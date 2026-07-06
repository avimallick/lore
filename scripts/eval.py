#!/usr/bin/env python3
"""Evaluate Lore extractions against human ground-truth labels."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.db import get_conn  # noqa: E402
from app.services.extraction import ExtractionService  # noqa: E402

SIGNALS = ["resolution", "authority", "consensus", "repetition", "durability"]


def load_ground_truth(path: Path) -> list[dict]:
    return json.loads(path.read_text())


def fetch_case_id(conn, source_ref: str):
    row = conn.execute(
        "SELECT id FROM cases WHERE source_ref = %s",
        (source_ref,),
    ).fetchone()
    if not row:
        raise ValueError(f"Case not found for source_ref={source_ref}")
    return row["id"]


def latest_extraction(conn, case_id):
    return conn.execute(
        """
        SELECT primary_label, confidence, resolution, authority, consensus, repetition, durability
        FROM extractions
        WHERE case_id = %s
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (case_id,),
    ).fetchone()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Lore extraction evaluation")
    parser.add_argument("ground_truth", type=Path, help="JSON file of expected labels/signals")
    parser.add_argument(
        "--re-extract",
        action="store_true",
        help="Run a fresh extraction for each case before scoring",
    )
    args = parser.parse_args()

    records = load_ground_truth(args.ground_truth)
    service = ExtractionService()

    discrimination_failures = []
    label_matches = 0
    signal_matches = {signal: 0 for signal in SIGNALS}

    with get_conn() as conn:
        for record in records:
            case_id = fetch_case_id(conn, record["source_ref"])
            if args.re_extract:
                service.extract_case(conn, case_id)
            extraction = latest_extraction(conn, case_id)
            if not extraction:
                print(f"Missing extraction for {record['source_ref']}", file=sys.stderr)
                continue

            expected_label = record["expected_label"]
            actual_label = extraction["primary_label"]
            if actual_label == expected_label:
                label_matches += 1

            for signal in SIGNALS:
                if extraction[signal] == record["expected_signals"][signal]:
                    signal_matches[signal] += 1

            if (
                expected_label != "SETTLED_PRECEDENT"
                and actual_label == "SETTLED_PRECEDENT"
                and extraction["confidence"] == "HIGH"
            ):
                discrimination_failures.append(
                    {
                        "source_ref": record["source_ref"],
                        "expected_label": expected_label,
                        "actual_label": actual_label,
                        "confidence": extraction["confidence"],
                    }
                )

    total = len(records)
    if total == 0:
        print("No records in ground truth file.")
        return 0
    print("=" * 60)
    print(f"DISCRIMINATION FAILURES: {len(discrimination_failures)}")
    for failure in discrimination_failures:
        print(
            f"  - {failure['source_ref']}: expected {failure['expected_label']}, "
            f"got {failure['actual_label']} ({failure['confidence']})"
        )
    print("=" * 60)
    print(f"Exact label match rate: {label_matches}/{total} ({label_matches / total:.1%})")
    for signal in SIGNALS:
        print(
            f"{signal} match rate: {signal_matches[signal]}/{total} "
            f"({signal_matches[signal] / total:.1%})"
        )
    return 1 if discrimination_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
