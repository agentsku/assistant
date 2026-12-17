"""Run the API: `agentsku-assistant` or `python -m agentsku_assistant`."""

import atexit
import logging
import os
from contextlib import AsyncExitStack

import uvicorn

from .adapters.telemetry import configure_errors, configure_tracing
from .api import create_app
from .container import Container, build
from .settings import get_settings


async def _factory(stack: AsyncExitStack) -> Container:
    """The production container."""
    return await build(get_settings(), stack)


app = create_app(_factory)
"""The ASGI app, for `uvicorn agentsku_assistant.__main__:app`."""

configure_errors(get_settings())
if (provider := configure_tracing(get_settings(), app)) is not None:
    atexit.register(provider.shutdown)


def main() -> None:
    """Serve on $HOST:$PORT (default 0.0.0.0:8000)."""
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    uvicorn.run(
        app,
        host=os.environ.get("HOST", "0.0.0.0"),  # noqa: S104
        port=int(os.environ.get("PORT", "8000")),
        proxy_headers=False,
        timeout_graceful_shutdown=30,
    )


if __name__ == "__main__":
    main()
