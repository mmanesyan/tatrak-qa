# Running the Tatrak pytest smoke suite

This standalone QA workspace contains pytest + Appium tests for the native Android app in
`Tatrak-dev/`. Python dependencies belong to this QA environment. The Android project's Gradle
dependencies and application source are unchanged.

## Current validation status

The suite has been executed against Tatrak 0.5.0 on Android 12/API 31 x86_64 emulators.
Runtime validation corrected the main-list sentinel, the avatar Skip selector, and message matching
for Unicode/newlines. Message bodies are compared against native TextView values, excluding the
EditText composer. See [RUN_RESULTS.md](RUN_RESULTS.md) for actual results and evidence.
The regression catalogue records which scenarios have executable cases and which are manual.

## Re-run in this prepared workspace

From the QA workspace root, with the existing Appium server and emulators running:

```sh
source scripts/env.sh
adb devices -l
.venv/bin/python -m pytest --run-e2e -m messaging \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester \
  --junitxml artifacts/messaging-results.xml -v
```

This selects the two-device tests. Search and draft isolation cases that use a second chat need
`--other-contact`. Offline cases need `--allow-emulator-network-toggle`. Server restart needs
`--allow-qa-server-restart`. First-login and backup tests use separate initial-state installations.
After stopping the environment, start the existing server with `podman start tatrak-qa-prosody`,
start A/B with `bash scripts/start-emulators.sh`, and run Appium in another terminal after sourcing
`scripts/env.sh`: `appium --address 127.0.0.1 --port 4723`.

The suite collects 34 cases. The default run skips device tests. Messaging requires explicit device
serials before Appium creates a session.

## Install test tools

Use Python 3.10 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.lock
```

`requirements-test.lock` records the installed Python dependency versions.
`requirements-test.txt` lists the direct dependency ranges for a deliberate future refresh.

Install an Appium server and its UiAutomator2 driver using the
[official quickstart](https://appium.io/docs/en/latest/quickstart/).
Match Node.js and Android SDK versions to the chosen Appium/driver requirements.
An existing Tatrak APK must be installed on each selected device.

```sh
mkdir -p .tools/appium
cp tooling/appium/package.json tooling/appium/package-lock.json .tools/appium/
npm ci --prefix .tools/appium --no-audit --no-fund
export APPIUM_HOME="$PWD/.tools/appium-home"
export PATH="$PWD/.tools/appium/node_modules/.bin:$PATH"
appium driver install uiautomator2@5.0.6
appium driver doctor uiautomator2
appium --address 127.0.0.1 --port 4723
```

Start Appium in its own terminal. The default server URL has no `/wd/hub` suffix.
Keep SDK `platform-tools` on PATH so `adb` is available. The suite uses explicit serials and
different UiAutomator2 system ports for its two simultaneous sessions. Run this suite serially;
pytest-xdist is not configured.

## Prepare the test environment

1. Start the test Prosody server using the commands below.
   The container definitions are in `Tatrak-dev/tools/test-server/`.
2. Start two dedicated Android emulators, set their UI/app language to English, and install Tatrak.
3. Sign A and B into different disposable test accounts. The server creates
   `tester@10.0.2.2` and `friend@10.0.2.2`, both with password `secret123`, for emulators;
   physical devices need a reachable server address and corresponding server configuration.
4. Complete required permissions and trust the expected test certificate manually or use the explicit
   pinned-certificate option described below for the isolated local server. Configure
   OMEMO trust on both clients if using an encrypted chat. The suite never accepts arbitrary TLS dialogs.
5. Create a mutual one-to-one chat, exchange one setup message, and use unique display names.
6. Leave both apps on the Chats list with the target row visible or inside that mutual conversation.
7. Run `adb devices -l` and copy the exact device serials into the following command.

From the QA workspace root, create the dedicated server once:

```sh
podman build -t tatrak-qa-prosody Tatrak-dev/tools/test-server
podman volume create tatrak-qa-prosody-data
podman run -d --name tatrak-qa-prosody \
  -p 127.0.0.1:5222:5222 -p 127.0.0.1:5281:5281 \
  -v tatrak-qa-prosody-data:/var/lib/prosody tatrak-qa-prosody
