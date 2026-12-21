from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.limits import (
    DEFAULT_BODY_LIMIT_BYTES,
    UPLOAD_OVERHEAD_BYTES,
    BodySizeLimitMiddleware,
)
from app.main import app as real_app


def build(
    rules: list[tuple[str, int]] | None = None, default_limit: int = 100
) -> tuple[TestClient, list[int]]:
    reached: list[int] = []
    app = FastAPI()

    @app.post("/upload")
    async def upload(request: Request) -> dict[str, int]:
        body = await request.body()
        reached.append(len(body))
        return {"size": len(body)}

    @app.post("/other")
    async def other(request: Request) -> dict[str, int]:
        body = await request.body()
        reached.append(len(body))
        return {"size": len(body)}

    @app.get("/thing")
    def thing() -> dict[str, bool]:
        return {"ok": True}

    app.add_middleware(
        BodySizeLimitMiddleware,
        default_limit=default_limit,
        rules=rules if rules is not None else [("/upload", 1000)],
    )
    return TestClient(app), reached


def chunks(*sizes: int) -> Iterator[bytes]:
    for size in sizes:
        yield b"x" * size


def test_a_body_within_the_limit_gets_through() -> None:
    client, reached = build()
    response = client.post("/upload", content=b"x" * 500)
    assert response.status_code == 200
    assert response.json() == {"size": 500}
    assert reached == [500]


def test_the_limit_itself_is_allowed_and_one_byte_more_is_not() -> None:
    client, reached = build()
    assert client.post("/upload", content=b"x" * 1000).status_code == 200
    over = client.post("/upload", content=b"x" * 1001)
    assert over.status_code == 413
    assert reached == [1000]


def test_a_refusal_says_so_in_json() -> None:
    client, _ = build()
    response = client.post("/upload", content=b"x" * 5000)
    assert response.status_code == 413
    assert response.json() == {"detail": "The request is too large."}


def test_a_body_with_no_declared_length_is_cut_off_while_it_is_read() -> None:
    client, reached = build()
    small = client.post("/upload", content=chunks(400, 400))
    large = client.post("/upload", content=chunks(600, 600))
    assert small.status_code == 200
    assert large.status_code == 413
    assert reached == [800]


def test_other_paths_get_the_default_limit() -> None:
    client, reached = build()
    assert client.post("/other", content=b"x" * 50).status_code == 200
    assert client.post("/other", content=b"x" * 150).status_code == 413
    assert reached == [50]


def test_the_longest_matching_prefix_wins() -> None:
    client, _ = build(rules=[("/up", 10), ("/upload", 1000)])
    assert client.post("/upload", content=b"x" * 500).status_code == 200


def test_requests_without_a_body_are_never_limited() -> None:
    client, _ = build(default_limit=1)
    assert client.get("/thing").status_code == 200


def test_the_real_app_has_the_limits_installed() -> None:
    entries = [m for m in real_app.user_middleware if m.cls is BodySizeLimitMiddleware]
    assert len(entries) == 1
    options = entries[0].kwargs
    assert options["default_limit"] == DEFAULT_BODY_LIMIT_BYTES
    assert (
        f"{settings.api_prefix}/documents",
        settings.max_upload_bytes + UPLOAD_OVERHEAD_BYTES,
    ) in options["rules"]


@pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")
def test_the_real_app_refuses_a_huge_json_body_before_it_asks_who_you_are(
    client: TestClient,
) -> None:
    response = client.post(
        f"{settings.api_prefix}/properties",
        content=b"x" * (DEFAULT_BODY_LIMIT_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
