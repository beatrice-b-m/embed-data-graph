"""C5 / CORE2-5: the single row-combining engine."""

from embed_data_graph.core.parsers import number
from embed_data_graph.sources.embed._reconcile import combine, for_mode, reconcile_merge


def test_combine_reports_conflicts_in_first_seen_order_and_parse_failures_once():
    issues = []
    rows = [({"a": "2", "b": "x"}, {"a": "a", "b": "b"}), ({"a": "1", "b": "y"}, {"a": "a", "b": "b"}),
            ({"a": "2.0", "b": None}, {"a": "a", "b": "b"})]
    values, conflicts = combine(rows, grain="exam", key="A", issues=issues, convert={"a": number, "b": number})
    assert values == {"a": None, "b": None} and conflicts == {"a"}
    assert [(i.code, i.context["field"]) for i in issues] == [("value_parse", "b"), ("conflicting_value", "a")]
    assert issues[1].context == {"grain": "exam", "identity": "A", "field": "a", "values": [2, 1]}


def test_supplied_nulls_and_modes():
    values, conflicts = combine([({"a": None}, {"a": "a", "b": "b"})], grain=None, key=1, issues=[])
    assert values == {"a": None} and not conflicts
    assert for_mode(values, conflicts, merge=False) == {"a": None}
    assert for_mode(values, conflicts, merge=True) == {}


def test_merge_conflicts_name_their_reason():
    issues, updates = [], {"a": "new", "b": "same"}
    reconcile_merge({"a": "old", "b": "same"}, updates, grain="exam", key="A", issues=issues)
    assert updates == {"a": None, "b": "same"}
    assert issues[0].code == "conflicting_value" and issues[0].context["reason"] == "merge"
