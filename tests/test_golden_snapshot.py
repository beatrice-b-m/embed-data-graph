"""Golden snapshot of one edge-case load: tables, issues, entities and validation.

The snapshot pins today's observable behavior before the 0.4.0 refactor. A
change that alters it must be deliberate: regenerate with
``uv run --frozen pytest tests/test_golden_snapshot.py --update-goldens`` and
review the diff in the same commit, which then documents the change.
"""

import json
from pathlib import Path

from support.golden import snapshot

GOLDEN = Path(__file__).with_name("golden_snapshot.json")


def test_golden_snapshot(request):
    current = snapshot()
    if request.config.getoption("--update-goldens"):
        GOLDEN.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n")
    assert GOLDEN.exists(), "run with --update-goldens to create the snapshot"
    assert current == json.loads(GOLDEN.read_text())
