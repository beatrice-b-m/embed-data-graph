"""docs/columns.md is the generated column reference, equal to the table schemas."""

from pathlib import Path

from embed_data_graph.core.tabular import TABLE_NAMES, _column_reference, table_schema

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "columns.md"


def test_reference_file_matches_the_generated_schemas():
    assert REFERENCE.read_text() == _column_reference(), "run: uv run --frozen python -m tools.generate_column_reference"


def test_reference_lists_every_column_of_every_table_in_order():
    text = _column_reference()
    for name in TABLE_NAMES:
        section = text.split(f"\n## {name}\n", 1)[1].split("\n## ", 1)[0]
        listed = [line.split("`")[1] for line in section.splitlines() if line.startswith("| `")]
        assert listed == list(table_schema(name).columns), name
