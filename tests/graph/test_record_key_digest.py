"""unresolved record keys are short digests shared by the three joined tables (D4)."""

import re

from embed_data_graph import load_embed
from support.golden import tables


def test_record_keys_are_fixed_length_and_join_across_tables():
    inputs = tables()
    # An unreadable report date gives the unresolved pathology record an issue.
    inputs["pathology"] = [{**row, "pdate_anon": "unreadable"} for row in inputs["pathology"]]
    graph = load_embed(**inputs).graph
    unresolved = graph.records("unresolved")
    keys = {row["record_key"] for row in unresolved}
    assert keys and all(re.fullmatch(r"[0-9a-f]{32}:\d+", key) for key in keys)
    assert {row["record_key"] for row in graph.records("unresolved_values")} <= keys
    assert {row["entity_key"] for row in graph.records("issues")} & keys


def test_record_keys_are_deterministic_across_loads():
    first = {row["record_key"] for row in load_embed(**tables()).graph.records("unresolved")}
    second = {row["record_key"] for row in load_embed(**tables()).graph.records("unresolved")}
    assert first == second
