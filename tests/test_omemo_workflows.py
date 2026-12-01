import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.omemo]


def require_omemo(app):
    from tests.support import accessibility

    app.visible(accessibility("More options")).click()
    try:
        app.text("Encrypted with OMEMO")
    finally:
        app.driver.press_keycode(4)


def check_received_key(app, body):
    from appium.webdriver.common.appiumby import AppiumBy

    app.message(body).click()
    app.tap_text("Message info")
    app.visible((AppiumBy.XPATH,
                 '//*[starts-with(@text,"OMEMO · trusted, not verified") or starts-with(@text,"OMEMO · verified")]'))
    app.text("Show this key in the key list")
    app.driver.press_keycode(4)
    app.composer()


def test_omemo_round_trip_displays_both_peer_keys(chat_pair):
    """TC-OMEMO-001 (text): each peer decrypts the message and shows a trusted OMEMO key."""
    from tests.support import unique_message

    primary, peer, _ = chat_pair
    require_omemo(primary)
    require_omemo(peer)

    outgoing = unique_message("omemo-outgoing")
    primary.send(outgoing)
    check_received_key(peer, outgoing)

    reply = unique_message("omemo-reply")
    peer.send(reply)
    check_received_key(primary, reply)
