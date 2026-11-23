"""EMBED coverage audit (review item C0, with Q-A1 folded in).

Profiles EMBED tables so the embed-data-graph refactor can decide which
columns to parse, which object level each column belongs to, and which value
forms the parsers must accept. Run it on the server that holds the data and
return the output directory to the review.

Output policy
-------------
Only aggregate statistics are written:

* identifier-like columns (patient, accession, path, UID, name, date-of-birth
  and similar, plus any near-unique text column) get counts and masked format
  patterns only, never values;
* low-cardinality coded columns get value counts;
* every other column gets masked format patterns (digits become ``9``, runs of
  letters become ``A``) and, for numeric columns, a min/median/max summary.

No row-level data is written.

Usage
-----
    python embed_coverage_audit.py \
        --table magview=/path/to/magview_all_cohorts_pacs_v2_anon.csv \
        --table images=/path/to/metadata_all_cohorts_v1c.csv \
        --table mr=/path/to/mr_metadata.parquet \
        --out audit_out/ [--sample-patients 20000] [--max-levels 60]

Table names that match ``load_embed`` keywords (``patients``, ``exams``,
``findings``, ``images``, ``rois``, ``magview``, ``registry``,
``procedures``, ``pathology`` and the history tables) are compared with the
library's default column bindings, if ``embed_data_graph`` is importable. Any
other name is profiled without that comparison.

Inputs may be CSV, Parquet, Feather or pickle; the format is chosen by file
extension. If ``mammo_aligner`` is importable and the image columns are
present, the audit also compares the Patient Orientation and Field of View
alignment per manufacturer (Q-A1).

Requires Python 3.9+ and pandas.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

IDENTIFIER_PATTERN = re.compile(
    r"(empi|^acc|_acc|accession|mrn|path|uid|sop|filler|patient_?id|name|address|"
    r"birth|dob|ssn|phone|png_filename|png_folder)",
    re.IGNORECASE,
)
PATIENT_KEYS = ("empi_anon", "empi", "PatientID")
EXAM_KEYS = ("acc_anon", "acc", "AccessionNumber")
FINDING_NUMBER = ("numfind",)
IMAGE_KEYS = ("anon_dicom_path", "orig_dicom_path", "original_dicom_path", "SOPInstanceUID")
SERIES_KEYS = ("SeriesInstanceUID_anon", "SeriesInstanceUID")
ALIGNMENT_COLUMNS = (
    "PatientOrientation",
    "FieldOfViewRotation",
    "FieldOfViewHorizontalFlip",
    "FieldOfViewOrigin",
    "ImageLateralityFinal",
    "ImageLaterality",
    "Laterality",
    "ViewPosition",
    "Manufacturer",
    "ManufacturerModelName",
    "PixelSpacing",
    "ImagerPixelSpacing",
    "ContentTime",
    "ProtocolName",
    "FinalImageType",
)
GRAIN_MAPS_FOR_MAGVIEW = ("patients", "exams", "findings", "procedures", "pathology", "magview")


def read_table(path: Path) -> pd.DataFrame:
    """Read one table by extension, keeping every column as source text where possible."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], low_memory=False)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix == ".feather":
        return pd.read_feather(path)
    if suffix in (".pkl", ".pickle"):
        return pd.read_pickle(path)
    raise SystemExit(f"Unsupported file type for {path.name}: {suffix}")


def first_present(df: pd.DataFrame, names: Sequence[str]) -> Optional[str]:
    return next((name for name in names if name in df.columns), None)


def sample_by_patient(df: pd.DataFrame, n_patients: Optional[int], seed: int = 0) -> pd.DataFrame:
    """Keep every row of a random subset of patients so within-patient structure survives."""
    key = first_present(df, PATIENT_KEYS)
    if not n_patients or key is None:
        return df
    patients = pd.Series(df[key].dropna().unique())
    if len(patients) <= n_patients:
        return df
    chosen = set(patients.sample(n=n_patients, random_state=seed))
    return df[df[key].isin(chosen)]


def mask(value: Any, limit: int = 60) -> str:
    """Format pattern: each digit becomes 9, each run of letters becomes A."""
    text = str(value)
    text = re.sub(r"[0-9]", "9", text)
    text = re.sub(r"[A-Za-z]+", "A", text)
    return text[:limit] + ("…" if len(text) > limit else "")


def is_identifier(column: str, series: pd.Series) -> bool:
    if IDENTIFIER_PATTERN.search(column):
        return True
    non_null = series.dropna()
    if len(non_null) < 50 or non_null.map(type).eq(str).mean() < 0.9:
        return False
    return non_null.nunique() / len(non_null) > 0.9


def numeric_view(series: pd.Series) -> Optional[pd.Series]:
    parsed = pd.to_numeric(series.dropna(), errors="coerce")
    if len(parsed) == 0 or parsed.isna().mean() > 0.01:
        return None
    return parsed


