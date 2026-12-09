"""Run the API with the built-in uvicorn runner.

    python -m app

The bind host uses the uvicorn default and can be overridden with UVICORN_HOST.
"""

from __future__ import annotations

import os

import uvicorn

from app.main import app


def main() -> None:
    port = int(os.getenv("PORT") or "8000")
    host = os.getenv("UVICORN_HOST")
    if host:
        uvicorn.run(app, host=host, port=port)
    else:
        uvicorn.run(app, port=port)


if __name__ == "__main__":
    main()
