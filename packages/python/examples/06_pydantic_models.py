"""
Use Pydantic to validate a nested user object.

Run: python examples/06_pydantic_models.py
Test: a2a-lite test http://localhost:8787 create_user -p 'user={"name":"Alice","email":"alice@example.com","age":30}'
"""

from pydantic import BaseModel

from a2a_lite import Agent


# Define your models - that's it!
class User(BaseModel):
    name: str
    email: str
    age: int


# Create agent
agent = Agent(
    name="UserService",
    description="Manages users with Pydantic models",
)

# Fake database
users_db: list[User] = []


@agent.skill("create_user", description="Create a new user")
async def create_user(user: User) -> dict:
    """
    Just use the Pydantic model as a parameter.
    A2A Lite automatically converts JSON to the model!
    """
    users_db.append(user)
    return {
        "id": len(users_db),
        "user": user.model_dump(),
        "message": f"Created user {user.name}",
    }


@agent.skill("list_users", description="List all users")
async def list_users() -> list[dict]:
    """Return all users."""
    return [u.model_dump() for u in users_db]


@agent.skill("find_user", description="Find user by name")
async def find_user(name: str) -> dict:
    """Find a user by name."""
    for user in users_db:
        if user.name.lower() == name.lower():
            return user.model_dump()
    return {"error": f"User {name} not found"}


if __name__ == "__main__":
    agent.run(port=8787)
