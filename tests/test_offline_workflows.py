import re
import uuid
import xml.etree.ElementTree as ET

import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.messaging, pytest.mark.regression, pytest.mark.offline]


@pytest.fixture
def emulator_network(request):
    from tests.support import EmulatorNetwork

    if not request.config.getoption("--allow-emulator-network-toggle"):
        pytest.skip("Offline cases require --allow-emulator-network-toggle")
    serial = request.config.getoption("--primary-udid")
    if not serial or not re.fullmatch(r"emulator-\d+", serial):
        pytest.fail("Offline cases require an explicit primary emulator serial", pytrace=False)
    network = EmulatorNetwork(serial, request.config.getoption("--ui-timeout"))
    yield network
    network.restore()


def wait_for_message_status(app, body, statuses):
    from selenium.webdriver.support.ui import WebDriverWait

    def has_status(driver):
        for container in ET.fromstring(driver.page_source).iter("android.view.View"):
            if any(child.tag == "android.widget.TextView" and child.get("text") == body for child in container):
                if any(node.get("content-desc") in statuses for node in container.iter()):
                    return True
        return False

    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        has_status, message=f"Message did not reach any of these states: {statuses}",
    )


def visible_bubbles(app, body):
    from tests.support import text_locator

    return [
        node for node in app.driver.find_elements(*text_locator(body))
        if node.get_attribute("class") == "android.widget.TextView" and node.is_displayed()
    ]


def test_offline_send_is_queued_and_delivered_once(emulator_network, chat_pair):
    """TC-NET-001: a queued message is delivered after reconnect without a visible duplicate."""
    from tests.support import unique_message

    primary, peer, _ = chat_pair
    queued = unique_message("offline-queued")
    emulator_network.disconnect()
    primary.send(queued)
    wait_for_message_status(primary, queued, ("Sending",))
    assert not visible_bubbles(peer, queued)

    emulator_network.restore()
    peer.message(queued)
    wait_for_message_status(primary, queued, ("Sent", "Delivered", "Read"))

    emulator_network.disconnect()
    emulator_network.restore()
    probe = unique_message("after-reconnect")
    primary.send(probe)
    peer.message(probe)
    assert len(visible_bubbles(peer, queued)) == 1


def test_offline_recipient_gets_messages_in_order(emulator_network, chat_pair):
    """TC-NET-002: the offline recipient gets a three-message batch in order."""
    primary, peer, _ = chat_pair
    prefix = f"qa-batch-{uuid.uuid4().hex[:8]}"
    messages = [f"{prefix}-{index}" for index in range(1, 4)]
    emulator_network.disconnect()
    for message in messages:
        peer.send(message)
        wait_for_message_status(peer, message, ("Sent", "Delivered", "Read"))
        assert not visible_bubbles(primary, message)

    emulator_network.restore()
    primary.message(messages[-1])
    positions = []
    for message in messages:
        primary.message(message)
        bubbles = visible_bubbles(primary, message)
        assert len(bubbles) == 1, f"Expected exactly one visible bubble for {message!r}"
        positions.append(bubbles[0].rect["y"])
    assert positions[0] < positions[1] < positions[2], "Queued messages were rendered out of order"


def test_received_history_survives_offline_restart(emulator_network, chat_pair):
    """TC-HIST-002: a previously loaded message is readable after a fully offline restart."""
    from tests.support import unique_message

    primary, peer, contact = chat_pair
    original = unique_message("offline-history")
    peer.send(original)
    primary.message(original)

    emulator_network.disconnect()
    primary.restart()
    primary.open_chat(contact)
    primary.message(original)
    assert not emulator_network.online()
