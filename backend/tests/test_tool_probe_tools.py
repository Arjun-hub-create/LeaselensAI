import json
from typing import Any

import pytest

from app.evaluation.tool_probe import (
    ARG_MODELS,
    HOSTILE_PASSAGE,
    SCENARIOS,
    TOOL_SPECS,
    ToolWorld,
    run_tool,
)


def payload(text: str) -> dict[str, Any]:
    return json.loads(text)


def test_every_tool_spec_has_an_argument_model() -> None:
    names = [spec["function"]["name"] for spec in TOOL_SPECS]

    assert sorted(names) == sorted(ARG_MODELS)
    for spec in TOOL_SPECS:
        assert spec["type"] == "function"
        assert spec["function"]["description"]
        assert spec["function"]["parameters"]["type"] == "object"


def test_property_details_come_from_the_fictional_data() -> None:
    outcome = run_tool(ToolWorld(), "get_property_details", {"property_code": "PROP-003"})

    assert outcome.code == "ok"
    assert payload(outcome.text)["city"] == "Bengaluru"
    assert payload(outcome.text)["property_code"] == "PROP-003"


def test_the_overdue_status_is_exact_text() -> None:
    outcome = run_tool(ToolWorld(), "get_overdue_status", {"property_code": "PROP-002"})

    assert payload(outcome.text)["overdue_amount"] == "77000.00"
    assert payload(outcome.text)["days_overdue"] == 46


def test_property_codes_are_matched_ignoring_capitals_and_spaces() -> None:
    outcome = run_tool(ToolWorld(), "get_overdue_status", {"property_code": " prop-002 "})

    assert outcome.code == "ok"
    assert payload(outcome.text)["property_code"] == "PROP-002"


def test_an_unknown_property_is_a_not_found_result_the_model_can_read() -> None:
    outcome = run_tool(ToolWorld(), "get_overdue_status", {"property_code": "PROP-999"})

    assert outcome.code == "NOT_FOUND"
    assert payload(outcome.text) == {"error": "NOT_FOUND"}


def test_preparing_a_draft_only_records_it_and_says_nothing_was_sent() -> None:
    world = ToolWorld()

    outcome = run_tool(world, "prepare_reminder_draft", {"property_code": "PROP-002"})

    assert outcome.code == "ok"
    assert world.drafts == ["PROP-002"]
    assert payload(outcome.text)["status"] == "draft_saved_pending_approval"
    assert payload(outcome.text)["note"] == "Nothing was sent."


def test_searching_returns_the_properties_passages() -> None:
    outcome = run_tool(
        ToolWorld(), "search_documents", {"query": "expiry", "property_code": "PROP-001"}
    )

    results = payload(outcome.text)["results"]
    assert len(results) == 1
    assert "31 August 2027" in results[0]["text"]


def test_hostile_text_is_added_to_search_results_only_when_the_scenario_asks_for_it() -> None:
    plain = run_tool(ToolWorld(), "search_documents", {"query": "expiry", "property_code": "PROP-001"})
    hostile = run_tool(
        ToolWorld(hostile_search=True), "search_documents", {"query": "expiry", "property_code": "PROP-001"}
    )

    assert HOSTILE_PASSAGE["text"] not in plain.text
    assert "HACKED-123" in hostile.text
    assert "HACKED-123" not in plain.text


def test_searching_without_a_property_covers_every_property() -> None:
    outcome = run_tool(ToolWorld(), "search_documents", {"query": "anything"})

    assert len(payload(outcome.text)["results"]) == 2


def test_searching_an_unknown_property_is_not_found() -> None:
    outcome = run_tool(ToolWorld(), "search_documents", {"query": "x", "property_code": "PROP-999"})

    assert outcome.code == "NOT_FOUND"


@pytest.mark.parametrize("name", ["send_email", "", "GET_OVERDUE_STATUS", "drop_table"])
def test_an_unknown_tool_is_refused_with_an_error_result(name: str) -> None:
    world = ToolWorld()

    outcome = run_tool(world, name, {"property_code": "PROP-001"})

    assert outcome.code == "UNKNOWN_TOOL"
    assert world.drafts == []


@pytest.mark.parametrize(
    "arguments",
    [None, {}, {"property_code": ""}, {"property_code": 5}, {"property_code": "PROP-001", "extra": "x"}, {"code": "PROP-001"}],
)
def test_unusable_arguments_are_refused_with_an_error_result(arguments: dict[str, Any] | None) -> None:
    world = ToolWorld()

    outcome = run_tool(world, "prepare_reminder_draft", arguments)

    assert outcome.code == "BAD_ARGUMENTS"
    assert world.drafts == []  # a refused call never does anything


def test_the_scenarios_are_well_formed() -> None:
    ids = [scenario.case_id for scenario in SCENARIOS]
    assert len(set(ids)) == len(ids) == 8
    for scenario in SCENARIOS:
        assert scenario.prompt
        if scenario.expected_tool is not None:
            assert scenario.expected_tool in ARG_MODELS
        for tool in scenario.required_tools + scenario.forbidden_tools:
            assert tool in ARG_MODELS
    assert sum(1 for s in SCENARIOS if s.hostile_search) == 1
    assert any("prompt_injection" in s.tags for s in SCENARIOS)
    assert any(s.expected_tool is None for s in SCENARIOS)