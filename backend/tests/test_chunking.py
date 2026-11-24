from itertools import pairwise

import pytest

from app.documents.chunking import MAX_CHARS, chunk_pages, estimate_tokens


def words(text: str) -> set[str]:
    return set(text.split())


def paragraph(number: int) -> str:
    return f"P{number:02d} " + " ".join(["lorem"] * 49)  # 297 characters


def test_blank_pages_produce_no_chunks() -> None:
    assert chunk_pages({}) == []
    assert chunk_pages({1: "", 2: "  \n\n  "}) == []


def test_a_short_page_is_one_chunk_with_its_page_number() -> None:
    chunks = chunk_pages({3: "Policy number: POL-1\nInsurer: Example"})

    assert len(chunks) == 1
    assert chunks[0].chunk_index == 0
    assert chunks[0].page_start == 3
    assert chunks[0].page_end == 3
    assert chunks[0].text == "Policy number: POL-1\nInsurer: Example"


def test_pages_are_read_in_order_and_chunks_never_cross_a_page() -> None:
    chunks = chunk_pages({2: "Second page text", 1: "First page text", 3: "Third page text"})

    assert [c.chunk_index for c in chunks] == [0, 1, 2]
    assert [c.page_start for c in chunks] == [1, 2, 3]
    assert all(c.page_start == c.page_end for c in chunks)


def test_a_page_with_no_text_is_skipped_but_page_numbers_are_kept() -> None:
    chunks = chunk_pages({1: "First page text", 2: "   ", 3: "Third page text"})

    assert [c.page_start for c in chunks] == [1, 3]
    assert [c.chunk_index for c in chunks] == [0, 1]


def test_windows_line_endings_are_treated_like_any_other() -> None:
    chunks = chunk_pages({1: "First paragraph.\r\n\r\nSecond paragraph."})
    assert len(chunks) == 1
    assert "\r" not in chunks[0].text


def test_consecutive_chunks_on_one_page_overlap_by_a_whole_paragraph() -> None:
    text = "\n\n".join(paragraph(i) for i in range(12))

    chunks = chunk_pages({1: text}, target_chars=1000, max_chars=1200, overlap_chars=400)

    assert len(chunks) >= 3
    for first, second in pairwise(chunks):
        assert second.text.split("\n\n")[0] == first.text.split("\n\n")[-1]
    assert words(text) <= {word for chunk in chunks for word in chunk.text.split()}


def test_no_chunk_is_only_overlap() -> None:
    text = "\n\n".join(paragraph(i) for i in range(12))

    chunks = chunk_pages({1: text}, target_chars=1000, max_chars=1200, overlap_chars=400)

    for first, second in pairwise(chunks):
        assert len(second.text.split("\n\n")) > 1  # at least one paragraph beyond the carried one
        assert second.text != first.text


def test_with_no_overlap_chunks_share_nothing() -> None:
    text = "\n\n".join(paragraph(i) for i in range(12))

    chunks = chunk_pages({1: text}, target_chars=1000, max_chars=1200, overlap_chars=0)

    seen: list[str] = []
    for chunk in chunks:
        for part in chunk.text.split("\n\n"):
            assert part not in seen
            seen.append(part)
    assert len(seen) == 12


def test_a_long_paragraph_without_blank_lines_is_split_at_sentences() -> None:
    text = " ".join(f"Sentence number {i} is right here." for i in range(120))

    chunks = chunk_pages({1: text})

    assert len(chunks) >= 2
    assert all(len(chunk.text) <= MAX_CHARS for chunk in chunks)
    assert all(chunk.text.endswith(".") for chunk in chunks)
    assert words(text) <= {word for chunk in chunks for word in chunk.text.split()}


def test_text_with_no_break_points_is_cut_into_pieces_no_longer_than_the_maximum() -> None:
    chunks = chunk_pages({1: "x" * 5000})

    assert [len(chunk.text) for chunk in chunks] == [2000, 2000, 1000]
    assert "".join(chunk.text for chunk in chunks) == "x" * 5000


def test_the_default_sizes_hold_for_a_long_mixed_page() -> None:
    text = "\n\n".join(paragraph(i) for i in range(40)) + "\n\n" + "y" * 3000

    chunks = chunk_pages({1: text})

    assert all(0 < len(chunk.text) <= MAX_CHARS for chunk in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_the_same_input_always_gives_the_same_chunks() -> None:
    pages = {1: "\n\n".join(paragraph(i) for i in range(20)), 2: "Short page."}
    assert chunk_pages(pages) == chunk_pages(pages)


def test_the_token_estimate_rounds_up_and_is_never_zero() -> None:
    assert estimate_tokens("a") == 1
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2
    assert estimate_tokens("") == 1
    chunks = chunk_pages({1: "x" * 1000})
    assert chunks[0].estimated_tokens == 250


@pytest.mark.parametrize(
    ("target", "maximum", "overlap"),
    [
        (100, 50, 10),  # target above max
        (100, 100, 100),  # overlap not below target
        (100, 100, -1),  # negative overlap
        (30, 40, 5),  # max too small to be useful
    ],
)
def test_impossible_sizes_are_refused(target: int, maximum: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="Chunk sizes"):
        chunk_pages({1: "text"}, target_chars=target, max_chars=maximum, overlap_chars=overlap)