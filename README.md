# Tatrak Android QA Automation

End-to-end test automation for Tatrak, a native Android XMPP messaging app. The suite uses **Python, pytest, Appium, UiAutomator2, and ADB** to verify behavior across two or more Android clients, an isolated Prosody server, and an independent XMPP client.

The suite collects **62 automated test cases**. The first Android 12 emulator run passed all **12 cases** it executed. Later targeted runs recorded passes for audio and video calls, backup and restore, release migration, and text and attachment exchange with Slixmpp. The [run report](RUN_RESULTS.md) lists the outcomes, environment, and cases that still require additional fixtures.

## Code samples

| Scenario | What the test verifies | Code |
| --- | --- | --- |
| Two-device messaging | Each device receives the other device’s message, and delivered history survives an app restart. | [Messaging smoke tests](tests/test_messaging.py) |
| Message content | Armenian and Cyrillic text, emoji sequences, multiline messages, punctuation, and long text survive delivery. | [Parameterized regression tests](tests/test_regression.py) |
| Backup and recovery | A wrong password and a corrupt backup are rejected. A valid backup restores history and an attachment offline. | [Backup workflow](tests/test_backup_workflows.py) |
| Release upgrade | A signed upgrade preserves account and chat data, and Android rejects an APK signed by a different key. | [Upgrade tests](tests/test_upgrade_workflows.py) |
| XMPP interoperability | Tatrak and Slixmpp exchange exact message text and compare attachment bytes in both directions. | [Interop tests](tests/test_xmpp_interop.py) |

## Test design

- [Pytest fixtures](tests/conftest.py) require explicit device serials and give each UiAutomator2 session its own port so both clients can run together.
- [Shared UI helpers](tests/support.py) use explicit waits and exact native text comparisons. Unique message bodies let each test identify its own data in an existing chat.
- On failure with a live device session, the suite captures a screenshot, UI hierarchy, and Logcat for each device. JUnit XML is available through pytest’s `--junitxml` option. See the [failure evidence guide](TESTING.md#failure-evidence).

## Verify the suite without an emulator

From the repository root, use Python 3.10 or newer. The recorded runs and CI configuration use Python 3.13.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.lock
.venv/bin/python -m pytest --collect-only --strict-markers -q
.venv/bin/python -m pytest --strict-markers -q
```

Collection lists the 62 cases. The second pytest command reports the device tests as skipped because they require `--run-e2e`. The [GitHub Actions workflow](.github/workflows/qa-checks.yml) runs these same checks on push and pull requests without an Android device.

## Run the two-device smoke tests

Follow the [setup and execution guide](TESTING.md) to install the Tatrak APK, start Appium and Prosody, and prepare two Android emulators with disposable accounts and a mutual chat. Substitute your actual device serials and chat names.

```bash
source scripts/env.sh
.venv/bin/python -m pytest --run-e2e tests/test_messaging.py \
  --primary-udid emulator-5554 --peer-udid emulator-5556 \
  --primary-contact friend --peer-contact tester \
  --junitxml artifacts/messaging-smoke.xml -v
```

The smoke run sends a message in each direction and verifies chat history after an app restart. First login uses a separate installation. Other workflows have their own fixture requirements in the guide.

## Test documentation

- [Smoke and regression cases](TEST_CASES.md) describe the steps and expected results for the original suite.
- [Regression catalogue](REGRESSION_CASES.md) maps prioritized scenarios to automated and manual coverage.
- [Recorded results](RUN_RESULTS.md) give the tested APK and Android versions, case outcomes, and evidence paths.
- [Appium setup](setup/appium-environment.md) and [test chat fixtures](setup/test-chat-fixtures.md) document the local tooling and test accounts.
