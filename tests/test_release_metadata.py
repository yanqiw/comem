from __future__ import annotations

import json
import tomllib
from pathlib import Path


def test_release_metadata_versions_match_python_project_version() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((repository_root / "pyproject.toml").read_text(encoding="utf-8"))
    uv_lock = tomllib.loads((repository_root / "uv.lock").read_text(encoding="utf-8"))
    package_json = json.loads((repository_root / "package.json").read_text(encoding="utf-8"))
    package_lock = json.loads((repository_root / "package-lock.json").read_text(encoding="utf-8"))
    server = json.loads((repository_root / "server.json").read_text(encoding="utf-8"))

    project_version = project["project"]["version"]
    versions = {
        "uv.lock root package": next(
            package["version"]
            for package in uv_lock["package"]
            if package["name"] == "coordination-memory-mcp"
            and package["source"] == {"editable": "."}
        ),
        "package.json": package_json["version"],
        "package-lock.json root package": package_lock["packages"][""]["version"],
        "server.json": server["version"],
        "server.json PyPI package": server["packages"][0]["version"],
    }

    assert set(versions.values()) == {project_version}, versions
