import base64
import json
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.conftest import required
from tests.support import unique_message
from tests.test_media_workflows import (
    download_image,
    make_fixture_image,
    send_attachment,
    staged_attachment,
    verify_saved_image,
)


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.interop]
PEER_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "interop-peer.py"
SERVER = "tatrak-qa-prosody"


@pytest.fixture
def interop(request, session_factory):
    config = request.config
    local_user = config.getoption("--interop-local-user")
    app_user = config.getoption("--interop-app-user")
    if not local_user or not app_user:
        pytest.skip("Configure --interop-local-user and --interop-app-user for the isolated Slixmpp peer")
    serial = required(config, "--primary-udid")
    qemu = subprocess.check_output(["adb", "-s", serial, "shell", "getprop", "ro.kernel.qemu"],
                                  text=True, timeout=15)
    assert qemu.strip() == "1", "Use a disposable QA emulator"
    image = subprocess.check_output(["podman", "inspect", "--format", "{{.ImageName}}", SERVER],
                                    text=True, timeout=15).strip()
    assert image.split(":", 1)[0] == "localhost/tatrak-qa-prosody"
    app = session_factory("tatrak", serial, 8200)
    contact = required(config, "--primary-contact")
    app.open_chat(contact)
    previous = app.select_chat_encryption("Clear text")
    try:
        yield app, serial, local_user, app_user
    finally:
        if previous != "Clear text":
            app.restart()
            app.open_chat(contact)
            app.select_chat_encryption(previous)


@contextmanager
def slixmpp_peer(scenario, local_user, app_user, marker, png=b""):
    command = ["podman", "exec", SERVER, "python3", "-c", PEER_SCRIPT.read_text(),
               scenario, local_user, app_user, marker, base64.b64encode(png).decode()]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()


def peer_result(process):
    stdout, stderr = process.communicate(timeout=55)
    assert process.returncode == 0, stderr
    return json.loads(stdout)


def test_text_round_trip_with_slixmpp(interop):
    """TC-XMPP-001: Tatrak and an independent XMPP client exchange exact message text."""
    app, _, local_user, app_user = interop
    marker = unique_message("slixmpp-text")
    with slixmpp_peer("text", local_user, app_user, marker) as peer:
        app.message(marker)
        reply = f"{marker}-reply"
        app.send(reply)
        assert peer_result(peer) == {"reply": reply}


def test_attachments_round_trip_with_slixmpp(interop, tmp_path):
    """TC-XMPP-002: both clients receive an HTTP-uploaded PNG with matching bytes."""
    app, serial, local_user, app_user = interop
    marker = unique_message("slixmpp-image")
    incoming = make_fixture_image(marker)
    outgoing = make_fixture_image(f"{marker}-reply")
    with slixmpp_peer("attachment", local_user, app_user, marker, incoming) as peer:
        app.message(marker)
        download_image(app, marker, len(incoming))
        verify_saved_image(app, serial, marker, incoming)
        reply = f"{marker}-reply"
        app.send(reply)
        with staged_attachment(serial, tmp_path / f"{reply}.png", outgoing) as filename:
            send_attachment(app, filename)
            received = peer_result(peer)
        assert received["reply"] == reply
        assert base64.b64decode(received["attachment"], validate=True) == outgoing
