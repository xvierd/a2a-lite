r"""
Example: Authentication (optional).

Run: python examples/12_with_auth.py
Try this request with and without the X-API-Key header:

curl http://localhost:8787/message:send -H 'A2A-Version: 1.0' \
  -H 'X-API-Key: secret-key' \
  --json '{"message":{"messageId":"m1","role":"ROLE_USER","parts":[{"text":"{\"skill\":\"public_info\"}"}]}}'
"""

from a2a_lite import Agent, APIKeyAuth

# Simple API key auth
agent = Agent(
    name="SecureBot",
    description="Bot with authentication",
    auth=APIKeyAuth(
        keys=["secret-key", "another-key"],
        header="X-API-Key",
    ),
)


@agent.skill("public_info")
async def public_info() -> dict:
    """This skill is available to authenticated users."""
    return {"message": "You're authenticated!"}


@agent.skill("get_secrets")
async def get_secrets() -> dict:
    """Get secret data (requires auth)."""
    return {
        "secrets": ["secret1", "secret2"],
        "message": "Only authenticated users can see this",
    }


if __name__ == "__main__":
    agent.run(port=8787)


# More auth options:
#
# Bearer Token:
#   from a2a_lite import BearerAuth
#   auth = BearerAuth(validator=lambda token: verify_jwt(token))
#
# OAuth2/OIDC:
#   from a2a_lite import OAuth2Auth
#   auth = OAuth2Auth(
#       issuer="https://auth.company.com",
#       audience="my-agent",
#   )
