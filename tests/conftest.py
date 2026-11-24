"""Shared pytest configuration.

Tests import the installed ``embed_data_graph``. Pytest puts this directory on
``sys.path``, so shared helpers import as ``support.<module>``.
"""


def pytest_addoption(parser):
    parser.addoption("--update-goldens", action="store_true", default=False,
                     help="rewrite tests/golden_snapshot.json from the current behavior")
