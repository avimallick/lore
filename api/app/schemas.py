from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    repo: str
    discussion_numbers: list[int]


class IngestResult(BaseModel):
    source_ref: str
    case_id: UUID
    fetched_comment_count: int
    total_comment_count: int | None
    partial_visibility: bool


class IngestResponse(BaseModel):
    results: list[IngestResult]


class ExtractRequest(BaseModel):
    case_id: UUID


class ExtractResponse(BaseModel):
    extraction_id: UUID
    case_id: UUID
    primary_label: str
    confidence: str
    indexed: bool


class ExtractAllResponse(BaseModel):
    processed: int
    results: list[ExtractResponse]


class SignalScores(BaseModel):
    resolution: int
    authority: int
    consensus: int
    repetition: int
    durability: int


class Receipt(BaseModel):
    case_title: str
    url: str
    label: str
    surface_tier: str
    confidence: str
    signals: SignalScores
    partial_visibility: bool


class QueryRequest(BaseModel):
    question: str


class QueryResponse(BaseModel):
    answer: str
    found_precedent: bool
    receipts: list[Receipt] = Field(default_factory=list)


class CaseEventOut(BaseModel):
    id: UUID
    author: str | None
    author_association: str | None
    body: str
    posted_at: datetime | None
    reactions: dict[str, Any] | None
    permalink: str | None
    ordinal: int


class ExtractionOut(BaseModel):
    id: UUID
    resolution: int
    authority: int
    consensus: int
    repetition: int
    durability: int
    primary_label: str
    prior_label: str | None
    had_disputed_phase: bool
    confidence: str
    confidence_reason: str
    rationale: str
    surfaceable_summary: str
    partial_visibility: bool
    model: str
    prompt_version: str
    created_at: datetime
    surfaceable: bool


class CaseSummary(BaseModel):
    id: UUID
    source_ref: str
    url: str
    title: str
    opened_at: datetime | None
    platform_status: str | None
    total_comment_count: int | None
    fetched_comment_count: int | None
    partial_visibility: bool
    ingested_at: datetime
    latest_extraction: ExtractionOut | None = None


class CaseDetail(CaseSummary):
    events: list[CaseEventOut]
