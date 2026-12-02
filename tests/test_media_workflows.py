from contextlib import contextmanager
import os
from pathlib import PurePosixPath
import re
import shlex
from struct import pack, unpack_from
import subprocess
import zlib

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.support import accessibility, text_locator, unique_message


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


@contextmanager
def staged_attachment(serial, fixture, content):
    fixture.write_bytes(content)
    remote = str(PurePosixPath("/sdcard/Download") / fixture.name)
    adb(serial, "push", str(fixture), remote)
    try:
        yield fixture.name
    finally:
        adb(serial, "shell", "rm", "-f", shlex.quote(remote))


def send_attachment(app, filename):
    app.visible(accessibility("Attach")).click()
    app.tap_text("File")
    app.pick_download(filename)
    app.visible(accessibility("Remove attachment"))
    app.visible(accessibility("Send")).click()


def bubble_after(marker):
    # The chat list exposes newest rows first. Anchor to a unique preceding message.
    return (f'//android.widget.TextView[@text="{marker}"]/../..'
            '/preceding-sibling::android.view.View[@clickable="true"][1]/android.view.View[1]')


def open_attachment_menu(app, marker):
    row = app.visible((AppiumBy.XPATH, bubble_after(marker) + "/..")).rect
    # On the receiving side, the gutter opens the menu without activating the attachment.
    app.driver.execute_script("mobile: clickGesture", {
        "x": row["x"] + row["width"] - 12, "y": row["y"] + row["height"] // 2,
    })


def image_content(marker):
    return (AppiumBy.XPATH,
            f'{bubble_after(marker)}[not(.//android.widget.TextView[@text="image"])]'
            '[android.view.View/android.view.View]')


def download_image(app, marker, size):
    thumbnail = image_content(marker)
    offer = (AppiumBy.XPATH, f'{bubble_after(marker)}//android.widget.TextView[@text="{size} B"]')
    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        lambda _: app.has(thumbnail) or app.has(offer), message="No incoming image or download offer appeared",
    )
    if not app.has(thumbnail):
        download = app.visible(offer)
        app.driver.execute_script("mobile: clickGesture", {"elementId": download.id})


def verify_saved_image(app, serial, marker, png):
    photo = app.visible(image_content(marker))
    app.driver.execute_script("mobile: clickGesture", {"elementId": photo.id})
    app.visible(accessibility("Save"))
    assert app.driver.current_activity.endswith("MediaViewerActivity")
    wait = WebDriverWait(app.driver, app.timeout, poll_frequency=0.3)
    wait.until(lambda _: rendered_fixture(serial), message="The viewer did not render the fixture's colors")

    previous_saves = saved_images(serial)
    app.visible(accessibility("Save")).click()
    warning = text_locator("The saved copy is not encrypted: other apps and cloud backup can read it.")

    def exact_copy(_):
        if app.has(warning):
            app.visible((AppiumBy.ID, "android:id/button1")).click()
        for path in saved_images(serial) - previous_saves:
            if adb(serial, "exec-out", "cat", shlex.quote(path)) == png:
                return path
        return False

    copied_file = wait.until(exact_copy, message="The saved image did not match the original PNG")
    try:
        app.visible(accessibility("Back")).click()
        app.composer()
    finally:
        adb(serial, "shell", "rm", "-f", shlex.quote(copied_file))


def test_png_is_uploaded_downloaded_and_opened(media_emulators, chat_pair, tmp_path):
    """TC-MEDIA-001: attach a generated PNG, open it on the peer, and verify the pixels and bytes."""
    primary, peer, _ = chat_pair
    sender, receiver = media_emulators
    marker = unique_message("next-message-is-a-png")
    png = make_fixture_image(marker)
    primary.send(marker)
    peer.message(marker)
    with staged_attachment(sender, tmp_path / f"{marker}.png", png) as filename:
        send_attachment(primary, filename)
        download_image(peer, marker, len(png))
        verify_saved_image(peer, receiver, marker, png)


