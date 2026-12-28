import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

from demo.api import app as demo
from reprolab import cli

runner = CliRunner()
origin = ["--base-url", "http://testserver"]


def test_checkout_regression(tmp_path, monkeypatch):
    monkeypatch.delenv("CHECKOUT_BUG", raising=False)
    fixture = tmp_path / "checkout.json"
    cart = tmp_path / "cart.json"
    cart.write_text('{"quantity": 1}', encoding="utf-8")
    def request(method, url, *, json, headers, **kwargs):
        async def send():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=demo)) as client:
                return await client.request(method, url, json=json, headers=headers)

        return asyncio.run(send())

    monkeypatch.setattr(cli.httpx, "request", request)
    record = [
        "record", str(fixture), *origin, "--method", "POST",
        "--path", "/checkout", "--body-file", str(cart),
    ]
    replay = ["replay", str(fixture), *origin]
    assert runner.invoke(cli.app, record).exit_code == 0
    assert runner.invoke(cli.app, replay).exit_code == 0
    assert runner.invoke(cli.app, record).exit_code == 2

    monkeypatch.setenv("CHECKOUT_BUG", "1")
    failure = runner.invoke(cli.app, replay)
    assert failure.exit_code == 1
    assert '$["body"]["total_cents"]: expected 2499, got 2999' in failure.output

    monkeypatch.delenv("CHECKOUT_BUG")
    assert runner.invoke(cli.app, replay).exit_code == 0


def test_bearer_token_and_response_secrets_are_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("REPROLAB_BEARER_TOKEN", "header-secret")
    fixture = tmp_path / "case.json"

    def request(method, url, *, headers, **kwargs):
        assert headers["Authorization"] == "Bearer header-secret"
        return httpx.Response(200, json={"user": [{"access_token": "body-secret"}]})

    monkeypatch.setattr(cli.httpx, "request", request)
    result = runner.invoke(cli.app, ["record", str(fixture), *origin, "--path", "/"])
    assert result.exit_code == 0
    saved = fixture.read_text(encoding="utf-8")
    assert "header-secret" not in saved and "body-secret" not in saved
    assert json.loads(saved)["expected"]["body"] == {"user": [{"access_token": "[REDACTED]"}]}


def test_credentials_in_request_stop_recording_before_sending(tmp_path, monkeypatch):
    fixture = tmp_path / "case.json"
    body = tmp_path / "body.json"
    body.write_text('{"nested": [{"api-key": "credential"}]}', encoding="utf-8")

    def request(*args, **kwargs):
        pytest.fail("Credential-like request fields must be rejected before sending")

    monkeypatch.setattr(cli.httpx, "request", request)
    result = runner.invoke(
        cli.app, ["record", str(fixture), *origin, "--path", "/", "--body-file", str(body)],
    )
    assert result.exit_code == 2
    assert not fixture.exists()
    assert "credential-like field" in result.output


def test_comparison_reports_status_and_nested_type_changes():
    expected = {"status": 200, "body": {"items": [1], "active": True}}
    actual = {"status": 201, "body": {"items": [True], "extra": "value"}}
    assert list(cli.differences(expected, actual)) == [
        '$["body"]["active"]: missing field',
        '$["body"]["extra"]: unexpected field',
        '$["body"]["items"][0]: expected 1, got true',
        '$["status"]: expected 200, got 201',
    ]
