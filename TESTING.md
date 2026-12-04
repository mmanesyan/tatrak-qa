# Tatrak Android QA setup and execution

This standalone QA workspace contains pytest + Appium tests for the native Android app in
`Tatrak-dev/`. Python dependencies belong to this QA environment. The Android project's Gradle
dependencies and application source are unchanged.

## Current validation status

The suite has been executed against Tatrak 0.5.0 on Android 12/API 31 x86_64 emulators.
Runtime validation corrected the main-list sentinel, the avatar Skip selector, and message matching
for Unicode/newlines. Message bodies are compared against native TextView values, excluding the
EditText composer. See [RUN_RESULTS.md](RUN_RESULTS.md) for actual results and evidence.
The regression catalogue maps scenarios to executable cases.

## Re-run in this prepared workspace

From the QA workspace root, with the existing Appium server and emulators running:

```sh
source scripts/env.sh
adb devices -l
.venv/bin/python -m pytest --run-e2e tests/test_messaging.py tests/test_regression.py \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester \
  --junitxml artifacts/messaging-results.xml -v
```

This selects the eleven original messaging and regression cases. First-login and backup tests use
separate initial-state installations.
After stopping the environment, start the existing server with `podman start tatrak-qa-prosody`,
start A/B with `bash scripts/start-emulators.sh`, and run Appium in another terminal after sourcing
`scripts/env.sh`: `appium --address 127.0.0.1 --port 4723`.

The suite collects 62 cases. The default run skips device tests. Messaging requires explicit device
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

From the QA repository root, clone the Android source into `Tatrak-dev/` for its local server
container definition.

```bash
git clone https://github.com/CyberHayq/Tatrak.git Tatrak-dev
```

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
# Safe without devices: lists all 62 cases.
.venv/bin/python -m pytest --collect-only -q

# Safe without devices: reports E2E cases as skipped.
.venv/bin/python -m pytest -q

# Original two-device smoke checks. Replace serials and contact names with your test fixtures.
.venv/bin/python -m pytest --run-e2e tests/test_messaging.py \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v

# Messaging regression checks using the same two-device fixtures.
.venv/bin/python -m pytest --run-e2e tests/test_regression.py \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

Use the workflow-specific sections below to run additional suites. The `messaging` marker also
selects tests that need more fixtures or explicit network and server options. The `regression`
marker spans multiple workflows, including backup, calls, upgrades, and XMPP interop.

Search scope, global search, and draft isolation need a visible, unarchived one-to-one chat with
a different disposable contact on the primary device. Pass its unique display name as `--other-contact` or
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

The test enables **Include photos and files** for the one-off export. Leave the source backup format
set to **Tatrak** and prepare the peer to download a generated PNG. The case tries a wrong password
and a corrupted copy before importing the valid backup through Android's file picker. It opens
the restored PNG and checks the saved bytes while offline, then reconnects and exchanges messages.
The restore emulator ends with the disposable account installed. Use a fresh restore installation
for each run.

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
the displayed colors and the saved bytes. The voice case denies and then grants the microphone
permission and plays the recording on its peer. Use a QA emulator where Android can still show the
microphone permission prompt. The cancellation case uses `--allow-qa-server-restart` to pause the
isolated Prosody container, cancel the pending upload and resume the server.

Prepare OMEMO cases separately with both chats set to OMEMO and the original peer keys trusted.
The attachment case also checks the upload blob on the dedicated `tatrak-qa-prosody` container, so
run it while it is the only upload on that server. For the trust decision case, prepare a separate
signed-in emulator with the peer's disposable JID, a new OMEMO key unknown to the primary, and a
visible chat with the primary. Disable blind trust on the primary before first signing in on the
replacement to keep the new key untrusted. Pass its serial as `--replacement-peer-udid`.