def library_bindings(table: str) -> Dict[str, List[str]]:
    """Physical column -> semantic names that embed_data_graph binds by default."""
    try:
        from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS
    except Exception:
        return {}
    names = GRAIN_MAPS_FOR_MAGVIEW if table == "magview" else (table,)
    bound: Dict[str, List[str]] = {}
    for name in names:
        for semantic, physical in DEFAULT_COLUMNS.get(name, {}).items():
            if physical:
                bound.setdefault(physical, []).append(f"{name}.{semantic}")
    return bound


def level_keys(df: pd.DataFrame) -> List[Tuple[str, List[str]]]:
    """Candidate object levels whose key columns exist in this table, coarse to fine."""
    levels: List[Tuple[str, List[str]]] = []
    patient = first_present(df, PATIENT_KEYS)
    exam = first_present(df, EXAM_KEYS)
    if patient:
        levels.append(("patient", [patient]))
    if exam:
        levels.append(("exam", [exam]))
    series = first_present(df, SERIES_KEYS)
    if series:
        levels.append(("series", [series]))
    if exam and "numfind" in df.columns:
        side = first_present(df, ("side",))
        levels.append(("finding", [exam, "numfind"] + ([side] if side else [])))
    image = first_present(df, IMAGE_KEYS)
    if image:
        levels.append(("image", [image]))
    return levels


def constancy(df: pd.DataFrame, levels: List[Tuple[str, List[str]]], columns: List[str]) -> Dict[str, Dict[str, float]]:
    """Share of multi-row groups in which a column holds at most one distinct non-null value."""
    result: Dict[str, Dict[str, float]] = {column: {} for column in columns}
    for level, keys in levels:
        grouped = df.dropna(subset=keys).groupby(keys, sort=False)
        sizes = grouped.size()
        multi = sizes[sizes > 1].index
        if len(multi) == 0:
            # One row per key: this level is the table's grain, so every column is
            # trivially constant within it.
            for column in columns:
                result[column][level] = 1.0
            continue
        distinct = grouped[columns].nunique(dropna=True).loc[multi]
        for column in columns:
            result[column][level] = round(float((distinct[column] <= 1).mean()), 4)
    return result


def suggested_level(scores: Dict[str, float], threshold: float = 0.99) -> Optional[str]:
    """Coarsest level at which the column is (almost) constant."""
    for level, score in scores.items():
        if score >= threshold:
            return level
    return None


def profile_column(column: str, series: pd.Series, n_rows: int, max_levels: int) -> Dict[str, Any]:
    non_null = series.dropna()
    info: Dict[str, Any] = {
        "dtype": str(series.dtype),
        "null_fraction": round(1 - len(non_null) / n_rows, 4) if n_rows else None,
        "n_distinct": int(non_null.nunique()),
        "identifier_like": is_identifier(column, series),
    }
    if len(non_null) == 0:
        return info
    patterns = Counter(non_null.map(mask))
    info["patterns_top"] = patterns.most_common(15)
    info["n_patterns"] = len(patterns)
    if info["identifier_like"]:
        info["patterns_top"] = patterns.most_common(5)
        return info
    numbers = numeric_view(non_null)
    if numbers is not None:
        info["numeric"] = {
            "min": float(numbers.min()),
            "median": float(numbers.median()),
            "max": float(numbers.max()),
            "integer_fraction": round(float((numbers == numbers.round()).mean()), 4),
        }
    text_lengths = non_null.astype(str).str.len()
    if info["n_distinct"] <= max_levels and text_lengths.max() <= 64:
        info["values"] = [[str(k), int(v)] for k, v in non_null.astype(str).value_counts().items()]
    return info


def crosstab(df: pd.DataFrame, columns: Sequence[str], top: int = 80) -> List[List[Any]]:
    present = [c for c in columns if c in df.columns]
    if len(present) < 2:
        return []
    counts = df[present].astype(str).value_counts(dropna=False).head(top)
    return [[*map(str, key), int(n)] for key, n in counts.items()]


