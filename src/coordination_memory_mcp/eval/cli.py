"""Offline command handlers for reproducible evaluation preparation."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import Any

from coordination_memory_mcp.eval.baseline_registry import (
    find_baseline,
    load_registry,
    sync_snapshot,
)
from coordination_memory_mcp.eval.manifest import load_manifest
from coordination_memory_mcp.eval.schema_export import export_schemas
from coordination_memory_mcp.eval.validation import (
    build_manifest,
    validate_manifest_against_baseline,
)

Handler = Callable[[argparse.Namespace], dict[str, object]]


def _sync_baseline(args: argparse.Namespace) -> dict[str, object]:
    records_path = sync_snapshot(args.input, args.registry_dir)
    records = load_registry(records_path)
    return {
        "record_count": len(records),
        "records_path": str(records_path),
        "source_version": records[0].source_version,
    }


def _list_baseline(args: argparse.Namespace) -> dict[str, object]:
    records = load_registry(args.registry)
    return {
        "records": [
            {
                "baseline_id": record.baseline_id,
                "grade": record.comparability_grade.value,
                "pass_at_1": record.pass_at_1,
            }
            for record in records
        ]
    }


def _build_manifest(args: argparse.Namespace) -> dict[str, object]:
    _manifest, report = build_manifest(args.draft, args.registry, args.output)
    return {
        "baseline_grade": report.baseline_match.grade.value,
        "experiment_id": report.experiment_id,
        "manifest_path": str(args.output),
        "warnings": list(report.warnings),
    }


def _validate_manifest(args: argparse.Namespace) -> dict[str, object]:
    manifest = load_manifest(args.manifest)
    baseline = find_baseline(load_registry(args.registry), manifest.baseline.baseline_id)
    report = validate_manifest_against_baseline(manifest, baseline)
    return {
        "baseline_grade": report.baseline_match.grade.value,
        "experiment_id": report.experiment_id,
        "valid": True,
        "warnings": list(report.warnings),
    }


def _export_schema(args: argparse.Namespace) -> dict[str, object]:
    return {"schemas": [str(path) for path in export_schemas(args.output_dir)]}


def _configure_baseline(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    baseline = commands.add_parser("baseline", help="Manage immutable baseline snapshots.")
    operations = baseline.add_subparsers(dest="baseline_command", required=True)

    sync = operations.add_parser("sync", help="Import a validated JSONL baseline snapshot.")
    sync.add_argument("--input", required=True, help="Baseline JSONL snapshot path.")
    sync.add_argument("--registry-dir", required=True, help="Registry directory.")
    sync.set_defaults(eval_handler=_sync_baseline)

    listing = operations.add_parser("list", help="List records in an immutable baseline snapshot.")
    listing.add_argument("--registry", required=True, help="Snapshot records.jsonl path.")
    listing.set_defaults(eval_handler=_list_baseline)


def _configure_manifest(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    manifest = commands.add_parser("manifest", help="Build immutable experiment manifests.")
    operations = manifest.add_subparsers(dest="manifest_command", required=True)

    build = operations.add_parser("build", help="Bind a draft to baseline evidence.")
    build.add_argument("--draft", required=True, help="Experiment draft YAML path.")
    build.add_argument("--registry", required=True, help="Snapshot records.jsonl path.")
    build.add_argument("--output", required=True, help="Output manifest YAML path.")
    build.set_defaults(eval_handler=_build_manifest)


def _configure_validate(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    validate = commands.add_parser("validate", help="Validate a saved experiment manifest.")
    validate.add_argument("--manifest", required=True, help="Experiment manifest YAML path.")
    validate.add_argument("--registry", required=True, help="Snapshot records.jsonl path.")
    validate.set_defaults(eval_handler=_validate_manifest)


def _configure_schema(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    schema = commands.add_parser("schema", help="Export supported JSON Schemas.")
    operations = schema.add_subparsers(dest="schema_command", required=True)

    export = operations.add_parser("export", help="Write deterministic JSON Schema files.")
    export.add_argument("--output-dir", required=True, help="Directory for JSON Schema files.")
    export.set_defaults(eval_handler=_export_schema)


def configure_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register the fully offline ``comem eval`` parser tree."""
    eval_parser = subparsers.add_parser(
        "eval",
        help="Build and validate reproducible coding-agent evaluations.",
    )
    commands = eval_parser.add_subparsers(dest="eval_command", required=True)
    _configure_baseline(commands)
    _configure_manifest(commands)
    _configure_validate(commands)
    _configure_schema(commands)


def run(args: argparse.Namespace) -> int:
    """Run the selected pure handler and render its deterministic JSON result."""
    handler: Handler | None = getattr(args, "eval_handler", None)
    if handler is None:
        raise ValueError("missing eval command handler")
    try:
        payload: dict[str, Any] = handler(args)
    except OSError as exc:
        raise ValueError(f"eval command could not access local path: {exc}") from exc
    print(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    return 0
