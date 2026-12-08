"""Reduced ID-2 tests (identity-spaces review §7.2) not already covered by C4.

Original-space values all contain ``ZZ`` (dates use 1901) so a scan of a
pickle, a table or ``to_dict`` finds any that leak. Covered elsewhere: tests
1, 2, 4, 6, 6f, 6g, 9, 11 and 14 in ``test_identity_spaces.py``; 12 and 16 in
``test_space_projection.py``; 19 in ``test_identity_spaces.py`` and
``test_image_identity.py``.
"""

import json
import pickle

from embed_data_graph import load_embed

BOTH = ("anon", "orig")


def magview_row(anon="P1", orig="ZZM1", acc="A1", accession="ZZX1"):
    return {"empi_anon": anon, "empi": orig, "acc_anon": acc, "accession": accession,
            "studydate_anon": "2019-01-01", "studydate": "1901-03-07", "numfind": 1, "asses": "B"}


def image_row(sop="1.1", orig_sop="ZZS1", **extra):
    return {"anon_dicom_path": f"cohort1/P1/S/SE/{sop}.dcm", "orig_dicom_path": f"o/ZZM1/ZZST/ZZSE/{orig_sop}.dcm",
            "SOPInstanceUID_anon": sop, "SOPInstanceUID": orig_sop,
            "empi_anon": "P1", "PatientID": "ZZM1", "acc_anon": "A1", "AccessionNumber": "ZZX1", **extra}


def test_a_default_load_of_both_space_rows_keeps_no_original_value():
    # §7.2 tests 3 and 6b: nothing original in the store, to_dict, any table or the pickle.
    report = load_embed(magview=[magview_row()], images=[image_row()])
    graph = report.graph

    assert not graph.contains_phi and "contains_phi=False" in repr(graph)
    for kind in ("patient", "exam", "finding", "image"):
        for entity in getattr(graph, f"{kind}s"):
            assert all(value.space != "orig" for value in entity.source_values.values())
            assert "ZZ" not in json.dumps(entity.source_values.to_dict(spaces=BOTH))
    assert "ZZ" not in json.dumps(graph.to_dict()) and "1901" not in json.dumps(graph.to_dict())
    for name in ("patients", "exams", "findings", "images", "issues"):
        assert "ZZ" not in json.dumps(graph.records(name), default=str)
    assert b"ZZ" not in pickle.dumps(graph) and b"1901" not in pickle.dumps(graph)


def test_one_space_tables_join_through_a_later_both_space_table():
    # §7.2 test 7 (P6): anonymized exams, then a both-space image table into the graph.
    graph = load_embed(magview=[{k: v for k, v in magview_row().items() if "anon" in k or k in {"numfind", "asses"}}]).graph
    load_embed(images=[image_row()], into=graph, spaces=BOTH)

    assert [p.patient_id for p in graph.patients] == ["P1"] and [e.accession_number for e in graph.exams] == ["A1"]
    assert graph.image("1.1").exam is graph.exam("A1")
    assert graph.exam("ZZX1", space="orig") is graph.exam("A1")

    # §7.2 test 8 (P3): an original-only image row finds its patient and exam through the
    # learned pairs, with no duplicates. A new image has no anonymized SOP UID to key by, so
    # only its SOP is reported missing.
    report = load_embed(images=[{"SOPInstanceUID": "ZZS2", "orig_dicom_path": "o/ZZM1/ZZST/ZZSE/ZZS2.dcm", "PatientID": "ZZM1",
                                 "AccessionNumber": "ZZX1"}], into=graph, spaces=BOTH)

    assert [p.patient_id for p in graph.patients] == ["P1"] and [e.accession_number for e in graph.exams] == ["A1"]
    (missing,) = [issue for issue in report.issues if issue.code == "missing_primary_identity"]
    assert missing.context["columns"] == ("SOPInstanceUID",)
