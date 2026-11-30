"""Keep copyable researcher examples aligned with the public dependency API.

Every ``python`` fenced block in the listed documents runs as its own test,
identified by ``<document>:<line>``. Use a ``pycon`` or ``text`` fence for
illustrative snippets that should not run. Every ``examples/*.py`` module also
runs as its own test.
"""
from __future__ import annotations

from pathlib import Path
import re
import runpy

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOCUMENTS = ["README.md", "docs/api.md", "docs/user-guide.md", "docs/downstream-integration.md"]


def _blocks() -> list:
    found = []
    for document in DOCUMENTS:
        content = (PROJECT_ROOT / document).read_text()
        blocks = list(re.finditer(r"^```python\n(.*?)^```", content, re.M | re.S))
        assert blocks, f"No executable Python examples found in {document}"
        for block in blocks:
            line = content[:block.start()].count("\n") + 2
            found.append(pytest.param(document, line, block.group(1), id=f"{document}:{line}"))
    return found


@pytest.mark.parametrize(("document", "line", "source"), _blocks())
def test_documentation_block(document: str, line: int, source: str) -> None:
    # Each documented example is self-contained. A fresh namespace catches
    # accidental dependencies on another example's imports or live objects.
    code = compile(source, f"{document}:{line}", "exec")
    exec(code, {"__name__": "__main__"})


EXAMPLES = sorted(p for p in (PROJECT_ROOT / "examples").glob("*.py") if p.name != "__init__.py")


@pytest.mark.parametrize("example", EXAMPLES, ids=[p.name for p in EXAMPLES])
def test_example_runs(example: Path) -> None:
    runpy.run_path(str(example), run_name="__main__")
