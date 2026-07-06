from fastapi import APIRouter, HTTPException

from app.db import get_conn
from app.schemas import IngestRequest, IngestResponse, IngestResult
from app.services.github import GitHubIngestionService

router = APIRouter(tags=["ingest"])


@router.post("/ingest", response_model=IngestResponse)
async def ingest(body: IngestRequest) -> IngestResponse:
    service = GitHubIngestionService()
    try:
        with get_conn() as conn:
            results = await service.ingest_discussions(
                conn, body.repo, body.discussion_numbers
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IngestResponse(results=[IngestResult(**r) for r in results])
