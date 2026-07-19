"""Deterministic serialization and identifiers for evaluation manifests."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from coordination_memory_mcp.eval.models import ExperimentManifest

SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def canonical_json_bytes(model: BaseModel) -> bytes:
    """Render a model as deterministic UTF-8 JSON suitable for hashing."""
    data = model.model_dump(mode="json", by_alias=True, exclude_none=False)
    rendered = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return rendered.encode("utf-8")


def content_sha256(model: BaseModel) -> str:
    """Return the SHA-256 digest of a model's canonical JSON representation."""
    return hashlib.sha256(canonical_json_bytes(model)).hexdigest()


def experiment_id(manifest: ExperimentManifest) -> str:
    """Return the stable identifier for an experiment manifest."""
    return content_sha256(manifest)


def _required(name: str, value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{name} must not be blank")
    return stripped


def trial_id(
    *,
    experiment_id: str,
    benchmark: str,
    task_id: str,
    agent: str,
    profile: str,
    trial_index: int,
) -> str:
    """Return a domain-separated identifier for one experiment trial."""
    if not SHA256_PATTERN.fullmatch(experiment_id):
        raise ValueError("experiment_id must be a lowercase SHA-256")
    if trial_index < 1:
        raise ValueError("trial_index must be positive")

    components = {
        "agent": _required("agent", agent),
        "benchmark": _required("benchmark", benchmark),
        "experiment_id": experiment_id,
        "profile": _required("profile", profile),
        "task_id": _required("task_id", task_id),
        "trial_index": trial_index,
    }
    payload = json.dumps(
        components,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(b"comem-trial-v1\x00" + payload).hexdigest()


def load_manifest(path: str | Path) -> ExperimentManifest:
    """Load and strictly validate a YAML experiment manifest."""
    manifest_path = Path(path)
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot load manifest {manifest_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"manifest {manifest_path} must contain a YAML object")
    try:
        return ExperimentManifest.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"invalid manifest {manifest_path}: {exc}") from exc


def write_manifest(path: str | Path, manifest: ExperimentManifest) -> None:
    """Persist a manifest as a canonical YAML build artifact."""
    manifest_path = Path(path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = manifest.model_dump(mode="json", by_alias=True, exclude_none=False)
    rendered = yaml.safe_dump(
        payload,
        allow_unicode=True,
        sort_keys=True,
        default_flow_style=False,
    )
    manifest_path.write_text(rendered, encoding="utf-8")
