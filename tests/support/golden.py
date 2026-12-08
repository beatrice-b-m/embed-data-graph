"""Synthetic edge-case fixture and normalizer for the golden snapshot test.

The fixture covers the cases the 0.4.0 refactor must keep (or deliberately
change): a fully linked finding, procedure and pathology; a repeated finding
number split by side; an unkeyed finding; an invalid (sentinel) accession; a
procedure and pathology with incomplete identity; a contested exam; images
with ROI collections; a repeated CSV header row; a registry entry; and a
hormone history row.

``snapshot`` turns a load into plain JSON-safe data with a stable order, so the
snapshot does not depend on hash seeds or memory addresses.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List

from embed_data_graph import load_embed, validate


def _clinical(**fields: Any) -> Dict[str, Any]:
    row = {"empi_anon": "P1", "acc_anon": "A1", "numfind": "1", "side": "L", "studydate_anon": "2020-01-02",
           "asses": "S", "desc": "MG Diagnostic Left", "GENDER_DESC": "F", "age_at_study_anon": "55",
           "procdate_anon": "2020-01-10", "type": "biopsy", "bside": "L", "pdate_anon": "2020-01-12",
           "path1": "IDC", "path_severity": "0", "location": "UO", "depth": "M",
           "linkedaccession_anon": "A2", "cancer_outcome_registry_id": "7"}
    row.update(fields)
    return row


def tables() -> Dict[str, List[Dict[str, Any]]]:
    """Return the edge-case input tables, keyed by ``load_embed`` keyword."""
    magview = [
        _clinical(),
        # Repeated finding number on two populated sides: split findings.
        {"empi_anon": "P1", "acc_anon": "A2", "numfind": "1", "side": "L", "asses": "B",
         "studydate_anon": "2020-06-01", "massshape": "O", "location": "UOQ"},
        {"empi_anon": "P1", "acc_anon": "A2", "numfind": "1", "side": "R", "asses": "N",
         "studydate_anon": "2020-06-01", "calcfind": "A", "location": "LIQ"},
        # Missing finding number: an unkeyed finding.
        {"empi_anon": "P2", "acc_anon": "A3", "numfind": None, "side": "L", "asses": "A",
         "studydate_anon": "2021-03-03"},
        # Sentinel accession: diverted to an invalid-accession record.
        {"empi_anon": "P2", "acc_anon": "999", "numfind": "1", "asses": "A"},
        # Two patients claim one exam: a contested exam.
        {"empi_anon": "P4", "acc_anon": "A5", "numfind": "1", "side": "R", "asses": "N"},
        {"empi_anon": "P5", "acc_anon": "A5", "numfind": "1", "side": "R", "asses": "N"},
    ]
    return {
        "magview": magview,
        # Incomplete procedure and pathology identity: unresolved records.
        "procedures": [{"empi_anon": "P3", "acc_anon": "A4", "numfind": "1", "type": "biopsy"}],
        "pathology": [{"empi_anon": "P3", "acc_anon": "A4", "numfind": "1", "path1": "ADH"}],
        "images": [
            # A CSV header repeated inside the data: skipped, not an image or exam.
            {name: name for name in ("empi_anon", "acc_anon", "anon_dicom_path", "ImageLateralityFinal",
                                     "ViewPosition", "Modality", "FinalImageType", "Rows", "Columns")},
            {"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/d/cohort1/P1/S1/SE1/1.2.3.dcm",
             "StudyInstanceUID_anon": "S1", "SeriesInstanceUID_anon": "SE1",
             "ImageLateralityFinal": "L", "ViewPosition": "CC", "Modality": "MG", "FinalImageType": "2D",
             "Rows": "4096", "Columns": "3328", "Manufacturer": "HOLOGIC, Inc.",
             "ROI_coords": "[(10, 20, 30, 50), (100, 200, 140, 260)]"},
            {"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "1.2.4", "anon_dicom_path": "/d/cohort1/P1/S1/SE2/1.2.4.dcm",
             "StudyInstanceUID_anon": "S1", "SeriesInstanceUID_anon": "SE2",
             "ImageLateralityFinal": "L", "ViewPosition": "MLO", "Modality": "MG", "FinalImageType": "3D",
             "Rows": "2457", "Columns": "1996", "ImagesInAcquisition": "60",
             "ROI_coords": "[(5, 6, 15, 16)]", "ROI_frames": "[[12, 13]]"},
        ],
        "registry": [{"empi_anon": "P1", "cancer_outcome_registry_id": "7", "TUMOR_RECORD_NUMBER": "1", "LATERALITY": "2",
                      "HISTOLOGY_ICDO3": "8500", "BEHAVIOR_ICDO3": "3", "DATE_OF_DIAGNOSIS_ANON": "2020-02-01"}],
        "hormone_history": [{"empi_anon": "P1", "acc_anon": "A1", "type": "HRT", "code": "1",
                             "current": "1", "first_age": "50"}],
    }


def normalize(value: Any) -> Any:
    """Plain, order-stable JSON data for any value found in records or ``to_dict``."""
    if isinstance(value, dict):
        return {str(k): normalize(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (set, frozenset)):
        return sorted((normalize(v) for v in value), key=repr)
    if isinstance(value, (list, tuple)):
        return [normalize(v) for v in value]
    if isinstance(value, Enum):
        return normalize(value.value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float):
        return None if math.isnan(value) else value
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if type(value).__name__ in ("NAType", "NaTType"):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return repr(value)


COLLECTIONS = ("patients", "exams", "findings", "procedures", "pathology", "registry_entries", "images", "rois")


def snapshot() -> Dict[str, Any]:
    """Load the fixture and return its golden snapshot."""
    report = load_embed(**tables())
    graph = report.graph
    return normalize({
        "issues": [{"code": i.code, "severity": i.severity, "context": dict(i.context)} for i in report.issues],
        "tables": {name: graph.records(name) for name in graph.tables()},
        "entities": {kind: [entity.to_dict() for entity in getattr(graph, kind)] for kind in COLLECTIONS},
        "validate": {
            "graph": sorted(i.code for i in validate(graph).issues),
            **{kind: [sorted(i.code for i in validate(entity).issues) for entity in getattr(graph, kind)]
               for kind in COLLECTIONS},
        },
    })
