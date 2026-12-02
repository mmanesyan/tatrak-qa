import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.accounts]


@pytest.fixture
def account_chats(request, session_factory, other_contact):
    from tests.conftest import required

    config = request.config
    if not config.getoption("--other-peer-udid"):
        pytest.skip("Account isolation needs a second peer on a third dedicated QA emulator")
    primary_udid = required(config, "--primary-udid")
    first_udid = required(config, "--peer-udid")
    second_udid = required(config, "--other-peer-udid")
    assert len({primary_udid, first_udid, second_udid}) == 3, "Select three different QA devices"
    account_one = required(config, "--first-account")
    account_two = required(config, "--second-account")
    assert account_one != account_two, "The account switcher labels must be distinct"

    primary = session_factory("dual-account", primary_udid, 8200)
    first = session_factory("first-peer", first_udid, 8201)
    second = session_factory("second-peer", second_udid, 8204)
    first.open_chat(required(config, "--peer-contact"))
    second.open_chat(required(config, "--other-peer-contact"))
    return primary, (account_one, required(config, "--primary-contact"), first), (account_two, other_contact, second)


def select_account(app, account):
    from tests.support import accessibility, text_locator

    if not app.has(text_locator("Profile")):
        app.visible(accessibility("Back"))
        if app.driver.is_keyboard_shown():
            app.driver.hide_keyboard()
        app.driver.press_keycode(4)
    profile = app.text("Profile")
    app.driver.execute_script("mobile: longClickGesture", {"elementId": profile.id, "duration": 700})
    app.tap_text(account)


def test_selected_account_owns_the_chat_and_message(account_chats):
    """TC-ACCOUNT-001: each primary account sees and exchanges messages with its own peer."""
    from tests.support import text_locator, unique_message

    primary, first, second = account_chats
    first_account, first_contact, first_peer = first
    second_account, second_contact, second_peer = second

    select_account(primary, "All accounts")

    primary.text(first_contact)
    primary.text(second_contact)

    select_account(primary, first_account)
    primary.wait_hidden(text_locator(second_contact))
    primary.open_chat(first_contact)
    first_message = unique_message("first-account")
    primary.send(first_message)
    first_peer.message(first_message)

    select_account(primary, second_account)
    primary.wait_hidden(text_locator(first_contact))
    primary.open_chat(second_contact)
    second_message = unique_message("second-account")
    primary.send(second_message)
    second_peer.message(second_message)
    assert not first_peer.has(text_locator(second_message)), "The first peer received the second account's message"
    assert not second_peer.has(text_locator(first_message)), "The second peer received the first account's message"

    first_reply = unique_message("reply-first-account")
    second_reply = unique_message("reply-second-account")
    first_peer.send(first_reply)
    second_peer.send(second_reply)
    primary.message(second_reply)
    assert not primary.has(text_locator(first_reply)), "The second chat displayed the first account's reply"

    select_account(primary, first_account)
    primary.open_chat(first_contact)
    primary.message(first_reply)
    assert not primary.has(text_locator(second_reply)), "The first chat displayed the second account's reply"
    select_account(primary, "All accounts")

def toggle_account(app, jid, enabled):
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility

    app.open_chat_list()
    app.visible(accessibility("Open menu")).click()
    app.tap_text("Manage accounts")
    switch = (AppiumBy.XPATH, f'//*[@text="{jid}"]/following-sibling::*[@checkable="true"]')
    toggle = app.visible(switch)
    if (toggle.get_attribute("checked") == "true") != enabled:
        toggle.click()
        if not enabled:
            app.text(f"Disable {jid}?")
            app.tap_text("Disable")
        WebDriverWait(app.driver, app.timeout).until(
            lambda _: (app.visible(switch).get_attribute("checked") == "true") == enabled,
            message=f"Account {jid} did not reach the requested enabled state",
        )
    app.driver.press_keycode(4)


def test_disabled_account_retains_history_without_becoming_a_recipient(account_chats, request):
    """TC-ACCOUNT-002: disabled account history stays accessible and write pickers exclude it."""
    from appium.webdriver.common.appiumby import AppiumBy
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.conftest import required
    from tests.support import accessibility, text_locator, unique_message

    primary, first, second = account_chats
    first_account, first_contact, first_peer = first
    _, second_contact, second_peer = second
    jid = required(request.config, "--first-account-jid")
    select_account(primary, first_account)
    primary.open_chat(first_contact)
    history = unique_message("before-account-disabled")
    primary.send(history)
    first_peer.message(history)
    contacts_prompt = text_locator("Allow Tatrak to access your contacts?")
    deny = (AppiumBy.XPATH, '//*[contains(@resource-id, ":id/permission_deny")]')

    try:
        toggle_account(primary, jid, False)
        select_account(primary, first_account)
        primary.open_chat_list()
        primary.tap_text(first_contact)
        primary.message(history)
        primary.text("You have disabled this account")
        assert not primary.has(accessibility("Send"))

        primary.open_chat_list()
        primary.visible(accessibility("New chat")).click()

        def recipients_visible(_):
            if primary.has(contacts_prompt):
                primary.visible(deny).click()
            return primary.has(text_locator(second_contact))

        WebDriverWait(primary.driver, primary.timeout).until(
            recipients_visible, message="New chat did not list the enabled account's contact",
        )
        assert not primary.has(text_locator(first_contact)), "New chat contains the disabled account's contact"
        primary.driver.press_keycode(4)

        select_account(primary, "All accounts")
        primary.open_chat(second_contact)
        content = unique_message("enabled-account-share-source")
        second_peer.send(content)
        primary.message(content).click()
        primary.tap_text("Forward")
        primary.text(second_contact)
        assert not primary.has(text_locator(first_contact)), "The share picker can send through a disabled account"
        primary.driver.press_keycode(4)

        toggle_account(primary, jid, True)
        select_account(primary, first_account)
        primary.open_chat(first_contact)
        primary.wait_hidden(text_locator("You have disabled this account"))
        followup = unique_message("re-enabled-account")
        primary.send(followup)
        first_peer.message(followup)
    finally:
        if primary.has(contacts_prompt):
            primary.visible(deny).click()
        primary.restart()
        toggle_account(primary, jid, True)
        select_account(primary, "All accounts")
