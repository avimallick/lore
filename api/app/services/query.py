from __future__ import annotations

import json

import anthropic
from psycopg import Connection

from app.config import Settings, get_settings
from app.services.embedding import cosine_similarity, embed_text

SYNTHESIS_SYSTEM_PROMPT = """You are Lore, a precedent engine for company operations.

Rules:
- Answer ONLY from the provided precedents. If they do not actually address the question, say "I don't see a settled precedent for this" and stop.
- Never invent policy. Use hedged framing: "In similar past cases, the team appears to have..."
- CAVEATED-tier precedents are workarounds. Preserve their caveat: the team's standing answer does not fully resolve the original ask.
- Never present DISPUTED, NOISE, REVERSED_OR_SUPERSEDED, or ONE_OFF material as precedent.
- End with a "Receipts:" section listing each supporting case title, URL, label, confidence, and all five signal scores (resolution, authority, consensus, repetition, durability) as separate numbers.
- If a precedent has partial_visibility=true, note that next to its receipt.
"""


def parse_vector(value: object) -> list[float]:
    if isinstance(value, list):
        return [float(x) for x in value]
    if isinstance(value, str):
        return [float(x) for x in json.loads(value)]
    raise TypeError(f"Unexpected embedding type: {type(value)}")


class QueryService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=self.settings.anthropic_api_key,
            base_url=self.settings.anthropic_base_url,
        )

    def query(self, conn: Connection, question: str) -> dict:
        question_vec = embed_text(question)
        rows = conn.execute(
            """
            SELECT
              p.id,
              p.summary,
              p.surface_tier,
              p.embedding::text AS embedding,
              c.title,
              c.url,
              c.partial_visibility,
              e.primary_label,
              e.confidence,
              e.resolution,
              e.authority,
              e.consensus,
              e.repetition,
              e.durability
            FROM precedents p
            JOIN cases c ON c.id = p.case_id
            JOIN extractions e ON e.id = p.extraction_id
            """
        ).fetchall()

        scored: list[tuple[float, dict]] = []
        for row in rows:
            vec = parse_vector(row["embedding"])
            score = cosine_similarity(question_vec, vec)
            if score >= self.settings.similarity_floor:
                scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        top = [row for _, row in scored[:5]]

        if not top:
            answer = (
                "No precedent found. None of the indexed cases are similar enough to "
                "answer this question with confidence."
            )
            conn.execute(
                "INSERT INTO queries (question, answer, precedent_ids) VALUES (%s, %s, %s)",
                (question, answer, []),
            )
            return {"answer": answer, "found_precedent": False, "receipts": []}

        receipts = [self._to_receipt(row) for row in top]
        answer = self._synthesize(question, top, receipts)
        precedent_ids = [row["id"] for row in top]
        conn.execute(
            "INSERT INTO queries (question, answer, precedent_ids) VALUES (%s, %s, %s)",
            (question, answer, precedent_ids),
        )
        return {"answer": answer, "found_precedent": True, "receipts": receipts}

    def _to_receipt(self, row: dict) -> dict:
        return {
            "case_title": row["title"],
            "url": row["url"],
            "label": row["primary_label"],
            "surface_tier": row["surface_tier"],
            "confidence": row["confidence"],
            "signals": {
                "resolution": row["resolution"],
                "authority": row["authority"],
                "consensus": row["consensus"],
                "repetition": row["repetition"],
                "durability": row["durability"],
            },
            "partial_visibility": row["partial_visibility"],
        }

    def _synthesize(self, question: str, precedents: list[dict], receipts: list[dict]) -> str:
        blocks = []
        for idx, row in enumerate(precedents, start=1):
            blocks.append(
                f"Precedent {idx}:\n"
                f"Title: {row['title']}\n"
                f"URL: {row['url']}\n"
                f"Label: {row['primary_label']}\n"
                f"Surface tier: {row['surface_tier']}\n"
                f"Confidence: {row['confidence']}\n"
                f"Summary: {row['summary']}\n"
                f"Signals: resolution={row['resolution']}, authority={row['authority']}, "
                f"consensus={row['consensus']}, repetition={row['repetition']}, "
                f"durability={row['durability']}\n"
                f"Partial visibility: {row['partial_visibility']}"
            )
        user_content = (
            f"Question: {question}\n\n"
            "Use only these precedents:\n\n"
            + "\n\n".join(blocks)
            + "\n\nWrite the answer and end with a Receipts section."
        )
        client = self._client()
        message = client.messages.create(
            model=self.settings.anthropic_model,
            max_tokens=2048,
            system=SYNTHESIS_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        return message.content[0].text
