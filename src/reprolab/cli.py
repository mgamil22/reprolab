import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import typer

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
SENSITIVE_KEYS = {
    "authorization", "proxyauthorization", "cookie", "setcookie",
    "password", "passwd", "secret", "clientsecret", "apikey",
    "token", "accesstoken", "refreshtoken", "idtoken",
}


def clean_json(value, *, redact):
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", key.lower())
            if normalized in SENSITIVE_KEYS:
                if not redact:
                    raise ValueError("A credential-like field is present in the request body.")
                result[key] = "[REDACTED]"
            else:
                result[key] = clean_json(child, redact=redact)
        return result
    if isinstance(value, list):
        return [clean_json(child, redact=redact) for child in value]
    return value


def send(base_url, method, path, body):
    base = urlsplit(base_url)
    if (
        base.scheme not in {"http", "https"} or not base.hostname
        or base.username is not None or base.password is not None
        or base.path not in {"", "/"} or any(c in base_url for c in "?#\\")
    ):
        raise ValueError("Use an HTTP(S) base URL containing only a host and optional port.")
    if method not in METHODS:
        raise ValueError("Choose GET, POST, PUT, PATCH, or DELETE.")
    if not re.fullmatch(r"/(?!/)[A-Za-z0-9/._~-]*", path):
        raise ValueError("Use a relative API path such as /checkout, without a query or fragment.")

    headers = {}
    if token := os.environ.get("REPROLAB_BEARER_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    response = httpx.request(
        method, base_url.rstrip("/") + path, json=clean_json(body, redact=False),
        headers=headers, timeout=10, follow_redirects=False, trust_env=False,
    )
    return {
        "status": response.status_code,
        "body": clean_json(response.json(), redact=True),
    }


def differences(expected, actual, path="$"):
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(expected.keys() | actual.keys()):
            child = f"{path}[{json.dumps(key)}]"
            if key not in expected:
                yield f"{child}: unexpected field"
            elif key not in actual:
                yield f"{child}: missing field"
            else:
                yield from differences(expected[key], actual[key], child)
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            yield f"{path}: expected {len(expected)} items, got {len(actual)}"
        for index, (before, after) in enumerate(zip(expected, actual)):
            yield from differences(before, after, f"{path}[{index}]")
    elif type(expected) is not type(actual) or expected != actual:
        yield f"{path}: expected {json.dumps(expected)}, got {json.dumps(actual)}"


def fail(message):
    typer.echo(message, err=True)
    raise typer.Exit(2)


@app.command()
def record(
    fixture: Path,
    base_url: str = typer.Option(..., help="API origin, such as http://127.0.0.1:8000."),
    path: str = typer.Option(..., help="API path, such as /checkout."),
    method: str = typer.Option("GET", help="HTTP method."),
    body_file: Path | None = typer.Option(None, help="Optional JSON request body file."),
):
    """Send a request and save its JSON response as a baseline."""
    if fixture.exists():
        fail("Fixture already exists. Choose a new filename.")
    try:
        body = json.loads(body_file.read_text(encoding="utf-8")) if body_file else None
        request = {"method": method.upper(), "path": path, "body": body}
        expected = send(base_url, **request)
        serialized = json.dumps(
            {"version": 1, "request": request, "expected": expected},
            indent=2, allow_nan=False,
        )
        fixture.parent.mkdir(parents=True, exist_ok=True)
        with fixture.open("x", encoding="utf-8", newline="\n") as output:
            output.write(serialized + "\n")
    except httpx.HTTPError:
        fail("HTTP request failed. Check the API address and server availability.")
    except OSError as error:
        fail(f"Cannot read the request body or write the fixture ({type(error).__name__}).")
    except ValueError as error:
        fail(str(error))
    typer.echo(f"Recorded {fixture} (HTTP {expected['status']})")


@app.command()
def replay(
    fixture: Path,
    base_url: str = typer.Option(..., help="API origin to replay against."),
):
    """Replay a fixture and compare its status and JSON body."""
    try:
        data = json.loads(fixture.read_text(encoding="utf-8"))
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValueError("Unsupported fixture version.")
        request = data["request"]
        expected = data["expected"]
        if (
            set(request) != {"method", "path", "body"}
            or not isinstance(request["method"], str) or not isinstance(request["path"], str)
            or set(expected) != {"status", "body"} or type(expected["status"]) is not int
        ):
            raise ValueError("Invalid fixture structure.")
        expected["body"] = clean_json(expected["body"], redact=True)
        actual = send(base_url, **request)
    except httpx.HTTPError:
        fail("HTTP request failed. Check the API address and server availability.")
    except ValueError as error:
        fail(str(error))
    except (OSError, KeyError, TypeError) as error:
        fail(f"Cannot replay fixture ({type(error).__name__}).")
    changes = list(differences(expected, actual))
    if changes:
        typer.echo("FAIL: response changed")
        for change in changes:
            typer.echo(change)
        raise typer.Exit(1)
    typer.echo(f"PASS: {fixture}")
