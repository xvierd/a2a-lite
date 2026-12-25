"""Exercise the HTTP launchers up to the call that opens the listener."""

from unittest.mock import patch

import pytest

from a2a_lite import Agent, Router, RuntimeConfig
from a2a_lite.auth import APIKeyAuth, CompositeAuth, NoAuth


@pytest.fixture
def uvicorn_run():
    with patch("uvicorn.run") as run:
        yield run


@pytest.mark.parametrize("mounted", [False, True], ids=["agent", "router"])
def test_default_http_listener_is_local(mounted, uvicorn_run, capsys, caplog):
    agent = Agent("Weather", "Forecast")
    if mounted:
        router = Router()
        router.mount("/weather", agent)
        router.run()
    else:
        agent.run()

    uvicorn_run.assert_called_once()
    assert uvicorn_run.call_args.kwargs["host"] == "127.0.0.1"
    assert uvicorn_run.call_args.kwargs["port"] == 8787
    output = capsys.readouterr().out
    assert "127.0.0.1:8787" in output
    assert "anonymous" in output.lower()
    assert "anonymous" not in caplog.text.lower()


@pytest.mark.parametrize(
    ("host", "bind_address", "expect_warning"),
    [
        ("0.0.0.0", "0.0.0.0:9417", True),
        ("::", "[::]:9417", True),
        ("192.0.2.10", "192.0.2.10:9417", True),
        ("127.0.0.2", "127.0.0.2:9417", False),
        ("::1", "[::1]:9417", False),
        ("localhost", "localhost:9417", False),
    ],
)
def test_explicit_anonymous_http_listener(host, bind_address, expect_warning, uvicorn_run, capsys, caplog):
    Agent("Weather", "Forecast", auth=NoAuth()).run(host=host, port=9417)

    assert uvicorn_run.call_args.kwargs["host"] == host
    assert uvicorn_run.call_args.kwargs["port"] == 9417
    output = capsys.readouterr().out
    assert bind_address in output
    assert "anonymous" in output.lower()
    if expect_warning:
        assert "anonymous" in caplog.text.lower()
        assert host in caplog.text
        for provider in ("APIKeyAuth", "BearerAuth", "OAuth2Auth"):
            assert provider in caplog.text
    else:
        assert "anonymous" not in caplog.text.lower()


@pytest.mark.parametrize("profile", ["learning", "authenticated"])
def test_composite_auth_http_warning_respects_profile(profile, uvicorn_run, capsys, caplog):
    auth = CompositeAuth([APIKeyAuth(keys=["test-key"]), NoAuth()])
    Agent("Weather", "Forecast", auth=auth, runtime=RuntimeConfig(profile=profile)).run(host="0.0.0.0")

    output = capsys.readouterr().out
    if profile == "learning":
        assert "anonymous" in output.lower()
        assert "anonymous" in caplog.text.lower()
    else:
        assert "CompositeAuth" in output
        assert "anonymous" not in caplog.text.lower()


def test_router_http_warning_identifies_only_anonymous_mounts(uvicorn_run, capsys, caplog):
    router = Router()
    router.mount("/open", Agent("Forecast", "Forecast"))
    router.mount("/protected", Agent("Travel", "Travel", auth=APIKeyAuth(keys=["test-key"])))
    router.run(host="0.0.0.0", port=9417)

    assert uvicorn_run.call_args.kwargs["host"] == "0.0.0.0"
    assert uvicorn_run.call_args.kwargs["port"] == 9417
    output = capsys.readouterr().out
    assert "0.0.0.0:9417" in output
    assert "APIKeyAuth" in output
    assert "anonymous" in caplog.text.lower()
    assert "/open" in caplog.text
    assert "/protected" not in caplog.text
