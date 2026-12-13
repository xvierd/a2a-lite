"""Exercise the agent's HTTP authentication and per-skill permissions in memory."""

import httpx
import pytest
from agent import agent

from a2a_lite import AgentTestClient

API_KEY = {"X-API-Key": "secret-key-123"}


def test_agent_card_is_public():
    with AgentTestClient(agent) as client:
        assert "public_info" in client.list_skills()


def test_public_info_with_credentials():
    """This skill needs no identity parameter, but the agent requires credentials."""
    with AgentTestClient(agent, headers=API_KEY) as client:
        result = client.call("public_info")
    assert result.data["agent_name"] == "SecureAgent"
    assert "public_data" in result.data


@pytest.mark.parametrize(
    ("skill", "headers"),
    [
        pytest.param("get_secret", {}, id="missing-credentials"),
        pytest.param("get_secret", {"X-API-Key": "invalid-key"}, id="invalid-api-key"),
        pytest.param("get_secret", {"Authorization": "Bearer invalid-token"}, id="invalid-bearer"),
        pytest.param("public_info", {}, id="public-info-also-requires-credentials"),
    ],
)
def test_unauthorized_requests(skill, headers):
    with AgentTestClient(agent, headers=headers) as client:
        with pytest.raises(httpx.HTTPStatusError) as exc:
            client.call(skill)
    assert exc.value.response.status_code == 401
    assert exc.value.response.json() == {"error": "Authentication required"}


@pytest.mark.parametrize("headers", [API_KEY, {"Authorization": "Bearer valid-token-abc"}])
def test_protected_endpoint_with_valid_credentials(headers):
    with AgentTestClient(agent, headers=headers) as client:
        result = client.call("get_secret")
    assert result.data["secret"] == "The answer is 42"


def test_whoami_returns_auth_info():
    with AgentTestClient(agent, headers=API_KEY) as client:
        result = client.call("whoami")
    assert result.data["identity"]
    assert result.data["authenticated"] is True


def test_admin_only_with_regular_user():
    with AgentTestClient(agent, headers=API_KEY) as client:
        result = client.call("admin_only")
    assert "admin" in result.data["error"].lower()


def test_admin_only_with_admin_token():
    with AgentTestClient(agent, headers={"Authorization": "Bearer admin-token-ghi"}) as client:
        result = client.call("admin_only")
    assert result.data["system_status"] == "operational"
    assert "Welcome, administrator" in result.data["message"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
