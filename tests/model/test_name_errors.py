"""UX-5: name errors list the valid choices."""

import pytest

from embed_data_graph import DatasetGraph, load_embed


@pytest.mark.parametrize("call, expected", [
    (lambda: DatasetGraph().select(level="exams", predicate=bool), "valid levels: patient, exam"),
    (lambda: DatasetGraph().partition(level="exams", key=id), "valid levels: patient, exam"),
    (lambda: load_embed(columns={"exam": {}}), "valid tables: patients, exams"),
    (lambda: load_embed(columns={"exams": {"accession_number": "x"}}), "valid names: .*accession"),
    (lambda: load_embed(source_keys={"exam": lambda row: 0}), "valid tables: .*exams"),
])
def test_unknown_names_list_valid_choices(call, expected):
    with pytest.raises(ValueError, match=expected):
        call()
