import pytest
from appium.webdriver.common.appiumby import AppiumBy

from tests.conftest import required
from tests.support import accessibility, text_locator, unique_message


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.groups]


@pytest.fixture
def room(request, chat_pair):
    config = request.config
    name = config.getoption("--group-room")
    if not name:
        pytest.skip("Configure --group-room for a dedicated room joined by both QA accounts")
    primary, peer, direct_contact = chat_pair
    primary_nick = required(config, "--primary-nick")
    peer_nick = required(config, "--peer-nick")
    assert primary_nick != peer_nick, "Room participants need distinct nicknames"
    for app in (primary, peer):
        app.open_chat(name)
        app.text(name)
    return primary, peer, name, primary_nick, peer_nick, direct_contact


def test_room_reply_and_sender_survive_restart(room):
    """TC-GROUP-001: exchange a quoted reply in the room and reopen its history."""
    primary, peer, name, primary_nick, peer_nick, direct_contact = room
    original, reply = unique_message("group-post"), unique_message("group-reply")
    primary.send(original)
    peer.message(original)
    peer.text(primary_nick)
    peer.message(original).click()
    peer.tap_text("Reply")
    peer.send(reply)
    primary.message(reply)
    reply_bubble = f'//*[@text="{reply}"]/parent::*'
    primary.visible((AppiumBy.XPATH, f'{reply_bubble}//*[@text="{original}"]'))
    primary.visible((AppiumBy.XPATH, f'{reply_bubble}//*[@text="{peer_nick}"]'))

    primary.restart()
    primary.open_chat(name)
    primary.message(original)
    primary.message(reply)
    primary.visible((AppiumBy.XPATH, f'{reply_bubble}//*[@text="{peer_nick}"]'))
    primary.open_chat(direct_contact)
    assert not primary.has(text_locator(original))
    assert not primary.has(text_locator(reply))


def test_group_mention_completes_the_selected_nickname(room):
    """TC-GROUP-002: pick the peer's nickname and deliver the generated mention."""
    primary, peer, _, _, peer_nick, _ = room
    assert peer_nick.isascii(), "Use an ASCII fixture nickname for Android keyboard input"
    composer = primary.composer()
    assert composer.text in ("", "Message", "Send clear text message"), "Prepare an empty group composer"
    marker = unique_message("group-mention")
    prefix = f"@{peer_nick[:3]}"
    completed = f"{peer_nick}: "
    try:
        composer.send_keys(prefix)
        candidate = (AppiumBy.XPATH, f'//*[@text="{peer_nick}"]'
                     '/parent::*[@clickable="true" and @long-clickable="false"]')
        primary.visible(candidate).click()
        assert primary.composer().text == completed
        body = completed + marker
        primary.composer().send_keys(body)
        assert primary.composer().text == body
        primary.visible(accessibility("Send")).click()
        peer.message(body)
    finally:
        if primary.composer().text in (prefix, completed, completed + marker, marker):
            primary.composer().clear()
