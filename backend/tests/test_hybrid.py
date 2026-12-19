import pytest

from app.retrieval.bm25 import Bm25Index, tokenize
from app.retrieval.hybrid import rrf


def test_rrf_merges_two_lists() -> None:
    # Hand computation with k=60:
    #   a: 1/61 + 1/62 = 0.032523   c: 1/63 + 1/61 = 0.032266
    #   b: 1/62        = 0.016129   d: 1/63        = 0.015873
    fused = rrf([["a", "b", "c"], ["c", "a", "d"]], k=60)
    assert [doc for doc, _ in fused] == ["a", "c", "b", "d"]
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)
    assert fused[3][1] == pytest.approx(1 / 63)


def test_rrf_ties_keep_first_appearance_order() -> None:
    fused = rrf([["x"], ["y"]], k=60)
    assert [doc for doc, _ in fused] == ["x", "y"]


def test_rrf_handles_empty_lists() -> None:
    assert rrf([[], []]) == []
    assert [d for d, _ in rrf([["a"], []])] == ["a"]


def test_tokenize_keeps_financial_terms() -> None:
    assert tokenize("EBITDA rose in FY24 to 1,234.5 crore") == [
        "ebitda",
        "rose",
        "in",
        "fy24",
        "to",
        "1,234.5",
        "crore",
    ]


def test_bm25_finds_exact_term() -> None:
    index = Bm25Index(
        ["b1", "b2", "b3"],
        ["revenue grew in the consumer segment", "EBITDA margin was stable", "the board met twice"],
    )
    assert index.search("What was EBITDA?", k=5)[0] == "b2"
    assert index.search("zzz unknown", k=5) == []
