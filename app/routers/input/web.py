from fastapi import APIRouter

from app.models.schemas import AnalyzeRequest, AnalyzeResult, WebAnalyzeRequest
from app.services.analyze_flow import analyze_payload

router = APIRouter(prefix="/web", tags=["input-web"])


@router.post("/analyze", response_model=AnalyzeResult)
def web_analyze(payload: WebAnalyzeRequest) -> AnalyzeResult:
    analyze_request = AnalyzeRequest(text=payload.text, url=payload.url)
    return analyze_payload(analyze_request)
