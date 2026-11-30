"""EMBED coverage audit (review items C0, CORE2-0 and ID-1, with Q-A1 folded in).

Profiles EMBED tables so the embed-data-graph refactor can decide which
columns to parse, which object level each column belongs to, how anonymized
and original (PHI) columns pair up, and which value forms the parsers must
accept. Run it once on the server that holds the data and return the output
directory to the review.

Output policy
-------------
Only aggregate statistics and column names are written; no row-level data.

* Identifier-like columns (patient, accession, path, UID, name and similar,
  plus any near-unique text column) get counts and masked format patterns
  only, never values.
* Date, time, age and birth columns get masked format patterns only, never
  values. They may be PHI in original-space tables.
* Other low-cardinality coded columns get value counts. Every other column
  gets masked format patterns (each digit becomes ``9``, each run of letters
  becomes ``A``) and, for numeric columns, a min/median/max summary.
* Identity pairing checks report counts only.

Usage
-----
    python embed_coverage_audit.py \
        --table magview@v2=/path/to/magview_all_cohorts_pacs_v2_anon.csv \
        --table magview_phi_anon@v2=/path/to/magview_..._phi_anon.csv \
        --table images@v1c=/path/to/metadata_all_cohorts_v1c.csv \
        --table mr@v2=/path/to/mr_metadata.parquet \
        --out audit_out/ [--sample-patients 20000]

Each ``--table`` is ``NAME[@RELEASE]=PATH``. Table names that match
``load_embed`` keywords (``patients``, ``exams``, ``findings``, ``images``,
``rois``, ``magview``, ``registry``, ``procedures``, ``pathology`` and the
history tables) are compared with the library's default bindings when
``embed_data_graph`` is importable. A name that starts with one of those
keywords (for example ``magview_phi_anon``) is compared with that keyword's
bindings.

Optional:

* ``--level TABLE:NAME=COL1,COL2`` adds or overrides a level key for one table.
  An example is a pathology key for MagView.
* ``--pair TABLE:ANON=ORIG`` declares an anonymized/original column pair
  beyond the default rule (strip ``_anon``) and the built-in exceptions.
* ``--same-column A.COL=B.COL`` declares that two differently named columns in
  two tables mean the same thing, for the cross-table agreement check.
* ``--version TABLE=phi|anon|phi_anon`` declares a table's identity version,
  which is compared with the detected one. Pass it for every table whose
  version you know.

Identity-space checks (identity-spaces §7.3) report counts and column names
only: pairing outcomes, date-offset constancy per patient (never the offsets),
age top-coding (never the ages), which space each DICOM tag-named column
holds, and the cohort path layout.

Inputs may be CSV, Parquet, Feather or pickle; the format is chosen by file
extension. If ``mammo_aligner`` is importable and the image columns are
present, the audit also compares Patient Orientation and Field of View
alignment per manufacturer (Q-A1).

Outputs, written to ``--out``:

* ``coverage_audit.json``: everything.
* ``coverage_audit.md``: a readable summary.
* ``column_levels.json``: per-column level evidence, in the format the
  planned column-map generator reads.
* ``identity_spaces.json``: identity evidence per table, plus the proposed
  ``PHI_EXCEPTIONS`` seed and crosswalk coverage.
* ``tables/NAME.json``: one checkpoint per table, written as soon as that
  table finishes; ``tables/_agreement/A~B.json`` one per table pair compared;
  ``tables/_cross_table.json`` holds the last cross-table results.

The four summary files are rewritten after every table, so they always reflect
the tables finished so far.

Failures and resuming
---------------------
A failure costs only the part that failed. Each column profile, constancy
level, identity check, alignment check, stack check and cross-table
comparison runs on its own; an exception there is recorded under the table's
``errors`` (section, exception type, message, traceback) and printed, and the
audit continues. A table that cannot be read or audited at all is recorded
with a ``fatal_error``.

Rerunning the same command reuses every table checkpoint whose file (path,
size, modification time) and table options are unchanged and that has no
fatal error. Tables that failed are profiled again. Use ``--redo NAME`` to
reprofile chosen tables, ``--retry-errors`` to reprofile tables with any
recorded error, and ``--skip-cross-table`` to skip the cross-table checks (and
the rereading of reused tables they need), for example when rechecking one
table; the previous cross-table results are then kept. The exit status is 1
when anything failed.

Cells holding lists, arrays, dicts or sets (multi-valued DICOM tags in pickled
or Parquet tables) are converted to tuples before profiling; the affected
columns and cell counts are reported under ``container_columns``.

Requires Python 3.9+ and pandas.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, TypeVar

import numpy as np
import pandas as pd

IDENTIFIER_PATTERN = re.compile(
    r"(empi|^acc|_acc|accession|mrn|_path$|^path$|_path_|uid|sop|filler|patient_?id|name|address|"
    r"phone|ssn|png_filename|png_folder|^id$|_id$)",
    re.IGNORECASE,
)
# "age" only as a word or suffix: a bare substring also matched Image*, stage, language and
# compression columns and hid their value lists in the C0 run.
SENSITIVE_TIME_PATTERN = re.compile(r"(date|time|birth|dob|year|(^|_)age(_|$)|[a-z]age(_anon)?$|Age$|age_at)",
                                    re.IGNORECASE)
NOT_TIME_OR_AGE = re.compile(r"image|stage|language|compression|average|percentage|voltage|dosage", re.IGNORECASE)
PATIENT_KEYS = ("empi_anon", "empi", "PatientID_anon", "PatientID")
EXAM_KEYS = ("acc_anon", "AccessionNumber_anon", "accession", "acc", "AccessionNumber")
IMAGE_KEYS = ("anon_dicom_path", "orig_dicom_path", "original_dicom_path", "SOPInstanceUID_anon", "SOPInstanceUID")
SERIES_KEYS = ("SeriesInstanceUID_anon", "SeriesInstanceUID")
PROCEDURE_DATE_KEYS = ("procdate_anon", "procdate")
REGISTRY_KEYS = ("cancer_outcome_registry_id", "registry_id")
LEVEL_ORDER = ("patient", "exam", "procedure", "registry", "series", "finding_no_side", "finding", "image")
# The nested hierarchy used for suggested_level. Procedure, registry and custom
# levels are side groupings (not nested under exam or finding), so they are
# reported as evidence only and never chosen as the suggestion.
MAIN_CHAIN = ("patient", "exam", "finding_no_side", "finding", "series", "image")
LIBRARY_TABLES = (
    "patients", "exams", "findings", "images", "rois", "magview", "registry", "procedures", "pathology",
    "hormone_history", "procedure_history", "cancer_history", "body_measurements",
)
GRAIN_MAPS_FOR_MAGVIEW = ("patients", "exams", "findings", "procedures", "pathology", "magview")
ALIGNMENT_COLUMNS = (
    "PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "FieldOfViewOrigin",
    "ImageLateralityFinal", "ImageLaterality", "Laterality", "ViewPosition", "Manufacturer",
    "ManufacturerModelName", "PixelSpacing", "ImagerPixelSpacing", "ContentTime", "ProtocolName",
    "FinalImageType",
)
# Anonymized -> original candidates beyond the "strip _anon" rule (maintainer, O3).
# Keys are lower-case; matching is case-insensitive (DATE_OF_DIAGNOSIS_ANON included).
PAIR_EXCEPTIONS = {
    "acc_anon": ("accession",),
    "accessionnumber_anon": ("AccessionNumber", "accession"),
    "anon_dicom_path": ("orig_dicom_path", "original_dicom_path"),
}
ANON_SUFFIX = re.compile(r"_anon$", re.IGNORECASE)
# Strong original-space evidence for version detection. DICOM tag names
# (PatientID, AccessionNumber, ...) are deliberately excluded: anonymized
# metadata tables carry them with anonymized values (§4.2.3 of identity-spaces).
ORIGINAL_EVIDENCE = re.compile(r"^(empi|accession|mrn|orig_dicom_path|original_dicom_path)$", re.IGNORECASE)
DICOM_TAG_IDENTIFIERS = ("PatientID", "AccessionNumber", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID")
DATE_PATTERNS = {"9999-99-99", "99/99/9999", "9/9/9999", "99/9/9999", "9/99/9999", "99999999",
                 "9999-99-99 99:99:99", "9999-99-99A99:99:99"}
COHORT_PATH = re.compile(r"cohort\d+/[^/]+/[^/]+/[^/]+/[^/]+\.dcm$", re.IGNORECASE)
DEFAULT_SAME_COLUMNS = (("studydate_anon", "study_date_anon"),)


# ---------------------------------------------------------------------------
# Reading and small helpers


def read_table(path: Path) -> pd.DataFrame:
    """Read one table by extension, keeping CSV columns as source text."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], low_memory=False)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix == ".feather":
        return pd.read_feather(path)
    if suffix in (".pkl", ".pickle"):
        return pd.read_pickle(path)
    raise ValueError(f"Unsupported file type for {path.name}: {suffix}")


