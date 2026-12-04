# Tatrak Android QA run results

The suite collects 62 automated cases. The results below come from targeted runs with
different devices, account fixtures, and APK versions. Each table reports outcomes for
the named cases. Some reports also contain earlier failures or skips for other cases.

## Initial smoke and regression run

Recorded on November 25, 2026 at 11:46 UTC.

**12 passed, 0 failed, 0 errors, 0 skipped.**

The result combines one clean-install login case, two messaging smoke cases and nine regression cases.
Combined pytest suite time: 173.52 seconds; SDK downloads and environment setup are excluded.

### Environment

- Tatrak release APK: 0.5.0, versionCode 5000503, x86_64; minimum API 26, target API 37.
- APK SHA-256: `0027694ee8d041a07c6b91dc995e4dd8ef66df8d79fd0b3d92546b85d9e63907`.
- Release signing certificate SHA-256: `3bae017d66664f88502ab51a6868621c1f93fd47004b3666796d3cd9a6946d9b`.
- Android 12/API 31 default x86_64 image; Emulator 37.3.10 with KVM and `-gpu software -feature -Vulkan`.
- Messaging devices: `Tatrak_QA_A` / `emulator-5554`, `Tatrak_QA_B` / `emulator-5556`.
- First-login device: separate fresh `Tatrak_QA_Login` / `emulator-5558`; stopped after login validation.
- English UI, Easy first-run mode, window animations disabled for messaging fixtures.
- Appium 3.1.0, UiAutomator2 5.0.6, Python 3.13.13, pytest 9.2.0.
- Prosody 13.0.1 in dedicated `tatrak-qa-prosody`; disposable tester, friend and qa-login accounts.

### Executed cases

| Test | Result |
| --- | --- |
| `tests.test_login::test_login_existing_account` | Passed |
| `tests.test_messaging::test_message_round_trip` | Passed |
| `tests.test_messaging::test_history_survives_app_restart` | Passed |
| `tests.test_regression::test_message_content_preserved[punctuation]` | Passed |
| `tests.test_regression::test_message_content_preserved[armenian-cyrillic]` | Passed |
| `tests.test_regression::test_message_content_preserved[emoji-sequences]` | Passed |
| `tests.test_regression::test_message_content_preserved[multiline]` | Passed |
| `tests.test_regression::test_message_content_preserved[long-text-2048]` | Passed |
| `tests.test_regression::test_received_history_survives_app_restart` | Passed |
| `tests.test_regression::test_edit_message_updates_peer` | Passed |
| `tests.test_regression::test_draft_survives_leaving_conversation` | Passed |
| `tests.test_regression::test_empty_composer_has_no_send_action` | Passed |

### Evidence

Evidence paths below refer to local files or separately shared CI artifacts; raw artifacts are excluded from Git.

- Combined JUnit XML: `artifacts/emulator-run/final-results.xml`
- Clean login log: `artifacts/emulator-run/login-clean.log`
- Final smoke log: `artifacts/emulator-run/smoke-final.log`
- Final regression log: `artifacts/emulator-run/regression-final.log`
- Primary emulator screenshot: `artifacts/emulator-run/chat-A.png`

### Setup and harness corrections

Initial SwiftShader/Vulkan emulator startup crashed before Android booted; software rendering with Vulkan disabled booted successfully.
Early login attempts reached the app but failed the test's avatar/main-screen selectors. The harness now scopes Skip to the avatar activity and uses the New chat accessibility action as the list sentinel.
Escaped UiSelector string searches failed for newlines/Unicode while the actual native text remained intact. Message assertions now compare exact TextView values, excluding unsent composer text.
Local certificate trust during clean login was bootstrapped using an explicit SHA-256 pin checked against the certificate dialog. Unknown certificates are not accepted by default.
The combined JUnit report merges the final login, smoke, and regression XML files. The [report
script](scripts/summarize-run.py) writes the combined XML and a Markdown summary under
`artifacts/emulator-run/`.

### Scope and limits

This initial run covers one release APK on API 31 with the fixtures above. History checks kept
the network available, and text checks compared message content. Later runs below expanded
coverage to offline recovery, media, account isolation, backups, and other workflows.

## Additional full-flow checks

Recorded on December 1, 2026, on the Tatrak 0.5.0 APK with Android 12/API 31 emulators.

| Case | Result | JUnit XML |
| --- | --- | --- |
| TC-NET-003 · Exchange messages after a Prosody restart | Passed | `artifacts/server-restart-results.xml` |
| TC-BACKUP-001/002 · Reject a wrong password and corrupt backup, restore text history offline, and exchange new messages | Passed | `artifacts/backup-flow-results.xml` |
| TC-HIST-002 · Read history after an offline restart | Passed on rerun | `artifacts/offline-restore-regression-results.xml` |
| TC-MEDIA-001 · Upload, download, display, and save a generated PNG | Passed | `artifacts/media-omemo-results.xml` |
| TC-OMEMO-001 (text) · Exchange encrypted messages and inspect both receiving keys | Passed | `artifacts/media-omemo-results.xml` |
| TC-ACCOUNT-001 · Switch accounts and exchange separate messages with each peer | Passed | `artifacts/account-flow-results.xml` |

