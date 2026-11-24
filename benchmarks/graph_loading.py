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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    print(json.dumps({"environment": {"python": platform.python_version(), "platform": platform.platform()},
                      "measurements": [measure(args.base * factor, args.repeats) for factor in (1, 2, 4)]}, indent=2))
