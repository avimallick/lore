from uuid import UUID

from psycopg import Connection

from app.schemas import CaseDetail, CaseEventOut, CaseSummary, ExtractionOut


def _extraction_out(row: dict) -> ExtractionOut:
    surfaceable = row["primary_label"] in {"SETTLED_PRECEDENT", "WORKAROUND_AS_POLICY"}
    return ExtractionOut(
        id=row["id"],
        resolution=row["resolution"],
        authority=row["authority"],
        consensus=row["consensus"],
        repetition=row["repetition"],
        durability=row["durability"],
        primary_label=row["primary_label"],
        prior_label=row["prior_label"],
        had_disputed_phase=row["had_disputed_phase"],
        confidence=row["confidence"],
        confidence_reason=row["confidence_reason"],
        rationale=row["rationale"],
        surfaceable_summary=row["surfaceable_summary"],
        partial_visibility=row["partial_visibility"],
        model=row["model"],
        prompt_version=row["prompt_version"],
        created_at=row["created_at"],
        surfaceable=surfaceable,
    )


def list_cases(conn: Connection) -> list[CaseSummary]:
    rows = conn.execute(
        """
        SELECT c.*,
               e.id AS ext_id,
               e.resolution, e.authority, e.consensus, e.repetition, e.durability,
               e.primary_label, e.prior_label, e.had_disputed_phase,
               e.confidence, e.confidence_reason, e.rationale, e.surfaceable_summary,
               e.partial_visibility AS ext_partial_visibility,
               e.model, e.prompt_version, e.created_at AS ext_created_at
        FROM cases c
        LEFT JOIN LATERAL (
          SELECT *
          FROM extractions ex
          WHERE ex.case_id = c.id
          ORDER BY ex.created_at DESC
          LIMIT 1
        ) e ON true
        ORDER BY c.ingested_at DESC
        """
    ).fetchall()

    results: list[CaseSummary] = []
    for row in rows:
        latest = None
        if row.get("ext_id"):
            latest = _extraction_out(
                {
                    "id": row["ext_id"],
                    "resolution": row["resolution"],
                    "authority": row["authority"],
                    "consensus": row["consensus"],
                    "repetition": row["repetition"],
                    "durability": row["durability"],
                    "primary_label": row["primary_label"],
                    "prior_label": row["prior_label"],
                    "had_disputed_phase": row["had_disputed_phase"],
                    "confidence": row["confidence"],
                    "confidence_reason": row["confidence_reason"],
                    "rationale": row["rationale"],
                    "surfaceable_summary": row["surfaceable_summary"],
                    "partial_visibility": row["ext_partial_visibility"],
                    "model": row["model"],
                    "prompt_version": row["prompt_version"],
                    "created_at": row["ext_created_at"],
                }
            )
        results.append(
            CaseSummary(
                id=row["id"],
                source_ref=row["source_ref"],
                url=row["url"],
                title=row["title"],
                opened_at=row["opened_at"],
                platform_status=row["platform_status"],
                total_comment_count=row["total_comment_count"],
                fetched_comment_count=row["fetched_comment_count"],
                partial_visibility=row["partial_visibility"],
                ingested_at=row["ingested_at"],
                latest_extraction=latest,
            )
        )
    return results


def get_case(conn: Connection, case_id: UUID) -> CaseDetail | None:
    row = conn.execute("SELECT * FROM cases WHERE id = %s", (case_id,)).fetchone()
    if not row:
        return None

    ext_row = conn.execute(
        """
        SELECT * FROM extractions
        WHERE case_id = %s
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (case_id,),
    ).fetchone()
    latest = _extraction_out(ext_row) if ext_row else None

    events = conn.execute(
        "SELECT * FROM case_events WHERE case_id = %s ORDER BY ordinal",
        (case_id,),
    ).fetchall()

    return CaseDetail(
        id=row["id"],
        source_ref=row["source_ref"],
        url=row["url"],
        title=row["title"],
        opened_at=row["opened_at"],
        platform_status=row["platform_status"],
        total_comment_count=row["total_comment_count"],
        fetched_comment_count=row["fetched_comment_count"],
        partial_visibility=row["partial_visibility"],
        ingested_at=row["ingested_at"],
        latest_extraction=latest,
        events=[CaseEventOut(**event) for event in events],
    )
