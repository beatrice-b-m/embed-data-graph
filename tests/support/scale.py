"""Synthetic multigrain scale fixture shared by the scale tests and the loading benchmark.

Each patient contributes four MagView rows (two findings x two procedures), one
image row with two equal ROI slots and one registry entry, which load as
twelve objects: one patient, exam and image, two findings, procedures,
pathology bundles (one per procedure) and ROIs, and one registry entry.
"""

from __future__ import annotations

from typing import Any, Dict


def fixture(patient_count: int) -> Dict[str, list[dict[str, Any]]]:
    tables: Dict[str, list[dict[str, Any]]] = {name: [] for name in ("magview", "images", "registry")}
    for index in range(patient_count):
        patient, accession = "P" + str(index), "A" + str(index)
        for finding in (1, 2):
            for procedure in (1, 2):
                tables["magview"].append({
                    "empi_anon": patient, "acc_anon": accession,
                    "numfind": finding, "side": "L", "bside": "L",
                    "procdate_anon": "2020-01-0" + str(procedure), "type": "biopsy",
                    "pdate_anon": "2020-02-0" + str(procedure), "path1": "reported finding",
                    "cancer_outcome_registry_id": 1,
                    "linkedaccession_anon": "A" + str(index + 1) if index + 1 < patient_count else None,
                })
        tables["images"].append({
            "empi_anon": patient, "acc_anon": accession, "SOPInstanceUID_anon": f"SOP{index}",
            "anon_dicom_path": f"/data/cohort1/{patient}/study/series/SOP{index}.dcm",
            "ImageLateralityFinal": "L", "ViewPosition": "CC", "Modality": "MG",
            "Rows": 1000, "Columns": 1000, "ROI_coords": "[(1, 2, 10, 20), (1, 2, 10, 20)]",
        })
        tables["registry"].append({"empi_anon": patient, "cancer_outcome_registry_id": 1, "TUMOR_RECORD_NUMBER": 1})
    return tables


def assert_cardinality(graph: Any, size: int) -> Dict[str, int]:
    counts = {name: len(getattr(graph, name)) for name in (
        "patients", "exams", "findings", "procedures", "pathology", "images", "rois", "registry_entries")}
    expected = dict(patients=size, exams=size, findings=2 * size, procedures=2 * size,
                    pathology=2 * size, images=size, rois=2 * size, registry_entries=size)
    assert counts == expected, (counts, expected)
    assert len(graph.patient("P0").procedures) == 2
    assert len(graph.exam("A0").registry_entries) == 1
    return counts
