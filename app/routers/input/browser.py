from fastapi import APIRouter

from app.models.schemas import AnalyzeRequest, AnalyzeResult, BrowserAnalyzeRequest
from app.services.analyze_flow import analyze_payload

router = APIRouter(prefix="/browser", tags=["input-browser"])


@router.post("/analyze", response_model=AnalyzeResult)
def browser_analyze(payload: BrowserAnalyzeRequest) -> AnalyzeResult:
    analyze_request = AnalyzeRequest(text=payload.page_text, url=payload.url)
    return analyze_payload(analyze_request)
