from __future__ import annotations

import json

import pytest
import yaml

from coordination_memory_mcp.eval.manifest import (
    canonical_json_bytes,
    content_sha256,
    experiment_id,
    load_manifest,
    trial_id,
    write_manifest,
)

from .factories import valid_manifest


def test_canonical_json_is_independent_of_input_key_order() -> None:
    manifest = valid_manifest()
    reversed_data = dict(reversed(list(manifest.model_dump(mode="json").items())))
    reparsed = type(manifest).model_validate(reversed_data)

    assert canonical_json_bytes(manifest) == canonical_json_bytes(reparsed)
    assert json.loads(canonical_json_bytes(manifest))["schema_version"] == 1


def test_manifest_yaml_round_trip_preserves_content_hash(tmp_path) -> None:
    path = tmp_path / "manifest.yaml"
    manifest = valid_manifest()

    write_manifest(path, manifest)

    assert load_manifest(path) == manifest
    assert content_sha256(load_manifest(path)) == content_sha256(manifest)
    assert yaml.safe_load(path.read_text())["benchmark"]["task_ids"] == ["task-a", "task-b"]


def test_ids_are_stable_and_domain_separated() -> None:
    manifest = valid_manifest()
    exp_id = experiment_id(manifest)
    first = trial_id(
        experiment_id=exp_id,
        benchmark="deepswe",
        task_id="task-a",
        agent="codex",
        profile="budget_matched",
        trial_index=1,
    )
    second = trial_id(
        experiment_id=exp_id,
        benchmark="deepswe",
        task_id="task-a",
        agent="codex",
        profile="budget_matched",
        trial_index=2,
    )

    assert len(exp_id) == 64
    assert len(first) == 64
    assert first != second
    assert exp_id == experiment_id(manifest)


@pytest.mark.parametrize(
    "contents",
    [
        "- not\\n- a manifest\\n",
        "unregistered_setting: true\\n",
        "benchmark: [unterminated\\n",
    ],
)
def test_load_manifest_rejects_invalid_yaml_inputs(tmp_path, contents: str) -> None:
    path = tmp_path / "manifest.yaml"
    path.write_text(contents)

    with pytest.raises(ValueError, match=str(path)):
        load_manifest(path)


def test_load_manifest_rejects_an_absent_file(tmp_path) -> None:
    path = tmp_path / "missing.yaml"

    with pytest.raises(ValueError, match=str(path)):
        load_manifest(path)


def test_load_manifest_rejects_invalid_utf8(tmp_path) -> None:
    path = tmp_path / "manifest.yaml"
    path.write_bytes(b"\xff")

    with pytest.raises(ValueError, match=str(path)):
        load_manifest(path)


def test_trial_id_rejects_invalid_components() -> None:
    with pytest.raises(ValueError, match="lowercase SHA-256"):
        trial_id(
            experiment_id="A" * 64,
            benchmark="deepswe",
            task_id="task-a",
            agent="codex",
            profile="budget_matched",
            trial_index=1,
        )
    with pytest.raises(ValueError, match="positive"):
        trial_id(
            experiment_id="a" * 64,
            benchmark="deepswe",
            task_id="task-a",
            agent="codex",
            profile="budget_matched",
            trial_index=0,
        )
    with pytest.raises(ValueError, match="benchmark"):
        trial_id(
            experiment_id="a" * 64,
            benchmark="   ",
            task_id="task-a",
            agent="codex",
            profile="budget_matched",
            trial_index=1,
        )
