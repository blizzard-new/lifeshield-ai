"""FastAPI endpoint for TrackerAgent."""
from __future__ import annotations

from pydantic import BaseModel

from fastapi import APIRouter

from app.agents.tracker.agent import TrackerAgent
from app.agents.tracker.schemas import TrackerOutput

router = APIRouter(tags=["tracker"])


class TrackerRequest(BaseModel):
    text: str
    locale: str = "zh-TW"


@router.post("/api/tracker/run", response_model=TrackerOutput)
def run_tracker(payload: TrackerRequest) -> TrackerOutput:
    """Run entity tracking and evidence gathering for a given text."""
    agent = TrackerAgent()
    return agent.run(payload.text, locale=payload.locale)
