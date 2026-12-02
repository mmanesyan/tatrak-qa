import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.messaging, pytest.mark.regression, pytest.mark.notifications]


def test_notification_opens_the_expected_chat(chat_pair):
    """TC-NOTIFY-001: the notification for a backgrounded account opens the target chat."""
    from tests.support import accessibility, unique_message

    primary, peer, contact = chat_pair
    primary.driver.press_keycode(3)  # Android Home
    notification = unique_message("notification")
    peer.send(notification)
    primary.driver.open_notifications()
    primary.text(notification).click()

    primary.visible(accessibility("More options"))
    primary.text(contact)
    primary.composer()
    primary.message(notification)


def test_muted_chat_keeps_history_without_suppressing_other_chats(third_chat, chat_pair):
    """TC-NOTIFY-002: mute B, receive C's notification, then unmute B."""
    from tests.support import text_locator, unique_message
    from tests.test_chat_workflows import select_chat

    third, other_contact = third_chat
    primary, peer, contact = chat_pair
    primary.open_chat_list()
    select_chat(primary, contact, "Mute")
    primary.tap_text("Until further notice")
    muted = True
    try:
        primary.driver.press_keycode(3)
        muted_message = unique_message("while-muted")
        peer.send(muted_message)
        # A reply from the muted conversation is confirmed in history before using another
        # chat's notification as a positive control.
        primary.driver.activate_app(primary.package)
        primary.open_chat(contact)
        primary.message(muted_message)
        primary.open_chat(other_contact)
        primary.driver.press_keycode(3)
        suppressed = unique_message("second-while-muted")
        control = unique_message("unmuted-control")
        peer.send(suppressed)
        third.send(control)
        primary.driver.open_notifications()
        primary.text(control)
        assert not primary.has(text_locator(suppressed)), "The muted chat posted a notification"
        primary.tap_text(control)
        primary.message(control)

        primary.open_chat(contact)
        primary.message(suppressed)
        primary.open_chat_list()
        select_chat(primary, contact, "Unmute")
        muted = False
        primary.driver.press_keycode(3)
        restored = unique_message("after-unmute")
        peer.send(restored)
        primary.driver.open_notifications()
        primary.tap_text(restored)
        primary.message(restored)
    finally:
        if muted:
            primary.driver.press_keycode(4)
            primary.restart()
            primary.open_chat_list()
            select_chat(primary, contact, "Unmute")


def test_notification_permission_denial_preserves_foreground_delivery(chat_pair, request):
    """TC-PERM-001: receive in foreground when denied, then grant and receive in background."""
    import subprocess
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import RuntimePermission, text_locator, unique_message

    serial = request.config.getoption("--primary-udid")
    api = subprocess.check_output(["adb", "-s", serial, "shell", "getprop", "ro.build.version.sdk"], text=True)
    if int(api) < 33:
        pytest.skip("Notification runtime permission requires Android 13 or newer")
    primary, peer, contact = chat_pair
    permission = RuntimePermission(serial, primary, "POST_NOTIFICATIONS")
    try:
        permission.set(False)
        primary.driver.activate_app(primary.package)
        deny = (AppiumBy.XPATH, '//*[contains(@resource-id, ":id/permission_deny")]')

        def ready(_):
            if primary.has(deny):
                primary.visible(deny).click()
            return primary.has((AppiumBy.ACCESSIBILITY_ID, "New chat")) or primary.has(text_locator(contact))

        WebDriverWait(primary.driver, primary.timeout).until(ready)
        primary.open_chat(contact)
        foreground = unique_message("notifications-denied-foreground")
        peer.send(foreground)
        primary.message(foreground)

        primary.driver.press_keycode(3)
        background = unique_message("notifications-denied-background")
        peer.send(background)
        primary.driver.open_notifications()
        assert not primary.has(text_locator(background)), "A notification was shown despite permission denial"
        primary.driver.press_keycode(4)
        primary.driver.activate_app(primary.package)
        primary.open_chat(contact)
        primary.message(background)

        permission.set(True)
        primary.driver.press_keycode(3)
        granted = unique_message("notifications-granted")
        peer.send(granted)
        primary.driver.open_notifications()
        primary.tap_text(granted)
        primary.message(granted)
    finally:
        permission.restore()
