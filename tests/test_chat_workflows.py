import uuid

import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.messaging, pytest.mark.regression]


def test_forward_delivers_only_to_the_selected_chat(third_chat, chat_pair):
    """TC-MSG-007: forward an incoming message to the selected third participant."""
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility, text_locator, unique_message

    third, destination = third_chat
    primary, original_sender, _ = chat_pair
    body = unique_message("forward")
    original_sender.send(body)
    primary.message(body).click()
    primary.tap_text("Forward")
    primary.tap_text(destination)
    primary.text(destination)
    primary.composer()
    WebDriverWait(primary.driver, primary.timeout).until(
        lambda _: body in primary.composer().text,
        message="The selected destination did not receive the original content in its composer",
    )
    primary.visible(accessibility("Send")).click()
    third.message(body)

    receipt = unique_message("after-forward")
    third.send(receipt)
    primary.message(receipt)
    copies = original_sender.driver.find_elements(*text_locator(body))
    assert sum(element.is_displayed() for element in copies) == 1, "The original sender received a forwarded copy"


def test_reply_quote_links_to_the_selected_message(chat_pair):
    """TC-MSG-002: the reply quotes the chosen original and opens it on the peer."""
    from appium.webdriver.common.appiumby import AppiumBy
    from tests.support import unique_message

    primary, peer, _ = chat_pair
    original = f"qa-first-{uuid.uuid4().hex[:8]}"
    second = f"qa-second-{uuid.uuid4().hex[:8]}"
    for message in (original, second):
        peer.send(message)
        primary.message(message)

    primary.message(original).click()
    primary.tap_text("Reply")
    original_bubble = (
        AppiumBy.XPATH,
        f"//*[@class='android.widget.TextView' and @text='{original}']/parent::*[@long-clickable='true']",
    )
    # Move the original out of the recipient's viewport so a visible result
    # after tapping the quote proves navigation.
    for index in range(4):
        peer.send(f"qa-reply-spacer-{index}-{uuid.uuid4().hex[:8]}" + "\nQA spacer" * 4)
    peer.wait_hidden(original_bubble)
    reply = unique_message("reply")
    primary.send(reply)

    # The reply's preview uses a separate text node from the original message bubble.
    peer.message(reply)
    reply_container = f"//*[@class='android.widget.TextView' and @text='{reply}']/parent::*"
    quote = peer.visible((AppiumBy.XPATH, f"{reply_container}//*[@text='{original}']"))
    assert not peer.has((AppiumBy.XPATH, f"{reply_container}//*[@text='{second}']"))
    quote.click()
    peer.visible(original_bubble)


def test_delete_for_everyone_survives_restart(chat_pair, request):
    """TC-MSG-004: retract only a generated message, on both clients and after restart."""
    from tests.support import text_locator, unique_message

    primary, peer, contact = chat_pair
    removed = unique_message("retract")
    retained = unique_message("retain-after-retract")
    primary.send(removed)
    peer.message(removed)
    primary.send(retained)
    peer.message(retained)

    primary.message(removed).click()
    primary.tap_text("Delete")
    action = text_locator("Delete for everyone")
    primary.visible(action).click()
    for app in (primary, peer):
        app.message(retained)
        app.wait_hidden(text_locator(removed))

    # Reopen each chat and use the retained message to confirm the history loaded.
    primary.restart()
    primary.open_chat(contact)
    peer.restart()
    peer.open_chat(request.config.getoption("--peer-contact"))
    for app in (primary, peer):
        app.message(retained)
        app.wait_hidden(text_locator(removed))


def test_cancel_message_deletion_preserves_both_copies(chat_pair):
    """TC-MSG-005: cancel the confirmation and verify that the chat still works."""
    from tests.support import text_locator, unique_message

    primary, peer, _ = chat_pair
    original = unique_message("cancel-delete")
    primary.send(original)
    peer.message(original)

    primary.message(original).click()
    primary.tap_text("Delete")
    primary.tap_text("Cancel")
    primary.wait_hidden(text_locator("Cancel"))
    primary.message(original)
    peer.message(original)

    follow_up = unique_message("after-cancel-delete")
    primary.send(follow_up)
    peer.message(follow_up)


