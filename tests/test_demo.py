import json
from pathlib import Path

from scripts.build_demo import snapshot


def test_demo_uses_only_reproducible_synthetic_records():
    demo = snapshot()
    assert demo == json.loads(Path("frontend/src/demo.json").read_text())
    assert demo["summary"]["total_records"] == 60
    assert demo["summary"]["invalid_records"] == 10
    assert {row["format"] for row in demo["records"]} == {"FHIR", "CSV"}
    assert demo["audit"][0]["skipped_duplicates"] == 58
