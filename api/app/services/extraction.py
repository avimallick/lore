from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import anthropic
from psycopg import Connection

from app.config import Settings, get_settings
from app.services.embedding import embed_text

PROMPT_VERSION = "v2"
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "extraction_v2.txt"

SURFACEABLE_LABELS = {"SETTLED_PRECEDENT", "WORKAROUND_AS_POLICY"}
VALID_LABELS = SURFACEABLE_LABELS | {
    "DISPUTED",
    "REVERSED_OR_SUPERSEDED",
    "ONE_OFF",
    "NOISE",
}


class ExtractionError(Exception):
    pass


def load_extraction_prompt() -> str:
    return PROMPT_PATH.read_text()


def format_reactions(reactions: dict[str, Any] | None) -> str:
    if not reactions:
        return ""
    parts = []
    emoji_map = {
        "THUMBS_UP": "👍",
        "THUMBS_DOWN": "👎",
        "LAUGH": "😄",
        "HOORAY": "🎉",
        "CONFUSED": "😕",
        "HEART": "❤️",
        "ROCKET": "🚀",
        "EYES": "👀",
    }
    for key, count in reactions.items():
        emoji = emoji_map.get(key, key)
        parts.append(f"{emoji} {count}")
    return " ".join(parts)


def assemble_thread_text(case: dict[str, Any], events: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    if case["partial_visibility"]:
        fetched = case["fetched_comment_count"] or 0
        total = case["total_comment_count"] or 0
        lines.append(
            f"NOTE: You are seeing {fetched} of {total} total comments. "
            "Treat community-sentiment judgments with corresponding caution."
        )

    lines.append(f"Title: {case['title']}")
    for event in events:
        author = event.get("author") or "unknown"
        assoc = event.get("author_association") or "NONE"
        ts = event.get("posted_at") or "unknown time"
        reactions_raw = event.get("reactions")
        if isinstance(reactions_raw, str):
            reactions_raw = json.loads(reactions_raw)
        reaction_str = format_reactions(reactions_raw)
        reaction_line = f"\n[reactions: {reaction_str}]" if reaction_str else ""
        lines.append(
            f"[{event['ordinal']}] {author} ({assoc}) — {ts}:\n"
            f"{event['body']}{reaction_line}"
        )
    return "\n\n".join(lines)


def parse_extraction_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def validate_extraction(data: dict[str, Any]) -> None:
    for signal in ("resolution", "authority", "consensus", "repetition", "durability"):
        value = data[signal]
        if not isinstance(value, int) or value < 0 or value > 2:
            raise ExtractionError(f"Invalid {signal}: {value}")

    if data["primary_label"] not in VALID_LABELS:
        raise ExtractionError(f"Invalid primary_label: {data['primary_label']}")

    prior = data.get("prior_label")
    if prior is not None and prior not in VALID_LABELS:
        raise ExtractionError(f"Invalid prior_label: {prior}")

    if data["confidence"] not in {"HIGH", "MEDIUM", "LOW"}:
        raise ExtractionError(f"Invalid confidence: {data['confidence']}")


def surface_tier_for_label(label: str) -> str | None:
    if label == "SETTLED_PRECEDENT":
        return "CONFIDENT"
    if label == "WORKAROUND_AS_POLICY":
        return "CAVEATED"
    return None


class ExtractionService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.prompt_template = load_extraction_prompt()

    def _client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=self.settings.anthropic_api_key,
            base_url=self.settings.anthropic_base_url,
        )

    def extract_case(self, conn: Connection, case_id: UUID) -> dict[str, Any]:
        case = conn.execute("SELECT * FROM cases WHERE id = %s", (case_id,)).fetchone()
        if not case:
            raise ValueError(f"Case {case_id} not found")

        events = conn.execute(
            "SELECT * FROM case_events WHERE case_id = %s ORDER BY ordinal",
            (case_id,),
        ).fetchall()
        thread_text = assemble_thread_text(case, events)
        prompt = self.prompt_template.replace("[THREAD TEXT GOES HERE]", thread_text)

        data = self._call_and_parse(prompt)
        validate_extraction(data)

        if case["partial_visibility"] and data["confidence"] == "HIGH":
            consensus_dependent = data["consensus"] >= 1 or "consensus" in data["rationale"].lower()
            if consensus_dependent:
                data["confidence"] = "MEDIUM"
                data["confidence_reason"] = (
                    "Confidence capped to MEDIUM because the thread view is partial and "
                    "the judgment depends on community sentiment. "
                    + data["confidence_reason"]
                )

        with conn.transaction():
            row = conn.execute(
                """
                INSERT INTO extractions (
                  case_id, resolution, authority, consensus, repetition, durability,
                  primary_label, prior_label, had_disputed_phase, confidence,
                  confidence_reason, rationale, surfaceable_summary, partial_visibility,
                  model, prompt_version
                ) VALUES (
                  %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    case_id,
                    data["resolution"],
                    data["authority"],
                    data["consensus"],
                    data["repetition"],
                    data["durability"],
                    data["primary_label"],
                    data.get("prior_label"),
                    bool(data.get("had_disputed_phase", False)),
                    data["confidence"],
                    data["confidence_reason"],
                    data["rationale"],
                    data["surfaceable_summary"],
                    case["partial_visibility"],
                    self.settings.anthropic_model,
                    PROMPT_VERSION,
                ),
            ).fetchone()
            extraction_id = row["id"]
            indexed = self._maybe_index_precedent(conn, case, extraction_id, data)

        return {
            "extraction_id": extraction_id,
            "case_id": case_id,
            "primary_label": data["primary_label"],
            "confidence": data["confidence"],
            "indexed": indexed,
        }

    def _call_and_parse(self, prompt: str) -> dict[str, Any]:
        client = self._client()
        for attempt in range(2):
            message = client.messages.create(
                model=self.settings.anthropic_model,
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt if attempt == 0 else prompt + "\n\nReturn only valid JSON."}],
            )
            text = message.content[0].text
            try:
                data = parse_extraction_json(text)
                validate_extraction(data)
                return data
            except (json.JSONDecodeError, ExtractionError):
                if attempt == 1:
                    raise ExtractionError("Failed to parse extraction JSON after retry")
        raise ExtractionError("Unexpected extraction failure")

    def _maybe_index_precedent(
        self,
        conn: Connection,
        case: dict[str, Any],
        extraction_id: UUID,
        data: dict[str, Any],
    ) -> bool:
        tier = surface_tier_for_label(data["primary_label"])
        if tier is None:
            return False

        embed_input = f"{case['title']}\n{data['surfaceable_summary']}"
        vector = embed_text(embed_input)
        vector_literal = "[" + ",".join(str(v) for v in vector) + "]"

        conn.execute(
            """
            INSERT INTO precedents (case_id, extraction_id, summary, surface_tier, embedding)
            VALUES (%s, %s, %s, %s, %s::vector)
            """,
            (case["id"], extraction_id, data["surfaceable_summary"], tier, vector_literal),
        )
        return True

    def extract_all_unextracted(self, conn: Connection) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT c.id
            FROM cases c
            LEFT JOIN LATERAL (
              SELECT 1 AS has_extraction
              FROM extractions e
              WHERE e.case_id = c.id
              LIMIT 1
            ) latest ON true
            WHERE latest.has_extraction IS NULL
            ORDER BY c.ingested_at
            """
        ).fetchall()
        results = []
        for row in rows:
            results.append(self.extract_case(conn, row["id"]))
        return results
