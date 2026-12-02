"""Golden order of every projection table's columns and types.

Table schemas are generated from the typed views and the declared structural
and adapter columns, so their column names, order and types change only
when a declaration does. A change must be deliberate: regenerate with
``uv run --frozen pytest tests/test_golden_schemas.py --update-goldens``,
review the diff in the same commit and add a migration line.
"""

import json
from pathlib import Path

from embed_data_graph.core.tabular import TABLE_NAMES, table_schema

GOLDEN = Path(__file__).with_name("golden_schemas.json")


def _schemas():
    return {name: {"columns": [[column, kind] for column, kind in table_schema(name).columns.items()],
                   "key": list(table_schema(name).key)} for name in TABLE_NAMES}


def test_golden_schemas(request):
    current = _schemas()
    if request.config.getoption("--update-goldens"):
        GOLDEN.write_text(json.dumps(current, indent=1) + "\n")
    assert GOLDEN.exists(), "run with --update-goldens to create the schema golden"
    assert current == json.loads(GOLDEN.read_text())
