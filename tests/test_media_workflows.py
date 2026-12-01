from pathlib import PurePosixPath
import re
import shlex
from struct import pack, unpack_from
import subprocess
import zlib

import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.media]

RED = (225, 15, 75)
BLUE = (18, 181, 221)
SAVED_IMAGES = "/sdcard/Pictures/Tatrak"


def make_fixture_image(token):
    def chunk(kind, data):
        return pack(">I", len(data)) + kind + data + pack(">I", zlib.crc32(kind + data))

    width, height = 88, 60
    row = b"\x00" + bytes(RED) * (width // 2) + bytes(BLUE) * (width // 2)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"QA\x00" + token.encode("ascii"))
            + chunk(b"IDAT", zlib.compress(row * height))
            + chunk(b"IEND", b""))


def adb(serial, *args):
    return subprocess.check_output(["adb", "-s", serial, *args], timeout=15)


@pytest.fixture
def media_emulators(request):
    serials = tuple(request.config.getoption(f"--{role}-udid") for role in ("primary", "peer"))
    assert all(serials) and len(set(serials)) == 2, "Configure two distinct media QA emulators"
    for serial in serials:
        assert re.fullmatch(r"emulator-\d+", serial) and adb(serial, "shell", "getprop", "ro.kernel.qemu").strip() == b"1", (
            "The media workflow stages and saves files on dedicated QA emulators"
        )
    return serials


def rendered_fixture(serial):
    raw = adb(serial, "exec-out", "screencap")
    width, height, pixel_format = unpack_from("<III", raw)
    header = len(raw) - width * height * 4
    assert pixel_format == 1 and header in (12, 16), "Expected an RGBA8888 emulator screenshot"

    def pixel(x):
        offset = header + 4 * ((height // 2) * width + x)
        return tuple(raw[offset:offset + 3])

    samples = (pixel(width // 4), pixel(3 * width // 4))
    return all(abs(actual - expected) <= 8
               for color, expected_color in zip(samples, (RED, BLUE))
               for actual, expected in zip(color, expected_color))


def saved_images(serial):
    files = adb(serial, "shell", f"if [ -d {SAVED_IMAGES} ]; then find {SAVED_IMAGES} -maxdepth 1 -type f -name '*.png'; fi")
    return set(files.decode().splitlines())


def test_png_is_uploaded_downloaded_and_opened(media_emulators, chat_pair, tmp_path):
    """TC-MEDIA-001: attach a generated PNG, open it on the peer, and verify the pixels and bytes."""
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility, text_locator, unique_message

    primary, peer, _ = chat_pair
    sender, receiver = media_emulators
    marker = unique_message("next-message-is-a-png")
    png = make_fixture_image(marker)
    fixture = tmp_path / f"{marker}.png"
    fixture.write_bytes(png)
    remote_file = str(PurePosixPath("/sdcard/Download") / fixture.name)
    previous_saves = saved_images(receiver)
    copied_file = None

    adb(sender, "push", str(fixture), remote_file)
    try:
        primary.send(marker)
        peer.message(marker)
        primary.visible(accessibility("Attach")).click()
        primary.tap_text("File")
        primary.pick_download(fixture.name)
        primary.visible(accessibility("Remove attachment"))
        primary.visible(accessibility("Send")).click()

        # The chat list exposes newest rows first. Scope to the new message directly above the
        # unique marker because downloaded photo thumbnails have no filename in the chat UI.
        attachment = (f'//android.widget.TextView[@text="{marker}"]/../..'
                      '/preceding-sibling::android.view.View[@clickable="true"][1]/android.view.View[1]')
        download_size = (AppiumBy.XPATH, f'{attachment}//android.widget.TextView[@text="{len(png)} B"]')
        offer = peer.visible(download_size)
        peer.driver.execute_script("mobile: clickGesture", {"elementId": offer.id})
        # The byte count can disappear during the transfer. Wait for the photo bubble, since a
        # tap while the remote file card is still downloading would cancel the transfer.
        photo = peer.visible((AppiumBy.XPATH,
                              f'{attachment}[not(.//android.widget.TextView[@text="image"])]'
                              '[android.view.View/android.view.View]'))
        peer.driver.execute_script("mobile: clickGesture", {"elementId": photo.id})
        peer.visible(accessibility("Save"))
        assert peer.driver.current_activity.endswith("MediaViewerActivity")
        wait = WebDriverWait(peer.driver, peer.timeout, poll_frequency=0.3)
        wait.until(lambda _: rendered_fixture(receiver), message="The viewer did not render the fixture's colors")

        peer.visible(accessibility("Save")).click()
        warning = text_locator("The saved copy is not encrypted: other apps and cloud backup can read it.")

        def exact_copy(_):
            if peer.has(warning):
                peer.visible((AppiumBy.ID, "android:id/button1")).click()
            for path in saved_images(receiver) - previous_saves:
                if adb(receiver, "exec-out", "cat", shlex.quote(path)) == png:
                    return path
            return False

        copied_file = wait.until(exact_copy, message="The saved image did not match the original PNG")
        peer.visible(accessibility("Back")).click()
        peer.composer()
    finally:
        try:
            adb(sender, "shell", "rm", "-f", shlex.quote(remote_file))
        finally:
            if copied_file:
                adb(receiver, "shell", "rm", "-f", shlex.quote(copied_file))
