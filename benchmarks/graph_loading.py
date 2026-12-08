"""Multi-grain synthetic construction and fixed-patient update measurements."""
from __future__ import annotations

import argparse
import gc
import json
import platform
import statistics
import tracemalloc
from time import perf_counter
from typing import Any, Dict

from embed_data_graph import load_embed
from tests.support.scale import assert_cardinality, fixture


def measure(size: int, repeats: int = 3) -> Dict[str, Any]:
    tables = fixture(size)  # Input setup excluded from timed work and memory.
    elapsed, peaks, retained, updates, subsets, batches, deferred = [], [], [], [], [], [], []
    counts: Dict[str, int] = {}
    for _ in range(repeats):
        gc.collect()
        tracemalloc.start()
        started = perf_counter()
        graph = load_embed(**tables).graph
        elapsed.append(perf_counter() - started)
        current, peak = tracemalloc.get_traced_memory()
        retained.append(current)
        peaks.append(peak)
        tracemalloc.stop()
        counts = assert_cardinality(graph, size)
        update_rows = [{"acc_anon": "A0", "desc": "reviewed"}]
        started = perf_counter()
        for _ in range(50):
            load_embed(exams=update_rows, into=graph)
        updates.append((perf_counter() - started) / 50)
        # Complete patient groups: each invocation is a distinct refresh snapshot.
        started = perf_counter()
        subset = load_embed(magview=tables["magview"][:4], images=tables["images"][:1], registry=tables["registry"][:1]).graph
        subsets.append(perf_counter() - started)
        assert_cardinality(subset, 1)
        batch_graph = load_embed().graph
        started = perf_counter()
        for offset in range(0, size, 25):
            load_embed(magview=tables["magview"][offset * 4:(offset + 25) * 4],
                       images=tables["images"][offset:offset + 25],
                       registry=tables["registry"][offset:offset + 25], into=batch_graph)
        batches.append(perf_counter() - started)
        assert_cardinality(batch_graph, size)
        late_graph = load_embed(magview=tables["magview"], images=tables["images"]).graph
        started = perf_counter()
        load_embed(registry=tables["registry"], into=late_graph)
        deferred.append(perf_counter() - started)
        assert_cardinality(late_graph, size)
    return {"patients": size, "rows": sum(map(len, tables.values())), "objects": counts,
            "edges": sum(len(graph.parents(item)) for kind in ("exam", "finding", "procedure", "pathology", "registry", "image", "roi")
                         for item in getattr(graph, {"registry": "registry_entries"}.get(kind, kind + "s" if kind != "pathology" else kind)))
                     + sum(len(exam.linked_exams) for exam in graph.exams) // 2, "repeats": repeats,
            "median_seconds": statistics.median(elapsed),
            "median_peak_bytes": statistics.median(peaks),
            "median_retained_bytes": statistics.median(retained),
            "fixed_patient_update_seconds": statistics.median(updates),
            "patient_subset_seconds": statistics.median(subsets),
            "batched_seconds": statistics.median(batches),
            "late_registry_seconds": statistics.median(deferred)}


def wide_image_rows(rows: int, columns: int) -> list[dict[str, Any]]:
    """Image rows padded to ``columns`` physical columns, as in full V1c metadata.

    The extra columns hold short text, integers and floats in a fixed rotation,
    roughly matching DICOM metadata. Today's loader ignores unbound columns; the
    0.4.0 source-value store keeps them, so this case measures its memory cost
    against the about-4 GB-per-million-images budget (roadmap A8, CORE2-1).
    """
    base = ("empi_anon", "acc_anon", "SOPInstanceUID_anon", "anon_dicom_path", "ImageLateralityFinal", "ViewPosition",
            "Modality", "Rows", "Columns")
    padding = [f"Meta{i:03d}" for i in range(max(0, columns - len(base)))]
    out = []
    for index in range(rows):
        patient, accession = f"P{index // 8}", f"A{index // 4}"
        row: dict[str, Any] = {
            "empi_anon": patient, "acc_anon": accession, "SOPInstanceUID_anon": str(index),
            "anon_dicom_path": f"/data/cohort1/{patient}/{accession}/series/{index}.dcm",
            "ImageLateralityFinal": "LR"[index % 2], "ViewPosition": ("CC", "MLO")[index // 2 % 2],
            "Modality": "MG", "Rows": 4096, "Columns": 3328,
        }
        for position, name in enumerate(padding):
            kind = position % 3
            row[name] = f"VALUE{position % 17}" if kind == 0 else (index + position) % 1000 if kind == 1 else 0.07 * position
        out.append(row)
    return out


def measure_wide(rows: int, columns: int, repeats: int = 1) -> Dict[str, Any]:
    images = wide_image_rows(rows, columns)  # Input setup excluded from timed work and memory.
    elapsed, peaks, retained = [], [], []
    for _ in range(repeats):
        gc.collect()
        tracemalloc.start()
        started = perf_counter()
        graph = load_embed(images=images).graph
        elapsed.append(perf_counter() - started)
        current, peak = tracemalloc.get_traced_memory()
        retained.append(current)
        peaks.append(peak)
        tracemalloc.stop()
        assert len(graph.images) == rows
        del graph
    return {"image_rows": rows, "physical_columns": columns, "repeats": repeats,
            "median_seconds": statistics.median(elapsed),
            "median_peak_bytes": statistics.median(peaks),
            "median_retained_bytes": statistics.median(retained),
            "retained_bytes_per_image": statistics.median(retained) / rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--wide-images", type=int, default=0, metavar="ROWS",
                        help="also measure ROWS wide image rows (e.g. 100000); memory-heavy")
    parser.add_argument("--wide-columns", type=int, default=150, help="physical columns per wide image row")
    args = parser.parse_args()
    result: Dict[str, Any] = {"environment": {"python": platform.python_version(), "platform": platform.platform()},
                              "measurements": [measure(args.base * factor, args.repeats) for factor in (1, 2, 4)]}
    if args.wide_images:
        result["wide_images"] = measure_wide(args.wide_images, args.wide_columns)
    print(json.dumps(result, indent=2))
