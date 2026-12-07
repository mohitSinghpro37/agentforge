"""Start the AgentForge backend with the configured host/port (defaults to 127.0.0.1:8000)."""
from __future__ import annotations

import ipaddress
import sys

import uvicorn

from app.core.config import get_settings


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main() -> None:
    settings = get_settings()
    if not _is_loopback(settings.host):
        print(
            f"WARNING: AgentForge is binding to {settings.host}. It has no user authentication and can execute "
            "commands in project workspaces. Only do this on a trusted network.",
            file=sys.stderr,
        )
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload="--reload" in sys.argv, log_level="warning")


if __name__ == "__main__":
    main()
