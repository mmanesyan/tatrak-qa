import subprocess

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.conftest import required
from tests.support import accessibility, text_locator, unique_message
from tests.test_media_workflows import (
    download_image, make_fixture_image, media_emulators, open_attachment_menu, send_attachment,
    staged_attachment, verify_saved_image,
)


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.omemo]


def require_omemo(app):
    app.visible(accessibility("More options")).click()
    try:
        app.text("Encrypted with OMEMO")
    finally:
        app.driver.press_keycode(4)


def check_received_key(app, body):
    app.message(body).click()
    check_open_message_menu_key(app)


def check_open_message_menu_key(app):
    app.tap_text("Message info")
    app.visible((AppiumBy.XPATH,
                 '//*[starts-with(@text,"OMEMO · trusted, not verified") or starts-with(@text,"OMEMO · verified")]'))
    app.text("Show this key in the key list")
    app.driver.press_keycode(4)
    app.composer()


def test_omemo_round_trip_displays_both_peer_keys(chat_pair):
    """TC-OMEMO-001 (text): each peer decrypts the message and shows a trusted OMEMO key."""
    primary, peer, _ = chat_pair
    require_omemo(primary)
    require_omemo(peer)

    outgoing = unique_message("omemo-outgoing")
    primary.send(outgoing)
    check_received_key(peer, outgoing)

    reply = unique_message("omemo-reply")
    peer.send(reply)
    check_received_key(primary, reply)


def server_uploads():
    files = subprocess.check_output([
        "podman", "exec", "tatrak-qa-prosody", "find", "/var/lib/prosody", "-type", "f",
        "-path", "*/upload%2e10%2e0%2e2%2e2/http_file_share/*.bin",
    ], text=True, timeout=15)
    return set(files.splitlines())


def test_omemo_attachment_is_encrypted_on_the_server(media_emulators, chat_pair, tmp_path):
    """TC-OMEMO-001 (media): verify the server blob, the OMEMO stamp, and recovered bytes."""
    primary, peer, _ = chat_pair
    sender, receiver = media_emulators
    require_omemo(primary)
    require_omemo(peer)
    marker = unique_message("encrypted-attachment")
    png = make_fixture_image(marker)
    primary.send(marker)
    peer.message(marker)
    previous = server_uploads()
    with staged_attachment(sender, tmp_path / f"{marker}.png", png) as filename:
        send_attachment(primary, filename)
        download_image(peer, marker, len(png))
        verify_saved_image(peer, receiver, marker, png)

    uploaded = server_uploads() - previous
    assert len(uploaded) == 1, "Use an isolated server with a single upload during this scenario"
    ciphertext = subprocess.check_output([
        "podman", "exec", "tatrak-qa-prosody", "cat", uploaded.pop(),
    ], timeout=15)
    assert len(ciphertext) == len(png) + 16, "Expected an encrypted upload with its authentication tag"
    assert not ciphertext.startswith(b"\x89PNG\r\n\x1a\n")
    assert marker.encode() not in ciphertext

    open_attachment_menu(peer, marker)
    check_open_message_menu_key(peer)


@pytest.fixture
def replacement_peer(request, session_factory):
    config = request.config
    serial = config.getoption("--replacement-peer-udid")
    if not serial:
        pytest.skip("Configure a new device for the same disposable peer JID with --replacement-peer-udid")
    assert serial not in {required(config, "--primary-udid"), required(config, "--peer-udid")}

    def open_peer():
        app = session_factory("replacement-peer", serial, 8205)
        app.open_chat(required(config, "--peer-contact"))
        return app

    return open_peer


def test_untrusted_omemo_device_requires_a_trust_decision(replacement_peer, chat_pair):
    """TC-OMEMO-002: cancel the trust prompt and verify the draft was not sent."""
    primary, peer, contact = chat_pair
    require_omemo(primary)
    primary.open_settings()
    primary.tap_text("Security")
    preference = "Blind Trust Before Verification"
    original = primary.switch_preference(preference, False)
    draft = unique_message("untrusted-device")
    try:
        primary.restart()
        primary.open_chat(contact)
        replacement = replacement_peer()
        require_omemo(replacement)
        primary.composer().send_keys(draft)
        assert primary.composer().text == draft, "The trust test needs an empty initial composer"
        primary.visible(accessibility("Send")).click()
        primary.text("Trust OMEMO Fingerprints")
        WebDriverWait(primary.driver, primary.timeout).until(
            lambda driver: driver.current_activity.endswith("TrustKeysActivity"),
        )
        primary.driver.press_keycode(4)
        assert primary.composer().text == draft, "Cancelling key verification lost the unsent draft"
        sent = (AppiumBy.XPATH, f'//android.widget.TextView[@text="{draft}"]')
        assert not primary.has(sent), "The sender displayed a sent bubble"
        assert not peer.has(text_locator(draft)), "The previously trusted device received the rejected message"
        assert not replacement.has(text_locator(draft)), "The untrusted device received the rejected message"

        primary.composer().clear()
        require_omemo(primary)
    finally:
        primary.restart()
        primary.open_chat(contact)
        if primary.composer().text == draft:
            primary.composer().clear()
        primary.open_settings()
        primary.tap_text("Security")
        primary.switch_preference(preference, original)
        primary.restart()
