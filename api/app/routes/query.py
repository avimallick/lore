from fastapi import APIRouter, HTTPException

from app.db import get_conn
from app.schemas import QueryRequest, QueryResponse
from app.services.query import QueryService

router = APIRouter(tags=["query"])


@router.post("/query", response_model=QueryResponse)
def query(body: QueryRequest) -> QueryResponse:
    if not body.question.strip():
        raise HTTPException(status_code=400, detail="Question is required")
    service = QueryService()
    with get_conn() as conn:
        result = service.query(conn, body.question.strip())
    return QueryResponse(**result)