def test_pending_attachment_upload_can_be_cancelled(running_qa_server, media_emulators, chat_pair, tmp_path):
    """TC-MEDIA-003: cancel an in-progress upload and verify that subsequent delivery works."""
    sender, _ = media_emulators
    primary, peer, _ = chat_pair
    marker = unique_message("upload-cancel")
    primary.send(marker)
    peer.message(marker)
    cancel = accessibility("Cancel transmission")
    # Hold the slot response on the isolated server so the pending action cannot race the test.
    filename = f"{marker}.bin"
    with staged_attachment(sender, tmp_path / filename, os.urandom(1024 * 1024)):
        from tests.test_server_reconnect import podman

        podman("pause", running_qa_server)
        try:
            send_attachment(primary, filename)
            stop = primary.visible(cancel)
            primary.driver.execute_script("mobile: clickGesture", {"elementId": stop.id})
            primary.visible(accessibility("Sending cancelled"))
            primary.wait_hidden(cancel)
        finally:
            podman("unpause", running_qa_server)
    followup = unique_message("after-cancel")
    primary.send(followup)
    peer.message(followup)
    peer.visible((AppiumBy.XPATH, f'{bubble_after(marker)}//*[@text="{followup}"]'))


def allow_microphone(app, permission):
    permission.shell("am", "start", "-W", "-f", "0x10008000", "-a", "android.settings.APPLICATION_DETAILS_SETTINGS",
                     "-d", f"package:{app.package}")
    app.tap_text("Permissions")
    app.scroll_to("Microphone").click()
    app.tap_text("Allow only while using the app")


def test_microphone_denial_allows_later_recording_and_playback(media_emulators, chat_pair):
    """TC-MEDIA-002: deny recording, grant permission, then send and play a new voice message."""
    from tests.support import RuntimePermission

    sender, _ = media_emulators
    primary, peer, contact = chat_pair
    permission = RuntimePermission(sender, primary, "RECORD_AUDIO")
    mic = accessibility("Record a voice message")
    recording = accessibility("Recording voice message")
    marker = unique_message("before-voice")
    bubble = bubble_after(marker)
    offer = (AppiumBy.XPATH, f'{bubble}//*[@text="audio"]')
    ready_to_download = (AppiumBy.XPATH, f'{bubble}[not(.//*[@content-desc="Cancel transmission"])]'
                         '//*[contains(@text,"KiB") and @class="android.widget.TextView"]')
    play = (AppiumBy.XPATH, f'{bubble}//*[@content-desc="Play audio"]')
    deny = (AppiumBy.XPATH, '//*[contains(@resource-id, ":id/permission_deny")]')
    try:
        if permission.user_fixed:
            allow_microphone(primary, permission)
        permission.set(False)
        primary.driver.activate_app(primary.package)
        primary.open_chat(contact)
        primary.send(marker)
        peer.message(marker)
        button = primary.visible(mic)
        primary.driver.execute_script("mobile: longClickGesture", {"elementId": button.id, "duration": 1200})
        primary.visible(deny).click()
        primary.visible(mic)
        assert not primary.has(recording)
        assert not peer.has(offer), "A voice message appeared after microphone permission was denied"
        assert not peer.has(play)

        allow_microphone(primary, permission)
        primary.driver.activate_app(primary.package)
        primary.open_chat(contact)
        button = primary.visible(mic)
        primary.driver.execute_script("mobile: longClickGesture", {"elementId": button.id, "duration": 3500})
        transfer = WebDriverWait(peer.driver, peer.timeout, poll_frequency=0.3).until(
            lambda _: next((locator for locator in (play, ready_to_download) if peer.has(locator)), None),
            message="The recording did not become playable or available for download",
        )
        if transfer == ready_to_download:
            audio_offer = peer.visible(ready_to_download)
            peer.driver.execute_script("mobile: clickGesture", {"elementId": audio_offer.id})
        audio = peer.visible(play)
        peer.driver.execute_script("mobile: clickGesture", {"elementId": audio.id})
        peer.visible((AppiumBy.XPATH, f'{bubble}//*[@content-desc="Pause audio"]'))
    finally:
        if primary.has(deny):
            primary.driver.press_keycode(4)
        permission.restore()
