import json
import socket
import subprocess

import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.messaging, pytest.mark.regression, pytest.mark.server_restart]

SERVER = "tatrak-qa-prosody"
XMPP_ADDRESS = ("127.0.0.1", 5222)


def podman(*args):
    return subprocess.check_output(["podman", *args], text=True, timeout=25)


def xmpp_port_open():
    try:
        with socket.create_connection(XMPP_ADDRESS, timeout=1):
            return True
    except OSError:
        return False


@pytest.fixture
def running_qa_server(request):
    if not request.config.getoption("--allow-qa-server-restart"):
        pytest.skip("Server restart case requires --allow-qa-server-restart")

    container, = json.loads(podman("inspect", "--type", "container", SERVER))
    assert container["ImageName"].split(":", 1)[0] == "localhost/tatrak-qa-prosody"
    ports = container["HostConfig"]["PortBindings"]
    assert ports.get("5222/tcp") == [{"HostIp": XMPP_ADDRESS[0], "HostPort": str(XMPP_ADDRESS[1])}]
    assert container["State"]["Running"] and xmpp_port_open(), "Start the isolated Prosody fixture first"

    yield container["Id"]

    if podman("inspect", "--format", "{{.State.Running}}", container["Id"]).strip() != "true":
        podman("start", container["Id"])
        wait_for_xmpp(request, online=True)


def wait_for_xmpp(request, online):
    from selenium.webdriver.support.ui import WebDriverWait

    WebDriverWait(request, request.config.getoption("--ui-timeout"), poll_frequency=0.3).until(
        lambda _: xmpp_port_open() == online,
        message=f"Prosody did not reach the expected XMPP port state (online={online})",
    )


def test_round_trip_recovers_after_server_restart(running_qa_server, chat_pair, request):
    """TC-NET-003: both signed-in clients recover after the local server restarts."""
    from appium.webdriver.common.appiumby import AppiumBy
    from tests.support import unique_message

    primary, peer, primary_contact = chat_pair
    before = unique_message("before-server-restart")
    primary.send(before)
    peer.message(before)

    podman("stop", "--time", "5", running_qa_server)
    wait_for_xmpp(request, online=False)
    primary.open_chat_list()
    primary.visible((AppiumBy.XPATH, '//android.widget.TextView[@text="Connecting…"]'))
    primary.open_chat(primary_contact)
    primary.message(before)

    podman("start", running_qa_server)
    wait_for_xmpp(request, online=True)
    outgoing = unique_message("after-server-restart")
    primary.send(outgoing)
    peer.message(outgoing)
    reply = unique_message("reply-after-server-restart")
    peer.send(reply)
    primary.message(reply)
