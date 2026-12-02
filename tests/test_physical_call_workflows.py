import subprocess

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.conftest import required
from tests.support import accessibility, unique_message
from tests.test_call_workflows import (
    check_connected_media,
    in_call,
    incoming_title,
    reopen_chat_after_call,
    show_controls,
    start_call,
)
from tests.test_media_workflows import bubble_after


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.physical_calls]


@pytest.fixture
def physical_call_pair(request, session_factory):
    config = request.config
    profile = config.getoption("--physical-peer-user")
    if not profile:
        pytest.skip("Select an unlocked secondary Android QA profile with --physical-peer-user")
    assert profile.isdecimal() and int(profile) > 0, "Use a secondary Android QA profile"
    phone = required(config, "--peer-udid")
    caller_serial = required(config, "--primary-udid")
    assert caller_serial != phone

    def shell(*args):
        return subprocess.check_output(["adb", "-s", phone, "shell", *args], text=True, timeout=15).strip()

    assert shell("getprop", "ro.kernel.qemu") != "1", "Select the physical QA phone as the peer"
    assert shell("am", "get-current-user") == profile, "Switch the phone to the configured QA profile"
    package = config.getoption("--app-package")
    assert shell("pm", "path", "--user", profile, package).startswith("package:")

    caller = session_factory("caller", caller_serial, 8200)
    receiver = session_factory("physical-qa-peer", phone, 8201, user_profile=int(profile))
    contact = required(config, "--primary-contact")
    caller_name = required(config, "--peer-contact")
    for app, label in ((caller, contact), (receiver, caller_name)):
        app.driver.update_settings({"waitForIdleTimeout": 100})
        app.open_chat(label)
    try:
        yield caller, receiver, contact, caller_name
    finally:
        for control in ("Hang up", "Exit"):
            if in_call(caller):
                show_controls(caller)
                if caller.has(accessibility(control)):
                    caller.visible(accessibility(control)).click()
        if shell("am", "get-current-user") == profile and receiver.driver.is_locked():
            receiver.driver.unlock()


def lock_qa_phone(receiver):
    receiver.driver.lock()
    WebDriverWait(receiver.driver, receiver.timeout, poll_frequency=0.3).until(
        lambda driver: driver.is_locked(), message="The QA phone did not lock",
    )


@pytest.mark.parametrize("media", ["audio", "video"])
def test_locked_physical_phone_can_answer_call(physical_call_pair, media):
    """TC-CALL-007/008: receive and answer a full-screen call on the locked QA phone."""
    caller, receiver, contact, caller_name = physical_call_pair
    lock_qa_phone(receiver)
    start_call(caller, contact, media)
    receiver.text(incoming_title(media))
    assert in_call(receiver), "Expected a full-screen incoming call without opening the notification shade"
    assert receiver.resource("with").text == caller_name
    receiver.visible(accessibility("Answer")).click()
    check_connected_media(caller, media)
    check_connected_media(receiver, media)

    show_controls(caller)
    caller.visible(accessibility("Hang up")).click()
    reopen_chat_after_call(caller, contact)
    if receiver.driver.is_locked():
        receiver.driver.unlock()
    reopen_chat_after_call(receiver, caller_name)


def test_unanswered_locked_phone_call_is_recorded_as_missed(physical_call_pair):
    """TC-CALL-009: an unanswered ringing call appears as Missed call in the exact chat."""
    caller, receiver, contact, caller_name = physical_call_pair
    marker = unique_message("before-missed-call")
    caller.send(marker)
    receiver.message(marker)
    lock_qa_phone(receiver)
    start_call(caller, contact, "audio")
    receiver.text("Incoming call")
    receiver.visible(accessibility("Answer"))
    caller.text("Ringing")
    caller.visible(accessibility("Hang up")).click()
    reopen_chat_after_call(caller, contact)
    if receiver.driver.is_locked():
        receiver.driver.unlock()
    reopen_chat_after_call(receiver, caller_name)
    receiver.visible((AppiumBy.XPATH, f'{bubble_after(marker)}//*[@text="Missed call"]'))
