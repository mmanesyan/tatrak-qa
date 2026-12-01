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
