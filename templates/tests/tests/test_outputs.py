"""Hidden tests. Copied to /tests only after the agent finishes, so the agent never sees them."""

from pathlib import Path


def test_todo():
    # Replace with real checks on the state the agent left in /app.
    assert Path("/app").is_dir()
    raise AssertionError("TODO: write the real tests for this task")
