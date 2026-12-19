from app.ingest.chunk import chunk_pages, estimate_tokens
from app.ingest.parse import ParsedPage, TextBlock


def _block(page: int, i: int, words: int) -> TextBlock:
    text = " ".join(f"w{page}x{i}x{j}" for j in range(words))
    return TextBlock(page_no=page, bbox=(10.0, 10.0 * i, 200.0, 10.0 * i + 8), text=text)


def _page(page_no: int, word_counts: list[int]) -> ParsedPage:
    return ParsedPage(
        page_no=page_no,
        width=595,
        height=842,
        blocks=[_block(page_no, i, n) for i, n in enumerate(word_counts)],
    )


def test_chunks_never_cross_pages_and_keep_source_boxes() -> None:
    pages = [_page(1, [50, 50, 50]), _page(2, [50, 50])]
    chunks = chunk_pages(pages, min_tokens=250, max_tokens=400)

    for chunk in chunks:
        # every word in a chunk carries its page number in its name
        assert all(word.startswith(f"w{chunk.page_no}x") for word in chunk.text.split())

    # page 1: 3 blocks x 65 tokens < 250 → one chunk with all three boxes
    page1 = [c for c in chunks if c.page_no == 1]
    assert len(page1) == 1
    assert page1[0].bboxes == [b.bbox for b in pages[0].blocks]
    page2 = [c for c in chunks if c.page_no == 2]
    assert len(page2) == 1 and len(page2[0].bboxes) == 2


def test_chunk_closes_when_min_reached_and_respects_max() -> None:
    # 100 words ≈ 130 tokens; two blocks reach 260 ≥ 250 → close the chunk
    pages = [_page(1, [100, 100, 100, 100])]
    chunks = chunk_pages(pages, min_tokens=250, max_tokens=400)
    assert len(chunks) == 2
    assert all(len(c.bboxes) == 2 for c in chunks)
    assert all(c.tokens <= 400 for c in chunks)


def test_oversized_block_is_split_with_same_box() -> None:
    pages = [_page(1, [700])]  # ≈ 910 tokens
    chunks = chunk_pages(pages, min_tokens=250, max_tokens=400)
    assert len(chunks) == 3
    assert all(c.bboxes == [pages[0].blocks[0].bbox] for c in chunks)
    assert sum(len(c.text.split()) for c in chunks) == 700


def test_estimate_tokens() -> None:
    assert estimate_tokens("one two three four five six seven eight nine ten") == 13
