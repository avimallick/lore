from fastapi import APIRouter, HTTPException

from app.db import get_conn
from app.schemas import ExtractAllResponse, ExtractRequest, ExtractResponse
from app.services.extraction import ExtractionError, ExtractionService

router = APIRouter(tags=["extract"])


@router.post("/extract", response_model=ExtractResponse)
def extract_one(body: ExtractRequest) -> ExtractResponse:
    service = ExtractionService()
    try:
        with get_conn() as conn:
            result = service.extract_case(conn, body.case_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ExtractionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return ExtractResponse(**result)


@router.post("/extract/all", response_model=ExtractAllResponse)
def extract_all() -> ExtractAllResponse:
    service = ExtractionService()
    try:
        with get_conn() as conn:
            results = service.extract_all_unextracted(conn)
    except ExtractionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return ExtractAllResponse(processed=len(results), results=[ExtractResponse(**r) for r in results])
