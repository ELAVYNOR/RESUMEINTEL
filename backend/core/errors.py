"""One place that turns unexpected errors into safe API responses.

Routes no longer need their own try/except. Anything unexpected is logged
with the full traceback on the server, and the browser only gets a short,
generic message (so internal details are never leaked).
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)

GENERIC_MESSAGE = "Something went wrong on the server. Please try again."


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": GENERIC_MESSAGE})