def test_copy_selected_messages_keeps_conversation_order(chat_pair):
    """TC-MSG-006: only the two selected messages are copied in conversation order."""
    from tests.support import accessibility, unique_message

    primary, peer, _ = chat_pair
    first = unique_message("select-first")
    skipped = unique_message("select-skip")
    last = unique_message("select-last")
    for message in (first, skipped, last):
        peer.send(message)
        primary.message(message)

    bubble = primary.message(last)
    primary.driver.execute_script("mobile: longClickGesture", {"elementId": bubble.id})
    selection = accessibility("Cancel selection")
    primary.visible(selection)
    primary.message(first).click()
    primary.visible(accessibility("Copy")).click()
    primary.wait_hidden(selection)
    sender, _, bodies = primary.driver.get_clipboard_text().partition("\n")
    if not sender.endswith(":") or bodies != f"{first}\n\n{last}":
        pytest.fail("Clipboard did not contain just the selected messages in conversation order", pytrace=False)


def search_word():
    # One token as seen by SQLite full-text search.
    return f"qa{uuid.uuid4().hex[:12]}"


def open_message_search(app):
    from tests.support import accessibility

    app.visible(accessibility("More options")).click()
    app.tap_text("Search messages")
    app.text("Only messages of this chat are searched")
    return app.composer()


def open_search_result(app, message, contact):
    from tests.support import accessibility

    app.message(message).click()
    app.visible(accessibility("More options"))
    app.visible(accessibility("Back"))
    app.text(contact)
    app.composer()
    app.message(message)


def send_search_message_to_other_chat(app, contact, message, request):
    app.open_chat(contact)
    assert app.composer().text == "", "Precondition: the second chat must have an empty composer"

    def remove_failed_send_draft():
        result = getattr(request.node, "report_call", None)
        if result is not None and result.failed:
            app.restart()
            app.open_chat(contact)
            field = app.composer()
            if field.text == message:
                field.clear()
                app.open_chat(contact)

    request.addfinalizer(remove_failed_send_draft)
    app.send(message)


def test_search_in_chat_opens_matching_message(other_contact, chat_pair, request):
    """TC-SEARCH-001: a search in B excludes C's matching history."""
    from tests.support import text_locator

    primary, peer, contact = chat_pair
    term = search_word()
    other_message = f"{term} second conversation"
    send_search_message_to_other_chat(primary, other_contact, other_message, request)

    primary.open_chat(contact)
    in_chat = f"{term} first conversation"
    peer.send(in_chat)
    primary.message(in_chat)

    open_message_search(primary).send_keys(term)
    primary.message(in_chat)
    assert not primary.has(text_locator(other_message))
    open_search_result(primary, in_chat, contact)


def test_global_search_opens_the_correct_conversation(other_contact, chat_pair, request):
    """TC-SEARCH-002: open matching messages in both chats from global search."""
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility

    primary, peer, contact = chat_pair
    term = search_word()
    first = f"{term} first conversation"
    second = f"{term} second conversation"
    peer.send(first)
    primary.message(first)
    send_search_message_to_other_chat(primary, other_contact, second, request)

    primary.open_chat_list()
    close_search = accessibility("Close search")
    new_chat = accessibility("New chat")
    for index, (message, destination) in enumerate(((first, contact), (second, other_contact))):
        if index:
            primary.visible(accessibility("Back")).click()
        WebDriverWait(primary.driver, primary.timeout).until(
            lambda _: primary.has(close_search) or primary.has(new_chat),
            message="Expected the global search or chat list when returning from a result",
        )
        if primary.has(new_chat):
            primary.visible(accessibility("Search")).click()
        query = primary.composer()
        if query.text != term:
            query.clear()
            query.send_keys(term)
        primary.message(first)
        primary.message(second)
        open_search_result(primary, message, destination)


