"""Regenerate ``docs/columns.md``, the per-table column reference, from the generated schemas.

The reference is rendered by ``embed_data_graph.core.tabular._column_reference``
from the same declarations that build ``table_schema``, so it cannot drift;
``tests/test_column_reference.py`` fails until this is rerun after a schema
change.

    uv run --frozen python -m tools.generate_column_reference
"""

from __future__ import annotations

from pathlib import Path

from embed_data_graph.core.tabular import _column_reference

TARGET = Path(__file__).resolve().parents[1] / "docs" / "columns.md"


def main() -> None:
    TARGET.write_text(_column_reference())
    print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
