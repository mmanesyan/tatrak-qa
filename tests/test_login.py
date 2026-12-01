import pytest


pytestmark = pytest.mark.e2e


def open_login_form(app, request):
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import text_locator

    # Fresh installation security preferences are changed only by an explicit test option.
    start = (AppiumBy.ID, f"{app.package}:id/account_jid")
    welcome = (AppiumBy.ID, f"{app.package}:id/use_existing")
    mode_title = text_locator("How would you like to start?")
    WebDriverWait(app.driver, app.timeout).until(
        lambda _: app.has(mode_title) or app.has(welcome) or app.has(start),
        message="Expected the setup, welcome, or login screen on the dedicated login device",
    )
    if app.has(mode_title):
        mode = request.config.getoption("--setup-mode")
        assert mode, "Fresh install: pass --setup-mode easy or --setup-mode advanced explicitly"
        app.tap_text(mode.capitalize())
        WebDriverWait(app.driver, app.timeout).until(
            lambda _: app.has(welcome) or app.has(start),
            message="Security mode selection did not reach welcome or login",
        )
    if app.has(welcome):
        app.visible(welcome).click()
    # The new-account form shares these fields. Require the existing-account flow.
    app.text("Add existing account")


def submit_login(app, jid, password):
    # Fails on a signed-in device instead of treating an existing session as a login pass.
    address = app.resource("account_jid")
    address.clear()
    address.send_keys(jid)
    secret = app.resource("account_password")
    secret.clear()
    if password:
        secret.send_keys(password)
    app.resource("save_button").click()


def accept_pinned_certificate(app, request):
    import re
    from appium.webdriver.common.appiumby import AppiumBy
    from tests.support import text_locator

    pin = request.config.getoption("--test-server-sha256")
    if not pin or not app.has(text_locator("Accept Unknown Certificate?")):
        return False
    details = app.visible((AppiumBy.ID, "android:id/message")).text
    actual = re.search(r"SHA-256:\s*([0-9a-fA-F:]+)", details)
    assert actual and actual.group(1).replace(":", "").lower() == pin.replace(":", "").lower(), "Unexpected test server certificate"
    assert "CN=10.0.2.2" in details, "Certificate dialog is not for the local QA server"
    app.visible((AppiumBy.ID, "android:id/button1")).click()
    return True


def expect_login_error(app, layout, messages, request=None):
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait

    def shows_field_error(_):
        if request is not None and accept_pinned_certificate(app, request):
            return False
        for field in app.driver.find_elements(AppiumBy.ID, f"{app.package}:id/{layout}"):
            for error in field.find_elements(AppiumBy.ID, f"{app.package}:id/textinput_error"):
                if error.is_displayed() and error.text in messages:
                    return True
        return False

    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3).until(
        shows_field_error, message=f"Expected {messages!r} on {layout}",
    )
    assert app.driver.current_activity.endswith("EditAccountActivity")
    assert app.resource("account_password").is_enabled()


@pytest.mark.login
def test_login_existing_account(login_app, request):
    """TC-AUTH-001: an existing account gets from welcome to the chat interface."""
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import text_locator

    app, jid, password = login_app
    open_login_form(app, request)
    submit_login(app, jid, password)

    def logged_in(driver):
        activity = driver.current_activity
        if accept_pinned_certificate(app, request):
            return False
        if activity.endswith("PublishProfilePictureActivity"):
            skip = text_locator("Skip")
            for element in driver.find_elements(*skip):
                if element.is_displayed() and element.text == "Skip":
                    element.click()
                    return False
        chat_activity = activity.endswith(("ConversationActivity", "ConversationsActivity", "StartConversationActivity"))
        return chat_activity and (app.has((AppiumBy.ACCESSIBILITY_ID, "New chat")) or app.has(text_locator("New message")))

    WebDriverWait(app.driver, app.timeout, poll_frequency=0.3,
                  ignored_exceptions=(StaleElementReferenceException,)).until(
        logged_in,
        message="Login did not reach the chat interface; inspect artifacts for credentials, TLS, or permission prompts",
    )


@pytest.mark.login_negative
def test_login_rejects_wrong_password(login_app, request):
    """TC-AUTH-002: the known test account rejects a generated incorrect password."""
    from tests.support import unique_message

    app, jid, password = login_app
    wrong_password = unique_message("incorrect-password")
    assert wrong_password != password
    open_login_form(app, request)
    submit_login(app, jid, wrong_password)
    expect_login_error(app, "account_password_layout", {"Unauthorized"}, request)


@pytest.mark.login_negative
def test_login_rejects_malformed_address_and_missing_password(login_app, request):
    """TC-AUTH-003: an invalid address and an empty password are rejected on their respective fields."""
    from tests.support import unique_message

    app, jid, _ = login_app
    open_login_form(app, request)
    submit_login(app, "invalid@", unique_message("form-validation"))
    expect_login_error(app, "account_jid_layout", {"This is not a valid XMPP address"})

    submit_login(app, jid, "")
    expect_login_error(app, "account_password_layout", {"Password can’t be empty", "Unauthorized"}, request)


@pytest.mark.login_negative
def test_login_rejects_an_untrusted_certificate_when_cancelled(login_app, request):
    """TC-AUTH-004: cancelling the unknown-certificate prompt keeps the account unauthenticated."""
    from appium.webdriver.common.appiumby import AppiumBy
    from tests.support import text_locator

    app, jid, password = login_app
    open_login_form(app, request)
    submit_login(app, jid, password)
    prompt = text_locator("Accept Unknown Certificate?")
    app.visible(prompt)
    app.visible((AppiumBy.ID, "android:id/button2")).click()
    app.wait_hidden(prompt)
    expect_login_error(app, "account_jid_layout", {"Untrusted certificate"})
    assert app.resource("account_jid").is_enabled()
