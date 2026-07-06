import json

import pytest

from app.services.extraction import (
    parse_extraction_json,
    surface_tier_for_label,
    validate_extraction,
)


def test_surface_tier_rules():
    assert surface_tier_for_label("SETTLED_PRECEDENT") == "CONFIDENT"
    assert surface_tier_for_label("WORKAROUND_AS_POLICY") == "CAVEATED"
    assert surface_tier_for_label("DISPUTED") is None
    assert surface_tier_for_label("NOISE") is None
    assert surface_tier_for_label("REVERSED_OR_SUPERSEDED") is None
    assert surface_tier_for_label("ONE_OFF") is None


def test_parse_extraction_json_strips_fences():
    payload = {
        "resolution": 2,
        "authority": 2,
        "consensus": 1,
        "repetition": 0,
        "durability": 2,
        "primary_label": "SETTLED_PRECEDENT",
        "prior_label": None,
        "had_disputed_phase": False,
        "confidence": "HIGH",
        "confidence_reason": "Clear maintainer confirmation.",
        "rationale": "Maintainer confirmed the approach.",
        "surfaceable_summary": "In similar past cases, this team appears to have handled it by X.",
    }
    fenced = "```json\n" + json.dumps(payload) + "\n```"
    parsed = parse_extraction_json(fenced)
    validate_extraction(parsed)
    assert parsed["primary_label"] == "SETTLED_PRECEDENT"


def test_platform_status_not_used_in_extraction_module():
    import app.services.extraction as extraction_module

    source = open(extraction_module.__file__).read()
    assert "platform_status" not in source
