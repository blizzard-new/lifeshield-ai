from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Entity(BaseModel):
    type: str  # PERSON | ORG | COMPANY | URL | EMAIL | PHONE | MONEY | OTHER
    text: str
    normalized: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class SourceEvidence(BaseModel):
    url: str
    title: str
    snippet: str
    domain: str
    published_at: str | None = None
    credibility_score: float = Field(default=0.0, ge=0.0, le=100.0)
    credibility_reasons: list[str] = Field(default_factory=list)


class CompanyRecord(BaseModel):
    name: str
    tax_id: str | None = None
    status: str | None = None
    representative: str | None = None
    address: str | None = None
    source_url: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class TrackerOutput(BaseModel):
    entities: list[Entity] = Field(default_factory=list)
    wiki_matches: list[dict[str, Any]] = Field(default_factory=list)
    wikidata_matches: list[dict[str, Any]] = Field(default_factory=list)
    web_results: list[SourceEvidence] = Field(default_factory=list)
    company_records: list[CompanyRecord] = Field(default_factory=list)
    overall_score: float = Field(default=0.0, ge=0.0, le=100.0)
    reasons: list[str] = Field(default_factory=list)
    decision_log: list[dict[str, Any]] = Field(default_factory=list)
