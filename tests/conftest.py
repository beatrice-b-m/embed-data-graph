"""Shared pytest configuration.

Tests import the installed ``embed_data_graph``. Pytest puts this directory on
``sys.path``, so shared helpers import as ``support.<module>``.
"""


def pytest_addoption(parser):
    parser.addoption("--update-goldens", action="store_true", default=False,
                     help="rewrite the golden files (tests/golden_snapshot.json, tests/golden_schemas.json) from the current behavior")
