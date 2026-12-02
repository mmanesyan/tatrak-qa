import os
import subprocess
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import pytest
from selenium.webdriver.support.ui import WebDriverWait

from tests.conftest import required
from tests.support import unique_message


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.unifiedpush]
EXAMPLE_PACKAGE = "org.unifiedpush.example"


def adb(serial, *args):
    return subprocess.check_output(["adb", "-s", serial, *args], text=True, timeout=15).strip()


def publish_push(endpoint, payload):
    request = Request(endpoint, data=payload, method="POST", headers={
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": "60",
    })
    try:
        with urlopen(request, timeout=15) as response:
            assert 200 <= response.status < 300
    except HTTPError as exc:
        pytest.fail(f"The QA push gateway returned HTTP {exc.code}", pytrace=False)
    except URLError:
        pytest.fail("Could not reach the configured QA push gateway over HTTPS", pytrace=False)


def test_tatrak_distributes_push_to_background_client(request, session_factory):
    """TC-PUSH-001: Tatrak relays the real gateway payload to UP-Example in the background."""
    endpoint = os.getenv("TATRAK_UNIFIEDPUSH_ENDPOINT")
    if not endpoint:
        pytest.skip("Configure a disposable UP-Example endpoint through TATRAK_UNIFIEDPUSH_ENDPOINT")
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        pytest.fail("Configure a disposable HTTPS UnifiedPush endpoint", pytrace=False)
    serial = required(request.config, "--primary-udid")
    assert adb(serial, "shell", "getprop", "ro.kernel.qemu") == "1", "Use a dedicated QA emulator"
    assert adb(serial, "shell", "pm", "path", EXAMPLE_PACKAGE).startswith("package:")

    app = session_factory("distributor", serial, 8200)
    app.driver.activate_app(EXAMPLE_PACKAGE)
    WebDriverWait(app.driver, app.timeout).until(lambda driver: driver.current_package == EXAMPLE_PACKAGE)
    app.driver.press_keycode(3)
    assert app.driver.current_package != EXAMPLE_PACKAGE

    marker = unique_message("unifiedpush")
    payload = urlencode({"title": "Tatrak QA push", "message": marker}).encode()
    log_origin = int(adb(serial, "shell", "date", "+%s"))
    publish_push(endpoint, payload)
    app.driver.open_notifications()
    try:
        app.text(marker)

        def distributor_delivered(_):
            pid = adb(serial, "shell", "pidof", app.package)
            if not pid.isdecimal():
                return False
            log = adb(serial, "logcat", "-d", "-v", "epoch", "--pid", pid, "-s", "tatrak")
            expected = f"broadcasting a {len(payload)} bytes push message to {EXAMPLE_PACKAGE}"
            return any(float(line.split()[0]) >= log_origin for line in log.splitlines() if expected in line)

        WebDriverWait(app.driver, app.timeout, poll_frequency=0.5).until(
            distributor_delivered, message="No matching push delivery came from the Tatrak distributor",
        )
    finally:
        app.driver.press_keycode(4)
