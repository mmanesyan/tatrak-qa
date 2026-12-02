import re
from contextlib import ExitStack

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.support import RuntimePermission, accessibility, text_locator


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.calls]

AUDIO = pytest.param("audio", id="audio")
VIDEO = pytest.param("video", id="video")


def in_call(app):
    return app.driver.current_activity.endswith("RtpSessionActivity")


def call_view(app, name):
    return AppiumBy.ID, f"{app.package}:id/{name}"


def show_controls(app):
    if not app.has(accessibility("Hang up")) and app.has(call_view(app, "remote_video")):
        app.resource("remote_video").click()


@pytest.fixture
def call_pair(chat_pair, request, media):
    caller, receiver, _ = chat_pair
    with ExitStack() as permissions:
        for role, app in (("primary", caller), ("peer", receiver)):
            # The call timer and video surface update continuously.
            app.driver.update_settings({"waitForIdleTimeout": 100})
            serial = request.config.getoption(f"--{role}-udid")
            microphone = RuntimePermission(serial, app, "RECORD_AUDIO")
            sdk = int(microphone.shell("getprop", "ro.build.version.sdk"))
            requested = [microphone]
            if media == "video":
                requested.append(RuntimePermission(serial, app, "CAMERA"))
            if sdk >= 31:
                requested.append(RuntimePermission(serial, app, "BLUETOOTH_CONNECT"))
            if sdk >= 37:
                requested.append(RuntimePermission(serial, app, "ACCESS_LOCAL_NETWORK"))
            for permission in requested:
                if not permission.granted:
                    permissions.callback(permission.restore)
                    permission.set(True)
        try:
            yield chat_pair
        finally:
            for app in (caller, receiver):
                if not in_call(app):
                    continue
                show_controls(app)
                for button in ("Hang up", "Dismiss", "Exit"):
                    control = accessibility(button)
                    if app.has(control):
                        app.visible(control).click()
                        break
                else:
                    app.driver.terminate_app(app.package)


def start_call(caller, contact, media):
    kind = "Video call" if media == "video" else "Audio call"
    confirmation = f"Video call with {contact}?" if media == "video" else f"Call {contact}?"
    caller.visible(accessibility(kind)).click()
    caller.text(confirmation)
    caller.visible((AppiumBy.ID, "android:id/button1")).click()
    caller.visible(accessibility("Hang up"))


def incoming_title(media):
    return "Incoming video call" if media == "video" else "Incoming call"


def open_incoming_call(receiver, caller_name, media):
    title = incoming_title(media)
    answer = accessibility("Answer")
    if not (in_call(receiver) and receiver.has(answer)):
        receiver.driver.open_notifications()

        def incoming(_):
            if receiver.has(answer) and in_call(receiver):
                return True
            return receiver.has(text_locator(title))

        WebDriverWait(receiver.driver, receiver.timeout, poll_frequency=0.3).until(
            incoming, message=f"The peer did not receive the {media} call",
        )
        if not in_call(receiver):
            receiver.tap_text(title)
    receiver.visible(answer)
    assert in_call(receiver), "Expected the app's incoming call screen"
    receiver.text(title)
    assert receiver.resource("with").text == caller_name


def reopen_chat_after_call(app, contact):
    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        lambda _: not in_call(app), message="The call screen stayed open after the call ended",
    )
    app.driver.activate_app(app.package)
    app.open_chat(contact)
    app.text(contact)


@pytest.mark.parametrize("media", [AUDIO, VIDEO])
def test_answer_call_connects_both_peers_and_hang_up_ends_it(call_pair, media, request):
    """TC-CALL-001/002: answer the call, check media UI, then end it on both devices."""
    caller, receiver, contact = call_pair
    caller_name = request.config.getoption("--peer-contact")
    start_call(caller, contact, media)
    open_incoming_call(receiver, caller_name, media)
    receiver.visible(accessibility("Answer")).click()

    check_connected_media(caller, media)
    check_connected_media(receiver, media)

    if media == "video":
        enabled = accessibility("Video is enabled. Tap to disable.")
        disabled = accessibility("Video is disabled. Tap to enable.")
        show_controls(caller)
        caller.visible(enabled).click()
        caller.visible(disabled).click()
        caller.visible(enabled)

    show_controls(caller)
    caller.visible(accessibility("Hang up")).click()
    reopen_chat_after_call(caller, contact)
    reopen_chat_after_call(receiver, caller_name)


def check_connected_media(app, media):
    if media == "video":
        app.resource("remote_video_wrapper")
        app.resource("local_video")
        return
    app.text("Connected")
    duration = app.resource("duration").text
    assert re.fullmatch(r"\d+:\d{2}(?::\d{2})?", duration)
    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        lambda _: app.resource("duration").text != duration,
        message="The active audio call timer never advanced",
    )


@pytest.mark.parametrize("media", [AUDIO, VIDEO])
def test_receiver_can_decline_an_incoming_call(call_pair, media, request):
    """TC-CALL-003/004: dismiss the incoming call and observe Busy on the caller."""
    caller, receiver, contact = call_pair
    caller_name = request.config.getoption("--peer-contact")
    start_call(caller, contact, media)
    open_incoming_call(receiver, caller_name, media)
    receiver.visible(accessibility("Dismiss")).click()
    caller.text("Busy")
    caller.visible(accessibility("Exit")).click()
    reopen_chat_after_call(receiver, caller_name)
    reopen_chat_after_call(caller, contact)


@pytest.mark.parametrize("media", [AUDIO, VIDEO])
def test_caller_hang_up_while_ringing_clears_the_incoming_call(call_pair, media, request):
    """TC-CALL-005/006: cancel a ringing call and clear the peer's answer action."""
    caller, receiver, contact = call_pair
    caller_name = request.config.getoption("--peer-contact")
    start_call(caller, contact, media)
    open_incoming_call(receiver, caller_name, media)
    caller.text("Ringing")
    caller.visible(accessibility("Hang up")).click()
    reopen_chat_after_call(caller, contact)
    reopen_chat_after_call(receiver, caller_name)
    receiver.driver.open_notifications()
    try:
        receiver.wait_hidden(text_locator(incoming_title(media)))
    finally:
        receiver.driver.press_keycode(4)
