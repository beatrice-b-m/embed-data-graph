"""Raw source values next to typed fields; run with python -m examples.source_values.

Every value is synthetic. The original-space identifiers ("M1", "X1") stand
in for PHI, which exists only on approved servers.
"""
import json

from embed_data_graph import load_embed
from embed_data_graph.core.source_store import SourceConflictError


def main() -> None:
    """Read, project and strip raw values for one exam and one image."""
    magview = [
        {"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1", "numfind": 1,
         "desc": "MG Left", "tissueden": 3, "studydate_anon": "2020-01-02"},
        {"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1", "numfind": 2,
         "desc": "MG Right", "tissueden": 3.0, "studydate_anon": "2020-01-02"},
    ]
    images = [{"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "1.4", "anon_dicom_path": "cohort1/P1/1.2/1.3/1.4.dcm",
               "PixelSpacing": "('0.07', '0.07')", "KVP": "29"}]
    graph = load_embed(magview=magview, images=images, spaces=("anon", "orig"), release="v1c").graph
    exam = graph.exam("A1")
    image = graph.source_image("1.4")
    assert exam is not None and image is not None

    # 1. Raw values: every loaded column, as read, with its provenance.
    values = exam.source_values
    assert values.raw("tissueden") == 3  # 3 and 3.0 are one value
    assert values["tissueden"].provenance[0].release == "v1c"
    conflict = values["desc"].conflict  # the rows disagree
    assert conflict is not None and conflict.candidates == ("MG Left", "MG Right")
    assert exam.description is None  # the typed field is unknown, not a pick
    try:
        values.raw("desc")
    except SourceConflictError:
        pass  # raw() never picks a candidate
    else:
        raise AssertionError("a conflicted column has no single raw value")

    # 2. to_dict(spaces=): original identifiers only when asked for.
    assert "accession" not in values.to_dict()
    assert values.to_dict(spaces=("anon", "orig"))["accession"] == "X1"

    # 3. src.<column> through source_columns=: a column no view parses.
    (row,) = graph.records("images", source_columns=["PixelSpacing", "KVP"])
    assert row["pixel_spacing_row"] == 0.07  # typed
    assert row["src.PixelSpacing"] == "('0.07', '0.07')"  # raw text
    assert row["src.KVP"] == "29"
    (exam_row,) = graph.records("exams", source_columns=["desc"])
    assert json.loads(str(exam_row["src.desc"])) == {"conflict": ["MG Left", "MG Right"]}

    # 4. to_dict(source=True): the same raw values per entity.
    exported = exam.to_dict(source=True)["source_values"]
    assert exported["desc"] == {"conflict": ["MG Left", "MG Right"]}

    # 5. without_space and contains_phi: a copy without original identifiers.
    assert graph.contains_phi
    shared = graph.without_space("orig")
    assert not shared.contains_phi
    shared_exam = shared.exam("A1")
    assert shared_exam is not None and "accession" not in shared_exam.source_values
    print(shared)


if __name__ == "__main__":
    main()
