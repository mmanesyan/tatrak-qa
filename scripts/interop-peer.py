"""Independent Slixmpp client, run inside the isolated tatrak-qa-prosody container."""

import asyncio
import base64
import http.client
import json
import re
import socket
import ssl
import sys
from urllib.parse import urlsplit

import slixmpp


DOMAIN = "10.0.2.2"
CERT = f"/var/lib/prosody/certs/{DOMAIN}.crt"
PASSWORD = "secret123"  # The isolated Prosody image's disposable fixture password.


class LocalUploadConnection(http.client.HTTPSConnection):
    def connect(self):
        # The URL's XMPP fixture address points to the host only from Android.
        # Use the container loopback for TCP and keep the advertised TLS identity.
        connection = socket.create_connection(("127.0.0.1", self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(connection, server_hostname=DOMAIN)
        except OSError:
            connection.close()
            raise


def transfer(method, url, body=None, headers=None):
    location = urlsplit(url)
    assert location.scheme == "https" and location.netloc == f"{DOMAIN}:5281" and not location.fragment
    connection = LocalUploadConnection(DOMAIN, 5281, timeout=10, context=ssl.create_default_context(cafile=CERT))
    try:
        path = location.path + (f"?{location.query}" if location.query else "")
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        assert 200 <= response.status < 300, f"QA upload service returned HTTP {response.status}"
        return response.read(1024 * 1024)
    finally:
        connection.close()


class Peer(slixmpp.ClientXMPP):
    def __init__(self, scenario, local_user, app_user, marker, fixture):
        super().__init__(f"{local_user}@{DOMAIN}/qa-interop", PASSWORD)
        self.target = f"{app_user}@{DOMAIN}"
        self.scenario = scenario
        self.marker = marker
        self.fixture = fixture
        self.reply = None
        self.received = asyncio.get_running_loop().create_future()
        self.ssl_context = ssl.create_default_context(cafile=CERT)
        self.register_plugin("xep_0030")
        self.register_plugin("xep_0066")
        self.register_plugin("xep_0363")
        self.add_event_handler("session_start", self.start_fixture)
        self.add_event_handler("message", self.on_message)
        self.add_event_handler("failed_auth", self.on_auth_failure)

    def on_auth_failure(self, _):
        if not self.received.done():
            self.received.set_exception(RuntimeError("Could not authenticate the disposable Slixmpp account"))

    async def start_fixture(self, _):
        try:
            await self.get_roster(timeout=10)
            assert self.client_roster[self.target]["subscription"] == "both", "Seed the two QA roster entries"
            self.send_presence()
            self.send_message(mto=self.target, mbody=self.marker, mtype="chat")
            if self.scenario == "attachment":
                slot = await self["xep_0363"].request_slot(
                    f"upload.{DOMAIN}", f"{self.marker}.png", len(self.fixture), content_type="image/png",
                )
                put = slot["http_upload_slot"]["put"]
                headers = {"Content-Type": "image/png", **{h["name"]: h["value"] for h in put["headers"]}}
                await asyncio.to_thread(transfer, "PUT", put["url"], self.fixture, headers)
                url = slot["http_upload_slot"]["get"]["url"]
                message = self.make_message(mto=self.target, mbody=url, mtype="chat")
                message["oob"]["url"] = url
                message.send()
        except Exception as exc:
            if not self.received.done():
                self.received.set_exception(exc)

    async def on_message(self, stanza):
        if self.received.done() or str(stanza["from"].bare) != self.target:
            return
        if stanza["body"] == f"{self.marker}-reply":
            self.reply = stanza["body"]
            if self.scenario == "text":
                self.received.set_result({"reply": self.reply})
            return
        if self.scenario == "attachment" and self.reply:
            url = stanza["oob"]["url"]
            if url:
                try:
                    data = await asyncio.to_thread(transfer, "GET", url)
                except Exception as exc:
                    if not self.received.done():
                        self.received.set_exception(exc)
                else:
                    if not self.received.done():
                        self.received.set_result({"reply": self.reply, "attachment": base64.b64encode(data).decode()})


async def main():
    scenario, local_user, app_user, marker, fixture = sys.argv[1:]
    assert scenario in ("text", "attachment")
    assert local_user != app_user and all(re.fullmatch(r"[a-z0-9-]+", user) for user in (local_user, app_user))
    assert re.fullmatch(r"tatrak-qa-[a-z0-9-]+", marker)
    peer = Peer(scenario, local_user, app_user, marker, base64.b64decode(fixture, validate=True))
    peer.connect(host="127.0.0.1", port=5222)
    try:
        result = await asyncio.wait_for(peer.received, timeout=100)
        print(json.dumps(result), flush=True)
    finally:
        await peer.disconnect(wait=1)


if __name__ == "__main__":
    asyncio.run(main())
