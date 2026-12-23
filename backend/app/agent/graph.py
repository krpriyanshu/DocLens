"""The multi-step agent as a LangGraph graph.

    route ─ single ─> single-shot pipeline B ───────────────> END
      └─ agent ─> act ─ tool calls ─> tools ─> act
                   └─ final answer ─> verify ─ ok ──────────> END
                                         └─ failed once ─> act (one retry) ─> verify ─> END

The model only chooses tools and words the answer. All arithmetic runs in `compute`, and the
rule-based verifier checks every number before the answer is returned.
"""

from __future__ import annotations

import re
import time
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlmodel import Session

from app.agent.prompts import AGENT_SYSTEM, AgentStep, FinalAnswer, build_agent_prompt
from app.agent.router import route
from app.agent.tools import Toolbox
from app.answer.evidence import build_citations, log_query
from app.answer.numbers import extract_numbers, rounds_to
from app.answer.pipelines import NOT_FOUND_TEXT, run_single_shot, total_usage
from app.answer.schema import Computation, QueryResponse, TraceStep, Usage
from app.config import Settings
from app.llm.client import LLMClient, LLMResponse, RejectedReplyError
from app.verify.verifier import verify_answer

STEP_LIMIT_WARNING = "The agent reached its step limit without an answer."


class AgentState(TypedDict, total=False):
    notes: list[str]
    steps: int
    limit: int
    pending: AgentStep | None
    final: FinalAnswer | None
    problems: list[str]
    retried: bool
    out: QueryResponse  # set by the single-shot route


