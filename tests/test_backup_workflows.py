import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory
import uuid

import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.backup]

DOWNLOADS = PurePosixPath("/sdcard/Download")
BACKUP_DIR = DOWNLOADS / "Tatrak" / "Backup"


def adb(serial, *args):
    return subprocess.check_output(["adb", "-s", serial, *args], text=True, timeout=30).strip()


@pytest.fixture
def backup_devices(request, session_factory):
    config = request.config
    restore_serial = config.getoption("--restore-udid")
    if not restore_serial or not config.getoption("--allow-emulator-network-toggle"):
        pytest.skip("Backup cases require --restore-udid and --allow-emulator-network-toggle")
    jid = os.getenv("TATRAK_BACKUP_JID")
    password = os.getenv("TATRAK_BACKUP_PASSWORD")
    if not jid or not password:
        pytest.fail("Set TATRAK_BACKUP_JID and TATRAK_BACKUP_PASSWORD for the source QA account", pytrace=False)
    if not config.getoption("--test-server-sha256"):
        pytest.fail("Pass --test-server-sha256 for reconnecting the fresh restore emulator", pytrace=False)
    serials = [config.getoption("--primary-udid"), config.getoption("--peer-udid"), restore_serial]
    assert len(set(serials)) == 3 and all(serials), "Backup cases require three distinct emulators"
    for serial in serials:
        assert re.fullmatch(r"emulator-\d+", serial) and adb(serial, "shell", "getprop", "ro.kernel.qemu") == "1", (
            "Backup cases are restricted to explicitly configured QA emulators"
        )

    from tests.support import EmulatorNetwork

    network = EmulatorNetwork(restore_serial, config.getoption("--ui-timeout"))
    target = session_factory("restore", restore_serial, 8203)
    try:
        yield target, network, jid, password
    finally:
        network.restore()


def select_backup_settings(app):
    app.open_settings()
    app.scroll_to("Backup & Restore").click()


def allow_storage(app):
    from appium.webdriver.common.appiumby import AppiumBy

    button = (AppiumBy.ID, "com.android.permissioncontroller:id/permission_allow_button")
    if app.has(button):
        prompt = app.visible((AppiumBy.ID, "com.android.permissioncontroller:id/permission_message"))
        assert "photos and media" in prompt.text, "Expected the backup storage permission prompt"
        app.visible(button).click()


def backup_entries(serial):
    directory = shlex.quote(str(BACKUP_DIR))
    paths = adb(serial, "shell", f"if [ -d {directory} ]; then find {directory} -maxdepth 1 -type f -name '*.ceb'; fi")
    return {PurePosixPath(path) for path in paths.splitlines()}


def export_backup(app, serial, jid):
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import text_locator

    select_backup_settings(app)
    app.text("Tatrak: everything, restorable only in Tatrak")
    include_media = "Include photos and files"
    originally_enabled = app.switch_preference(include_media, True)
    try:
        before = backup_entries(serial)
        app.tap_text("Create backup")
        started = (AppiumBy.XPATH, '//*[contains(@text, "The backup has been started")]')

        def backup_started(_):
            allow_storage(app)
            return app.has(started)

        WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(backup_started)
        app.visible((AppiumBy.ID, "android:id/button1")).click()
        app.driver.open_notifications()
        completed = text_locator("Your backup has been created")

        def exported(_):
            files = sorted(file for file in backup_entries(serial) - before if file.name.startswith(f"{jid}."))
            return files[0] if len(files) == 1 and app.has(completed) else False

        try:
            return WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
                exported, message="Expected a new completed backup for the source QA account",
            )
        finally:
            app.driver.press_keycode(4)  # Close the notification shade.
    finally:
        if not originally_enabled:
            app.switch_preference(include_media, False)
        app.restart()


def begin_restore(app, request, jid, filename):
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import text_locator

    mode = text_locator("How would you like to start?")
    welcome = text_locator("Restore backup")
    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        lambda _: app.has(mode) or app.has(welcome),
        message="Use a fresh restore installation on the welcome screen",
    )
    if app.has(mode):
        choice = request.config.getoption("--setup-mode")
        assert choice, "Pass --setup-mode easy or advanced for the fresh restore installation"
        app.tap_text(choice.capitalize())
    assert not app.has(text_locator(jid)), "The restore installation must start at welcome"
    app.visible(welcome).click()

    open_backup = (AppiumBy.ID, f"{app.package}:id/action_open_backup_file")

    def backup_picker_ready(_):
        allow_storage(app)
        return app.has(open_backup)

    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        backup_picker_ready, message="The restore screen did not expose its file picker",
    )
    app.visible(open_backup).click()
    app.pick_download(filename)
    app.text(f"Enter your password for the account {jid} to restore the backup.")


