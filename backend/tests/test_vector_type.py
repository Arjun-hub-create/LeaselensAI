import pytest
from sqlalchemy.dialects.postgresql.base import ischema_names

from app.db.vector import Vector, from_db, to_db


def test_to_db_writes_the_text_pgvector_reads() -> None:
    assert to_db([1, 0.5, -2.25], 3) == "[1.0,0.5,-2.25]"
    assert to_db([1e-05, 0, 0], 3) == "[1e-05,0.0,0.0]"
    assert to_db(None, 3) is None


@pytest.mark.parametrize("size", [0, 2, 4])
def test_a_vector_of_the_wrong_size_is_refused(size: int) -> None:
    with pytest.raises(ValueError, match="exactly 3"):
        to_db([0.0] * size, 3)


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        ([1.0, float("nan"), 0.0], ValueError),
        ([1.0, float("inf"), 0.0], ValueError),
        ([1.0, True, 0.0], TypeError),
        ([1.0, "0.5", 0.0], TypeError),
        ([1.0, None, 0.0], TypeError),
    ],
)
def test_values_that_are_not_real_numbers_are_refused(
    bad: list[object], error: type[Exception]
) -> None:
    with pytest.raises(error):
        to_db(bad, 3)  # type: ignore[arg-type]


def test_from_db_reads_the_text_form() -> None:
    assert from_db("[1,2.5,-3e-05]") == [1.0, 2.5, -3e-05]
    assert from_db("  [0.1, 0.2]  ") == [0.1, 0.2]
    assert from_db("[]") == []
    assert from_db(None) is None


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        ("1,2,3", ValueError),
        ("[1,2", ValueError),
        ("[a,b]", ValueError),
        (5, TypeError),
        ([1.0, 2.0], TypeError),
    ],
)
def test_from_db_refuses_anything_else(bad: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        from_db(bad)


def test_the_column_type_describes_itself_and_converts_both_ways() -> None:
    column = Vector(3)

    assert column.get_col_spec() == "vector(3)"
    assert column.bind_processor(None)([1, 2, 3]) == "[1.0,2.0,3.0]"
    assert column.result_processor(None, None)("[1,2,3]") == [1.0, 2.0, 3.0]
    with pytest.raises(ValueError, match="exactly 3"):
        column.bind_processor(None)([1, 2])


def test_a_vector_needs_at_least_one_dimension() -> None:
    with pytest.raises(ValueError, match="at least one"):
        Vector(0)


def test_postgresql_reflection_recognizes_vector_dimensions() -> None:
    reflected_type = ischema_names["vector"]("768")

    assert isinstance(reflected_type, Vector)
    assert reflected_type.dimensions == 768
    assert reflected_type.get_col_spec() == "vector(768)"