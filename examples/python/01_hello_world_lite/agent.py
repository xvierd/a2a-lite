from a2a_lite import Agent

agent = Agent(name="HelloAgent", description="A simple greeting agent using A2A Lite")


@agent.skill()
def greet(name: str) -> str:
    """Greet someone by name."""
    return f"Hello, {name}!"


if __name__ == "__main__":
    agent.run(host="127.0.0.1")
