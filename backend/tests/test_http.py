import asyncio
import re
from uuid import UUID

import pytest
from fastapi import BackgroundTasks, FastAPI, Request
from httpx import ASGITransport, AsyncClient, Response

from app.core.logging import logger, request_id

pytestmark = pytest.mark.anyio

ORIGIN = "https://ui.example.test"


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    payload = response.json()
    assert set(payload) == {"code", "message", "request_id", "details"}
    assert payload["code"] == code
    assert payload["message"]
    assert payload["request_id"] == response.headers["x-request-id"]
    assert isinstance(payload["details"], list)


async def test_generated_ids_are_unique(client: AsyncClient) -> None:
    first = (await client.get("/health/live")).headers["x-request-id"]
    second = (await client.get("/health/live")).headers["x-request-id"]
    assert UUID(first).version == UUID(second).version == 4
    assert first != second


@pytest.mark.parametrize("value", ["trace.A-2:stage_3", "a" * 64])
async def test_valid_request_id(client: AsyncClient, value: str) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": value})
    assert response.headers["x-request-id"] == value


@pytest.mark.parametrize("value", ["", "a" * 65, "-bad", "a,b", "two words", "a\r\nb", "a/b"])
async def test_untrusted_request_id_is_replaced(client: AsyncClient, value: str) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": value})
    assert UUID(response.headers["x-request-id"]).version == 4


async def test_duplicate_request_id_is_replaced(client: AsyncClient) -> None:
    headers = [("X-Request-ID", "first"), ("X-Request-ID", "second")]
    response = await client.get("/health/live", headers=headers)
    assert UUID(response.headers["x-request-id"]).version == 4


async def test_request_context_is_isolated(app: FastAPI, client: AsyncClient) -> None:
    @app.get("/context")
    async def context(request: Request) -> dict[str, str]:
        await asyncio.sleep(0)
        return {"state": request.state.request_id, "log": request_id.get()}

    ids = [f"trace-{i}" for i in range(10)]
    responses = await asyncio.gather(
        *(client.get("/context", headers={"X-Request-ID": value}) for value in ids)
    )
    for value, response in zip(ids, responses, strict=True):
        assert response.json() == {"state": value, "log": value}
        assert response.headers["x-request-id"] == value
    assert request_id.get() == "-"


async def test_http_errors_keep_status_and_protocol_headers(client: AsyncClient) -> None:
    missing = await client.get("/missing", headers={"X-Request-ID": "trace-404"})
    assert_error(missing, 404, "http_error")
    assert missing.json()["request_id"] == "trace-404"
    assert missing.json()["message"] == "Not Found"
    wrong_method = await client.post("/health/live")
    assert_error(wrong_method, 405, "http_error")
    assert "GET" in wrong_method.headers["allow"]


async def test_validation_error_omits_input(app: FastAPI, client: AsyncClient) -> None:
    @app.get("/validate")
    async def validate(limit: int) -> int:
        return limit

    response = await client.get("/validate", params={"limit": "private-value"})
    assert_error(response, 422, "validation_error")
    assert response.json()["details"] == [{"source": "query", "type": "int_parsing"}]
    assert "private-value" not in response.text


async def test_sanitized_error_and_logs(app: FastAPI, capsys: pytest.CaptureFixture[str]) -> None:
    @app.post("/failure")
    async def fail() -> None:
        raise RuntimeError("secret-error")

    previous_handlers = logger.handlers.copy()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.post(
            "/failure?token=secret-query",
            json={"password": "secret-body"},
            headers={
                "Authorization": "Bearer secret-header",
                "Origin": ORIGIN,
                "X-Request-ID": "trace-500",
            },
        )
    assert logger.handlers == previous_handlers
    assert request_id.get() == "-"
    assert_error(response, 500, "internal_error")
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert response.json()["request_id"] == "trace-500"
    assert "RuntimeError" not in response.text
    logs = capsys.readouterr().err
    assert re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z level=INFO", logs)
    assert "startup environment=testing" in logs
    assert "request_id=trace-500 unhandled_error type=RuntimeError" in logs
    assert "request_id=trace-500 response status=500" in logs
    assert "request_id=- shutdown" in logs
    assert "secret-" not in logs + response.text
    assert "Traceback" not in logs + response.text


async def test_late_failure_cannot_send_a_second_response(
    app: FastAPI, client: AsyncClient
) -> None:
    async def fail_after_response() -> None:
        raise ValueError("private detail")

    @app.get("/late-failure")
    async def late_failure(tasks: BackgroundTasks) -> None:
        tasks.add_task(fail_after_response)

    with pytest.raises(RuntimeError, match="Response failed after headers were sent"):
        await client.get("/late-failure")
    assert request_id.get() == "-"


async def test_credentialed_cors_is_origin_specific(client: AsyncClient) -> None:
    allowed = await client.get("/api/v1/", headers={"Origin": ORIGIN})
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert allowed.headers["access-control-allow-credentials"] == "true"
    assert "X-Request-ID" in allowed.headers["access-control-expose-headers"]
    denied = await client.get("/api/v1/", headers={"Origin": ORIGIN + ".evil.test"})
    assert "access-control-allow-origin" not in denied.headers


async def test_allowed_preflight(client: AsyncClient) -> None:
    response = await client.options(
        "/api/v1/",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type,x-request-id",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "GET" in response.headers["access-control-allow-methods"]
    assert UUID(response.headers["x-request-id"]).version == 4


async def test_delete_preflight_is_allowed_for_record_unlinking(client: AsyncClient) -> None:
    response = await client.options(
        "/api/v1/incidents/id/detections/id",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "content-type,x-request-id",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "DELETE" in response.headers["access-control-allow-methods"]


async def test_put_preflight_is_allowed_for_evidence_incident_linking(
    client: AsyncClient,
) -> None:
    response = await client.options(
        "/api/v1/evidence/id/incident",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert response.status_code == 200
    assert "PUT" in response.headers["access-control-allow-methods"]


@pytest.mark.parametrize(
    "override",
    [
        {"Origin": "https://other.example.test"},
        {"Access-Control-Request-Headers": "X-Unknown"},
    ],
)
async def test_denied_preflight(client: AsyncClient, override: dict[str, str]) -> None:
    headers = {"Origin": ORIGIN, "Access-Control-Request-Method": "GET", **override}
    response = await client.options("/api/v1/", headers=headers)
    assert_error(response, 400, "cors_denied")
    assert "access-control-allow-origin" not in response.headers
