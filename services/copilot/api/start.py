"""API container entry point: apply migrations as copilot_owner, then hand over to uvicorn."""
import os

from ..store.migrate import upgrade

if __name__ == "__main__":
    upgrade()
    os.execvp("uvicorn", ["uvicorn", "copilot.api.main:app", "--host", "0.0.0.0", "--port", "8000",
                          "--workers", os.environ.get("UVICORN_WORKERS", "2"), "--no-server-header"])
