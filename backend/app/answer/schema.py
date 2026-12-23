"""Request/response models for answering."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PipelineName = Literal["A", "B", "C", "agent"]


class QueryRequest(BaseModel):
    document_id: str
    question: str = Field(min_length=3, max_length=1000)
    pipeline: PipelineName = "A"


class LLMAnswer(BaseModel):
    """What the model must return. Extra or missing keys are errors."""

    model_config = ConfigDict(extra="forbid")

    answer: str
    citations: list[int]
    numbers_used: list[str]
    not_found: bool


class Citation(BaseModel):
    n: int
    evidence_id: str
    page: int
    type: str
    bboxes: list[list[float]]
    page_size: list[float]
    snippet: str


class Computation(BaseModel):
    expr: str
    result: float
    evidence: list[int] = Field(default_factory=list)  # citation numbers of its inputs


class TraceStep(BaseModel):
    step: str
    input: str = ""
    ms: int = 0
    detail: dict = Field(default_factory=dict)


class Usage(BaseModel):
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model: str = ""
    cached: bool = False


class QueryResponse(BaseModel):
    answer: str
    not_found: bool
    citations: list[Citation]
    computations: list[Computation] = Field(default_factory=list)
    verified: bool
    warnings: list[str] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    usage: Usage
    retrieved_ids: list[str] = Field(default_factory=list)