class _Run:
    """The graph's nodes for one question. Holds what is not state: session, client, toolbox, trace."""

    def __init__(self, session: Session, settings: Settings, llm: LLMClient, document_id: str,
                 question: str, offline: bool) -> None:  # fmt: skip
        self.session, self.settings, self.llm = session, settings, llm
        self.document_id, self.question, self.offline = document_id, question, offline
        self.box = Toolbox(session, settings, document_id)
        self.trace: list[TraceStep] = []
        self.responses: list[LLMResponse] = []

    def _tool(self, name: str, text: str, run: Any) -> str:
        t0 = time.perf_counter()
        note = run()
        ms = int((time.perf_counter() - t0) * 1000)
        self.trace.append(TraceStep(step=name, input=text, ms=ms, detail={"result": note}))
        return note

    # ---- nodes ----
    def route(self, state: AgentState) -> AgentState:
        self.trace.append(TraceStep(step="route", input=self.question, detail={"to": route(self.question)}))
        return {}

    def single(self, state: AgentState) -> AgentState:
        out = run_single_shot(
            self.session, self.settings, self.llm, self.document_id, self.question, "B",
            offline=self.offline, log=False, strict_retry=self.offline,
        )  # fmt: skip
        out.trace = self.trace + out.trace
        return {"out": out}

    def start(self, state: AgentState) -> AgentState:
        """The first search is always the question itself, so it costs no LLM call."""
        self._tool(
            "search_document", self.question, lambda: self.box.search(self.question, self.settings.final_k)
        )
        limit = self.settings.agent_max_steps
        return {"notes": [], "steps": 0, "limit": limit, "retried": False, "problems": [], "final": None}

    def act(self, state: AgentState) -> AgentState:
        notes, steps = state["notes"], state["steps"] + 1
        prompt = build_agent_prompt(
            self.question, self.box.view(), notes, self.box.results, left=state["limit"] - steps + 1
        )
        try:
            response = self.llm.answer(AGENT_SYSTEM, prompt, offline=self.offline, remember_rejection=True)
        except RejectedReplyError as exc:
            self.trace.append(TraceStep(step="agent", detail={"invalid": str(exc)}))
            note = "Your reply was empty. Write the JSON object as the reply itself, not in your reasoning."
            return {"notes": notes + [note], "steps": steps, "pending": None, "final": None}
        self.responses.append(response)
        detail: dict[str, Any] = {"model": response.model, "cached": response.cached}
        pending, final = None, None
        try:
            step = AgentStep.model_validate_json(response.text)
            detail["plan"] = step.plan
            if step.final is not None and not step.actions:
                final = step.final
            elif step.actions and step.final is None:
                pending = step
            else:
                notes = notes + ["Your reply must hold either actions or a final answer, not both."]
        except ValidationError as exc:
            # Valid JSON in the wrong shape is reported back, never repaired; it costs a step.
            where = ".".join(str(p) for p in exc.errors()[0]["loc"])
            detail["invalid"] = f"{where}: {exc.errors()[0]['msg']}"
            notes = notes + [f"Your reply did not match the format ({detail['invalid']})."]
        self.trace.append(TraceStep(step="agent", ms=response.latency_ms, detail=detail))
        return {"notes": notes, "steps": steps, "pending": pending, "final": final}

    def tools(self, state: AgentState) -> AgentState:
        notes = list(state["notes"])
        for call in state["pending"].actions:  # type: ignore[union-attr]
            text = call.model_dump_json(exclude={"action"})
            notes.append(self._tool(call.action, text, lambda c=call: self.box.run(c)))
        return {"notes": notes, "pending": None}

    def verify(self, state: AgentState) -> AgentState:
        final = state["final"]
        assert final is not None
        problems = verify_answer(
            final.answer, final.not_found, self._cited(final), self.box.texts, self._computed()
        )
        self.trace.append(TraceStep(step="verify", detail={"problems": problems}))
        if problems and not state["retried"]:
            note = "Your final answer failed these checks: " + " ".join(problems)
            # Two more replies: one tool step (e.g. the compute it skipped) and the answer.
            return {
                "problems": problems, "retried": True, "final": None,
                "limit": state["steps"] + 2, "notes": state["notes"] + [note],
            }  # fmt: skip
        return {"problems": problems}

    # ---- edges ----
    def after_route(self, state: AgentState) -> Literal["single", "start"]:
        return "single" if self.trace[-1].detail["to"] == "single" else "start"

    def after_act(self, state: AgentState) -> str:
        if state["final"] is not None:
            return "verify"
        if state["steps"] >= state["limit"]:
            return END
        return "tools" if state["pending"] is not None else "act"

    def after_verify(self, state: AgentState) -> str:
        return "act" if state["final"] is None else END

    # ---- result ----
    def _computed(self) -> list[float]:
        return [c.result for c in self.box.results]

    def _cited(self, final: FinalAnswer) -> list[int]:
        """Citations listed or written in the text, plus the sources of computed numbers it states."""
        cited = list(final.citations) + [int(n) for n in re.findall(r"\[(\d+)\]", final.answer)]
        shown = [n.raw for n in extract_numbers(final.answer)]
        for c in self.box.results:
            if any(rounds_to(raw, c.result) for raw in shown):
                cited += c.evidence
        return list(dict.fromkeys(cited))

    def result(self, state: AgentState, started: float) -> QueryResponse:
        if "out" in state:
            return state["out"]
        final, problems = state.get("final"), state.get("problems", [])
        if final is None:  # out of steps, or the retry gave no answer
            final = FinalAnswer(answer=NOT_FOUND_TEXT, citations=[], not_found=True)
            problems = [STEP_LIMIT_WARNING]
        elif final.not_found:
            problems = []  # the fixed text below replaces whatever the model wrote
        return QueryResponse(
            answer=NOT_FOUND_TEXT if final.not_found else final.answer,
            not_found=final.not_found,
            citations=[]
            if final.not_found
            else build_citations(self.session, self.document_id, self._cited(final), self.box.blocks),
            computations=[
                Computation(expr=c.expr, result=c.result, evidence=c.evidence) for c in self.box.results
            ],
            verified=not problems,
            warnings=problems,
            trace=self.trace,
            usage=total_usage(self.responses, started) if self.responses else Usage(latency_ms=0),
            retrieved_ids=[b.id for b in self.box.blocks.values()],
        )


def _build(run: _Run) -> Any:
    graph = StateGraph(AgentState)
    for name in ("route", "single", "start", "act", "tools", "verify"):
        graph.add_node(name, getattr(run, name))
    graph.add_edge(START, "route")
    graph.add_conditional_edges("route", run.after_route, ["single", "start"])
    graph.add_edge("single", END)
    graph.add_edge("start", "act")
    graph.add_conditional_edges("act", run.after_act, ["tools", "act", "verify", END])
    graph.add_edge("tools", "act")
    graph.add_conditional_edges("verify", run.after_verify, ["act", END])
    return graph.compile()


def run_agent(
    session: Session, settings: Settings, llm: LLMClient, document_id: str, question: str,
    offline: bool = False, log: bool = True,
) -> QueryResponse:  # fmt: skip
    started = time.perf_counter()
    run = _Run(session, settings, llm, document_id, question, offline)
    # Each step passes at most two nodes; the limit is a backstop behind agent_max_steps.
    state = _build(run).invoke({}, {"recursion_limit": 4 * settings.agent_max_steps + 10})
    out = run.result(state, started)
    if log:
        log_query(session, document_id, question, "agent", out)
    return out
