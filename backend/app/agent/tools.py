"""The agent's tools and its working memory: search_document, get_evidence, compute."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlmodel import Session

from app.agent.compute import ComputeError, ComputeResult, run_compute
from app.agent.prompts import ComputeCall, EvidenceCall, SearchCall
from app.answer.evidence import load_blocks
from app.config import Settings
from app.db import EvidenceBlock
from app.llm.prompts import EvidenceItem
from app.retrieval.hybrid import retrieve

SEARCH_TYPES = ["text", "table", "chart"]
SHORT_CHARS = 160


@dataclass
class Toolbox:
    session: Session
    settings: Settings
    document_id: str
    blocks: dict[int, EvidenceBlock] = field(default_factory=dict)  # evidence number -> block
    results: list[ComputeResult] = field(default_factory=list)
    _priority: list[int] = field(default_factory=list)  # shown in full first

    @property
    def texts(self) -> dict[int, str]:
        return {n: b.text for n, b in self.blocks.items()}

    def run(self, call: SearchCall | EvidenceCall | ComputeCall) -> str:
        """Run one call and return a note for the model. Bad calls return the reason, never raise."""
        if isinstance(call, SearchCall):
            return self.search(call.query, self.settings.agent_search_k)
        if isinstance(call, EvidenceCall):
            return self.get_evidence(call.evidence)
        return self.compute(call)

    def search(self, query: str, keep: int) -> str:
        """Add the best `keep` blocks that are not in memory yet."""
        found = retrieve(
            self.session, self.settings, self.document_id, query, SEARCH_TYPES,
            final_k=keep + len(self.blocks),
        ).ids  # fmt: skip
        known = {b.id: n for n, b in self.blocks.items()}
        new = [i for i in found if i not in known][:keep]
        added = []
        for block in load_blocks(self.session, new):
            n = len(self.blocks) + 1
            self.blocks[n] = block
            added.append(n)
        self._show_first(added)
        if not added:
            return f'search_document "{query}": nothing new'
        return f'search_document "{query}": added evidence {added}'

    def get_evidence(self, numbers: list[int]) -> str:
        known = [n for n in dict.fromkeys(numbers) if n in self.blocks]
        self._show_first(known)
        return f"get_evidence: {known} shown in full" if known else f"get_evidence: {numbers} do not exist"

    def compute(self, call: ComputeCall) -> str:
        try:
            result = run_compute(call.expr, call.inputs, self.texts, self.results)
        except ComputeError as exc:
            return f'compute "{call.expr}" failed: {exc}'
        self.results.append(result)
        return f'compute "{call.expr}" gave {result.id}'

    def _show_first(self, numbers: list[int]) -> None:
        self._priority = numbers + [n for n in self._priority if n not in numbers]

    def view(self) -> list[EvidenceItem]:
        """All evidence in number order; what does not fit the budget is shortened."""
        budget = self.settings.agent_evidence_chars
        full: set[int] = set()
        for n in self._priority:
            size = len(self.blocks[n].text)
            if size <= budget or not full:
                full.add(n)
                budget -= size
        items = []
        for n, b in self.blocks.items():
            text = b.text
            if n not in full and len(text) > SHORT_CHARS:
                text = text[:SHORT_CHARS] + f" ... [shortened; get_evidence {n} shows the rest]"
            items.append(EvidenceItem(n, b.page_no, b.type, text))
        return items
