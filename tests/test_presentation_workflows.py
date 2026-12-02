import subprocess

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support.ui import WebDriverWait

from tests.support import accessibility, text_locator, unique_message


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.presentation]


def selected_row(app):
    return app.visible((AppiumBy.XPATH, '//*[@checked="true" or @selected="true"]'
                        '[.//android.widget.TextView]//android.widget.TextView')).text


def selected_theme(app):
    return app.visible((AppiumBy.XPATH, '//*[@checked="true"]/android.widget.TextView'
                        '[@text="Automatic" or @text="Light" or @text="Dark"]')).text


def test_theme_and_app_language_preserve_chat_history(chat_pair):
    """TC-UI-001: change light/dark and app language, retain the same conversation."""
    primary, peer, contact = chat_pair
    marker = unique_message("presentation")
    peer.send(marker)
    primary.message(marker)

    def appearance():
        primary.open_settings()
        primary.scroll_to("Appearance").click()
        primary.scroll_to("Light")

    appearance()
    original_theme = selected_theme(primary)
    try:
        for theme in ("Dark", "Light"):
            primary.tap_text(theme)
            WebDriverWait(primary.driver, primary.timeout).until(lambda _: selected_theme(primary) == theme)
            primary.restart()
            primary.open_chat(contact)
            primary.message(marker)
            appearance()
    finally:
        primary.restart()
        appearance()
        primary.tap_text(original_theme)

    primary.restart()
    primary.open_settings()
    primary.scroll_to("Language").click()
    original_language = selected_row(primary)
    primary.scroll_to("Русский").click()
    try:
        primary.restart()
        primary.visible(accessibility("Новый чат"))
        primary.tap_text(contact)
        primary.message(marker)
    finally:
        primary.restart()
        primary.visible(accessibility("Открыть меню")).click()
        primary.visible((AppiumBy.XPATH, '//*[@text="Настройки"]')).click()
        primary.scroll_to("Язык").click()
        primary.scroll_to("Как в системе" if original_language == "System default" else original_language).click()
        primary.restart()
    primary.open_chat(contact)
    primary.message(marker)


def test_rotation_and_large_font_preserve_draft_and_send(chat_pair, request):
    """TC-UI-002: preserve a draft through rotation and increased system font size."""
    primary, peer, contact = chat_pair
    serial = request.config.getoption("--primary-udid")

    def adb(*args):
        return subprocess.check_output(["adb", "-s", serial, "shell", *args], text=True, timeout=15).strip()

    assert adb("getprop", "ro.kernel.qemu") == "1", "Use a dedicated QA emulator for display changes"
    font = adb("settings", "get", "system", "font_scale")
    rotation = adb("settings", "get", "system", "user_rotation")
    auto_rotate = adb("settings", "get", "system", "accelerometer_rotation")
    orientation = primary.driver.orientation
    draft = unique_message("rotate-draft")
    assert primary.composer().text in ("", "Message", "Send clear text message", "Send OMEMO encrypted message")
    try:
        primary.composer().click()
        primary.composer().send_keys(draft)
        assert primary.composer().text == draft, "Start with an empty fixture composer"
        primary.driver.orientation = "LANDSCAPE"
        WebDriverWait(primary.driver, primary.timeout).until(lambda driver: driver.orientation == "LANDSCAPE")
        assert primary.composer().text == draft
        primary.visible(accessibility("Send"))
        primary.driver.orientation = "PORTRAIT"
        adb("settings", "put", "system", "font_scale", "1.3")
        assert adb("settings", "get", "system", "font_scale") == "1.3"
        if primary.has(accessibility("New chat")):
            primary.open_chat(contact)
        assert primary.composer().text == draft
        primary.visible(accessibility("Send")).click()
        peer.message(draft)
        copies = peer.driver.find_elements(*text_locator(draft))
        assert sum(element.is_displayed() for element in copies) == 1
    finally:
        primary.driver.orientation = orientation
        for setting, previous in (("font_scale", font), ("user_rotation", rotation),
                                  ("accelerometer_rotation", auto_rotate)):
            if previous == "null":
                adb("settings", "delete", "system", setting)
            else:
                adb("settings", "put", "system", setting, previous)
        primary.restart()
        primary.open_chat(contact)
        if primary.composer().text == draft:
            primary.composer().clear()
