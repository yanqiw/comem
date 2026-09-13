from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
import yaml

from coordination_memory_mcp import cli as root_cli
from coordination_memory_mcp.eval.baseline_registry import sync_snapshot
from coordination_memory_mcp.eval.models import ExperimentDraft

from .factories import valid_baseline_record, valid_manifest
from .test_baseline_registry import record_matching_manifest, write_baseline_jsonl


def write_valid_draft_and_registry(tmp_path: Path) -> tuple[Path, Path]:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest)
    input_path = write_baseline_jsonl(tmp_path, [record])
    records_path = sync_snapshot(input_path, tmp_path / "registry")
    draft = ExperimentDraft(
        **{key: value for key, value in manifest.model_dump().items() if key != "baseline"},
        baseline_id=record.baseline_id,
    )
    draft_path = tmp_path / "draft.yaml"
    draft_path.write_text(yaml.safe_dump(draft.model_dump(mode="json")), encoding="utf-8")
    return draft_path, records_path


def test_eval_help_lists_foundation_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        root_cli.main(["eval", "--help"])
    assert exc.value.code == 0
    output = capsys.readouterr().out
    assert "baseline" in output
    assert "manifest" in output
    assert "validate" in output
    assert "schema" in output


def test_baseline_sync_and_list_emit_machine_readable_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = write_baseline_jsonl(tmp_path, [valid_baseline_record()])
    registry = tmp_path / "registry"
    assert (
        root_cli.main(
            ["eval", "baseline", "sync", "--input", str(source), "--registry-dir", str(registry)]
        )
        == 0
    )
    sync_output = json.loads(capsys.readouterr().out)
    assert sync_output["source_version"] == "1.1"
    records_path = registry / "1.1" / "records.jsonl"
    assert root_cli.main(["eval", "baseline", "list", "--registry", str(records_path)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["records"][0]["baseline_id"] == valid_baseline_record().baseline_id


def test_manifest_build_and_validate_emit_same_experiment_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft_path, records_path = write_valid_draft_and_registry(tmp_path)
    output_path = tmp_path / "manifest.yaml"
    assert (
        root_cli.main(
            [
                "eval",
                "manifest",
                "build",
                "--draft",
                str(draft_path),
                "--registry",
                str(records_path),
                "--output",
                str(output_path),
            ]
        )
        == 0
    )
    built = json.loads(capsys.readouterr().out)
    assert (
        root_cli.main(
            ["eval", "validate", "--manifest", str(output_path), "--registry", str(records_path)]
        )
        == 0
    )
    validated = json.loads(capsys.readouterr().out)
    assert built["experiment_id"] == validated["experiment_id"]


@pytest.mark.parametrize(
    "argv",
    [
        ["eval", "baseline", "sync"],
        ["eval", "baseline", "list"],
        ["eval", "manifest", "build"],
        ["eval", "validate"],
        ["eval", "schema", "export"],
        ["eval", "unexpected"],
    ],
)
def test_eval_required_arguments_and_unknown_subcommands_fail(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        root_cli.main(argv)
    assert exc.value.code != 0


def test_validate_reports_grade_c_as_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft_path, records_path = write_valid_draft_and_registry(tmp_path)
    output_path = tmp_path / "manifest.yaml"
    assert (
        root_cli.main(
            [
                "eval",
                "manifest",
                "build",
                "--draft",
                str(draft_path),
                "--registry",
                str(records_path),
                "--output",
                str(output_path),
            ]
        )
        == 0
    )
    grade_c = valid_baseline_record().model_copy(update={"model": "unrelated"})
    grade_c_input = write_baseline_jsonl(tmp_path, [grade_c], name="grade-c.jsonl")
    grade_c_registry = sync_snapshot(grade_c_input, tmp_path / "grade-c-registry")
    with pytest.raises(SystemExit) as exc:
        root_cli.main(
            [
                "eval",
                "validate",
                "--manifest",
                str(output_path),
                "--registry",
                str(grade_c_registry),
            ]
        )
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "baseline assessed Grade C" in error
    assert "Traceback" not in error


def test_schema_export_emits_deterministic_four_path_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output_dir = tmp_path / "schemas"
    argv = ["eval", "schema", "export", "--output-dir", str(output_dir)]
    assert root_cli.main(argv) == 0
    first = capsys.readouterr().out
    assert root_cli.main(argv) == 0
    second = capsys.readouterr().out
    assert first == second
    assert json.loads(first) == {
        "schemas": [
            str(output_dir / "baseline-record-v1.json"),
            str(output_dir / "coordination-metrics-v1.json"),
            str(output_dir / "experiment-manifest-v1.json"),
            str(output_dir / "trial-result-v1.json"),
        ]
    }


def test_schema_export_filesystem_error_is_an_argparse_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output_file = tmp_path / "not-a-directory"
    output_file.write_text("not a directory", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        root_cli.main(["eval", "schema", "export", "--output-dir", str(output_file)])
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert str(output_file) in error
    assert "error:" in error
    assert "Traceback" not in error


def _all_option_strings(parser: argparse.ArgumentParser) -> set[str]:
    options = {option for action in parser._actions for option in action.option_strings}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for nested_parser in action.choices.values():
                options.update(_all_option_strings(nested_parser))
    return options


def test_eval_has_no_latest_argument_at_any_parser_depth() -> None:
    assert "--latest" not in _all_option_strings(root_cli.build_parser())