```

For later runs, use `podman start tatrak-qa-prosody`. The named volume retains the test
accounts, history, and self-signed certificate. These emulator-only defaults are not a production
configuration. `scripts/env.sh`, `scripts/create-avds.py` and `scripts/start-emulators.sh` record
the local SDK/AVD setup. Emulator 37.3.10 required `-gpu software -feature -Vulkan` on this host;
the initial SwiftShader/Vulkan startup crashed before Android booted.

The login case uses a separate initial-state installation, or the same dedicated emulator prepared
for that case in a separate run. It changes login state and must not share an already signed-in
installation with the messaging tests in one combined run. No automatic reset, uninstall, or `pm clear`
is performed. Android 17 LAN prompts and server-specific onboarding may require further automation;
unexpected dialogs intentionally fail for inspection.

## Collect tests and run

```sh
# Safe without devices: lists all 34 cases.
.venv/bin/python -m pytest --collect-only -q

# Safe without devices: reports E2E cases as skipped.
.venv/bin/python -m pytest -q

# Original two-device smoke checks. Replace serials and contact names with your test fixtures.
.venv/bin/python -m pytest --run-e2e -m 'messaging and not regression' \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v

# Messaging regression checks using the same two-device fixtures.
.venv/bin/python -m pytest --run-e2e -m regression \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

Use `-m messaging` to select all two-device cases. The extra chat cases for search scope, global
search, and draft isolation need a visible, unarchived one-to-one chat with a different disposable
contact on the primary device. Pass its unique display name as `--other-contact` or
`TATRAK_OTHER_CONTACT`. Both chats must be ready to send without trust or first-contact prompts.
Keep both test chats' composers empty for draft and search cases.
Draft cleanup removes only generated drafts. Archive cases restore the chat to the main list, including
after a failed assertion. Use a default English UI with the archive available from the navigation menu.
The retraction case removes a message generated for the test and requires support for deletion on
both clients. The selection case writes generated text to the primary device's clipboard.
The notification case needs permission to display notifications on the primary device and a chat
configured to show message previews.

Run offline cases using two dedicated emulators with both accounts connected, the primary device's
airplane mode off, and Appium reachable independently of the guest network:

```sh
.venv/bin/python -m pytest --run-e2e -m offline --allow-emulator-network-toggle \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

The offline tests temporarily disable Wi-Fi and mobile data on the primary emulator and restore the
initial settings during cleanup. Use an XMPP endpoint reached over the emulator's guest network.
Start with ordinary text chats and a responsive server. Use `--ui-timeout 60` if reconnects are slow.

## Restart the isolated server

Use the two signed-in QA devices and the running, loopback-only `tatrak-qa-prosody` Podman container.
The case checks message delivery before and after the interruption, as well as visibility of the
existing conversation while the server is down. Cleanup restarts the test container if needed.

```sh
.venv/bin/python -m pytest --run-e2e -m server_restart --allow-qa-server-restart \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester --ui-timeout 65 -v
```

## Export and restore a backup

Use the two messaging QA emulators plus a third fresh emulator with Tatrak installed. Leave the
source app's backup location at the default `Download/Tatrak/Backup` and keep its backup notifications
enabled. Provide the source QA account as `TATRAK_BACKUP_JID` and `TATRAK_BACKUP_PASSWORD` and use
the test server certificate fingerprint as `QA_CERT_SHA256`.

The test exports through the app and imports through Android's file picker. It tries a wrong
password and a corrupted copy before importing the valid backup. It verifies the fixture message
offline, enables the restored account if necessary, and exchanges new messages with the peer after
reconnecting. The restore emulator ends with the disposable account installed. Use a fresh restore
installation for each run.

```sh
.venv/bin/python -m pytest --run-e2e -m backup --allow-emulator-network-toggle \
  --primary-udid emulator-5554 --peer-udid emulator-5556 --restore-udid emulator-5562 \
  --primary-contact friend --peer-contact tester --setup-mode easy \
  --test-server-sha256 "$QA_CERT_SHA256" --ui-timeout 60 -v
```

## Media and OMEMO

Use two dedicated QA emulators on the isolated server with the upload component available and
automatic downloads off for the media case. Use the English UI with empty composers. The media
test generates a PNG, selects it in Android's file picker, downloads it on the peer and checks both
the displayed colors and the saved bytes. The OMEMO test uses chats already set to OMEMO and trusted
peer keys. It checks the decrypted messages and each recipient's Message info sheet.

```sh
.venv/bin/python -m pytest --run-e2e -m 'media or omemo' \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

