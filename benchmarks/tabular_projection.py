"""Synthetic load and projection measurements; pandas is optional until tables()."""
from __future__ import annotations

import argparse
import json
from time import perf_counter
import tracemalloc

from benchmarks.graph_loading import fixture, wide_image_rows
from embed_data_graph import load_embed


def measure(patients: int) -> dict[str, object]:
    """Measure one run, excluding input construction and pandas import costs."""
    import pandas  # noqa: F401

    inputs = fixture(patients)
    tracemalloc.start()
    started = perf_counter()
    graph = load_embed(**inputs).graph
    load_seconds = perf_counter() - started
    load_bytes = tracemalloc.get_traced_memory()[0]
    started = perf_counter()
    exams = graph.records("exams")
    records_seconds = perf_counter() - started
    assert len(exams) == patients
    started = perf_counter()
    tables = graph.tables()
    tables_seconds = perf_counter() - started
    retained, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(patients=patients, input_rows=6 * patients, load_seconds=load_seconds,
                exam_records_seconds=records_seconds, all_tables_seconds=tables_seconds,
                load_bytes=load_bytes, retained_bytes=retained, peak_bytes=peak,
                output_rows=sum(len(frame) for frame in tables.values()))


def measure_wide(rows: int, widths: list[int]) -> list[dict[str, object]]:
    """Time the ``images`` table on image rows padded to each physical width.

    Full V1c metadata rows carry well over a hundred columns. The default
    fixture carries a handful, which hid a per-row cost that grew with the
    width (#53). Time per row should stay flat across widths.
    """
    import pandas  # noqa: F401

    out: list[dict[str, object]] = []
    for columns in widths:
        graph = load_embed(images=wide_image_rows(rows, columns)).graph
        started = perf_counter()
        frame = graph.table("images")
        seconds = perf_counter() - started
        assert len(frame) == rows
        out.append(dict(image_rows=rows, physical_columns=columns, images_table_seconds=seconds,
                        microseconds_per_row=seconds / rows * 1e6))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 200, 400])
    parser.add_argument("--wide-images", type=int, default=0, metavar="ROWS",
                        help="also time the images table on ROWS wide image rows (e.g. 20000)")
    parser.add_argument("--wide-columns", nargs="+", type=int, default=[10, 150, 300],
                        help="physical columns per wide image row")
    args = parser.parse_args()
    result: object = [measure(size) for size in args.sizes]
    if args.wide_images:
        result = {"fixture": result, "wide_images": measure_wide(args.wide_images, args.wide_columns)}
    print(json.dumps(result, indent=2))
