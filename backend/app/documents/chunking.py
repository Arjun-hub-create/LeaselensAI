"""Split page text into chunks for search. Pure code: no model, no database.

Choices (starting points, not yet tested against real questions):
- A chunk never crosses a page boundary, so every citation can point at one exact page.
  The cost: something that runs over a page break is split in two.
- Sizes are in characters, because we have no tokenizer. About 4 characters per token is a
  rule of thumb for English, and the embedding probe prints the real ratio.
- 1600 characters is about 400 tokens, the middle of the 350-500 range in docs/04.
"""

import math
import re
from dataclasses import dataclass

TARGET_CHARS = 1600
MAX_CHARS = 2000
OVERLAP_CHARS = 200
CHARS_PER_TOKEN = 4
MIN_MAX_CHARS = 50

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    chunk_index: int  # 0-based, in reading order across the whole document
    page_start: int  # 1-based
    page_end: int  # 1-based. Always equal to page_start in this build.
    text: str
    estimated_tokens: int


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def _last_break(text: str, limit: int) -> int:
    """Index of the last whitespace character at or before `limit`, or -1."""
    return max(
        text.rfind(" ", 0, limit + 1),
        text.rfind("\n", 0, limit + 1),
        text.rfind("\t", 0, limit + 1),
    )


def _hard_split(text: str, max_chars: int) -> list[str]:
    """Cut text that has no good break points into pieces of at most max_chars."""
    pieces: list[str] = []
    rest = text.strip()
    while len(rest) > max_chars:
        cut = _last_break(rest, max_chars)
        if cut < max_chars // 2:  # no break nearby: cut mid-word rather than make a tiny piece
            cut = max_chars
        piece = rest[:cut].strip()
        if piece:
            pieces.append(piece)
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return pieces


def _units(text: str, max_chars: int) -> list[str]:
    """Break page text into pieces that are each at most max_chars, preferring natural breaks."""
    units: list[str] = []
    for paragraph in _PARAGRAPH_BREAK.split(text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= max_chars:
            units.append(paragraph)
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) <= max_chars:
                units.append(sentence)
            else:
                units.extend(_hard_split(sentence, max_chars))
    return units


def _overlap_tail(units: list[str], overlap: int) -> tuple[list[str], int]:
    """The last whole units that fit within `overlap` characters, and their joined size."""
    tail: list[str] = []
    size = 0
    for unit in reversed(units):
        extra = len(unit) + (2 if tail else 0)
        if size + extra > overlap:
            break
        tail.insert(0, unit)
        size += extra
    return tail, size


def _pack(units: list[str], target: int, max_chars: int, overlap: int) -> list[str]:
    """Group units into chunks of about `target` characters, never above `max_chars`.

    Units are joined with a blank line, so a chunk's size is the sum of its units plus 2 for
    each join. Every chunk after a flush starts with the overlap carried from the one before,
    plus at least one new unit, so a chunk is never only overlap.
    """
    chunks: list[str] = []
    current: list[str] = []
    size = 0

    for unit in units:
        if current and size + 2 + len(unit) > target:
            chunks.append("\n\n".join(current))
            current, size = _overlap_tail(current, overlap)
        if current and size + 2 + len(unit) > max_chars:
            current, size = [], 0  # the carried overlap does not fit next to this unit
        size += len(unit) + (2 if current else 0)
        current.append(unit)

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_pages(
    pages: dict[int, str],
    *,
    target_chars: int = TARGET_CHARS,
    max_chars: int = MAX_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
) -> list[Chunk]:
    """pages maps a 1-based page number to that page's text. Blank pages produce no chunks."""
    if max_chars < MIN_MAX_CHARS or not 0 <= overlap_chars < target_chars <= max_chars:
        raise ValueError("Chunk sizes must satisfy 0 <= overlap < target <= max, and max >= 50.")

    chunks: list[Chunk] = []
    for number in sorted(pages):
        text = pages[number].replace("\r\n", "\n").replace("\x00", "")
        for piece in _pack(_units(text, max_chars), target_chars, max_chars, overlap_chars):
            chunks.append(
                Chunk(
                    chunk_index=len(chunks),
                    page_start=number,
                    page_end=number,
                    text=piece,
                    estimated_tokens=estimate_tokens(piece),
                )
            )
    return chunks