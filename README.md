# ReproLab

ReproLab is a Python CLI that captures a JSON API response as a regression fixture. Replay the same request after a change to see exactly which fields differ.

![Terminal demo showing ReproLab recording a checkout, catching a price regression, and passing after the fix](docs/reprolab-demo.gif)

```text
FAIL: response changed
$["body"]["total_cents"]: expected 2499, got 2999
```

## 1. Install

From the repository root, with Python 3.11 or later, run these commands in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[demo,test]"
```

On macOS or Linux, use `./.venv/bin/python` and `./.venv/bin/reprolab` in place of the PowerShell executable paths below.

## 2. Record a working checkout

Start the demo API in one terminal.

```powershell
.\.venv\Scripts\python.exe -m uvicorn demo.api:app --port 8000
```

In a second terminal at the repository root, record and replay a checkout.

```powershell
.\.venv\Scripts\reprolab.exe record fixtures/checkout.json --base-url http://127.0.0.1:8000 --method POST --path /checkout --body-file demo/cart.json
.\.venv\Scripts\reprolab.exe replay fixtures/checkout.json --base-url http://127.0.0.1:8000
```

Open `fixtures/checkout.json` to see the HTTP method, path, request body, expected status, and expected JSON body.

## 3. Introduce and fix the regression

Stop the API with Ctrl+C. In the API terminal, enable the demo bug and restart it.

```powershell
$env:CHECKOUT_BUG = "1"
.\.venv\Scripts\python.exe -m uvicorn demo.api:app --port 8000
```

Run the same replay command in the second terminal. It reports the change from 2499 to 2999 cents and exits with code 1. Stop the API again, run `Remove-Item Env:CHECKOUT_BUG`, restart it, and replay once more. The fixture passes.

In Bash or Zsh, use `export CHECKOUT_BUG=1` to enable the bug and `unset CHECKOUT_BUG` to clear it.

## 4. Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

GitHub Actions runs the suite on Python 3.11 and 3.14. Replay exits with 0 for a match, 1 for a mismatch, and 2 for setup, fixture, or request errors.

## Fixture handling

Use test data and a local or staging API. Replaying a write request can change state. ReproLab takes an explicit API origin for every run and supports requests with path-only URLs and responses with JSON bodies. JSON object key order is ignored, and array order is compared.

For bearer authentication, set `REPROLAB_BEARER_TOKEN` in the environment. Fixtures omit headers and the server origin. The recorder rejects common credential field names in request bodies and masks those keys in response bodies. Review any fixture before sharing it because key-based masking cannot identify every secret or piece of personal data. The demo's `fixtures/` directory is ignored by Git.
