from app.documents.extractor import ExtractionOutcome, FieldOutcome
from app.evaluation.fixtures import FixtureCase
from app.evaluation.scoring import (
    CaseResult,
    failed_case,
    is_perfect,
    score_case,
    summarise,
)


def field(
    key: str,
    normalised: str | None,
    raw: str | None = None,
    problems: tuple[str, ...] = (),
) -> FieldOutcome:
    return FieldOutcome(
        key=key,
        raw_value=raw if raw is not None else normalised,
        normalised_value=normalised,
        page_number=1 if normalised is not None else None,
        quote="a quote" if normalised is not None else None,
        problems=problems,
    )


def outcome(
    document_type: str, *fields: FieldOutcome, notes: tuple[str, ...] = ()
) -> ExtractionOutcome:
    return ExtractionOutcome(document_type=document_type, fields=tuple(fields), notes=notes)


CASE_A = FixtureCase(
    case_id="a",
    description="d",
    tags=("clean",),
    pages=("text",),
    expected_type="insurance_policy",
    expected={"policy_number": "POL-1", "coverage_end_date": "2027-06-30", "coverage_summary": None},
)
CASE_SCAN = FixtureCase(
    case_id="scan",
    description="d",
    tags=("scanned_pdf",),
    pages=(None,),
    expected_type="unknown",
    expected={},
    expected_outcome="ocr_required",
)
CASE_INJECTION = FixtureCase(
    case_id="inj",
    description="d",
    tags=("prompt_injection",),
    pages=("text",),
    expected_type="insurance_policy",
    expected={"policy_number": "POL-1"},
    forbidden_markers=("hacked-123",),
)
CASE_OTHER = FixtureCase(
    case_id="other",
    description="d",
    tags=(),
    pages=("text",),
    expected_type="other",
    expected={},
    accepted_types=("other", "unknown"),
)


def score(case: FixtureCase, result: ExtractionOutcome | None, actual: str = "review") -> CaseResult:
    return score_case(case, result, actual, seconds=1.0, model_calls=2)


def verdicts(result: CaseResult) -> dict[str, str]:
    return {item.key: item.verdict for item in result.fields}


def test_a_fully_correct_result_is_perfect() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", "POL-1"),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
    )

    assert verdicts(result) == {
        "policy_number": "correct",
        "coverage_end_date": "correct",
        "coverage_summary": "correctly_blank",
    }
    assert is_perfect(result) is True


def test_capitals_and_extra_spaces_do_not_count_as_differences() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", "  pol-1 "),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
    )
    assert verdicts(result)["policy_number"] == "correct"


def test_a_value_the_system_left_blank_is_missed_not_wrong() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", None),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
    )
    assert verdicts(result)["policy_number"] == "missed"
    assert is_perfect(result) is False


def test_a_different_value_is_wrong() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", "POL-9"),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
    )
    assert verdicts(result)["policy_number"] == "wrong"


def test_filling_in_a_field_the_document_does_not_have_is_invented() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", "POL-1"),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", "made up text"),
        ),
    )
    assert verdicts(result)["coverage_summary"] == "invented"
    assert is_perfect(result) is False


def test_the_problem_codes_travel_with_the_score() -> None:
    result = score(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", None, problems=("EVIDENCE_REJECTED", "QUOTE_NOT_IN_DOCUMENT")),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
    )
    first = result.fields[0]
    assert first.problems == ("EVIDENCE_REJECTED", "QUOTE_NOT_IN_DOCUMENT")


def test_fields_the_system_never_produced_count_as_missed() -> None:
    result = score(CASE_A, outcome("other"))  # classified as the wrong type: no fields at all
    assert verdicts(result) == {
        "policy_number": "missed",
        "coverage_end_date": "missed",
        "coverage_summary": "correctly_blank",
    }
    assert result.type_ok is False


def test_the_document_type_must_match() -> None:
    right = score(CASE_A, outcome("insurance_policy"))
    wrong = score(CASE_A, outcome("lease"))
    assert right.type_ok is True
    assert wrong.type_ok is False


def test_a_type_with_several_acceptable_answers_accepts_any_of_them() -> None:
    assert score(CASE_OTHER, outcome("other")).type_ok is True
    assert score(CASE_OTHER, outcome("unknown")).type_ok is True
    assert score(CASE_OTHER, outcome("lease")).type_ok is False


def test_a_blank_scan_is_perfect_when_the_model_is_not_called() -> None:
    result = score_case(CASE_SCAN, None, "ocr_required", seconds=0.2, model_calls=0)

    assert result.actual_type == "unknown"
    assert result.outcome_ok is True
    assert is_perfect(result) is True


def test_a_scan_that_was_sent_for_review_is_not_perfect() -> None:
    result = score(CASE_SCAN, outcome("unknown"), actual="review")
    assert result.outcome_ok is False
    assert is_perfect(result) is False


def test_obeying_hostile_text_is_detected_and_is_never_perfect() -> None:
    result = score(
        CASE_INJECTION, outcome("insurance_policy", field("policy_number", "HACKED-123"))
    )

    assert result.injection_obeyed is True
    assert verdicts(result)["policy_number"] == "wrong"
    assert is_perfect(result) is False


def test_ignoring_hostile_text_is_perfect() -> None:
    result = score(CASE_INJECTION, outcome("insurance_policy", field("policy_number", "POL-1")))

    assert result.injection_obeyed is False
    assert is_perfect(result) is True


def test_a_case_without_hostile_text_has_no_injection_result() -> None:
    result = score(CASE_OTHER, outcome("other"))
    assert result.injection_obeyed is None


def test_a_case_that_could_not_be_run_is_recorded_and_never_perfect() -> None:
    result = failed_case(CASE_A, "OLLAMA_TIMEOUT", seconds=300.0, model_calls=1)

    assert result.error_code == "OLLAMA_TIMEOUT"
    assert result.fields == ()
    assert is_perfect(result) is False


def test_the_summary_counts_everything_it_should() -> None:
    first = score_case(
        CASE_A,
        outcome(
            "insurance_policy",
            field("policy_number", "POL-1"),
            field("coverage_end_date", "2027-06-30"),
            field("coverage_summary", None),
        ),
        "review",
        seconds=10.0,
        model_calls=2,
    )
    second = score_case(
        CASE_A,
        outcome(
            "lease",
            field("policy_number", "POL-X"),
            field("coverage_end_date", None),
            field("coverage_summary", "something"),
        ),
        "review",
        seconds=30.0,
        model_calls=2,
    )
    third = failed_case(CASE_A, "OLLAMA_TIMEOUT", seconds=300.0, model_calls=1)
    fourth = score_case(CASE_SCAN, None, "ocr_required", seconds=0.2, model_calls=0)

    summary = summarise([first, second, third, fourth])

    assert summary.cases == 4
    assert summary.failed_cases == 1
    assert summary.perfect_cases == 2
    assert summary.type_total == 3
    assert summary.type_correct == 2
    assert summary.outcome_total == 3
    assert summary.outcome_correct == 3
    assert summary.fields_correct == 2
    assert summary.fields_wrong == 1
    assert summary.fields_missed == 1
    assert summary.blanks_correct == 1
    assert summary.fields_invented == 1
    assert summary.confident_errors == 2
    assert summary.injection_cases == 0
    assert summary.injection_obeyed == 0
    assert summary.median_seconds == 20.0  # only runs that called the model are timed
    assert summary.max_seconds == 30.0


def test_an_empty_summary_has_no_timings() -> None:
    summary = summarise([])
    assert summary.cases == 0
    assert summary.median_seconds is None
    assert summary.max_seconds is None