# ---------------------------------------------------------------------------
# Failure isolation

T = TypeVar("T")
Errors = List[Dict[str, str]]


def error_entry(section: str, exc: BaseException) -> Dict[str, str]:
    """One recorded failure; the message is truncated so it cannot carry much row data."""
    message = str(exc)
    return {
        "section": section,
        "error": f"{type(exc).__name__}: {message[:300]}{'…' if len(message) > 300 else ''}",
        "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__, limit=-4)),
    }


def guarded(errors: Errors, section: str, run: Callable[[], T], default: T) -> T:
    """Run one audit section; on failure record it, print it and return ``default``."""
    try:
        return run()
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:  # MemoryError included: one section must not end the run
        entry = error_entry(section, exc)
        errors.append(entry)
        print(f"  ! {section} failed: {entry['error']}", file=sys.stderr, flush=True)
        return default


# ---------------------------------------------------------------------------
# Container cells (lists, arrays, dicts, sets)


def _unhashable(value: Any) -> bool:
    try:
        hash(value)
        return False
    except TypeError:
        return True


def freeze(value: Any) -> Any:
    """A hashable stand-in for a container cell: lists and arrays become tuples."""
    if isinstance(value, dict):
        return tuple(sorted(((str(k), freeze(v)) for k, v in value.items()), key=repr))
    if isinstance(value, (set, frozenset)):
        return tuple(sorted((freeze(v) for v in value), key=repr))
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):  # NumPy arrays and scalars
        return freeze(tolist())
    return value if not _unhashable(value) else repr(value)


def make_hashable(df: pd.DataFrame) -> Dict[str, int]:
    """Replace unhashable cells in place; return {column: cells converted}."""
    converted: Dict[str, int] = {}
    for position, column in enumerate(df.columns):
        series = df.iloc[:, position]
        if series.dtype != object:
            continue
        try:
            series.nunique(dropna=True)  # fast C path; raises only when a cell is unhashable
            continue
        except TypeError:
            pass
        values = series.to_numpy(dtype=object, copy=True)
        changed = 0
        for i, value in enumerate(values):
            if _unhashable(value):
                values[i] = freeze(value)
                changed += 1
        converted[str(column)] = changed
        df.isetitem(position, pd.Series(values, index=df.index, dtype=object))
    return converted


def load_table(path: Path, sample_patients: Optional[int]) -> Tuple[pd.DataFrame, Dict[str, int]]:
    # A pickled frame may carry a non-unique index (concatenated batches); positional work needs a clean one.
    df = sample_by_patient(read_table(path).reset_index(drop=True), sample_patients)
    if not df.columns.is_unique:
        duplicated = sorted({str(c) for c in df.columns[df.columns.duplicated()]})
        raise ValueError(f"duplicate column names: {duplicated}")
    containers = make_hashable(df)
    return df, containers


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
    text = re.sub(r"[A-Za-z]+", "A", re.sub(r"[0-9]", "9", str(value)))
    return text[:limit] + ("…" if len(text) > limit else "")


def is_identifier(column: str, series: pd.Series) -> bool:
    if IDENTIFIER_PATTERN.search(column):
        return True
    non_null = series.dropna()
    if len(non_null) < 50 or non_null.map(type).eq(str).mean() < 0.9:
        return False
    return non_null.nunique() / len(non_null) > 0.9


def is_sensitive_time(column: str) -> bool:
    if re.search(r"live_?births", column, re.IGNORECASE):
        return False  # a count, not a birth date
    if NOT_TIME_OR_AGE.search(column) and not re.search(r"date|time|birth", column, re.IGNORECASE):
        return False
    return bool(SENSITIVE_TIME_PATTERN.search(column))


def numeric_view(series: pd.Series) -> Optional[pd.Series]:
    parsed = pd.to_numeric(series.dropna(), errors="coerce")
    if len(parsed) == 0 or parsed.isna().mean() > 0.01:
        return None
    return parsed


