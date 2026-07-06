from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.db import get_conn
from app.schemas import CaseDetail, CaseSummary
from app.services.cases import get_case, list_cases

router = APIRouter(tags=["cases"])


@router.get("/cases", response_model=list[CaseSummary])
def cases_list() -> list[CaseSummary]:
    with get_conn() as conn:
        return list_cases(conn)


@router.get("/cases/{case_id}", response_model=CaseDetail)
def cases_detail(case_id: UUID) -> CaseDetail:
    with get_conn() as conn:
        case = get_case(conn, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case
