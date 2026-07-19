from __future__ import annotations

import json
from pathlib import Path

from coordination_memory_mcp.eval.schema_export import export_schemas


def test_export_schemas_is_deterministic(tmp_path: Path) -> None:
    first = export_schemas(tmp_path / "first")
    second = export_schemas(tmp_path / "second")
    assert [path.name for path in first] == [
        "baseline-record-v1.json",
        "coordination-metrics-v1.json",
        "experiment-manifest-v1.json",
        "trial-result-v1.json",
    ]
    assert [path.read_bytes() for path in first] == [path.read_bytes() for path in second]
    for path in first:
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["additionalProperties"] is False


def test_checked_in_schemas_match_generated_files(tmp_path: Path) -> None:
    generated = export_schemas(tmp_path)
    checked_in = Path("evals/schemas")
    for generated_path in generated:
        assert generated_path.read_bytes() == (checked_in / generated_path.name).read_bytes()