def alignment_check(df: pd.DataFrame) -> Dict[str, Any]:
    """Q-A1: value forms plus orientation-vs-FOV agreement by manufacturer (needs mammo_aligner)."""
    report: Dict[str, Any] = {
        "present_columns": [c for c in ALIGNMENT_COLUMNS if c in df.columns],
        "manufacturer_x_fov": crosstab(df, ["Manufacturer", "FieldOfViewRotation", "FieldOfViewHorizontalFlip"]),
        "manufacturer_x_view_x_orientation": crosstab(df, ["Manufacturer", "ViewPosition", "PatientOrientation"]),
        "manufacturer_x_image_type": crosstab(df, ["Manufacturer", "FinalImageType"]),
    }
    if "PatientOrientation" in df.columns:
        forms = df["PatientOrientation"].dropna().astype(str).map(
            lambda v: "literal_list" if v.strip().startswith("[") else "backslash" if "\\" in v else "other"
        )
        report["patient_orientation_forms"] = forms.value_counts().to_dict()
    try:
        from mammo_aligner import Alignment, Edge
    except Exception as exc:
        report["mammo_aligner"] = f"not importable ({type(exc).__name__}); agreement check skipped"
        return report
    needed = ["PatientOrientation", "ImageLateralityFinal", "ViewPosition",
              "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "Manufacturer"]
    if not all(c in df.columns for c in needed):
        report["mammo_aligner"] = "required columns missing; agreement check skipped"
        return report

    def status(alignment: Any) -> str:
        if not alignment.is_known:
            return "unknown"
        return "known" if alignment.chest_wall in (Edge.LEFT, Edge.RIGHT) else "rotated"

    def outcome(row: pd.Series) -> str:
        lat = row["ImageLateralityFinal"]
        by_o = Alignment.from_orientation(row["PatientOrientation"], lat)
        by_f = Alignment.from_fov(row["FieldOfViewRotation"], row["FieldOfViewHorizontalFlip"], lat,
                                  row["ViewPosition"], row["Manufacturer"])
        o, f = status(by_o), status(by_f)
        if o == f == "known":
            if by_o == by_f:
                return "agree"
            if by_o.chest_wall is by_f.chest_wall:
                return "disagree: superior only"
            if by_o.superior is by_f.superior:
                return "disagree: chest wall only"
            return "disagree: both"
        return f"orientation {o} / fov {f}"

    rows = df[needed + [c for c in ("FinalImageType",) if c in df.columns]].copy()
    rows["outcome"] = rows.apply(outcome, axis=1)
    group = ["Manufacturer"] + (["FinalImageType"] if "FinalImageType" in rows.columns else []) + ["outcome"]
    counts = rows[group].astype(str).value_counts()
    report["mammo_aligner_agreement"] = [[*key, int(n)] for key, n in counts.items()]
    return report


def audit_table(name: str, path: Path, sample_patients: Optional[int], max_levels: int) -> Dict[str, Any]:
    df = sample_by_patient(read_table(path), sample_patients)
    n_rows = len(df)
    bindings = library_bindings(name)
    levels = level_keys(df)
    columns = list(df.columns)
    level_scores = constancy(df, levels, columns) if levels else {c: {} for c in columns}
    report: Dict[str, Any] = {
        "file": path.name,
        "rows_profiled": n_rows,
        "n_columns": len(columns),
        "levels_detected": {level: keys for level, keys in levels},
        "library_comparison": bool(bindings),
        "columns": {},
    }
    for column in columns:
        info = profile_column(column, df[column], n_rows, max_levels)
        info["constancy_by_level"] = level_scores.get(column, {})
        info["suggested_level"] = suggested_level(info["constancy_by_level"])
        info["bound_by_library"] = bindings.get(column, [])
        report["columns"][column] = info
    if bindings:
        report["library_bound_but_absent"] = sorted(set(bindings) - set(columns))
    if any(c in df.columns for c in ("PatientOrientation", "FieldOfViewRotation")):
        report["alignment"] = alignment_check(df)
    return report


def markdown_summary(results: Dict[str, Any]) -> str:
    lines = ["# EMBED coverage audit summary", ""]
    for name, table in results["tables"].items():
        lines += [f"## {name} (`{table['file']}`)", "",
                  f"Rows profiled: {table['rows_profiled']}; columns: {table['n_columns']}; "
                  f"levels: {', '.join(table['levels_detected']) or 'none detected'}", "",
                  "| column | null % | distinct | suggested level | bound by library | identifier-like |",
                  "|---|---|---|---|---|---|"]
        for column, info in table["columns"].items():
            null = "" if info["null_fraction"] is None else f"{100 * info['null_fraction']:.1f}"
            bound = ", ".join(info["bound_by_library"]) or ("—" if table["library_comparison"] else "n/a")
            lines.append(f"| `{column}` | {null} | {info['n_distinct']} | {info['suggested_level'] or '—'} "
                         f"| {bound} | {'yes' if info['identifier_like'] else ''} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", action="append", required=True, metavar="NAME=PATH",
                        help="table to profile; repeat for each table")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--sample-patients", type=int, default=None,
                        help="profile every row of N random patients per table (default: all rows)")
    parser.add_argument("--max-levels", type=int, default=60,
                        help="largest distinct count for which non-identifier values are listed")
    args = parser.parse_args(argv)

    results: Dict[str, Any] = {"tables": {}}
    for spec in args.table:
        name, _, path = spec.partition("=")
        if not path:
            raise SystemExit(f"--table expects NAME=PATH, got {spec!r}")
        print(f"profiling {name} ...", flush=True)
        results["tables"][name] = audit_table(name, Path(path), args.sample_patients, args.max_levels)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "coverage_audit.json").write_text(json.dumps(results, indent=1, default=str))
    (args.out / "coverage_audit.md").write_text(markdown_summary(results))
    print(f"wrote {args.out / 'coverage_audit.json'} and {args.out / 'coverage_audit.md'}")


if __name__ == "__main__":
    main()