## Account isolation

Use a primary QA emulator with two enabled accounts and **Floating bars** enabled under Appearance.
Give each account its own mutually subscribed contact on a separate signed-in peer emulator, with
visible one-to-one chats. Pass the account labels from the **Profile** long-press menu and the contact
display names from all three chat lists. Keep the composers empty and the chats ready to send.

```sh
.venv/bin/python -m pytest --run-e2e -m accounts \
  --primary-udid emulator-5564 --peer-udid emulator-5556 --other-peer-udid emulator-5566 \
  --first-account qa-scope-a-72 --second-account qa-scope-b-72 \
  --primary-contact friend --other-contact qa-scope-peer-72 \
  --peer-contact qa-scope-a-72 --other-peer-contact qa-scope-b-72 -v
```

The case checks that each account's filter shows its own chat, and exchanges separate messages and
replies using the two peer devices. The [chat fixtures](setup/test-chat-fixtures.md) describe seeding
additional disposable account pairs.

## First login

For login, provide `TATRAK_LOGIN_JID` and `TATRAK_LOGIN_PASSWORD` as environment variables using your
shell or CI secret store. Do not put passwords in command-line arguments or committed files.

```sh
.venv/bin/python -m pytest --run-e2e -m login \
  --login-udid emulator-5558 --setup-mode easy -v
```

For the self-signed certificate of this isolated server, obtain its current pin with:

```sh
podman exec tatrak-qa-prosody openssl x509 \
  -in /var/lib/prosody/certs/10.0.2.2.crt -noout -fingerprint -sha256
```

Pass that exact value using `--test-server-sha256 <fingerprint>` for unattended login. Acceptance
requires a matching fingerprint and the local server's certificate dialog. Without the option,
unknown certificates are not automatically accepted. The successful login run used a separate
`Tatrak_QA_Login` emulator and disposable `qa-login@10.0.2.2` account. That installation is now signed
in; prepare a fresh dedicated installation before repeating the first-login test.

The negative cases share the login fixture. Use a separate fresh installation for each invocation, and
select a single case by node ID. For example:

```sh
.venv/bin/python -m pytest --run-e2e \
  tests/test_login.py::test_login_rejects_wrong_password \
  --login-udid emulator-5558 --setup-mode easy --test-server-sha256 "$QA_CERT_SHA256" -v
```

Set `QA_CERT_SHA256` to the certificate fingerprint obtained above. Use it for wrong or empty
password cases when the isolated server's certificate is untrusted. For the certificate rejection
case, use a fresh installation where the
specified server certificate triggers a prompt. That case clicks Cancel and verifies the trust error.

Device/contact/server/package options can also be set as `TATRAK_PRIMARY_UDID`, `TATRAK_PEER_UDID`,
`TATRAK_LOGIN_UDID`, `TATRAK_RESTORE_UDID`, `TATRAK_PRIMARY_CONTACT`, `TATRAK_PEER_CONTACT`,
`TATRAK_OTHER_CONTACT`, `TATRAK_APPIUM_URL`, and
`TATRAK_APP_PACKAGE`. Default package: `am.cyberhayq.chat`; launcher:
`eu.siacs.conversations.ui.ConversationActivity`.

Use `--ui-timeout 60` for a slower test environment. Element waits poll for state, with bounded
timeouts. Avoid fixed sleeps. Messaging fixtures preserve accounts and history and leave generated
messages in the test chat, so repeat runs should use disposable accounts only.

## Failure evidence

After a setup or test failure with a live session, `artifacts/<case>-<run>/<device-role>/` contains:

- `screenshot.png`
- `hierarchy.xml`
- `logcat.txt` (last 500 lines, collected with an explicit device serial)
- `capture-errors.txt` when an artifact could not be captured

Keep the Appium server's console log alongside the report when diagnosing session creation failures.
The suite cannot capture a UI before Appium creates a session. Artifacts may contain test account
addresses, messages, and device logs; inspect them before sharing. They are excluded from version control.

The login flow has native resource IDs. Compose chat controls use accessibility labels and a scoped
EditText rather than CSS selectors. Validate locators with a live UI hierarchy before claiming coverage.
See [TEST_CASES.md](TEST_CASES.md) for exact assertions, preconditions, and coverage limits.
[REGRESSION_CASES.md](REGRESSION_CASES.md) records both automated and manual catalogue cases.