```sh
.venv/bin/python -m pytest --run-e2e -m 'media or omemo' \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

## Audio and video calls

Use two dedicated QA emulators with mutual XMPP contacts, incoming call notifications enabled,
and a network path between the guests for call media. Give both emulators a virtual camera for
video calls. Keep each test account online only on its selected emulator while running calls.
The tests temporarily grant the relevant app permissions and restore their prior grant state.

```sh
source scripts/env.sh
.venv/bin/python -m pytest --run-e2e -m calls \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester -v
```

The tests cover answering, dismissing, and caller hang-up while ringing for both call types.
Connected calls check the advancing audio timer or the local and remote video surfaces. Audio
intelligibility, video image quality, and physical microphone and camera behavior need device checks.

For `-m physical_calls`, use the caller emulator as `--primary-udid` and the USB phone as `--peer-udid`.
On the phone, switch to the secondary QA profile, leave it unlocked, and pass its Android user ID as
`--physical-peer-user`. Use disposable accounts and a server reachable from both devices. Allow voice,
camera, Bluetooth and full-screen call notifications in the QA fixtures, and use a QA profile that
Appium can unlock. Run the manual audio and video quality check from the regression catalogue on
the same QA profiles. The physical call cases check the UI and call history.

## Release upgrade

Set up the primary QA emulator with the supplied older APK installed. Use a second signed-in QA
emulator with a mutual one-to-one chat, an empty primary composer and the HTTP upload component
available. Supply the same package and ABI for both release APKs. The test verifies that the installed
baseline and both supplied APKs have the pinned release certificate. Source `scripts/env.sh` for
ADB, Android build-tools and the JDK.

```sh
.venv/bin/python -m pytest --run-e2e tests/test_upgrade_workflows.py \
  --primary-udid emulator-5562 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester \
  --baseline-apk=/path/to/older.apk --upgrade-apk=/path/to/newer.apk \
  --allow-emulator-network-toggle -v
```

The wrong-signer case runs first and tests Android's installer rejection. The migration case updates
the selected emulator in place and leaves it on the newer version. Use a separate baseline fixture
for a repeat run. The positive case checks the existing account, history, attachment and draft
before restoring the temporary offline state and exchanging messages again.

## UnifiedPush, OpenPGP and independent XMPP client

For `-m unifiedpush`, install [UP-Example](https://f-droid.org/en/packages/org.unifiedpush.example/)
on a dedicated emulator and register it with Tatrak as the distributor. Configure Tatrak's UnifiedPush
account and push server and enable notifications from UP-Example. Use a disposable gateway endpoint
that accepts the UP-Example cleartext test payload documented by the [example app](https://github.com/UnifiedPush/android-example).
Supply the endpoint through `TATRAK_UNIFIEDPUSH_ENDPOINT`. Run with `--run-e2e` and `--primary-udid`.

For `-m openpgp`, install [OpenKeychain](https://f-droid.org/en/packages/org.sufficientlysecure.keychain/)
on both messaging emulators, import test-only private keys and each other's public keys, and publish
both public keys through Tatrak's account manager. Authorize Tatrak in OpenKeychain. Start with normal
one-to-one chats and empty composers. Pass `--openpgp-fixtures` and the ordinary messaging options.
For the missing-key case, also configure the third disposable peer through `--other-peer-udid`,
`--other-contact` and `--other-peer-contact`. The third peer has no published OpenPGP key.

For `-m interop`, register a separate Slixmpp QA account in the local container and use the
[roster seeding script](setup/test-chat-fixtures.md) to pair it with the account signed in on the
primary QA emulator. The primary chat must be visible. The test runs the independent client inside
the isolated Prosody container and validates TLS for both XMPP and the HTTP upload service.

```sh
.venv/bin/python -m pytest --run-e2e -m interop \
  --primary-udid emulator-5554 --primary-contact qa-interop-peer \
  --interop-app-user tester --interop-local-user qa-interop-peer -v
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
  --first-account-jid qa-scope-a-72@10.0.2.2 \
  --primary-contact friend --other-contact qa-scope-peer-72 \
  --peer-contact qa-scope-a-72 --other-peer-contact qa-scope-b-72 -v
```

The case checks that each account's filter shows its own chat, and exchanges separate messages and
replies using the two peer devices. The [chat fixtures](setup/test-chat-fixtures.md) describe seeding
additional disposable account pairs. The disable/re-enable case additionally needs the first
account's address from **Manage accounts** as `--first-account-jid`.

## Forwarding, notifications, groups and presentation

For forwarding and mute tests, prepare two chats on the primary account and open each on its own
peer emulator. Pass `--other-peer-udid`, `--other-contact` and `--other-peer-contact` for the third
participant. Start with normal chat previews enabled and both chats unmuted. The notification
permission test requires Android 13 or newer on the primary QA emulator.

For `-m groups`, have both accounts join the same dedicated room on the QA server. Give them distinct
nicknames with different three-character prefixes, configure those with `--primary-nick` and
`--peer-nick`, and pass the room's displayed name with `--group-room`. Leave the direct fixture
chat visible, since the group history case also checks for cross-chat delivery.

For `-m presentation`, start with an English Android system and Tatrak using English or the system
language. The checks switch themes and app language, rotate the primary and adjust its system font
scale. They restore settings after use and require an empty QA composer.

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
