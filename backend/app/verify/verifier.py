"""Rule-based answer checks. No LLM: the same answer and evidence always give the same verdict.

- every cited evidence number exists, and an answer has at least one citation;
- every number in the answer appears in the cited evidence or is a compute result;
- a not-found answer states no figures.
"""

from __future__ import annotations

from app.answer.numbers import extract_numbers, unsupported_numbers


def verify_answer(
    answer: str,
    not_found: bool,
    cited: list[int],
    evidence: dict[int, str],
    computed: list[float] | None = None,
) -> list[str]:
    """Problems found, as messages for the user (and for the one retry). Empty means verified."""
    if not_found:
        invented = [n.raw for n in extract_numbers(answer)]
        return [f"A not-found answer states figures: {', '.join(invented)}."] if invented else []
    problems = [
        f"The answer cites evidence [{n}], which does not exist."
        for n in dict.fromkeys(cited)
        if n not in evidence
    ]
    valid = [n for n in dict.fromkeys(cited) if n in evidence]
    if not valid:
        problems.append("The answer has no valid citations.")
    missing = unsupported_numbers(answer, [evidence[n] for n in valid], computed)
    if missing:
        problems.append(
            f"Not found in the cited evidence or calculations: {', '.join(dict.fromkeys(missing))}."
        )
    return problems


def retry_note(problems: list[str]) -> str:
    """Appended to the prompt for the single retry."""
    return (
        "\n\nYour previous answer failed these checks:\n- "
        + "\n- ".join(problems)
        + "\nAnswer again. Use only numbers printed in the evidence you cite, cite every source you use, "
        "and set not_found to true if the evidence does not contain the answer."
    )
