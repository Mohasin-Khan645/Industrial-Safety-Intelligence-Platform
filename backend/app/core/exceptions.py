"""Sanitized HTTP failures with a top-level message for the existing API client."""

from http import HTTPStatus

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import logger, request_id


def error_response(
    status: int,
    code: str,
    message: str,
    *,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "code": code,
            "message": message,
            "request_id": request_id.get(),
            "details": details or [],
        },
        headers=headers,
    )


async def http_error(request: Request, exc: HTTPException) -> Response:
    # Exception details can contain arbitrary input. Only relay public HTTP semantics.
    status = exc.status_code
    message = HTTPStatus(status).phrase if status in HTTPStatus else "Request failed"
    return error_response(status, "http_error", message, headers=exc.headers)


async def validation_error(request: Request, exc: RequestValidationError) -> Response:
    details = []
    for error in exc.errors():
        location = error["loc"]
        # Do not reflect input, validator messages, untrusted object keys or raw bodies.
        source = (
            location[0]
            if location and location[0] in {"query", "path", "body", "header", "cookie"}
            else "request"
        )
        details.append({"source": source, "type": error["type"]})
    return error_response(422, "validation_error", "Request validation failed", details=details)


class ApiCORSMiddleware(CORSMiddleware):
    def preflight_response(self, request_headers: Headers) -> Response:
        response = super().preflight_response(request_headers)
        if response.status_code != 400:
            return response
        return error_response(
            400, "cors_denied", "CORS preflight denied", headers={"Vary": "Origin"}
        )


class UnexpectedErrorMiddleware:
    """Terminate failed requests inside CORS, before the server logs an unsafe traceback."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def track_response(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, track_response)
        except Exception as exc:  # noqa: BLE001 - final HTTP boundary sanitizes every application error
            logger.error("unhandled_error type=%s", type(exc).__name__)
            if started:
                # A second response is invalid once the server has sent the headers.
                raise RuntimeError("Response failed after headers were sent") from None
            response = error_response(500, "internal_error", "Internal server error")
            await response(scope, receive, send)
