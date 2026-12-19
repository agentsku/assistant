"""Serving the built widget: loader.js, the hashed bundle and the Assistant mark."""

import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response

from .http import container

router = APIRouter()

WIDGET_FILE = re.compile(r"^((loader|widget\.[A-Za-z0-9_-]+)\.js|assistant-mark\.svg)$")
"""The only names served from the widget directory, so no path can escape it."""


def widget_response(directory: Path, name: str, accept_encoding: str) -> Response:
    """A built widget file with its caching policy, gzipped when the client accepts it.

    loader.js and the Assistant mark are cached for 5 minutes so changes roll out quickly; hashed
    widget files never change, so they are immutable. The SVG gets a no-script CSP in case it is
    opened directly. `Access-Control-Allow-Origin: *` is required because the loader fetches
    the widget with crossorigin="anonymous" from the merchant's page.
    """
    if not WIDGET_FILE.match(name):
        return Response(status_code=404)
    path = directory / name
    if not path.is_file():
        return Response(status_code=404)
    svg = name.endswith(".svg")
    media_type = "image/svg+xml" if svg else "text/javascript"
    headers = {
        "Cache-Control": "public, max-age=31536000, immutable"
        if name.startswith("widget.")
        else "public, max-age=300, stale-while-revalidate=86400",
        "Access-Control-Allow-Origin": "*",
        "Cross-Origin-Resource-Policy": "cross-origin",
        "X-Content-Type-Options": "nosniff",
        "Vary": "Accept-Encoding",
    }
    if svg:
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    gz = path.with_name(name + ".gz")
    if "gzip" in accept_encoding and gz.is_file():
        return FileResponse(
            gz,
            media_type=media_type,
            headers=headers | {"Content-Encoding": "gzip"},
        )
    return FileResponse(path, media_type=media_type, headers=headers)


@router.api_route("/widget/{name}", methods=["GET", "HEAD"])
async def widget(request: Request, name: str) -> Response:
    """The embeddable widget: loader.js and the hashed bundle it loads."""
    directory = container(request).settings.widget_dir
    if directory is None:
        return Response(status_code=404)
    return widget_response(directory, name, request.headers.get("accept-encoding", ""))
