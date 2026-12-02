import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.support import EmulatorNetwork, unique_message
from tests.test_media_workflows import (
    download_image,
    make_fixture_image,
    send_attachment,
    staged_attachment,
    verify_saved_image,
)


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.upgrade]
RELEASE_CERT = "3bae017d66664f88502ab51a6868621c1f93fd47004b3666796d3cd9a6946d9b"


def run(*args, timeout=30):
    # Several Android tools write useful failure status to either stream.
    return subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)


def checked(*args, timeout=30):
    result = run(*args, timeout=timeout)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def build_tool(name):
    sdk = Path(os.environ.get("ANDROID_HOME", ".tools/android-sdk"))
    candidates = sorted(sdk.glob(f"build-tools/*/{name}"), reverse=True)
    assert candidates, f"Android SDK build-tools do not include {name}"
    return str(candidates[0])


def apk_metadata(apk):
    out = checked(build_tool("aapt"), "dump", "badging", str(apk))
    version = re.search(r"^package: name='([^']+)' versionCode='(\d+)'", out, re.MULTILINE)
    assert version, f"Could not read package and version from {apk.name}"
    signers = checked(build_tool("apksigner"), "verify", "--print-certs", str(apk))
    fingerprints = set(re.findall(r"certificate SHA-256 digest: ([0-9a-f]+)", signers))
    assert fingerprints, f"Could not read APK signers from {apk.name}"
    return version[1], int(version[2]), fingerprints


def installed_version(serial, package):
    dump = checked("adb", "-s", serial, "shell", "dumpsys", "package", package)
    version = re.search(r"(?m)^\s*versionCode=(\d+)", dump)
    assert version, f"Install the baseline APK on {serial} before running upgrade cases"
    return int(version[1])


@pytest.fixture
def upgrade_release(request, tmp_path):
    config = request.config
    baseline = config.getoption("--baseline-apk")
    target = config.getoption("--upgrade-apk")
    if not baseline or not target:
        pytest.skip("Configure --baseline-apk and --upgrade-apk for the release upgrade cases")
    serial = config.getoption("--primary-udid")
    assert serial and re.fullmatch(r"emulator-\d+", serial), "Select a disposable primary QA emulator"
    assert checked("adb", "-s", serial, "shell", "getprop", "ro.kernel.qemu").strip() == "1"
    baseline, target = Path(baseline).resolve(strict=True), Path(target).resolve(strict=True)
    package = config.getoption("--app-package")
    baseline_package, baseline_version, baseline_signers = apk_metadata(baseline)
    target_package, target_version, target_signers = apk_metadata(target)
    assert baseline_package == target_package == package
    assert baseline_version < target_version, "The target APK must have a higher version code"
    assert baseline_signers == target_signers and RELEASE_CERT in baseline_signers
    assert installed_version(serial, package) == baseline_version, "Start with the supplied baseline APK installed"
    package_paths = checked("adb", "-s", serial, "shell", "pm", "path", package).splitlines()
    assert len(package_paths) == 1 and package_paths[0].startswith("package:")
    installed = tmp_path / "installed.apk"
    checked("adb", "-s", serial, "pull", package_paths[0].removeprefix("package:"), str(installed))
    assert apk_metadata(installed) == (package, baseline_version, baseline_signers)
    return serial, package, baseline_version, target, target_version


def test_update_with_a_different_signer_is_rejected(upgrade_release, chat_pair, tmp_path):
    """TC-UPGRADE-002: a wrong-signed release candidate cannot replace the installed app."""
    serial, package, baseline_version, target, target_version = upgrade_release
    primary, peer, contact = chat_pair
    marker = unique_message("before-rejected-update")
    primary.send(marker)
    peer.message(marker)

    keystore = tmp_path / "qa.jks"
    wrong_apk = tmp_path / "wrong-signer.apk"
    keytool = str(Path(os.environ["JAVA_HOME"]) / "bin" / "keytool") if os.getenv("JAVA_HOME") else "keytool"
    checked(keytool, "-genkeypair", "-keystore", str(keystore), "-storepass", "qatestonly",
            "-keypass", "qatestonly", "-alias", "qa", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "3650", "-dname", "CN=Tatrak QA Wrong Signer", "-noprompt")
    checked(build_tool("apksigner"), "sign", "--ks", str(keystore), "--ks-key-alias", "qa",
            "--ks-pass", "pass:qatestonly", "--key-pass", "pass:qatestonly", "--out", str(wrong_apk), str(target))
    wrong_package, wrong_version, wrong_signers = apk_metadata(wrong_apk)
    assert (wrong_package, wrong_version) == (package, target_version) and RELEASE_CERT not in wrong_signers

    result = run("adb", "-s", serial, "install", "-r", str(wrong_apk), timeout=90)
    assert result.returncode and "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in (result.stdout + result.stderr)
    assert installed_version(serial, package) == baseline_version
    primary.restart()
    primary.open_chat(contact)
    primary.message(marker)


def test_signed_upgrade_preserves_account_history_attachment_and_draft(upgrade_release, chat_pair, tmp_path, request):
    """TC-UPGRADE-001: update an existing installation and open the migrated data offline."""
    if not request.config.getoption("--allow-emulator-network-toggle"):
        pytest.skip("The upgrade case verifies local data offline; pass --allow-emulator-network-toggle")
    serial, package, _, target, target_version = upgrade_release
    primary, peer, contact = chat_pair
    other_serial = request.config.getoption("--peer-udid")
    assert checked("adb", "-s", other_serial, "shell", "getprop", "ro.kernel.qemu").strip() == "1"
    network = EmulatorNetwork(serial, primary.timeout)

    marker = unique_message("before-update")
    peer.send(marker)
    primary.message(marker)
    image = make_fixture_image(marker)
    with staged_attachment(other_serial, tmp_path / f"{marker}.png", image) as filename:
        send_attachment(peer, filename)
        download_image(primary, marker, len(image))
        verify_saved_image(primary, serial, marker, image)

    draft = unique_message("draft-before-update")
    composer = primary.composer()
    assert composer.text in ("", "Send clear text message", "Send encrypted message"), "Start with an empty QA composer"
    try:
        composer.send_keys(draft)
        if primary.driver.is_keyboard_shown():
            primary.driver.hide_keyboard()
        primary.open_chat_list()  # Persist the unsent draft by leaving the conversation.
        network.disconnect()
        primary.driver.terminate_app(package)
        checked("adb", "-s", serial, "install", "-r", str(target), timeout=120)
        assert installed_version(serial, package) == target_version
        primary.driver.activate_app(package)
        primary.open_chat(contact)
        primary.message(marker)
        assert primary.composer().text == draft, "The upgrade lost the chat draft"
        verify_saved_image(primary, serial, marker, image)
        assert not network.online(), "Reading the attachment must work from local data after the upgrade"
    finally:
        network.restore()
        primary.driver.activate_app(package)
        primary.open_chat(contact)
        if primary.composer().text == draft:
            primary.composer().clear()

    outgoing = unique_message("after-update")
    primary.send(outgoing)
    peer.message(outgoing)
    reply = unique_message("reply-after-update")
    peer.send(reply)
    primary.message(reply)