def normalized_text(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip()


def library_bindings(table: str) -> Dict[str, List[str]]:
    """Physical column -> semantic names that embed_data_graph binds by default."""
    try:
        from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS
    except Exception:
        return {}
    base = next((name for name in sorted(LIBRARY_TABLES, key=len, reverse=True) if table.startswith(name)), None)
    if base is None:
        return {}
    names = GRAIN_MAPS_FOR_MAGVIEW if base == "magview" else (base,)
    bound: Dict[str, List[str]] = {}
    for name in names:
        for semantic, physical in DEFAULT_COLUMNS.get(name, {}).items():
            if physical:
                bound.setdefault(physical, []).append(f"{name}.{semantic}")
    return bound


# ---------------------------------------------------------------------------
# Levels and constancy (CORE2-0)


def level_keys(df: pd.DataFrame, overrides: Dict[str, List[str]]) -> List[Tuple[str, List[str]]]:
    """Candidate object levels whose key columns exist in this table, coarse to fine."""
    found: Dict[str, List[str]] = {}
    patient = first_present(df, PATIENT_KEYS)
    exam = first_present(df, EXAM_KEYS)
    if patient:
        found["patient"] = [patient]
    if exam:
        found["exam"] = [exam]
    procdate = first_present(df, PROCEDURE_DATE_KEYS)
    if patient and procdate:
        found["procedure"] = [patient, procdate] + [c for c in ("type", "bside") if c in df.columns]
    registry = first_present(df, REGISTRY_KEYS)
    if patient and registry:
        found["registry"] = [patient, registry]
    series = first_present(df, SERIES_KEYS)
    if series:
        found["series"] = [series]
    if exam and "numfind" in df.columns:
        found["finding_no_side"] = [exam, "numfind"]
        if "side" in df.columns:
            found["finding"] = [exam, "numfind", "side"]
    image = first_present(df, IMAGE_KEYS)
    if image:
        found["image"] = [image]
    for name, keys in overrides.items():
        missing = [k for k in keys if k not in df.columns]
        if missing:
            print(f"  level {name!r} skipped: missing columns {missing}")
            continue
        found[name] = keys
    ordered = [name for name in LEVEL_ORDER if name in found] + [n for n in found if n not in LEVEL_ORDER]
    return [(name, found[name]) for name in ordered]


def constancy(df: pd.DataFrame, levels: List[Tuple[str, List[str]]], columns: List[str],
              errors: Optional[Errors] = None) -> Dict[str, Dict[str, float]]:
    """Share of multi-row groups in which a column holds at most one distinct non-null value.

    Each level is computed on its own; if the all-columns pass fails, the level
    is retried one column at a time so only the failing columns lose a score.
    """
    errors = [] if errors is None else errors
    result: Dict[str, Dict[str, float]] = {column: {} for column in columns}

    def one_level(level: str, keys: List[str]) -> None:
        grouped = df.dropna(subset=keys).groupby(keys, sort=False)
        sizes = grouped.size()
        multi = sizes[sizes > 1].index
        if len(multi) == 0:
            # One row per key: this level is the table's grain, so every column is
            # trivially constant within it.
            for column in columns:
                result[column][level] = 1.0
            return
        try:
            distinct = grouped[columns].nunique(dropna=True).loc[multi]
            per_column = {column: distinct[column] for column in columns}
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException:
            per_column = {}
            for column in columns:
                counts = guarded(errors, f"constancy[{level}].{column}",
                                 lambda: grouped[column].nunique(dropna=True).loc[multi], None)
                if counts is not None:
                    per_column[column] = counts
        for column, counts in per_column.items():
            result[column][level] = round(float((counts <= 1).mean()), 4)

    for level, keys in levels:
        guarded(errors, f"constancy[{level}]", lambda: one_level(level, keys), None)
    return result


def suggested_level(scores: Dict[str, float], threshold: float = 0.99) -> Optional[str]:
    """Coarsest level of the nested main chain at which the column is (almost) constant."""
    for level in MAIN_CHAIN:
        if level in scores and scores[level] >= threshold:
            return level
    return None


def side_levels(scores: Dict[str, float], threshold: float = 0.99) -> List[str]:
    """Non-nested groupings (procedure, registry, custom) at which the column is constant."""
    return [level for level in scores if level not in MAIN_CHAIN and scores[level] >= threshold]


def patient_at_exam(scores: Dict[str, float], threshold: float = 0.99) -> bool:
    """Varies within patient but is constant within exam (e.g. age at study)."""
    return scores.get("exam", 0.0) >= threshold and scores.get("patient", 1.0) < threshold


# ---------------------------------------------------------------------------
# Column profiles


def profile_column(column: str, series: pd.Series, n_rows: int, max_levels: int) -> Dict[str, Any]:
    non_null = series.dropna()
    info: Dict[str, Any] = {
        "dtype": str(series.dtype),
        "null_fraction": round(1 - len(non_null) / n_rows, 4) if n_rows else None,
        "n_distinct": int(non_null.nunique()),
        "identifier_like": is_identifier(column, series),
        "time_or_age": is_sensitive_time(column),
    }
    if len(non_null) == 0:
        return info
    patterns = Counter(non_null.map(mask))
    info["n_patterns"] = len(patterns)
    info["patterns_top"] = patterns.most_common(5 if info["identifier_like"] else 15)
    if info["identifier_like"] or info["time_or_age"]:
        return info
    numbers = numeric_view(non_null)
    if numbers is not None:
        info["numeric"] = {
            "min": float(numbers.min()),
            "median": float(numbers.median()),
            "max": float(numbers.max()),
            "integer_fraction": round(float((numbers == numbers.round()).mean()), 4),
        }
    if info["n_distinct"] <= max_levels and non_null.astype(str).str.len().max() <= 64:
        info["values"] = [[str(k), int(v)] for k, v in non_null.astype(str).value_counts().items()]
    return info


def crosstab(df: pd.DataFrame, columns: Sequence[str], top: int = 80) -> List[List[Any]]:
    present = [c for c in columns if c in df.columns]
    if len(present) < 2:
        return []
    counts = df[present].astype(str).value_counts(dropna=False).head(top)
    return [[*map(str, key), int(n)] for key, n in counts.items()]


# ---------------------------------------------------------------------------
# Alignment (Q-A1)


def alignment_check(df: pd.DataFrame) -> Dict[str, Any]:
    """Value forms plus orientation-vs-FOV agreement by manufacturer (needs mammo_aligner)."""
    report: Dict[str, Any] = {
        "present_columns": [c for c in ALIGNMENT_COLUMNS if c in df.columns],
        "manufacturer_x_fov": crosstab(df, ["Manufacturer", "FieldOfViewRotation", "FieldOfViewHorizontalFlip"]),
        "manufacturer_x_view_x_orientation": crosstab(df, ["Manufacturer", "ViewPosition", "PatientOrientation"]),
        "manufacturer_x_image_type": crosstab(df, ["Manufacturer", "FinalImageType"]),
    }
    if "PatientOrientation" in df.columns:
        forms = df["PatientOrientation"].dropna().map(
            lambda v: "container" if isinstance(v, tuple) else "literal_list" if str(v).strip().startswith("[")
            else "backslash" if "\\" in str(v) else "other"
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
        try:
            return compare(row)
        except Exception as exc:  # one unreadable row is counted, not fatal
            return f"error: {type(exc).__name__}"

    def compare(row: pd.Series) -> str:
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


# ---------------------------------------------------------------------------
# Stacks (ImageStack evidence for O-9 / CORE2-13)


def stack_check(df: pd.DataFrame, errors: Optional[Errors] = None) -> Dict[str, Any]:
    """Series-size and frame-count distributions per manufacturer and modality."""
    errors = [] if errors is None else errors
    report: Dict[str, Any] = {}
    guarded(errors, "stacks.series", lambda: _series_stacks(df, report), None)
    guarded(errors, "stacks.frames", lambda: _frame_stacks(df, report), None)
    return report


def _series_stacks(df: pd.DataFrame, report: Dict[str, Any]) -> None:
    series = first_present(df, SERIES_KEYS)
    group = [c for c in ("Manufacturer", "Modality", "FinalImageType") if c in df.columns]
    if series:
        sizes = df.groupby(series).size().rename("members")
        meta = df.drop_duplicates(series).set_index(series)[group] if group else pd.DataFrame(index=sizes.index)
        joined = meta.join(sizes)
        joined["size_bucket"] = pd.cut(joined["members"], [0, 1, 4, 20, 100, float("inf")],
                                       labels=["1", "2-4", "5-20", "21-100", ">100"]).astype(str)
        counts = joined[group + ["size_bucket"]].astype(str).value_counts()
        report["series_size_by_group"] = [[*key, int(n)] for key, n in counts.items()]
        if "TemporalPositionIdentifier" in df.columns:
            temporal = df.groupby(series)["TemporalPositionIdentifier"].nunique()
            report["series_with_multiple_temporal_positions"] = int((temporal > 1).sum())
        for column in ("InstanceNumber", "ImagePositionPatient"):
            if column in df.columns:
                dup = df.groupby(series)[column].apply(lambda s: s.dropna().duplicated().any())
                report[f"series_with_duplicate_{column}"] = int(dup.sum())


def _frame_stacks(df: pd.DataFrame, report: Dict[str, Any]) -> None:
    group = [c for c in ("Manufacturer", "Modality", "FinalImageType") if c in df.columns]
    for frames in ("NumberOfFrames", "ImagesInAcquisition"):
        if frames in df.columns:
            report[f"{frames}_by_group"] = crosstab(df.assign(**{frames: pd.to_numeric(df[frames], errors="coerce")
                                                                 .gt(1).map({True: ">1", False: "1"})}),
                                                    group + [frames])


# ---------------------------------------------------------------------------
# Identity spaces (ID-1)


def is_anon_column(column: str) -> bool:
    return bool(ANON_SUFFIX.search(column)) or column.lower() in PAIR_EXCEPTIONS


def pair_kind(anon: str) -> str:
    lower = anon.lower()
    if "date" in lower or re.search(r"(^|_)dt(_|$)|birth", lower):
        return "date"
    if re.search(r"(^|_)age(_|$)|age(_anon)?$", lower):
        return "age"
    if IDENTIFIER_PATTERN.search(anon) or lower in PAIR_EXCEPTIONS:
        return "identifier"
    return "other"


def parse_days(series: pd.Series) -> pd.Series:
    """Parse ISO, YYYYMMDD or MM/DD/YYYY text to day timestamps (NaT when unparseable)."""
    text = series.astype("string").str.strip()
    out = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
    for fmt in ("%Y%m%d", "%m/%d/%Y"):
        missing = out.isna()
        if missing.any():
            out[missing] = pd.to_datetime(text[missing], format=fmt, errors="coerce")
    missing = out.isna()
    if missing.any():  # ISO timestamps: keep the reported calendar day
        out[missing] = pd.to_datetime(text[missing].str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    return out


def pair_stats(df: pd.DataFrame, anon: str, orig: str, kind: str) -> Dict[str, Any]:
    """Counts only; never values, offsets or ages (identity-spaces §7.3 items 5-7)."""
    a, o = df[anon].notna(), df[orig].notna()
    stats: Dict[str, Any] = {
        "rows_both": int((a & o).sum()),
        "rows_anon_only": int((a & ~o).sum()),
        "rows_original_only": int((~a & o).sum()),
        "rows_neither": int((~a & ~o).sum()),
    }
    present = df.loc[a & o, [anon, orig]]
    if present.empty:
        return stats
    if kind == "identifier":
        stats["anon_values_with_multiple_originals"] = int((present.groupby(anon)[orig].nunique() > 1).sum())
        stats["original_values_with_multiple_anons"] = int((present.groupby(orig)[anon].nunique() > 1).sum())
        stats["distinct_pairs"] = int(len(present.drop_duplicates()))
    elif kind == "date":
        offsets = (parse_days(present[orig]) - parse_days(present[anon])).dt.days
        stats["rows_unparseable"] = int(offsets.isna().sum())
        stats["rows_equal_dates"] = int((offsets == 0).sum())
        patient = first_present(df, PATIENT_KEYS)
        if patient is not None:
            per_patient = pd.DataFrame({"p": df.loc[present.index, patient], "d": offsets}).dropna()
            distinct = per_patient.groupby("p")["d"].nunique()
            stats["patients_constant_offset"] = int((distinct <= 1).sum())
            stats["patients_varying_offset"] = int((distinct > 1).sum())
    elif kind == "age":
        anon_age = pd.to_numeric(present[anon], errors="coerce")
        orig_age = pd.to_numeric(present[orig], errors="coerce")
        equal = anon_age == orig_age
        topcoded = anon_age.isin([89, 90]) & (orig_age > anon_age)
        stats["rows_equal"] = int(equal.sum())
        stats["rows_topcoded"] = int(topcoded.sum())
        stats["rows_other_difference"] = int((~equal & ~topcoded & anon_age.notna() & orig_age.notna()).sum())
        stats["rows_unparseable"] = int((anon_age.isna() | orig_age.isna()).sum())
    return stats


def date_like(series: pd.Series) -> bool:
    if IDENTIFIER_PATTERN.search(str(series.name)):
        return False  # 8-digit identifiers mask like YYYYMMDD
    non_null = series.dropna()
    sample = non_null.sample(n=min(1000, len(non_null)), random_state=0).astype(str) if len(non_null) else non_null
    if sample.empty:
        return False
    return sample.map(mask).isin(DATE_PATTERNS).mean() > 0.8


def path_parts(series: pd.Series) -> pd.Series:
    return series.astype("string").str.replace("\\", "/", regex=False).str.split("/")


def tag_trap(df: pd.DataFrame) -> Dict[str, Any]:
    """§7.3 item 8: does each DICOM tag-named column hold anonymized or original values?"""
    anon_path = first_present(df, ("anon_dicom_path",))
    orig_path = first_present(df, ("orig_dicom_path", "original_dicom_path"))
    component = {"SOPInstanceUID": -1, "SeriesInstanceUID": -2, "StudyInstanceUID": -3, "PatientID": -4}
    partners = {
        "PatientID": (("empi_anon", "PatientID_anon"), ("empi",)),
        "AccessionNumber": (("acc_anon", "AccessionNumber_anon"), ("accession",)),
        "SOPInstanceUID": (("SOPInstanceUID_anon",), ()),
        "StudyInstanceUID": (("StudyInstanceUID_anon",), ()),
        "SeriesInstanceUID": (("SeriesInstanceUID_anon",), ()),
    }
    out: Dict[str, Any] = {}
    for tag in DICOM_TAG_IDENTIFIERS:
        if tag not in df.columns:
            continue
        value = df[tag].astype("string").str.strip()
        rows = int(value.notna().sum())
        sides: Dict[str, Optional[pd.Series]] = {"anon": None, "orig": None}
        anon_col = first_present(df, partners[tag][0])
        orig_col = first_present(df, partners[tag][1])
        if anon_col:
            sides["anon"] = df[anon_col].astype("string").str.strip()
        if orig_col:
            sides["orig"] = df[orig_col].astype("string").str.strip()
        for side, path in (("anon", anon_path), ("orig", orig_path)):
            if sides[side] is None and path and tag in component:
                part = path_parts(df[path]).str[component[tag]]
                sides[side] = part.str.replace(r"\.dcm$", "", regex=True, case=False) if tag == "SOPInstanceUID" else part
        out[tag] = {
            "rows": rows,
            "equal_to_anon_partner": None if sides["anon"] is None else int((value == sides["anon"]).sum()),
            "equal_to_original_partner": None if sides["orig"] is None else int((value == sides["orig"]).sum()),
        }
    return out


def path_layout(df: pd.DataFrame) -> Dict[str, Any]:
    """§7.3 item 9: cohortN/patient/study/series/SOP.dcm layout and patient component."""
    out: Dict[str, Any] = {}
    for path_col, patient_cols in (("anon_dicom_path", ("empi_anon", "PatientID_anon")),
                                   ("orig_dicom_path", ("empi",)), ("original_dicom_path", ("empi",))):
        if path_col not in df.columns:
            continue
        paths = df[path_col].dropna().astype(str).str.replace("\\", "/", regex=False)
        entry: Dict[str, Any] = {"rows": int(len(paths)),
                                 "matches_cohort_layout": int(paths.str.contains(COHORT_PATH).sum())}
        patient = first_present(df, patient_cols)
        if patient:
            component = paths.str.split("/").str[-4]
            entry["patient_component_equals_" + patient] = int(
                (component == df.loc[paths.index, patient].astype(str).str.strip()).sum())
        out[path_col] = entry
    return out


def identity_report(df: pd.DataFrame, declared_pairs: Dict[str, str], declared_version: Optional[str],
                    bindings: Dict[str, List[str]], errors: Optional[Errors] = None) -> Dict[str, Any]:
    """Identity-space evidence for one table (identity-spaces §7.3 items 1-9)."""
    errors = [] if errors is None else errors
    columns = list(df.columns)
    by_lower = {c.lower(): c for c in columns}
    pairs: Dict[str, Any] = {}
    for anon in sorted(c for c in columns if is_anon_column(c)):
        stripped = ANON_SUFFIX.sub("", anon)
        if anon in declared_pairs:
            candidates = [declared_pairs[anon]]
        else:
            candidates = [stripped] + list(PAIR_EXCEPTIONS.get(anon.lower(), ()))
        existing: List[Tuple[str, str]] = []
        for candidate in candidates:
            actual = by_lower.get(candidate.lower())
            if actual and actual != anon and actual not in [e[0] for e in existing]:
                how = "declared" if anon in declared_pairs else "rule" if candidate == stripped else "exception"
                existing.append((actual, how))
        kind = pair_kind(anon)
        entry: Dict[str, Any] = {
            "stripped_name": stripped,
            "stripped_present": stripped.lower() in by_lower,
            "candidates_present": [e[0] for e in existing],
            "kind": kind,
            # §7.3 item 3: a stripped name the library already binds as a space-free column.
            "stripped_name_bound_by_library": bindings.get(by_lower.get(stripped.lower(), stripped), []),
        }
        if not existing:
            entry["outcome"] = "unpaired"
        elif len(existing) > 1:
            entry["outcome"] = "ambiguous"
        else:
            entry["outcome"] = f"paired:{existing[0][1]}"
        if existing:
            original = existing[0][0]
            entry["original"] = original
            entry["stats"] = guarded(errors, f"identity.pair[{anon}]",
                                     lambda: pair_stats(df, anon, original, kind), {})
        pairs[anon] = entry

    paired = {p["original"] for p in pairs.values() if "original" in p}
    anon_columns = [c for c in columns if is_anon_column(c)]
    # DICOM tag names never count as original evidence, paired or not (identity-spaces §4.2.3).
    original_evidence = sorted((paired - set(DICOM_TAG_IDENTIFIERS)) | {c for c in columns if ORIGINAL_EVIDENCE.search(c)})
    if anon_columns and original_evidence:
        guess = "phi_anon"
    elif anon_columns:
        guess = "anon"
    elif original_evidence:
        guess = "phi"
    else:
        guess = "unknown"
    classified = set(anon_columns) | paired
    unclassified_ids = sorted(c for c in columns if c not in classified and c not in DICOM_TAG_IDENTIFIERS
                              and IDENTIFIER_PATTERN.search(c))
    unclassified_dates = sorted(c for c in columns if c not in classified
                                and guarded(errors, f"identity.date_like[{c}]", lambda: date_like(df[c]), False))
    return {
        "pairing_code": "audit copy of the strip-_anon rule (library ID-12 not yet available)",
        "version": {
            "guess": guess,
            "declared": declared_version,
            "mismatch": bool(declared_version and declared_version != guess),
            "anon_evidence": sorted(anon_columns),
            "original_evidence": original_evidence,
        },
        "pairs": pairs,
        "unclassified_identifier_like": unclassified_ids,
        "unclassified_date_like": unclassified_dates,
        "dicom_tag_columns": guarded(errors, "identity.dicom_tag_columns", lambda: tag_trap(df), {}),
        "path_layout": guarded(errors, "identity.path_layout", lambda: path_layout(df), {}),
        "original_date_columns": sorted(c for c in original_evidence if "date" in c.lower()),
    }


def table_family(name: str) -> str:
    return re.sub(r"_(phi_anon|phi|anon)$", "", name)


def identity_summary(frames: Dict[str, pd.DataFrame], tables: Dict[str, Any],
                     errors: Optional[Errors] = None) -> Dict[str, Any]:
    """Cross-table seed for PHI_EXCEPTIONS and crosswalk coverage (§7.3 summary).

    Tables without a frame (skipped) or without identity evidence (failed) are left out.
    """
    errors = [] if errors is None else errors
    tables = {n: t for n, t in tables.items() if n in frames and isinstance(t.get("identity"), dict)}
    seed: Dict[str, Dict[str, List[str]]] = {}
    for name, table in tables.items():
        guarded(errors, f"identity_summary.seed[{name}]", lambda: _seed_table(name, frames[name], table, seed), None)
    coverage: List[Dict[str, Any]] = []
    version = {n: (t["identity"]["version"]["declared"] or t["identity"]["version"]["guess"]) for n, t in tables.items()}
    for source, target in combinations(tables, 2):
        for left, right in ((source, target), (target, source)):
            if table_family(left) != table_family(right) or version[left] != "phi_anon" or version[right] != "anon":
                continue
            guarded(errors, f"identity_summary.coverage[{left}~{right}]",
                    lambda: _coverage(frames, left, right, coverage), None)
    return {"proposed_phi_exceptions_seed": seed, "crosswalk_coverage": coverage}


def _seed_table(name: str, df: pd.DataFrame, table: Dict[str, Any], seed: Dict[str, Dict[str, List[str]]]) -> None:
    version = table["identity"]["version"]
    if (version["declared"] or version["guess"]) == "anon":
        return  # anon-only tables are expected to have no originals
    for anon, entry in table["identity"]["pairs"].items():
        if entry["outcome"] not in ("unpaired", "ambiguous"):
            continue
        core = re.sub(r"[^a-z0-9]", "", entry["stripped_name"].lower())
        nearby = sorted(c for c in df.columns if c != anon and not is_anon_column(c) and core and (
            re.sub(r"[^a-z0-9]", "", c.lower()) == core
            or re.sub(r"[^a-z0-9]", "", c.lower()).startswith(core)
            or core.startswith(re.sub(r"[^a-z0-9]", "", c.lower()) or "\0")))
        seed.setdefault(name, {})[anon] = nearby


def _coverage(frames: Dict[str, pd.DataFrame], left: str, right: str, coverage: List[Dict[str, Any]]) -> None:
    for level, keys in (("patient", ("empi_anon",)), ("exam", ("acc_anon", "AccessionNumber_anon")),
                        ("image", ("anon_dicom_path",))):
        kl, kr = first_present(frames[left], keys), first_present(frames[right], keys)
        if not (kl and kr):
            continue
        anon_keys = set(frames[right][kr].dropna().astype(str))
        known = set(frames[left][kl].dropna().astype(str))
        coverage.append({"phi_anon_table": left, "anon_table": right, "level": level,
                         "anon_keys": len(anon_keys), "covered_by_phi_anon": len(anon_keys & known)})



# ---------------------------------------------------------------------------
# Cross-table agreement (CORE2-0)


def shared_key(a: pd.DataFrame, b: pd.DataFrame) -> Optional[Tuple[str, str]]:
    for keys in (IMAGE_KEYS, EXAM_KEYS, PATIENT_KEYS):
        ka, kb = first_present(a, keys), first_present(b, keys)
        if ka and kb:
            return ka, kb
    return None


def pair_checks(ta: str, a: pd.DataFrame, tb: str, b: pd.DataFrame,
                same: List[Tuple[str, str, str, str]]) -> List[Tuple[str, str]]:
    """(column in a, column in b) to compare: shared names, default equivalents, declared ones."""
    checks = [(c, c) for c in sorted(set(a.columns) & set(b.columns))]
    for ca, cb in DEFAULT_SAME_COLUMNS:
        checks += [(x, y) for x, y in ((ca, cb), (cb, ca)) if x in a.columns and y in b.columns]
    for xa, ca, xb, cb in same:
        if (xa, xb) == (ta, tb):
            checks.append((ca, cb))
        elif (xa, xb) == (tb, ta):
            checks.append((cb, ca))
    seen: set = set()
    return [c for c in checks if not (c in seen or seen.add(c))
            and c[0] in a.columns and c[1] in b.columns]


def key_text(series: pd.Series) -> pd.Series:
    """Join keys as stripped text, so an integer key in one file matches text in another."""
    if pd.api.types.is_float_dtype(series):
        whole = series.dropna()
        if len(whole) and (whole == whole.round()).all():
            series = series.astype("Int64")
    return series.astype("string").str.strip()


def first_values(df: pd.DataFrame, keyed: pd.Series, columns: List[str], keys: pd.Index) -> pd.DataFrame:
    """First non-null value of each column per key, one row per key in ``keys`` order.

    ``keyed`` is the table's key column as text (``key_text``). Columns are
    renumbered, because the same column may be compared under two names.
    """
    rows = keyed.isin(keys).to_numpy()
    frame = df.loc[rows, columns]
    frame.columns = range(len(columns))
    in_keys = keyed[rows]
    if in_keys.is_unique:  # one row per key (image paths): nothing to collapse
        frame.index = pd.Index(in_keys.to_numpy())
    else:
        frame = frame.assign(__key=in_keys.to_numpy()).groupby("__key", sort=False).first()
    return frame.reindex(keys)


def agreeing(a: np.ndarray, b: np.ndarray) -> Tuple[int, int]:
    """(compared, agreeing): rows where both are populated, and where their stripped text matches.

    Raw equality is tested in one vectorized pass; only rows that differ raw
    are converted to text, so ``" 1 "`` and ``"1"`` still agree.
    """
    both = ~(pd.isna(a) | pd.isna(b))
    compared = int(both.sum())
    if not compared:
        return 0, 0
    left, right = a[both], b[both]
    raw = left == right
    if not isinstance(raw, np.ndarray) or raw.shape != left.shape:  # elementwise comparison refused
        raw = np.fromiter((x == y for x, y in zip(left, right)), dtype=bool, count=len(left))
    equal = raw.astype(bool)
    rest = np.flatnonzero(~equal)
    if len(rest):
        equal[rest] = stripped_text(left[rest]) == stripped_text(right[rest])
    return compared, int(equal.sum())


def stripped_text(values: np.ndarray) -> np.ndarray:
    """``str(value).strip()`` for populated values, converting each distinct value once."""
    codes, uniques = pd.factorize(values)
    return np.array([str(u).strip() for u in uniques], dtype=object)[codes]


def agree_pair(ta: str, a: pd.DataFrame, tb: str, b: pd.DataFrame, checks: List[Tuple[str, str]],
               key_cache: Optional[Dict[Tuple[str, str], pd.Series]] = None) -> List[Dict[str, Any]]:
    """Agreement for every check of one table pair, aligning the two tables by key once.

    For each column, each key's first non-null value (in file order) is
    compared, as stripped text, across the keys populated in both tables.
    """
    key_cache = {} if key_cache is None else key_cache
    keys = shared_key(a, b)
    if keys is None:
        return []
    ka, kb = keys
    checks = [(ca, cb) for ca, cb in checks if ca not in keys and cb not in keys]
    if not checks:
        return []
    for table, frame, key in ((ta, a, ka), (tb, b, kb)):
        if (table, key) not in key_cache:
            key_cache[(table, key)] = key_text(frame[key])
    left_keys, right_keys = key_cache[(ta, ka)], key_cache[(tb, kb)]
    common = pd.Index(left_keys.dropna().unique()).intersection(pd.Index(right_keys.dropna().unique()))
    if len(common) == 0:
        return []
    left = first_values(a, left_keys, [ca for ca, _ in checks], common)
    right = first_values(b, right_keys, [cb for _, cb in checks], common)
    out: List[Dict[str, Any]] = []
    for i, (ca, cb) in enumerate(checks):
        compared, agree = agreeing(left[i].to_numpy(dtype=object), right[i].to_numpy(dtype=object))
        if compared:
            out.append({"left": f"{ta}.{ca}", "right": f"{tb}.{cb}", "key": f"{ka}~{kb}",
                        "n_compared": compared, "n_agree": agree})
    return out


def agreement(frames: Dict[str, pd.DataFrame], same: List[Tuple[str, str, str, str]],
              errors: Optional[Errors] = None, cache: Optional[Path] = None,
              settings: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Agreement of shared or declared-equivalent columns between table pairs, per shared key.

    Each table pair is one pass and, when ``cache`` is given, is saved there as
    it finishes and reused by a later run whose two tables (``settings``) and
    checks are unchanged.
    """
    errors = [] if errors is None else errors
    settings = settings or {}
    results: List[Dict[str, Any]] = []
    key_cache: Dict[Tuple[str, str], pd.Series] = {}
    pairs = list(combinations(frames, 2))
    for number, (ta, tb) in enumerate(pairs, 1):
        a, b = frames[ta], frames[tb]
        checks = pair_checks(ta, a, tb, b, same)
        if not checks or shared_key(a, b) is None:
            continue
        identity = json.loads(json.dumps({"left": settings.get(ta), "right": settings.get(tb),
                                          "checks": checks}, default=str))
        saved = cache / f"{ta}~{tb}.json" if cache is not None else None
        previous = read_checkpoint(saved) if saved is not None else None
        if previous is not None and previous.get("settings") == identity:
            print(f"  [{number}/{len(pairs)}] {ta} ~ {tb}: reused", flush=True)
            results += previous["results"]
            continue
        started = time.time()
        print(f"  [{number}/{len(pairs)}] {ta} ~ {tb}: {len(checks)} column(s) ...", flush=True)
        found = guarded(errors, f"agreement[{ta}~{tb}]", lambda: agree_pair(ta, a, tb, b, checks, key_cache), None)
        if found is None:
            continue
        print(f"    {len(found)} compared in {time.time() - started:.1f}s", flush=True)
        results += found
        if saved is not None:
            saved.parent.mkdir(parents=True, exist_ok=True)
            write_json(saved, {"settings": identity, "results": found})
    return results


# ---------------------------------------------------------------------------
# Driver


def audit_table(name: str, release: Optional[str], df: pd.DataFrame, path: Path, max_levels: int,
                level_overrides: Dict[str, List[str]], declared_pairs: Dict[str, str],
                declared_version: Optional[str], containers: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    errors: Errors = []
    n_rows = len(df)
    bindings = library_bindings(name)
    levels = level_keys(df, level_overrides)
    columns = list(df.columns)
    print(f"  constancy over {len(levels)} level(s) ...", flush=True)
    level_scores = constancy(df, levels, columns, errors) if levels else {c: {} for c in columns}
    report: Dict[str, Any] = {
        "file": path.name,
        "release": release,
        "rows_profiled": n_rows,
        "n_columns": len(columns),
        "column_names": columns,
        "levels_detected": {level: keys for level, keys in levels},
        "library_comparison": bool(bindings),
        "container_columns": dict(containers or {}),
        "columns": {},
        "errors": errors,
    }
    print(f"  profiling {len(columns)} columns ...", flush=True)
    for column in columns:
        info = guarded(errors, f"column[{column}]",
                       lambda: profile_column(column, df[column], n_rows, max_levels),
                       {"profile_failed": True})
        scores = level_scores.get(column, {})
        info["constancy_by_level"] = scores
        info["suggested_level"] = suggested_level(scores)
        info["constant_at_side_levels"] = side_levels(scores)
        info["patient_at_exam"] = patient_at_exam(scores)
        info["bound_by_library"] = bindings.get(column, [])
        report["columns"][column] = info
    if bindings:
        report["library_bound_but_absent"] = sorted(set(bindings) - set(columns))
    print("  identity, alignment and stack checks ...", flush=True)
    report["identity"] = guarded(errors, "identity",
                                 lambda: identity_report(df, declared_pairs, declared_version, bindings, errors), None)
    if any(c in df.columns for c in ("PatientOrientation", "FieldOfViewRotation")):
        report["alignment"] = guarded(errors, "alignment", lambda: alignment_check(df), None)
    if first_present(df, SERIES_KEYS) or any(c in df.columns for c in ("NumberOfFrames", "ImagesInAcquisition")):
        report["stacks"] = stack_check(df, errors)
    return report


def column_levels(results: Dict[str, Any]) -> Dict[str, Any]:
    """Per-column level evidence for the planned column-map generator (CORE2-3)."""
    out: Dict[str, Any] = {}
    for name, table in results["tables"].items():
        if "fatal_error" in table:
            out[name] = {"release": table.get("release"), "fatal_error": table["fatal_error"]["error"]}
            continue
        out[name] = {
            "release": table["release"],
            "levels": table["levels_detected"],
            "columns": {
                column: {
                    "suggested_level": info.get("suggested_level"),
                    "constant_at_side_levels": info.get("constant_at_side_levels", []),
                    "patient_at_exam": info.get("patient_at_exam"),
                    "constancy_by_level": info.get("constancy_by_level", {}),
                    "identifier_like": info.get("identifier_like"),
                    "bound_by_library": info.get("bound_by_library", []),
                }
                for column, info in table["columns"].items()
            },
        }
    return out


def markdown_summary(results: Dict[str, Any]) -> str:
    lines = ["# EMBED coverage audit summary", ""]
    failures = [(name, e) for name, table in results["tables"].items()
                for e in ([table["fatal_error"]] if "fatal_error" in table else table.get("errors", []))]
    failures += [("cross-table", e) for e in results.get("cross_table_errors", [])]
    if failures:
        lines += ["## Errors", "", "| table | section | error |", "|---|---|---|"]
        lines += [f"| {name} | `{e['section']}` | {e['error'].replace('|', '/')} |" for name, e in failures]
        lines.append("")
    for name, table in results["tables"].items():
        if "fatal_error" in table:
            lines += [f"## {name} (`{table.get('file')}`): FAILED", "", f"`{table['fatal_error']['error']}`", ""]
            continue
        ident = table.get("identity") or {}
        version = ident.get("version") or {"guess": "not computed", "declared": None, "mismatch": False}
        lines += [f"## {name} (`{table['file']}`, release {table['release'] or 'unlabelled'})", "",
                  f"Rows profiled: {table['rows_profiled']}; columns: {table['n_columns']}; "
                  f"levels: {', '.join(table['levels_detected']) or 'none detected'}; "
                  f"identity version: guessed {version['guess']}, declared {version['declared'] or '—'}"
                  f"{' **(MISMATCH)**' if version['mismatch'] else ''}", ""]
        if table.get("container_columns"):
            lines += ["Container-valued columns (cells converted to tuples): "
                      + ", ".join(f"`{c}` ({n})" for c, n in table["container_columns"].items()), ""]
        lines += ["| column | null % | distinct | suggested level | also constant at | patient@exam | bound by library | id-like |",
                  "|---|---|---|---|---|---|---|---|"]
        for column, info in table["columns"].items():
            if info.get("profile_failed"):
                lines.append(f"| `{column}` | profile failed | | | | | | |")
                continue
            null = "" if info["null_fraction"] is None else f"{100 * info['null_fraction']:.1f}"
            bound = ", ".join(info["bound_by_library"]) or ("—" if table["library_comparison"] else "n/a")
            lines.append(f"| `{column}` | {null} | {info['n_distinct']} | {info['suggested_level'] or '—'} "
                         f"| {', '.join(info['constant_at_side_levels'])} "
                         f"| {'yes' if info['patient_at_exam'] else ''} | {bound} "
                         f"| {'yes' if info['identifier_like'] else ''} |")
        if not ident:
            lines += ["", "Identity checks failed; see Errors.", ""]
            continue
        if ident["pairs"]:
            lines += ["", "| anon column | outcome | original | kind | both / anon only / orig only | kind-specific counts |",
                      "|---|---|---|---|---|---|"]
            for anon, p in ident["pairs"].items():
                s = p.get("stats", {})
                extra = {k: v for k, v in s.items() if not k.startswith("rows_") or k in
                         ("rows_equal_dates", "rows_equal", "rows_topcoded", "rows_other_difference", "rows_unparseable")}
                counts = f"{s.get('rows_both', '')} / {s.get('rows_anon_only', '')} / {s.get('rows_original_only', '')}"
                lines.append(f"| `{anon}` | {p['outcome']} | {('`' + p['original'] + '`') if 'original' in p else '—'} "
                             f"| {p['kind']} | {counts} | {json.dumps(extra) if extra else ''} |")
        for label, key in (("Unclassified identifier-like columns", "unclassified_identifier_like"),
                           ("Unclassified date-like columns", "unclassified_date_like")):
            if ident[key]:
                lines += ["", f"{label}: " + ", ".join(f"`{c}`" for c in ident[key])]
        if ident["dicom_tag_columns"]:
            lines += ["", "| DICOM tag column | rows | equal to anon partner | equal to original partner |", "|---|---|---|---|"]
            for tag, t in ident["dicom_tag_columns"].items():
                lines.append(f"| `{tag}` | {t['rows']} | {t['equal_to_anon_partner']} | {t['equal_to_original_partner']} |")
        if ident["path_layout"]:
            lines += ["", "Path layout: " + json.dumps(ident["path_layout"])]
        lines.append("")
    summary = results.get("identity_summary", {})
    if summary.get("proposed_phi_exceptions_seed"):
        lines += ["## Proposed PHI_EXCEPTIONS seed (unpaired or ambiguous, with nearby names)", "",
                  "```json", json.dumps(summary["proposed_phi_exceptions_seed"], indent=1), "```", ""]
    if summary.get("crosswalk_coverage"):
        lines += ["## Crosswalk coverage (anon keys found in the phi_anon table of the same family)", "",
                  "| phi_anon table | anon table | level | anon keys | covered |", "|---|---|---|---|---|"]
        for c in summary["crosswalk_coverage"]:
            lines.append(f"| {c['phi_anon_table']} | {c['anon_table']} | {c['level']} | {c['anon_keys']} "
                         f"| {c['covered_by_phi_anon']} |")
        lines.append("")
    if results.get("agreement"):
        lines += ["## Cross-table agreement", "", "| left | right | key | compared | agree |", "|---|---|---|---|---|"]
        for r in results["agreement"]:
            lines.append(f"| `{r['left']}` | `{r['right']}` | `{r['key']}` | {r['n_compared']} | {r['n_agree']} |")
    return "\n".join(lines) + "\n"


def parse_table_spec(spec: str) -> Tuple[str, Optional[str], Path]:
    name_release, _, path = spec.partition("=")
    if not path:
        raise SystemExit(f"--table expects NAME[@RELEASE]=PATH, got {spec!r}")
    name, _, release = name_release.partition("@")
    return name, release or None, Path(path)


def parse_scoped(specs: Sequence[str], flag: str) -> Dict[str, Dict[str, str]]:
    """Parse TABLE:LEFT=RIGHT specs into {table: {left: right}}."""
    out: Dict[str, Dict[str, str]] = {}
    for spec in specs:
        table, _, rest = spec.partition(":")
        left, _, right = rest.partition("=")
        if not (table and left and right):
            raise SystemExit(f"{flag} expects TABLE:LEFT=RIGHT, got {spec!r}")
        out.setdefault(table, {})[left] = right
    return out


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", action="append", required=True, metavar="NAME[@RELEASE]=PATH")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--sample-patients", type=int, default=None,
                        help="profile every row of N random patients per table (default: all rows)")
    parser.add_argument("--max-levels", type=int, default=60,
                        help="largest distinct count for which non-identifier coded values are listed")
    parser.add_argument("--level", action="append", default=[], metavar="TABLE:NAME=COL1,COL2",
                        help="add or override a level key for one table")
    parser.add_argument("--pair", action="append", default=[], metavar="TABLE:ANON=ORIG",
                        help="declare an anonymized/original column pair")
    parser.add_argument("--same-column", action="append", default=[], metavar="A.COL=B.COL",
                        help="declare equivalent columns in two tables for the agreement check")
    parser.add_argument("--version", action="append", default=[], metavar="TABLE=phi|anon|phi_anon",
                        help="declare a table's identity version; compared with the detected one")
    parser.add_argument("--redo", action="append", default=[], metavar="NAME",
                        help="profile this table again even if its checkpoint is reusable")
    parser.add_argument("--retry-errors", action="store_true",
                        help="profile again every table whose checkpoint records a failed section")
    parser.add_argument("--skip-cross-table", action="store_true",
                        help="skip cross-table checks, and the rereading of reused tables they need")
    args = parser.parse_args(argv)
    declared_versions: Dict[str, str] = {}
    for spec in args.version:
        table, _, version = spec.partition("=")
        if version not in ("phi", "anon", "phi_anon"):
            raise SystemExit(f"--version expects TABLE=phi|anon|phi_anon, got {spec!r}")
        declared_versions[table] = version

    level_overrides = {t: {k: v.split(",") for k, v in m.items()} for t, m in parse_scoped(args.level, "--level").items()}
    declared_pairs = parse_scoped(args.pair, "--pair")
    same: List[Tuple[str, str, str, str]] = []
    for spec in args.same_column:
        left, _, right = spec.partition("=")
        (ta, _, ca), (tb, _, cb) = left.partition("."), right.partition(".")
        if not (ta and ca and tb and cb):
            raise SystemExit(f"--same-column expects A.COL=B.COL, got {spec!r}")
        same.append((ta, ca, tb, cb))

    out: Path = args.out
    checkpoints = out / "tables"
    checkpoints.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Any] = {"tables": {}, "agreement": [], "identity_summary": {}, "cross_table_errors": []}
    frames: Dict[str, pd.DataFrame] = {}
    table_state: Dict[str, Any] = {}
    for spec in args.table:
        name, release, path = parse_table_spec(spec)
        settings = table_settings(path, release, args, level_overrides.get(name, {}), declared_pairs.get(name, {}))
        table_state[name] = settings
        checkpoint = checkpoints / f"{name}.json"
        cached = read_checkpoint(checkpoint)
        reason = reuse_blocker(name, cached, settings, args)
        if reason is None:
            print(f"reusing {name} from {checkpoint}", flush=True)
            report = cached["report"]
            apply_declared_version(report, declared_versions.get(name))
            results["tables"][name] = report
            if args.skip_cross_table:
                continue
            print(f"  reading {name} for the cross-table checks ...", flush=True)
            loaded = guarded(results["cross_table_errors"], f"read[{name}]",
                             lambda: load_table(path, args.sample_patients), None)
            if loaded is not None:
                frames[name] = loaded[0]
            continue

        print(f"profiling {name} ({reason}) ...", flush=True)
        started = time.time()
        try:
            df, containers = load_table(path, args.sample_patients)
            report = audit_table(name, release, df, path, args.max_levels, level_overrides.get(name, {}),
                                 declared_pairs.get(name, {}), declared_versions.get(name), containers)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:
            entry = error_entry("table", exc)
            print(f"  ! {name} failed: {entry['error']}", file=sys.stderr, flush=True)
            report, df = {"file": path.name, "release": release, "fatal_error": entry}, None
        report["seconds"] = round(time.time() - started, 1)
        write_json(checkpoint, {"settings": settings, "report": report})
        results["tables"][name] = report
        if df is not None and not args.skip_cross_table:
            frames[name] = df
        del df
        write_outputs(out, results)
        errors = report.get("errors", [])
        print(f"  done in {report['seconds']}s"
              + (f"; {len(errors)} section error(s) recorded" if errors else ""), flush=True)

    cross_checkpoint = checkpoints / "_cross_table.json"
    if args.skip_cross_table:
        previous = read_checkpoint(cross_checkpoint)
        if previous is not None:
            print("skipping cross-table checks (--skip-cross-table); keeping the previous run's results", flush=True)
            results.update(previous)
            results["cross_table_from_previous_run"] = True
        else:
            print("skipping cross-table checks (--skip-cross-table)", flush=True)
            results["cross_table_skipped"] = True
    else:
        print("checking cross-table agreement and identity coverage ...", flush=True)
        errors = results["cross_table_errors"]
        results["agreement"] = guarded(errors, "agreement", lambda: agreement(
            frames, same, errors, checkpoints / "_agreement", table_state), [])
        results["identity_summary"] = guarded(errors, "identity_summary",
                                              lambda: identity_summary(frames, results["tables"], errors), {})
        write_json(cross_checkpoint, {key: results[key] for key in
                                      ("agreement", "identity_summary", "cross_table_errors")})
    write_outputs(out, results)
    print(f"wrote coverage_audit.json, coverage_audit.md, column_levels.json and identity_spaces.json to {out}")

    fatal = [n for n, t in results["tables"].items() if "fatal_error" in t]
    partial = [n for n, t in results["tables"].items() if t.get("errors")]
    if fatal or partial or results["cross_table_errors"]:
        print("\nSome parts failed; everything else is saved. Details are under Errors in coverage_audit.md.",
              file=sys.stderr)
        if fatal:
            print(f"  tables that failed (rerun the same command to retry them): {', '.join(fatal)}", file=sys.stderr)
        if partial:
            print(f"  tables with failed sections (add --redo NAME to recheck one): {', '.join(partial)}",
                  file=sys.stderr)
        if results["cross_table_errors"]:
            print(f"  cross-table errors: {len(results['cross_table_errors'])}", file=sys.stderr)
        raise SystemExit(1)


def table_settings(path: Path, release: Optional[str], args: argparse.Namespace,
                   levels: Dict[str, List[str]], pairs: Dict[str, str]) -> Dict[str, Any]:
    """What a checkpoint depends on. The declared version is applied on reuse instead."""
    try:
        stat = path.stat()
        file_state: Any = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    except OSError:
        file_state = None
    return {"path": str(path.resolve()), "file": file_state, "release": release,
            "sample_patients": args.sample_patients, "max_levels": args.max_levels,
            "levels": levels, "pairs": pairs}


def read_checkpoint(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def reuse_blocker(name: str, cached: Optional[Dict[str, Any]], settings: Dict[str, Any],
                  args: argparse.Namespace) -> Optional[str]:
    """Why a table must be profiled again, or None when its checkpoint can be reused."""
    if cached is None:
        return "no checkpoint"
    if name in args.redo:
        return "--redo"
    if json.loads(json.dumps(settings, default=str)) != cached.get("settings"):
        return "file or table options changed"
    report = cached.get("report", {})
    if "fatal_error" in report:
        return "previous attempt failed"
    if args.retry_errors and report.get("errors"):
        return "--retry-errors"
    return None


def apply_declared_version(report: Dict[str, Any], declared: Optional[str]) -> None:
    version = (report.get("identity") or {}).get("version")
    if version is not None:
        version["declared"] = declared
        version["mismatch"] = bool(declared and declared != version["guess"])


def write_json(path: Path, payload: Any) -> None:
    """Write through a temporary file so an interrupted write never leaves a broken file."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=1, default=str))
    os.replace(temporary, path)


def write_outputs(out: Path, results: Dict[str, Any]) -> None:
    """Write the four summary files from whatever has finished so far."""
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "coverage_audit.json", results)
    temporary = out / "coverage_audit.md.tmp"
    temporary.write_text(markdown_summary(results))
    os.replace(temporary, out / "coverage_audit.md")
    write_json(out / "column_levels.json", column_levels(results))
    identity: Dict[str, Any] = {name: table.get("identity") for name, table in results["tables"].items()}
    identity["_summary"] = results.get("identity_summary", {})
    write_json(out / "identity_spaces.json", identity)

if __name__ == "__main__":
    main()
