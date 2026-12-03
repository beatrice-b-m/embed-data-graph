"""Release verification: load one EMBED snapshot under 0.3.1 and 0.4.0 and compare.

Roadmap item D2 (REPO-7b), with process-release §4.7 and the CORE2-1 server
measurement folded in. The maintainer runs it once on the server. Each version
is measured in its own interpreter, then a compare step reads both
measurements. The script supports both library versions: it passes only the
tables and options the installed ``load_embed`` accepts, and it reads the
graph through API that exists in both (``graph.<kind>`` tuples and
``report.issues``), plus the tabular projection where the version has one.

Output policy
-------------
Everything under ``--out`` is aggregate and safe to leave the server: counts
of rows, entities, projected table rows and issues by code and severity;
load time; peak and retained memory; table and column-binding *names*; the
library version. No identifier, date, value or issue message is written there.
Failures record the section, the exception type and the traceback's file,
line and function names, never the exception message (which can name a key);
the full message is printed to stderr on the server only.

The natural keys of procedures and images, which the compare step needs, are
written as salted SHA-256 digests under ``--private``. That directory, and the
salt in it, must stay on the server. The compare step reports set sizes and
differences as counts only.

Natural keys
------------
procedure
    ``raw``: the identity as the version stores it (patient, performed date
    text, procedure type code, laterality). ``day``: the same with the date
    reduced to its reported ``YYYY-MM-DD`` day. 0.4.0 keys procedures by the
    reported day (LOAD-1, B4), so ``raw`` differences that vanish under ``day``
    are the expected encoding change.
image
    ``image_id``: the image key, stripped. 0.4.0 loads sentinel-accession image
    rows that 0.3.1 diverted (B6), so new-only images are expected there.

Usage
-----
Inputs are the anonymized tables, one ``--table KEYWORD=PATH`` each, where
``KEYWORD`` is a ``load_embed`` keyword (``magview``, ``images``, ``rois``,
``registry``, ``patients``, ``procedures``, ``pathology``, ``hormone_history``,
``procedure_history``, ``body_measurements``, ``cancer_history`` ...). Use the
same tables for both versions; a keyword one version does not accept is
skipped and listed. Files may be CSV (read as text), Parquet, Feather or pickle.
Optional ``--columns <columns.json>`` is a ``columns=`` override map passed to
both versions (an override the version rejects is recorded as a load failure).

Run from a checkout of this repository on the server, with ``<repo>`` the git
URL of embed-data-graph (``https://github.com/beatrice-b-m/embed-data-graph.git``)
and the 0.4.0 ref being the release tag once it exists, else the release
commit::

    uv run --no-project --python 3.12 --with pandas --with pyarrow \\
        --with 'embed-data-graph @ git+<repo>@v0.3.1' \\
        python reviews/audit/release_verification.py measure --label v0.3.1 \\
        --table magview=<magview.csv> --table images=<images.csv> \\
        --table rois=<rois.csv> --table registry=<registry.csv> \\
        --out <release_out> --private <release_private>

    uv run --no-project --python 3.12 --with pandas --with pyarrow \\
        --with 'embed-data-graph @ git+<repo>@v0.4.0' \\
        python reviews/audit/release_verification.py measure --label v0.4.0 \\
        --table magview=<magview.csv> --table images=<images.csv> \\
        --table rois=<rois.csv> --table registry=<registry.csv> \\
        --out <release_out> --private <release_private>

    uv run --no-project --python 3.12 \\
        python reviews/audit/release_verification.py compare \\
        --old v0.3.1 --new v0.4.0 --out <release_out> --private <release_private>

Outputs
-------
``<release_out>/<label>/measure.json``
    One file per version, rewritten after every section (inputs, load,
    entities, issues, projection, keys), so a crash keeps every finished
    section. Rerunning a label whose ``measure.json`` finished with the same
    inputs and version does nothing; pass ``--redo`` to measure again.
``<release_out>/compare.json`` and ``compare.md``
    Side-by-side counts, time and memory, and the key-set comparison.
``<release_private>/salt`` and ``<release_private>/<label>/keys_<kind>.txt``
    Salted key digests. Never copy these off the server.

The exit status is 1 when any section failed. Memory is the process's peak
resident set size (``ru_maxrss``) after reading the inputs and after loading,
plus the current resident size after loading where ``/proc`` provides it.
Peak RSS includes the input DataFrames, so the load's own cost is the
difference between the two peaks at most.

Requires Python 3.12 and pandas (plus pyarrow for Parquet and Feather).
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import inspect
import json
import os
import platform
import resource
import secrets
import sys
import time
import traceback
from collections import Counter
from functools import partial
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, TypeVar

SCHEMA = 1
KINDS = (
    ("patient", "patients"),
    ("exam", "exams"),
    ("finding", "findings"),
    ("procedure", "procedures"),
    ("pathology", "pathology"),
    ("registry", "registry_entries"),
    ("image", "images"),
    ("roi", "rois"),
)
KEY_VARIANTS = {"procedure": ("raw", "day"), "image": ("image_id",)}

T = TypeVar("T")
Errors = List[Dict[str, Any]]


# ---------------------------------------------------------------------------
# Failure isolation and checkpoints


def error_entry(section: str, exc: BaseException) -> Dict[str, Any]:
    """Record a failure without its message, which may carry an identifier."""

    frames = traceback.extract_tb(exc.__traceback__)
    return {
        "section": section,
        "type": type(exc).__name__,
        "frames": [f"{Path(frame.filename).name}:{frame.lineno} {frame.name}" for frame in frames[-8:]],
    }


def guarded(errors: Errors, section: str, run: Callable[[], T], default: T) -> T:
    """Run one section; on failure record it, print it locally, and return ``default``."""

    try:
        return run()
    except Exception as exc:  # noqa: BLE001 - every section failure is recorded, never fatal
        errors.append(error_entry(section, exc))
        print(f"[{section}] failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return default


def empty() -> Dict[str, Any]:
    """A typed empty default for a failed section."""

    return {}


def write_json(path: Path, data: Any) -> None:
    """Write atomically, so an interrupted write never leaves a truncated checkpoint."""

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Inputs


def read_table(path: Path) -> Any:
    """Read one table by extension, keeping CSV columns as source text."""

    import pandas as pd

    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], low_memory=False)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix == ".feather":
        return pd.read_feather(path)
    if suffix in (".pkl", ".pickle"):
        return pd.read_pickle(path)
    raise ValueError(f"unsupported file type: {suffix}")


def fingerprint(tables: Dict[str, Path], columns: Optional[Path]) -> Dict[str, Any]:
    """Name, size and mtime of each input; enough to tell whether a rerun can reuse a result."""

    files = dict(tables)
    if columns is not None:
        files["--columns"] = columns
    return {name: [path.stat().st_size, int(path.stat().st_mtime)] for name, path in sorted(files.items())}


# ---------------------------------------------------------------------------
# Memory


def peak_rss_mib() -> float:
    """Peak resident set size of this process (``ru_maxrss`` is KiB on Linux, bytes on macOS)."""

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def current_rss_mib() -> Optional[float]:
    """Current resident set size from ``/proc``, or None where it is unavailable."""

    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
    except (OSError, IndexError, ValueError):
        return None
    return round(pages * os.sysconf("SC_PAGE_SIZE") / 2**20, 1)


# ---------------------------------------------------------------------------
# Version-tolerant graph reading


def projected_rows(graph: Any, name: str) -> int:
    return len(graph.records(name))


def library_version() -> str:
    import embed_data_graph

    return str(getattr(embed_data_graph, "__version__", "unknown"))


def accepted(function: Callable[..., Any]) -> set[str]:
    return set(inspect.signature(function).parameters)


def code_text(value: Any) -> Optional[str]:
    """A code or enum as plain text: ``Code.code``, ``Enum.value``, else ``str``."""

    if value is None:
        return None
    value = getattr(value, "code", value)
    value = getattr(value, "value", value)
    return str(value).strip()


def reported_day(value: Any) -> Optional[str]:
    """``YYYY-MM-DD`` for any date form both versions may store; other text as stripped."""

    if value is None:
        return None
    import pandas as pd

    text = str(value).strip()
    for parse in (
        lambda: pd.Timestamp(value),
        lambda: pd.to_datetime(text, format="%Y%m%d"),
        lambda: pd.to_datetime(text, format="%m/%d/%Y"),
    ):
        try:
            stamp = parse()
        except (ValueError, TypeError, OverflowError):
            continue
        if not pd.isna(stamp):
            return str(stamp.date())
    return text


def procedure_keys(procedure: Any) -> Dict[str, Tuple[Any, ...]]:
    identity = procedure.identity
    patient = code_text(identity.patient_id)
    kind = code_text(identity.procedure_type)
    side = code_text(identity.laterality)
    return {
        "raw": (patient, str(identity.performed_date), kind, side),
        "day": (patient, reported_day(identity.performed_date), kind, side),
    }


def image_keys(image: Any) -> Dict[str, Tuple[Any, ...]]:
    return {"image_id": (str(image.image_id).strip(),)}


def digest(salt: bytes, key: Tuple[Any, ...]) -> str:
    return hashlib.sha256(salt + json.dumps(key, default=str).encode()).hexdigest()


def write_keys(private: Path, label: str, salt: bytes, kind: str, entities: Iterable[Any],
               keys_of: Callable[[Any], Dict[str, Tuple[Any, ...]]]) -> Dict[str, Any]:
    """Write sorted digests per key variant; return counts only."""

    variants: Dict[str, set[str]] = {name: set() for name in KEY_VARIANTS[kind]}
    entity_count = 0
    for entity in entities:
        entity_count += 1
        for name, key in keys_of(entity).items():
            variants[name].add(digest(salt, key))
    summary: Dict[str, Any] = {"entities": entity_count}
    for name, values in variants.items():
        path = private / label / f"keys_{kind}_{name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(f"{value}\n" for value in sorted(values)))
        os.replace(tmp, path)
        summary[name] = {"distinct": len(values)}
    return summary


def salt_for(private: Path) -> bytes:
    """One random salt per private directory, shared by every version measured into it."""

    path = private / "salt"
    if not path.exists():
        private.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32) + "\n")
        path.chmod(0o600)
    return bytes.fromhex(path.read_text().strip())


# ---------------------------------------------------------------------------
# measure


def measure(args: argparse.Namespace) -> int:
    from embed_data_graph import load_embed

    tables = dict(args.table)
    out = args.out / args.label
    target = out / "measure.json"
    stamp = fingerprint(tables, args.columns)
    version = library_version()
    if target.exists() and not args.redo:
        previous = json.loads(target.read_text())
        if previous.get("finished") and previous.get("inputs_fingerprint") == stamp and previous.get("library_version") == version:
            print(f"{target} is complete for these inputs; pass --redo to measure again")
            return 1 if previous.get("errors") else 0

    errors: Errors = []
    result: Dict[str, Any] = {
        "schema": SCHEMA,
        "label": args.label,
        "library_version": version,
        "python": platform.python_version(),
        "platform": sys.platform,
        "inputs_fingerprint": stamp,
        "errors": errors,
        "finished": False,
    }

    def checkpoint() -> None:
        write_json(target, result)

    checkpoint()

    allowed = accepted(load_embed)
    usable = {name: path for name, path in tables.items() if name in allowed}
    result["inputs"] = {"skipped_tables": sorted(set(tables) - set(usable)), "rows": {}}
    frames: Dict[str, Any] = {}
    for name, path in sorted(usable.items()):
        frame = guarded(errors, f"read:{name}", partial(read_table, path), None)
        if frame is not None:
            frames[name] = frame
            result["inputs"]["rows"][name] = int(len(frame))
    result["memory"] = {"peak_rss_after_read_mib": peak_rss_mib()}
    checkpoint()

    options: Dict[str, Any] = {}
    if args.columns is not None:
        options["columns"] = json.loads(args.columns.read_text())
    gc.collect()
    started = time.perf_counter()
    report = guarded(errors, "load", lambda: load_embed(**frames, **options), None)
    result["load"] = {"seconds": round(time.perf_counter() - started, 2), "ok": report is not None}
    result["memory"]["peak_rss_after_load_mib"] = peak_rss_mib()
    checkpoint()
    if report is None:
        return 1

    frames.clear()
    gc.collect()
    result["memory"]["rss_after_load_without_inputs_mib"] = current_rss_mib()
    graph = report.graph

    def entities() -> Dict[str, int]:
        return {kind: len(getattr(graph, attribute)) for kind, attribute in KINDS if hasattr(graph, attribute)}

    result["entities"] = guarded(errors, "entities", entities, empty())
    result["unresolved_records"] = guarded(errors, "unresolved", lambda: len(getattr(graph, "unresolved_records", empty())), None)
    counts = getattr(report, "counts", None)
    if counts is not None:
        result["report_counts"] = guarded(
            errors, "report_counts",
            lambda: {name: {"rows": c.rows, "outside_graph": c.outside_graph} for name, c in counts.items()}, empty(),
        )
    checkpoint()

    def issue_counts() -> Dict[str, Any]:
        by_code: Counter[Tuple[str, str]] = Counter()
        for issue in report.issues:
            by_code[(str(issue.code), code_text(issue.severity) or "")] += 1
        return {
            "total": sum(by_code.values()),
            "by_code": [{"code": code, "severity": severity, "count": count}
                        for (code, severity), count in sorted(by_code.items())],
        }

    result["issues"] = guarded(errors, "issues", issue_counts, empty())
    checkpoint()

    result["projection"] = {}
    if args.skip_projection:
        result["projection"]["skipped"] = True
    elif hasattr(graph, "records"):
        import embed_data_graph.core.tabular as tabular

        names = getattr(tabular, "TABLE_NAMES", ())
        for name in names:
            started = time.perf_counter()
            rows = guarded(errors, f"projection:{name}", partial(projected_rows, graph, name), None)
            result["projection"][name] = {"rows": rows, "seconds": round(time.perf_counter() - started, 2)}
            checkpoint()
        result["memory"]["peak_rss_after_projection_mib"] = peak_rss_mib()
    else:
        result["projection"]["unavailable"] = "this version has no tabular projection"
    checkpoint()

    salt = salt_for(args.private)
    result["keys"] = {
        "procedure": guarded(errors, "keys:procedure",
                             lambda: write_keys(args.private, args.label, salt, "procedure", graph.procedures, procedure_keys), empty()),
        "image": guarded(errors, "keys:image",
                         lambda: write_keys(args.private, args.label, salt, "image", graph.images, image_keys), empty()),
    }
    result["finished"] = True
    checkpoint()
    print(f"wrote {target}")
    return 1 if errors else 0


# ---------------------------------------------------------------------------
# compare


def read_keys(private: Path, label: str, kind: str, variant: str) -> Optional[set[str]]:
    path = private / label / f"keys_{kind}_{variant}.txt"
    if not path.exists():
        return None
    return set(path.read_text().split())


def delta(old: Any, new: Any) -> Optional[float]:
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return round(new - old, 1) if isinstance(old, float) or isinstance(new, float) else new - old
    return None


def side_by_side(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    names = sorted(set(old) | set(new))
    return {name: {"old": old.get(name), "new": new.get(name),
                   "delta": delta(old.get(name), new.get(name))}
            for name in names}


def compare(args: argparse.Namespace) -> int:
    old = json.loads((args.out / args.old / "measure.json").read_text())
    new = json.loads((args.out / args.new / "measure.json").read_text())

    def issue_map(measurement: Dict[str, Any]) -> Dict[str, int]:
        return {f"{row['code']} ({row['severity']})": row["count"] for row in measurement.get("issues", empty()).get("by_code", [])}

    keys: Dict[str, Any] = {}
    for kind, variants in KEY_VARIANTS.items():
        for variant in variants:
            a = read_keys(args.private, args.old, kind, variant)
            b = read_keys(args.private, args.new, kind, variant)
            if a is None or b is None:
                keys[f"{kind}:{variant}"] = {"missing": [label for label, s in ((args.old, a), (args.new, b)) if s is None]}
                continue
            keys[f"{kind}:{variant}"] = {"old": len(a), "new": len(b), "both": len(a & b),
                                         "only_old": len(a - b), "only_new": len(b - a)}

    result = {
        "schema": SCHEMA,
        "old": {k: old.get(k) for k in ("label", "library_version", "python", "finished")},
        "new": {k: new.get(k) for k in ("label", "library_version", "python", "finished")},
        "same_inputs": old.get("inputs_fingerprint") == new.get("inputs_fingerprint"),
        "skipped_tables": {"old": old.get("inputs", empty()).get("skipped_tables"), "new": new.get("inputs", empty()).get("skipped_tables")},
        "input_rows": side_by_side(old.get("inputs", empty()).get("rows", empty()), new.get("inputs", empty()).get("rows", empty())),
        "entities": side_by_side(old.get("entities", empty()), new.get("entities", empty())),
        "unresolved_records": {"old": old.get("unresolved_records"), "new": new.get("unresolved_records")},
        "projection_rows": {name: value.get("rows") for name, value in new.get("projection", empty()).items() if isinstance(value, dict)},
        "issues_total": {"old": old.get("issues", empty()).get("total"), "new": new.get("issues", empty()).get("total")},
        "issues": side_by_side(issue_map(old), issue_map(new)),
        "load_seconds": {"old": old.get("load", empty()).get("seconds"), "new": new.get("load", empty()).get("seconds")},
        "memory_mib": side_by_side(old.get("memory", empty()), new.get("memory", empty())),
        "keys": keys,
        "errors": {"old": old.get("errors", []), "new": new.get("errors", [])},
    }
    write_json(args.out / "compare.json", result)
    (args.out / "compare.md").write_text(markdown(result))
    print(f"wrote {args.out / 'compare.json'} and compare.md")
    return 1 if result["errors"]["old"] or result["errors"]["new"] or not result["same_inputs"] else 0


def markdown(result: Dict[str, Any]) -> str:
    old, new = result["old"], result["new"]
    lines = [
        f"# Release verification: {old['label']} ({old['library_version']}) vs {new['label']} ({new['library_version']})",
        "",
        f"Same inputs: {result['same_inputs']}. Load seconds: {result['load_seconds']['old']} → {result['load_seconds']['new']}.",
        f"Unresolved records: {result['unresolved_records']['old']} → {result['unresolved_records']['new']}.",
        f"Issues: {result['issues_total']['old']} → {result['issues_total']['new']}.",
        f"Inputs skipped as unsupported: old {result['skipped_tables']['old']}, new {result['skipped_tables']['new']}.",
        "",
    ]

    def table(title: str, rows: Dict[str, Dict[str, Any]]) -> None:
        lines.extend([f"## {title}", "", "| name | old | new | delta |", "| --- | ---: | ---: | ---: |"])
        lines.extend(f"| {name} | {row['old']} | {row['new']} | {row['delta']} |" for name, row in rows.items())
        lines.append("")

    table("Input rows", result["input_rows"])
    table("Entities", result["entities"])
    table("Memory (MiB)", result["memory_mib"])
    table("Issues by code", result["issues"])
    lines.extend(["## Natural keys (counts only)", "", "| key | old | new | both | only old | only new |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for name, row in result["keys"].items():
        if "missing" in row:
            lines.append(f"| {name} | missing for {', '.join(row['missing'])} | | | | |")
        else:
            lines.append(f"| {name} | {row['old']} | {row['new']} | {row['both']} | {row['only_old']} | {row['only_new']} |")
    lines.extend(["", "## Projection rows (new)", "", "| table | rows |", "| --- | ---: |"])
    lines.extend(f"| {name} | {rows} |" for name, rows in result["projection_rows"].items())
    failures = [(side, e) for side in ("old", "new") for e in result["errors"][side]]
    lines.extend(["", f"## Failures ({len(failures)})", ""])
    lines.extend(f"- {side}: `{e['section']}` {e['type']}" for side, e in failures)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI


def table_spec(text: str) -> Tuple[str, Path]:
    name, sep, path = text.partition("=")
    if not sep or not name or not path:
        raise argparse.ArgumentTypeError("expected KEYWORD=PATH")
    return name.strip(), Path(path).expanduser()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("measure", help="load the inputs with the installed version and record aggregates")
    run.add_argument("--label", required=True, help="output subdirectory, e.g. v0.3.1")
    run.add_argument("--table", action="append", type=table_spec, required=True, metavar="KEYWORD=PATH")
    run.add_argument("--columns", type=Path, help="JSON columns= override map for load_embed")
    run.add_argument("--out", type=Path, required=True, help="aggregate output directory (safe to share)")
    run.add_argument("--private", type=Path, required=True, help="key-digest directory (stays on the server)")
    run.add_argument("--skip-projection", action="store_true", help="do not count projected table rows")
    run.add_argument("--redo", action="store_true", help="measure again even if a finished result exists")

    diff = commands.add_parser("compare", help="compare two measured labels; counts only")
    diff.add_argument("--old", required=True)
    diff.add_argument("--new", required=True)
    diff.add_argument("--out", type=Path, required=True)
    diff.add_argument("--private", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "measure":
        if args.private.resolve() == args.out.resolve() or args.out.resolve() in args.private.resolve().parents:
            parser.error("--private must not be inside --out, which is meant to leave the server")
        return measure(args)
    return compare(args)


if __name__ == "__main__":
    sys.exit(main())
