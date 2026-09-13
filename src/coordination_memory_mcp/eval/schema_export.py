"""Deterministic JSON Schema export for stable evaluation records."""

from __future__ import annotations

import json
from pathlib import Path

from coordination_memory_mcp.eval.models import (
    BaselineRecord,
    CoordinationMetrics,
    ExperimentManifest,
    TrialResult,
)

SCHEMA_MODELS = {
    "baseline-record-v1.json": BaselineRecord,
    "coordination-metrics-v1.json": CoordinationMetrics,
    "experiment-manifest-v1.json": ExperimentManifest,
    "trial-result-v1.json": TrialResult,
}


def export_schemas(output_dir: str | Path) -> list[Path]:
    """Write the approved model schemas in a stable order and format."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for filename, model_type in sorted(SCHEMA_MODELS.items()):
        path = target / filename
        rendered = (
            json.dumps(
                model_type.model_json_schema(),  # type: ignore[attr-defined]
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n"
        )
        path.write_text(rendered, encoding="utf-8")
        written.append(path)
    return written