def test_message_search_recovers_after_an_empty_result(chat_pair):
    """TC-SEARCH-003: a missing token shows the empty state, and editing the query recovers."""
    from tests.support import text_locator

    primary, peer, _ = chat_pair
    known = search_word()
    peer.send(known)
    primary.message(known)

    open_message_search(primary).send_keys(search_word())
    primary.text("Nothing found")
    primary.composer().clear()
    primary.text("Only messages of this chat are searched")
    primary.composer().send_keys(known)
    primary.message(known)
    primary.wait_hidden(text_locator("Nothing found"))


def test_draft_stays_in_its_own_conversation(other_contact, chat_pair, request):
    """TC-DRAFT-002: a draft follows the originating chat across a switch to another chat."""
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import unique_message

    primary, _, contact = chat_pair
    primary.open_chat(other_contact)
    assert primary.composer().text == "", "Precondition: second chat must have an empty composer"
    primary.open_chat(contact)
    assert primary.composer().text == "", "Precondition: original chat must have an empty composer"
    draft = unique_message("chat-only-draft")

    def remove_generated_draft():
        primary.open_chat(contact)
        field = primary.composer()
        if field.text == draft:
            field.clear()
            primary.open_chat(contact)

    request.addfinalizer(remove_generated_draft)
    primary.composer().send_keys(draft)
    primary.open_chat(other_contact)
    assert primary.composer().text == "", "The first chat's draft appeared in the second chat"
    primary.open_chat(contact)
    WebDriverWait(primary.driver, primary.timeout).until(
        lambda _: primary.composer().text == draft, message="The original chat lost its draft",
    )


def open_archive(app):
    from tests.support import accessibility

    app.visible(accessibility("Open menu")).click()
    app.tap_text("Archive")
    app.visible(accessibility("Close search"))


def select_chat(app, contact, action):
    from tests.support import accessibility

    row = app.text(contact)
    app.driver.execute_script("mobile: longClickGesture", {"elementId": row.id})
    app.visible(accessibility(action)).click()


def restore_archived_chat(app, contact):
    from tests.support import accessibility, text_locator

    # Reopen the main list even if an assertion failed inside the archive or selection.
    app.restart()
    app.open_chat_list()
    if app.has(text_locator(contact)):
        return
    open_archive(app)
    select_chat(app, contact, "Unarchive")
    app.visible(accessibility("Close search")).click()
    app.text(contact)


@pytest.mark.parametrize("undo", [
    pytest.param(False, id="archive-unarchive"),
    pytest.param(True, id="archive-undo"),
])
def test_archived_chat_returns_with_its_history(chat_pair, request, undo):
    """TC-ARCHIVE-001/002: return a disposable chat through Unarchive or Undo."""
    from selenium.webdriver.support.ui import WebDriverWait
    from tests.support import accessibility, text_locator, unique_message

    primary, peer, contact = chat_pair
    message = unique_message("archive-history")
    peer.send(message)
    primary.message(message)
    primary.open_chat_list()
    primary.text(contact)
    request.addfinalizer(lambda: restore_archived_chat(primary, contact))

    select_chat(primary, contact, "Archive")
    primary.wait_hidden(text_locator(contact))
    if undo:
        primary.tap_text("Undo")
    else:
        open_archive(primary)
        select_chat(primary, contact, "Unarchive")
        primary.wait_hidden(text_locator(contact))
        primary.visible(accessibility("Close search")).click()

    contact_locator = text_locator(contact)
    WebDriverWait(primary.driver, primary.timeout).until(
        lambda _: sum(row.is_displayed() for row in primary.driver.find_elements(*contact_locator)) == 1,
        message="Expected exactly one copy of the restored chat row",
    )
    primary.open_chat(contact)
    primary.message(message)
