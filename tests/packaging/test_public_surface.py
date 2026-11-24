"""REPO-3: docs/api.md's public-surface tables match the package."""

import importlib
import re
from pathlib import Path

import embed_data_graph

API = (Path(__file__).resolve().parents[2] / "docs" / "api.md").read_text()
SECTION = API.split("## Public surface", 1)[1].split("\n## ", 1)[0]


def _first_column(header: str) -> list[str]:
    table = SECTION.split(header, 1)[1].split("\n\n", 1)[0]
    return re.findall(r"^\| `([^`]+)` \|", table, re.M)


def test_root_table_matches_all():
    names = _first_column("| Name | Kind | Purpose |")
    assert len(names) == len(set(names))
    assert set(names) == set(embed_data_graph.__all__)


def test_specialist_modules_import_and_are_public():
    modules = _first_column("| Module | Contents |")
    assert modules
    for module in modules:
        assert not any(part.startswith("_") for part in module.split("."))
        importlib.import_module(module)
