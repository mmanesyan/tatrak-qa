from contextlib import contextmanager
import subprocess

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.support import text_locator, unique_message


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.openpgp]
KEYCHAIN_PACKAGE = "org.sufficientlysecure.keychain"


@pytest.fixture
def openpgp_fixtures(request):
    if not request.config.getoption("--openpgp-fixtures"):
        pytest.skip("Configure disposable OpenKeychain keys and pass --openpgp-fixtures")
    for role in ("primary", "peer"):
        serial = request.config.getoption(f"--{role}-udid")
        assert serial, f"Configure the {role} OpenPGP QA emulator"
        qemu = subprocess.check_output(["adb", "-s", serial, "shell", "getprop", "ro.kernel.qemu"],
                                       text=True, timeout=15)
        assert qemu.strip() == "1", "Use disposable emulators for the OpenPGP key fixtures"
        output = subprocess.check_output(["adb", "-s", serial, "shell", "pm", "path", KEYCHAIN_PACKAGE],
                                         text=True, timeout=15)
        assert output.startswith("package:"), f"Install OpenKeychain on {serial}"


@contextmanager
def classic_openpgp_chat(app, contact):
    previous = app.select_chat_encryption("OpenPGP")
    classic_input = (AppiumBy.ID, f"{app.package}:id/text_input")
    classic_view = text_locator("Classic view")
    try:
        WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
            lambda _: app.has(classic_input) or app.has(classic_view),
            message="OpenPGP did not expose its classic chat view",
        )
        if app.has(classic_view):
            app.visible(classic_view).click()
        app.resource("text_input")
        yield
    finally:
        if previous != "OpenPGP":
            app.restart()
            app.open_chat_list()
            app.tap_text(contact)
            security = (AppiumBy.ID, f"{app.package}:id/action_security")
            WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
                lambda _: app.has(security) or app.has(classic_view),
            )
            if app.has(security):
                app.visible(security).click()
                app.tap_text(previous)
            else:
                app.select_chat_encryption(previous)


def submit_openpgp(app, marker):
    field = app.resource("text_input")
    assert field.text in ("", "Send OpenPGP encrypted message", "Send encrypted message"), (
        "Start with an empty classic QA composer"
    )
    field.send_keys(marker)
    app.resource("textSendButton").click()


def encrypted_bubble(app, marker):
    body = f'//*[@resource-id="{app.package}:id/message_body" and @text="{marker}"]'
    icon = f'*[@resource-id="{app.package}:id/security_indicator"]'
    app.visible((AppiumBy.XPATH, body))
    app.visible((AppiumBy.XPATH, f'{body}/ancestor::*[@resource-id="{app.package}:id/message_box"][1]//{icon}'))


def test_openpgp_round_trip_decrypts_on_both_devices(openpgp_fixtures, chat_pair, request):
    """TC-PGP-001: both OpenKeychain-backed peers decrypt the intended encrypted message."""
    primary, peer, contact = chat_pair
    caller = request.config.getoption("--peer-contact")
    with classic_openpgp_chat(primary, contact), classic_openpgp_chat(peer, caller):
        outgoing, reply = unique_message("pgp-outgoing"), unique_message("pgp-reply")
        submit_openpgp(primary, outgoing)
        encrypted_bubble(peer, outgoing)
        submit_openpgp(peer, reply)
        encrypted_bubble(primary, reply)


def test_openpgp_missing_peer_key_keeps_message_unsent(openpgp_fixtures, third_chat, chat_pair):
    """TC-PGP-002: cancel the missing-key warning and retain the unsent draft."""
    unkeyed_peer, contact = third_chat
    primary, _, _ = chat_pair
    primary.open_chat(contact)
    marker = unique_message("pgp-missing-key")
    with classic_openpgp_chat(primary, contact):
        try:
            submit_openpgp(primary, marker)
            primary.text("No OpenPGP Key found")
            primary.text("Send clear text")
            primary.tap_text("Cancel")
            assert primary.resource("text_input").text == marker
            assert not unkeyed_peer.has(text_locator(marker)), "The peer received the rejected draft"
        finally:
            field = primary.resource("text_input")
            if field.text == marker:
                field.clear()