The backup run used two messaging emulators and a fresh third emulator. Account isolation used a
dual-account emulator and two peers.

## Regression catalogue completion

This batch brought the suite to 46 cases. The December 2, 2026 validation used Tatrak 0.5.0, Appium
and Android 12/API 31 emulators connected to the isolated local Prosody server. Results below come from
targeted runs with different fixtures.

| Case | Result | JUnit XML |
| --- | --- | --- |
| TC-MSG-007 · Forward to the selected chat | Passed | `artifacts/full-flow-ui.xml` |
| TC-GROUP-001 · Group reply and sender history after restart | Passed | `artifacts/full-flow-final-api31.xml` |
| TC-GROUP-002 · Mention the selected group participant | Passed | `artifacts/full-flow-retry.xml` |
| TC-NOTIFY-002 · Mute one chat while another still notifies | Passed | `artifacts/full-flow-ui.xml` |
| TC-MEDIA-002 · Deny microphone access, then record and play a voice message | Passed | `artifacts/full-flow-voice-playback.xml` |
| TC-MEDIA-003 · Cancel a pending upload and send again | Passed | `artifacts/full-flow-retry.xml` |
| TC-PERM-001 · Android notification permission | Skipped on API 31. Requires API 33 or newer. | `artifacts/full-flow-permissions.xml` |
| TC-UI-001 · Theme and language changes preserve chat history | Passed | `artifacts/full-flow-emulator-checks.xml` |
| TC-UI-002 · Rotation and larger font preserve a draft | Passed | `artifacts/full-flow-ui.xml` |
| TC-ACCOUNT-002 · Disabled account keeps its history and stays out of write pickers | Passed | `artifacts/full-flow-account-complete.xml` |
| TC-OMEMO-001 (media) · Encrypted upload and byte-for-byte recovery | Passed | `artifacts/full-flow-emulator-checks.xml` |
| TC-OMEMO-002 · Cancel a new-device trust prompt without sending | Passed | `artifacts/full-flow-key-trust.xml` |
| TC-BACKUP-001 (media) · Restore and open an attachment offline | Passed | `artifacts/full-flow-backup.xml` |

## Audio and video calls

All six call tests passed on December 2, 2026 with Tatrak 0.5.0, Android 12/API 31 QA emulators
on the same virtual Wi-Fi, and the isolated Prosody server. The JUnit report is in
`artifacts/call-workflows.xml`.

| Scenario | Audio | Video |
| --- | --- | --- |
| Answer, connect, and hang up | TC-CALL-001 passed | TC-CALL-002 passed, including camera off/on |
| Decline incoming call | TC-CALL-003 passed | TC-CALL-004 passed |
| Hang up while ringing | TC-CALL-005 passed | TC-CALL-006 passed |

## Release upgrade and independent XMPP client

The suite now collects 62 automated cases. The following checks ran on December 2, 2026 with
disposable accounts, Android 12/API 31 emulators, and the isolated Prosody server.

| Case | Result | JUnit XML |
| --- | --- | --- |
| TC-UPGRADE-001 · Upgrade Tatrak 0.5.0 to 0.5.2 and open migrated data offline | Passed | `artifacts/release-upgrade-migration.xml` |
| TC-UPGRADE-002 · Reject a distinct APK signer and retain the baseline chat | Passed | `artifacts/release-upgrade.xml` |
| TC-XMPP-001 · Round-trip exact message text with Slixmpp | Passed | `artifacts/release-interop.xml` |
| TC-XMPP-002 · Round-trip generated PNGs with Slixmpp | Passed | `artifacts/release-interop.xml` |
| TC-CALL-007–010 · Locked-screen calls, missed-call history and physical media quality | Physical QA phone unavailable | `artifacts/release-external-fixtures.xml` for the automated cases |
| TC-PUSH-001 · UnifiedPush delivery through Tatrak | Requires a registered UP-Example client and a disposable HTTPS endpoint | `artifacts/release-external-fixtures.xml` |
| TC-PGP-001 · OpenPGP round trip with disposable OpenKeychain keys | Passed | `artifacts/release-openpgp-verified.xml` |
| TC-PGP-002 · Missing-key warning leaves the draft unsent | Passed | `artifacts/release-openpgp-verified.xml` |

The app checkout at `16a1fb69d` also passed all nine `UpdaterTest` unit tests, including the
in-app signer-set rejection rule. Its Gradle output is in `artifacts/emulator-run/release-updater-unit.log`.

## Repeat the two-device suite

```sh
source scripts/env.sh
.venv/bin/python -m pytest --run-e2e tests/test_messaging.py tests/test_regression.py \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

This repeats eleven messaging/regression cases. Login requires a fresh dedicated installation and is run separately; see [TESTING.md](TESTING.md).
