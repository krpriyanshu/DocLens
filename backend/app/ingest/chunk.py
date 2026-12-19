"""Merge consecutive text blocks into chunks that never cross a page."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ingest.parse import BBox, ParsedPage, TextBlock

TOKENS_PER_WORD = 1.3


def estimate_tokens(text: str) -> int:
    return int(len(text.split()) * TOKENS_PER_WORD + 0.5)


@dataclass
class Chunk:
    page_no: int
    text: str
    bboxes: list[BBox] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)


def _split_long_block(block: TextBlock, max_tokens: int) -> list[Chunk]:
    """A single block above the limit becomes several chunks sharing its box."""
    words = block.text.split()
    per_chunk = max(1, int(max_tokens / TOKENS_PER_WORD))
    return [
        Chunk(block.page_no, " ".join(words[i : i + per_chunk]), [block.bbox])
        for i in range(0, len(words), per_chunk)
    ]


def chunk_page(page: ParsedPage, min_tokens: int, max_tokens: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    texts: list[str] = []
    boxes: list[BBox] = []
    tokens = 0

    def flush() -> None:
        nonlocal texts, boxes, tokens
        if texts:
            chunks.append(Chunk(page.page_no, "\n".join(texts), list(boxes)))
        texts, boxes, tokens = [], [], 0

    for block in page.blocks:
        block_tokens = estimate_tokens(block.text)
        if block_tokens > max_tokens:
            flush()
            chunks.extend(_split_long_block(block, max_tokens))
            continue
        if tokens + block_tokens > max_tokens:
            flush()
        texts.append(block.text)
        boxes.append(block.bbox)
        tokens += block_tokens
        if tokens >= min_tokens:
            flush()
    flush()
    return chunks


def chunk_pages(pages: list[ParsedPage], min_tokens: int, max_tokens: int) -> list[Chunk]:
    out: list[Chunk] = []
    for page in pages:
        out.extend(chunk_page(page, min_tokens, max_tokens))
    return out
