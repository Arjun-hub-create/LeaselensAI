from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response

from app.core.config import settings
from app.core.rate_limit import LoginRateLimiter, get_login_limiter
from app.models import Workspace

pytestmark = pytest.mark.skipif(not settings.database_url, reason="DATABASE_URL is not set")

LOGIN = "/api/v1/auth/login"
PASSWORD = "correct horse battery staple"
EMAIL = "rate@example.com"
OTHER_EMAIL = "rate-other@example.com"


@pytest.fixture
def limiter(api_app: FastAPI) -> LoginRateLimiter:
    instance = LoginRateLimiter(max_per_pair=3, max_per_address=50, max_per_email=50)
    api_app.dependency_overrides[get_login_limiter] = lambda: instance
    return instance


@pytest.fixture
def accounts(
    make_workspace: Callable[[str], Workspace],
    make_user: Callable[[str, Workspace, str], object],
) -> None:
    workspace = make_workspace("ws-rate")
    make_user(EMAIL, workspace, "viewer")
    make_user(OTHER_EMAIL, workspace, "viewer")


def attempt(client: TestClient, email: str, password: str = "wrong password") -> Response:
    return client.post(LOGIN, json={"email": email, "password": password})


@pytest.mark.usefixtures("limiter", "accounts")
def test_repeated_wrong_passwords_are_refused_with_a_wait_time(client: TestClient) -> None:
    results = [attempt(client, EMAIL).status_code for _ in range(3)]
    blocked = attempt(client, EMAIL)
    assert results == [401, 401, 401]
    assert blocked.status_code == 429
    assert "Too many sign-in attempts" in blocked.json()["detail"]
    assert 1 <= int(blocked.headers["retry-after"]) <= 900


@pytest.mark.usefixtures("limiter", "accounts")
def test_while_blocked_even_the_correct_password_is_refused_and_no_session_starts(
    client: TestClient,
) -> None:
    for _ in range(3):
        attempt(client, EMAIL)
    response = attempt(client, EMAIL, PASSWORD)
    assert response.status_code == 429
    assert client.cookies.get(settings.session_cookie_name) is None


@pytest.mark.usefixtures("limiter", "accounts")
def test_an_unknown_email_is_limited_exactly_like_a_real_one(client: TestClient) -> None:
    for _ in range(3):
        assert attempt(client, "ghost@example.com").status_code == 401
    ghost = attempt(client, "ghost@example.com")
    for _ in range(3):
        attempt(client, EMAIL)
    real = attempt(client, EMAIL)
    assert (ghost.status_code, real.status_code) == (429, 429)
    assert ghost.json() == real.json()


@pytest.mark.usefixtures("limiter", "accounts")
def test_a_correct_password_clears_the_count(client: TestClient) -> None:
    attempt(client, EMAIL)
    attempt(client, EMAIL)
    assert attempt(client, EMAIL, PASSWORD).status_code == 200
    after = [attempt(client, EMAIL).status_code for _ in range(3)]
    assert after == [401, 401, 401]
    assert attempt(client, EMAIL).status_code == 429


@pytest.mark.usefixtures("limiter", "accounts")
def test_another_account_is_not_affected(client: TestClient) -> None:
    for _ in range(3):
        attempt(client, EMAIL)
    assert attempt(client, EMAIL).status_code == 429
    assert attempt(client, OTHER_EMAIL, PASSWORD).status_code == 200


@pytest.mark.usefixtures("limiter", "accounts")
def test_malformed_requests_are_not_counted(client: TestClient) -> None:
    for _ in range(5):
        assert client.post(LOGIN, json={"email": "x", "password": ""}).status_code == 422
    assert attempt(client, EMAIL).status_code == 401


@pytest.mark.usefixtures("accounts")
def test_the_real_app_starts_with_its_own_limiter_and_still_signs_people_in(
    client: TestClient,
) -> None:
    assert attempt(client, EMAIL, PASSWORD).status_code == 200
