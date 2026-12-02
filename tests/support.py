"""Black-box helpers for a dedicated, English-language Tatrak test installation."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import uuid

from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from selenium.webdriver.support.ui import WebDriverWait


def text_locator(value: str) -> tuple[str, str]:
    # JSON string escaping also produces a valid Java string for UiSelector.
    return (AppiumBy.ANDROID_UIAUTOMATOR, f"new UiSelector().text({json.dumps(value, ensure_ascii=True)})")


def unique_message(label: str) -> str:
    return f"tatrak-qa-{label}-{uuid.uuid4().hex}"


def accessibility(label: str) -> tuple[str, str]:
    return AppiumBy.ACCESSIBILITY_ID, label


class EmulatorNetwork:
    def __init__(self, serial, timeout):
        self.serial = serial
        self.timeout = timeout
        assert self.adb("getprop", "ro.kernel.qemu") == "1", "ADB target is not an Android emulator"
        assert self.adb("settings", "get", "global", "airplane_mode_on") == "0", (
            "Precondition: turn off airplane mode on the dedicated emulator"
        )
        self.wifi = self.adb("settings", "get", "global", "wifi_on")
        self.data = self.adb("settings", "get", "global", "mobile_data")
        assert {self.wifi, self.data} <= {"0", "1"}, "Could not record the initial emulator radio settings"
        assert self.online(), "Precondition: the dedicated emulator must start online"
        self.changed = False

    def adb(self, *command):
        return subprocess.check_output(
            ["adb", "-s", self.serial, "shell", *command], text=True, timeout=10,
        ).strip()

    def online(self):
        status = self.adb("dumpsys", "connectivity")
        match = re.search(r"(?m)^\s*Active default network:\s*(none|\d+)\s*$", status)
        assert match, "Could not read the emulator's active default network"
        return match[1] != "none"

    def set_radios(self, wifi, data):
        # Attempt both settings even when restoring after a partial ADB failure.
        try:
            self.adb("svc", "wifi", "enable" if wifi == "1" else "disable")
        finally:
            self.adb("svc", "data", "enable" if data == "1" else "disable")

    def wait_for(self, online):
        WebDriverWait(self, self.timeout, poll_frequency=0.3).until(
            lambda network: network.online() == online,
            message=f"Emulator did not reach the requested online={online} state",
        )

    def disconnect(self):
        self.changed = True
        self.set_radios("0", "0")
        self.wait_for(online=False)

    def restore(self):
        if self.changed:
            self.set_radios(self.wifi, self.data)
            self.wait_for(online=True)
            self.changed = False


class RuntimePermission:
    """Temporarily change one app permission on a dedicated QA emulator."""

    def __init__(self, serial, app, name):
        self.serial = serial
        self.app = app
        self.name = f"android.permission.{name}"
        assert self.shell("getprop", "ro.kernel.qemu") == "1", "Use a dedicated QA emulator"
        status = self.shell("dumpsys", "package", app.package)
        match = re.search(rf"(?m)^\s+{re.escape(self.name)}: granted=(true|false), flags=\[([^\]]*)\]", status)
        assert match, f"Could not read the initial state of {self.name}"
        self.granted = match[1] == "true"
        self.user_fixed = "USER_FIXED" in {flag.strip() for flag in match[2].split("|")}

    def shell(self, *args):
        return subprocess.check_output(["adb", "-s", self.serial, "shell", *args], text=True, timeout=15).strip()

    def set(self, granted):
        self.shell("pm", "grant" if granted else "revoke", self.app.package, self.name)

    def restore(self):
        self.set(self.granted)


class Tatrak:
    def __init__(self, driver, package: str, timeout: float):
        self.driver = driver
        self.package = package
        self.timeout = timeout

    def visible(self, locator):
        def find(driver):
            for element in driver.find_elements(*locator):
                if element.is_displayed():
                    return element
            return False

        return WebDriverWait(
            self.driver, self.timeout, poll_frequency=0.3,
            ignored_exceptions=(NoSuchElementException, StaleElementReferenceException),
        ).until(find, message=f"Visible element not found: {locator}")

    def has(self, locator) -> bool:
        try:
            return any(e.is_displayed() for e in self.driver.find_elements(*locator))
        except StaleElementReferenceException:
            return False

    def wait_hidden(self, locator):
        WebDriverWait(self.driver, self.timeout, poll_frequency=0.3).until_not(
            lambda _: self.has(locator), message=f"Element is still visible: {locator}",
        )

    def text(self, value: str):
        return self.visible(text_locator(value))

    def tap_text(self, value: str):
        self.text(value).click()

    def scroll_to(self, label: str):
        size = self.driver.get_window_size()
        locator = (AppiumBy.XPATH, f"//*[@text={json.dumps(label, ensure_ascii=False)}]")
        for _ in range(12):
            if self.has(locator):
                break
            self.driver.execute_script("mobile: scrollGesture", {
                "left": 10, "top": size["height"] // 5, "width": size["width"] - 20,
                "height": size["height"] // 2, "direction": "down", "percent": 0.7,
            })
        return self.visible(locator)

    def resource(self, name: str):
        return self.visible((AppiumBy.ID, f"{self.package}:id/{name}"))

    def pick_download(self, filename: str):
        if not self.has(text_locator(filename)):
            self.visible(accessibility("Show roots")).click()
            self.visible((AppiumBy.XPATH, '//*[@resource-id="android:id/title" and @text="Downloads"]')).click()
        self.tap_text(filename)

    def composer(self):
        # Composer.kt uses one BasicTextField, exposed by Android as EditText.
        return self.visible((AppiumBy.CLASS_NAME, "android.widget.EditText"))

    def open_chat_list(self):
        back = accessibility("Back")
        new_chat = accessibility("New chat")
        WebDriverWait(self.driver, self.timeout, poll_frequency=0.3).until(
            lambda _: self.has(back) or self.has(new_chat),
            message="Expected the Chats list or an open conversation",
        )
        if self.has(back):
            self.visible(back).click()
        self.visible(new_chat)

    def open_chat(self, contact_label: str):
        self.open_chat_list()
        self.tap_text(contact_label)
        self.composer()

    def select_chat_encryption(self, mode):
        statuses = {
            "Clear text": "Not encrypted",
            "OMEMO": "Encrypted with OMEMO",
            "OpenPGP": "Encrypted with OpenPGP",
        }
        assert mode in statuses
        self.visible(accessibility("More options")).click()
        previous = WebDriverWait(self.driver, self.timeout, poll_frequency=0.3).until(
            lambda _: next((option for option, label in statuses.items() if self.has(text_locator(label))), None),
            message="The conversation's encryption choice was not visible",
        )
        if previous == mode:
            self.driver.press_keycode(4)
        else:
            self.tap_text(statuses[previous])
            self.tap_text(mode)
        return previous

    def open_settings(self):
        self.open_chat_list()
        self.visible(accessibility("Open menu")).click()
        self.tap_text("Settings")

    def switch_preference(self, label, enabled):
        title = self.text(label)
        row = f'//*[@text="{label}"]/ancestor::*'
        compose_toggle = (AppiumBy.XPATH, row + '[@checkable="true"][1]')
        native_toggle = (AppiumBy.XPATH, row + '[.//android.widget.Switch][1]//android.widget.Switch')
        locator = compose_toggle if self.has(compose_toggle) else native_toggle
        checked = self.visible(locator).get_attribute("checked") == "true"
        if checked != enabled:
            title.click()
            WebDriverWait(self.driver, self.timeout).until(
                lambda _: (self.visible(locator).get_attribute("checked") == "true") == enabled,
                message=f"Preference {label} did not change",
            )
        return checked

    def send(self, message: str):
        field = self.composer()
        field.clear()
        field.send_keys(message)
        self.visible((AppiumBy.ACCESSIBILITY_ID, "Send")).click()
        # The assertion is scoped to a message node, excluding an unsent composer value.
        self.message(message)

    def message(self, message: str):
        def find(driver):
            # Read the native text value: UiSelector's string parser does not
            # reliably round-trip escaped newlines and Unicode escape sequences.
            # TextView excludes the EditText composer, so an unsent draft cannot pass.
            for element in driver.find_elements(AppiumBy.CLASS_NAME, "android.widget.TextView"):
                if element.text == message and element.is_displayed():
                    return element
            return False

        return WebDriverWait(
            self.driver, self.timeout, poll_frequency=0.3,
            ignored_exceptions=(NoSuchElementException, StaleElementReferenceException),
        ).until(find, message=f"Message bubble not found: {message}")

    def restart(self):
        self.driver.terminate_app(self.package)
        self.driver.activate_app(self.package)


def capture_failure(driver, udid: str, directory: Path):
    """Keep collection failures from hiding the original assertion failure."""
    directory.mkdir(parents=True, exist_ok=True)
    errors = []
    for name, action in (
        ("screenshot.png", lambda: driver.save_screenshot(str(directory / "screenshot.png"))),
        ("hierarchy.xml", lambda: (directory / "hierarchy.xml").write_text(driver.page_source, encoding="utf-8")),
    ):
        try:
            action()
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    try:
        result = subprocess.run(
            ["adb", "-s", udid, "logcat", "-d", "-t", "500"],
            capture_output=True, text=True, timeout=15, check=False,
        )
        (directory / "logcat.txt").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            errors.append(f"adb logcat exited {result.returncode}")
    except Exception as exc:
        errors.append(f"logcat: {type(exc).__name__}: {exc}")
    if errors:
        (directory / "capture-errors.txt").write_text("\n".join(errors), encoding="utf-8")