def submit_backup_password(app, password):
    from appium.webdriver.common.appiumby import AppiumBy

    field = app.resource("account_password")
    field.send_keys(password)
    app.visible((AppiumBy.ID, "android:id/button1")).click()


def test_backup_restores_history_and_rejects_bad_inputs(backup_devices, chat_pair, request, tmp_path):
    """TC-BACKUP-001/002: reject bad backups, restore text and media offline, then send again."""
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility, text_locator, unique_message
    from tests.test_login import accept_pinned_certificate
    from tests.test_media_workflows import (
        download_image, make_fixture_image, send_attachment, staged_attachment, verify_saved_image,
    )

    target, network, jid, password = backup_devices
    source, peer, contact = chat_pair
    source_serial = request.config.getoption("--primary-udid")
    marker = unique_message("backed-up-history")
    source.send(marker)
    peer.message(marker)
    png = make_fixture_image(marker)
    with staged_attachment(source_serial, tmp_path / f"{marker}.png", png) as filename:
        send_attachment(source, filename)
        download_image(peer, marker, len(png))
        verify_saved_image(peer, request.config.getoption("--peer-udid"), marker, png)
    exported = export_backup(source, source_serial, jid)
    target_file = DOWNLOADS / f"qa-restore-{uuid.uuid4().hex}.ceb"

    with TemporaryDirectory(prefix="tatrak-qa-backup-") as scratch:
        valid = Path(scratch) / "valid.ceb"
        damaged = Path(scratch) / "damaged.ceb"
        try:
            adb(source_serial, "pull", str(exported), str(valid))
            original = valid.read_bytes()
            assert len(original) > 64, "Backup export was incomplete"
            damaged.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            network.disconnect()

            for fixture, attempted_password in ((valid, unique_message("wrong-backup-password")), (damaged, password)):
                adb(network.serial, "push", str(fixture), str(target_file))
                begin_restore(target, request, jid, target_file.name)
                submit_backup_password(target, attempted_password)
                errors = [text_locator(text) for text in (
                    "Could not decrypt backup. Is the password correct?", "Could not restore backup.",
                )]
                WebDriverWait(target.driver, target.timeout, poll_frequency=0.2).until(
                    lambda _: any(target.has(error) for error in errors),
                    message=f"Expected a decryption or integrity error for fixture {fixture.name}",
                )
                target.restart()
                target.visible(text_locator("Restore backup"))
                assert not target.has(accessibility("New chat")), "A rejected restore left an active account"

            adb(network.serial, "push", str(valid), str(target_file))
            begin_restore(target, request, jid, target_file.name)
            submit_backup_password(target, password)
            target.text("Review backup import")
            target.tap_text("Accept and import")

            battery_prompt = text_locator("Battery optimizations enabled")
            WebDriverWait(target.driver, target.timeout, poll_frequency=0.3).until(
                lambda _: target.has(battery_prompt) or target.has(accessibility("New chat")),
                message="Restore did not reach the chats screen",
            )
            if target.has(battery_prompt):
                target.driver.press_keycode(4)  # Dismiss the advisory without changing Android settings.
            target.open_chat(contact)
            target.message(marker)
            verify_saved_image(target, network.serial, marker, png)
            assert not network.online(), "Restored history must be visible before a server connection"

            source.driver.terminate_app(source.package)
            try:
                network.restore()
                disabled = text_locator("You have disabled this account")
                if target.has(disabled):
                    target.tap_text("Enable")

                def reconnected(_):
                    return (not accept_pinned_certificate(target, request)
                            and not target.has(disabled)
                            and target.has(accessibility("Online")))

                WebDriverWait(target.driver, target.timeout, poll_frequency=0.3).until(
                    reconnected, message="The restored account did not receive the peer's online presence",
                )
                new_message = unique_message("after-backup-restore")
                target.send(new_message)
                peer.message(new_message)
                reply = unique_message("reply-after-backup-restore")
                peer.send(reply)
                target.message(reply)
            finally:
                target.driver.terminate_app(target.package)
                source.driver.activate_app(source.package)
        finally:
            try:
                network.adb("rm", "-f", str(target_file))
            finally:
                adb(source_serial, "shell", f"rm -f {shlex.quote(str(exported))}")
