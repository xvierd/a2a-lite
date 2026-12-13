"""
Secure Agent - A2A Lite Implementation

Demonstrates simplified authentication with A2A Lite.
Compare this ~60 line implementation with the ~374 line Google SDK version.
"""

from a2a_lite import Agent, APIKeyAuth, BearerAuth
from a2a_lite.auth import AuthResult, CompositeAuth

# Demo bearer tokens mapped to identities
DEMO_TOKENS = {
    "valid-token-abc": "bearer_user_1",
    "user-token-def": "bearer_user_2",
    "admin-token-ghi": "admin_user",
}

# Create authentication provider
# A2A Lite handles all the hashing, validation, and security automatically
auth_provider = CompositeAuth([
    APIKeyAuth(
        keys=["secret-key-123", "client-key-456", "test-key-789"],
        header="X-API-Key"
    ),
    BearerAuth(
        validator=lambda token: DEMO_TOKENS.get(token)
    )
])

# Create secure agent with authentication
agent = Agent(
    name="SecureAgent",
    description="A secure agent requiring authentication",
    version="1.0.0",
    auth=auth_provider  # Single line for full auth setup!
)


@agent.skill("get_secret")
async def get_secret() -> dict:
    """Get secret data - requires authentication."""
    return {
        "secret": "The answer is 42",
        "classified": "Project Phoenix is a go",
        "clearance_level": "top_secret"
    }


@agent.skill("whoami")
async def whoami(auth: AuthResult) -> dict:
    """
    Get current user information.
    
    The auth parameter is auto-injected by A2A Lite when type-hinted!
    """
    return {
        "identity": auth.user_id,
        "scopes": sorted(auth.scopes),
        "authenticated": auth.authenticated,
    }


@agent.skill("admin_only")
async def admin_only(auth: AuthResult) -> dict:
    """
    Admin-only endpoint.
    
    Demonstrates permission checking via the injected AuthResult.
    """
    if auth.user_id != "admin_user":
        raise PermissionError("Admin permission required")
    
    return {
        "system_status": "operational",
        "active_users": 42,
        "server_load": "34%",
        "message": "Welcome, administrator!"
    }


@agent.skill("public_info")
async def public_info() -> dict:
    """Share general information with any authenticated caller."""
    return {
        "agent_name": "SecureAgent",
        "version": "1.0.0",
        "public_data": "This is visible to every authenticated user"
    }


if __name__ == "__main__":
    print("=" * 70)
    print("Secure Agent - A2A Lite (Authentication Demo)")
    print("=" * 70)
    print("Agent: SecureAgent")
    print("Port: 8790")
    print("-" * 70)
    print("Authentication Methods:")
    print("  1. API Key Header: X-API-Key: <key>")
    print("  2. Bearer Token: Authorization: Bearer <token>")
    print("-" * 70)
    print("Demo Credentials:")
    print("  API Keys: secret-key-123, client-key-456, test-key-789")
    print("  Bearer: valid-token-abc, user-token-def, admin-token-ghi")
    print("-" * 70)
    print("Skills (all require a valid API key or bearer token):")
    print("  - get_secret: Requires auth")
    print("  - whoami: Returns auth info (auto-injected)")
    print("  - admin_only: Requires admin permission")
    print("  - public_info: General information for authenticated users")
    print("Public discovery: /.well-known/agent-card.json")
    print("=" * 70)
    print("\nA2A Lite handles:")
    print("  ✓ SHA-256 key hashing (automatic)")
    print("  ✓ Timing-safe comparison")
    print("  ✓ HTTP 401 for missing or invalid credentials")
    print("  ✓ Auth context injection")
    print("=" * 70)
    
    agent.run(port=8790)
