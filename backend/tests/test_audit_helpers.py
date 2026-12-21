import uuid

import pytest

from app.audit import (
    ACTION_NAMES,
    outcome_for,
    resource_from_path,
    route_action,
    safe_details,
)


def test_known_routes_get_readable_action_names() -> None:
    assert (
        route_action("POST", "/api/v1/approvals/{approval_id}/decision")
        == "approval.decide"
    )
    assert route_action("POST", "/api/v1/properties") == "property.create"
    assert (
        route_action("PATCH", "/api/v1/documents/{document_id}/fields/{field_id}")
        == "document.field_decision"
    )
    assert all("." in name for name in ACTION_NAMES.values())


def test_unknown_routes_keep_their_method_and_path() -> None:
    assert (
        route_action("DELETE", "/api/v1/things/{thing_id}")
        == "DELETE /things/{thing_id}"
    )


def test_a_very_long_action_is_cut_to_the_column_size() -> None:
    assert len(route_action("POST", "/api/v1/" + "x" * 500)) == 120


def test_the_resource_is_the_thing_named_before_the_first_id_in_the_path() -> None:
    some = uuid.uuid4()
    assert resource_from_path(
        "/api/v1/approvals/{approval_id}/decision",
        {"approval_id": str(some)},
    ) == ("approvals", some)
    assert resource_from_path(
        "/api/v1/properties/{property_id}/ledger",
        {"property_id": str(some)},
    ) == ("properties", some)
    assert resource_from_path(
        "/api/v1/documents/{document_id}/fields/{field_id}",
        {"document_id": str(some), "field_id": str(uuid.uuid4())},
    ) == ("documents", some)


def test_a_path_without_an_id_names_only_the_kind_of_thing() -> None:
    assert resource_from_path("/api/v1/properties", {}) == ("properties", None)
    assert resource_from_path(
        "/api/v1/workflows/{code}/runs", {"code": "expiry_review"}
    ) == ("workflows", None)
    assert resource_from_path("/api/v1", {}) == (None, None)


@pytest.mark.parametrize(
    ("code", "outcome"),
    [
        (401, "denied"),
        (403, "denied"),
        (404, "failed"),
        (409, "failed"),
        (422, "failed"),
        (500, "failed"),
    ],
)
def test_permission_and_other_statuses_have_the_right_outcome(
    code: int, outcome: str
) -> None:
    assert outcome_for(code) == outcome


def test_details_keep_only_short_plain_values() -> None:
    safe = safe_details(
        {
            "reason": "x" * 500,
            "count": 3,
            "ratio": 0.5,
            "flag": True,
            "nothing": None,
            "nested": {"a": 1},
            "list": [1],
        }
    )
    assert len(safe["reason"]) == 100
    assert safe["count"] == 3
    assert safe["flag"] is True
    assert safe["nothing"] is None
    assert "nested" not in safe and "list" not in safe


def test_details_are_limited_to_a_few_keys_and_none_means_empty() -> None:
    assert len(safe_details({f"key{i}": i for i in range(50)})) == 10
    assert safe_details(None) == {}
