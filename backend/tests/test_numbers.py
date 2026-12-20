from app.answer.numbers import extract_numbers, same_value, unsupported_numbers


def values(text: str) -> list[float]:
    return [n.value for n in extract_numbers(text)]


def test_indian_grouping_decimals_and_currency() -> None:
    assert values("Employees: 3,52,095; revenue ₹1,78,650 crore; EPS ₹63.39") == [352095, 178650, 63.39]
    assert values("Rs. 1,524 crore and $2.5 billion") == [1524, 2.5]


def test_percent_negative_and_brackets() -> None:
    nums = extract_numbers("Margin fell to 21.1% (546) and −3.2% but (546 crore) is positive")
    assert [(n.value, n.percent) for n in nums] == [(21.1, True), (-546, False), (-3.2, True), (546, False)]


def test_skips_citations_years_and_glued_digits() -> None:
    assert values("In fiscal 2026 [1] revenue grew 3.1% [2, 3] in FY26 Q4") == [3.1]
    assert values("Scope3 and ISO 14001") == [14001]
    assert [n.value for n in extract_numbers("in 2026", keep_years=True)] == [2026]


def test_unsupported_numbers() -> None:
    evidence = ["| Retail | 13.5 | 12.9 |", "Total - ₹2,931 crore"]
    assert unsupported_numbers("Retail was 12.90% in 2026 of ₹2,931 crore [1].", evidence) == []
    assert unsupported_numbers("Retail was 14.2% [1].", evidence) == ["14.2"]
    assert unsupported_numbers("The increase was 0.6 points.", evidence, computed=[0.6]) == []
    assert same_value(-546, 546)
