"""Shared pytest configuration.

Tests import the installed ``embed_data_graph``. Pytest puts this directory on
``sys.path``, so shared helpers import as ``support.<module>``.
"""
