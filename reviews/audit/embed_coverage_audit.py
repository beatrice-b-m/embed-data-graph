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

Inputs may be CSV, Parquet, Feather or pickle; the format is chosen by file
extension. If ``mammo_aligner`` is importable and the image columns are
present, the audit also compares Patient Orientation and Field of View
alignment per manufacturer (Q-A1).

Outputs, written to ``--out``:

* ``coverage_audit.json``: everything.
* ``coverage_audit.md``: a readable summary.
* ``column_levels.json``: per-column level evidence, in the format the
  planned column-map generator reads.

Requires Python 3.9+ and pandas.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

IDENTIFIER_PATTERN = re.compile(
    r"(empi|^acc|_acc|accession|mrn|_path$|^path$|_path_|uid|sop|filler|patient_?id|name|address|"
    r"phone|ssn|png_filename|png_folder|^id$|_id$)",
    re.IGNORECASE,
)
SENSITIVE_TIME_PATTERN = re.compile(r"(date|time|age|birth|dob|year)", re.IGNORECASE)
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
# Built-in anonymized -> original exceptions to the "strip _anon" rule (maintainer, O3).
PAIR_EXCEPTIONS = {
    "acc_anon": ("accession", "AccessionNumber", "acc"),
    "AccessionNumber_anon": ("AccessionNumber", "accession"),
    "anon_dicom_path": ("orig_dicom_path", "original_dicom_path"),
    "empi_anon": ("empi", "PatientID"),
}
ORIGINAL_ID_HINTS = re.compile(r"^(empi|accession|acc|mrn|PatientID|AccessionNumber|orig_dicom_path|original_dicom_path)$|"
                               r"(date|_age|age_)", re.IGNORECASE)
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


# ---------------------------------------------------------------------------
# Stacks (ImageStack evidence for O-9 / CORE2-13)


def stack_check(df: pd.DataFrame) -> Dict[str, Any]:
    """Series-size and frame-count distributions per manufacturer and modality."""
    series = first_present(df, SERIES_KEYS)
    report: Dict[str, Any] = {}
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
    for frames in ("NumberOfFrames", "ImagesInAcquisition"):
        if frames in df.columns:
            report[f"{frames}_by_group"] = crosstab(df.assign(**{frames: pd.to_numeric(df[frames], errors="coerce")
                                                                 .gt(1).map({True: ">1", False: "1"})}),
                                                    group + [frames])
    return report


# ---------------------------------------------------------------------------
# Identity spaces (ID-1)


def identity_pairs(df: pd.DataFrame, declared: Dict[str, str]) -> Dict[str, Any]:
    """Apply the maintainer's pairing rule and report counts only."""
    columns = set(df.columns)
    pairs: Dict[str, Any] = {}
    unpaired_anon: List[str] = []
    for anon in sorted(c for c in columns if c.endswith("_anon") or c in PAIR_EXCEPTIONS):
        if anon in declared:
            candidates: Tuple[str, ...] = (declared[anon],)
            rule = "declared"
        elif anon in PAIR_EXCEPTIONS:
            candidates = PAIR_EXCEPTIONS[anon]
            rule = "exception"
        else:
            candidates = (anon[: -len("_anon")],)
            rule = "strip_anon"
        orig = next((c for c in candidates if c in columns and c != anon), None)
        if orig is None:
            unpaired_anon.append(anon)
            continue
        both = df[[anon, orig]]
        a, o = both[anon].notna(), both[orig].notna()
        stats: Dict[str, Any] = {
            "original": orig,
            "rule": rule,
            "rows_both": int((a & o).sum()),
            "rows_anon_only": int((a & ~o).sum()),
            "rows_original_only": int((~a & o).sum()),
        }
        present = both[a & o]
        if len(present):
            stats["anon_values_with_multiple_originals"] = int((present.groupby(anon)[orig].nunique() > 1).sum())
            stats["original_values_with_multiple_anons"] = int((present.groupby(orig)[anon].nunique() > 1).sum())
        pairs[anon] = stats
    paired_originals = {p["original"] for p in pairs.values()}
    original_like = sorted(c for c in columns if c not in paired_originals and not c.endswith("_anon")
                           and ORIGINAL_ID_HINTS.search(c))
    has_anon = any(c.endswith("_anon") for c in columns) or "anon_dicom_path" in columns
    has_orig = bool(paired_originals) or bool(original_like)
    version = "phi_anon" if has_anon and has_orig else "anon" if has_anon else "phi" if has_orig else "unknown"
    return {
        "table_version_guess": version,
        "pairs": pairs,
        "anon_columns_without_original": unpaired_anon,
        "original_like_columns_without_anon": original_like,
        "original_date_columns": sorted(c for c in paired_originals | set(original_like) if "date" in c.lower()),
    }


# ---------------------------------------------------------------------------
# Cross-table agreement (CORE2-0)


def shared_key(a: pd.DataFrame, b: pd.DataFrame) -> Optional[Tuple[str, str]]:
    for keys in (IMAGE_KEYS, EXAM_KEYS, PATIENT_KEYS):
        ka, kb = first_present(a, keys), first_present(b, keys)
        if ka and kb:
            return ka, kb
    return None


def agreement(frames: Dict[str, pd.DataFrame], same: List[Tuple[str, str, str, str]]) -> List[Dict[str, Any]]:
    """Agreement of shared or declared-equivalent columns between table pairs, per shared key."""
    results: List[Dict[str, Any]] = []
    checks: List[Tuple[str, str, str, str]] = list(same)
    for (ta, a), (tb, b) in combinations(frames.items(), 2):
        for column in sorted(set(a.columns) & set(b.columns)):
            checks.append((ta, column, tb, column))
        for ca, cb in DEFAULT_SAME_COLUMNS:
            for x, y in ((ca, cb), (cb, ca)):
                if x in a.columns and y in b.columns:
                    checks.append((ta, x, tb, y))
    seen = set()
    for ta, ca, tb, cb in checks:
        if (ta, ca, tb, cb) in seen or ta not in frames or tb not in frames:
            continue
        seen.add((ta, ca, tb, cb))
        a, b = frames[ta], frames[tb]
        if ca not in a.columns or cb not in b.columns:
            continue
        keys = shared_key(a, b)
        if keys is None or ca in keys or cb in keys:
            continue
        ka, kb = keys
        left = a[[ka, ca]].dropna().drop_duplicates(ka).set_index(ka)[ca]
        right = b[[kb, cb]].dropna().drop_duplicates(kb).set_index(kb)[cb]
        joined = pd.concat([normalized_text(left).rename("a"), normalized_text(right).rename("b")],
                           axis=1, join="inner")
        if joined.empty:
            continue
        results.append({
            "left": f"{ta}.{ca}", "right": f"{tb}.{cb}", "key": f"{ka}~{kb}",
            "n_compared": int(len(joined)), "n_agree": int((joined["a"] == joined["b"]).sum()),
        })
    return results


# ---------------------------------------------------------------------------
# Driver


def audit_table(name: str, release: Optional[str], df: pd.DataFrame, path: Path, max_levels: int,
                level_overrides: Dict[str, List[str]], declared_pairs: Dict[str, str]) -> Dict[str, Any]:
    n_rows = len(df)
    bindings = library_bindings(name)
    levels = level_keys(df, level_overrides)
    columns = list(df.columns)
    level_scores = constancy(df, levels, columns) if levels else {c: {} for c in columns}
    report: Dict[str, Any] = {
        "file": path.name,
        "release": release,
        "rows_profiled": n_rows,
        "n_columns": len(columns),
        "column_names": columns,
        "levels_detected": {level: keys for level, keys in levels},
        "library_comparison": bool(bindings),
        "columns": {},
    }
    for column in columns:
        info = profile_column(column, df[column], n_rows, max_levels)
        scores = level_scores.get(column, {})
        info["constancy_by_level"] = scores
        info["suggested_level"] = suggested_level(scores)
        info["constant_at_side_levels"] = side_levels(scores)
        info["patient_at_exam"] = patient_at_exam(scores)
        info["bound_by_library"] = bindings.get(column, [])
        report["columns"][column] = info
    if bindings:
        report["library_bound_but_absent"] = sorted(set(bindings) - set(columns))
    report["identity"] = identity_pairs(df, declared_pairs)
    if any(c in df.columns for c in ("PatientOrientation", "FieldOfViewRotation")):
        report["alignment"] = alignment_check(df)
    if first_present(df, SERIES_KEYS) or any(c in df.columns for c in ("NumberOfFrames", "ImagesInAcquisition")):
        report["stacks"] = stack_check(df)
    return report


def column_levels(results: Dict[str, Any]) -> Dict[str, Any]:
    """Per-column level evidence for the planned column-map generator (CORE2-3)."""
    out: Dict[str, Any] = {}
    for name, table in results["tables"].items():
        out[name] = {
            "release": table["release"],
            "levels": table["levels_detected"],
            "columns": {
                column: {
                    "suggested_level": info["suggested_level"],
                    "constant_at_side_levels": info["constant_at_side_levels"],
                    "patient_at_exam": info["patient_at_exam"],
                    "constancy_by_level": info["constancy_by_level"],
                    "identifier_like": info["identifier_like"],
                    "bound_by_library": info["bound_by_library"],
                }
                for column, info in table["columns"].items()
            },
        }
    return out


def markdown_summary(results: Dict[str, Any]) -> str:
    lines = ["# EMBED coverage audit summary", ""]
    for name, table in results["tables"].items():
        ident = table["identity"]
        lines += [f"## {name} (`{table['file']}`, release {table['release'] or 'unlabelled'})", "",
                  f"Rows profiled: {table['rows_profiled']}; columns: {table['n_columns']}; "
                  f"levels: {', '.join(table['levels_detected']) or 'none detected'}; "
                  f"identity version guess: {ident['table_version_guess']}", "",
                  "| column | null % | distinct | suggested level | also constant at | patient@exam | bound by library | id-like |",
                  "|---|---|---|---|---|---|---|---|"]
        for column, info in table["columns"].items():
            null = "" if info["null_fraction"] is None else f"{100 * info['null_fraction']:.1f}"
            bound = ", ".join(info["bound_by_library"]) or ("—" if table["library_comparison"] else "n/a")
            lines.append(f"| `{column}` | {null} | {info['n_distinct']} | {info['suggested_level'] or '—'} "
                         f"| {', '.join(info['constant_at_side_levels'])} "
                         f"| {'yes' if info['patient_at_exam'] else ''} | {bound} "
                         f"| {'yes' if info['identifier_like'] else ''} |")
        if ident["pairs"]:
            lines += ["", "| anon column | original | rule | both | anon only | orig only | 1:many anon→orig | 1:many orig→anon |",
                      "|---|---|---|---|---|---|---|---|"]
            for anon, p in ident["pairs"].items():
                lines.append(f"| `{anon}` | `{p['original']}` | {p['rule']} | {p['rows_both']} | {p['rows_anon_only']} "
                             f"| {p['rows_original_only']} | {p.get('anon_values_with_multiple_originals', '')} "
                             f"| {p.get('original_values_with_multiple_anons', '')} |")
        for label, key in (("Anon columns without an original", "anon_columns_without_original"),
                           ("Original-like columns without an anon counterpart", "original_like_columns_without_anon")):
            if ident[key]:
                lines += ["", f"{label}: " + ", ".join(f"`{c}`" for c in ident[key])]
        lines.append("")
    if results["agreement"]:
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
    args = parser.parse_args(argv)

    level_overrides = {t: {k: v.split(",") for k, v in m.items()} for t, m in parse_scoped(args.level, "--level").items()}
    declared_pairs = parse_scoped(args.pair, "--pair")
    same: List[Tuple[str, str, str, str]] = []
    for spec in args.same_column:
        left, _, right = spec.partition("=")
        (ta, _, ca), (tb, _, cb) = left.partition("."), right.partition(".")
        if not (ta and ca and tb and cb):
            raise SystemExit(f"--same-column expects A.COL=B.COL, got {spec!r}")
        same.append((ta, ca, tb, cb))

    results: Dict[str, Any] = {"tables": {}, "agreement": []}
    frames: Dict[str, pd.DataFrame] = {}
    for spec in args.table:
        name, release, path = parse_table_spec(spec)
        print(f"profiling {name} ...", flush=True)
        df = sample_by_patient(read_table(path), args.sample_patients)
        frames[name] = df
        results["tables"][name] = audit_table(name, release, df, path, args.max_levels,
                                              level_overrides.get(name, {}), declared_pairs.get(name, {}))
    print("checking cross-table agreement ...", flush=True)
    results["agreement"] = agreement(frames, same)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "coverage_audit.json").write_text(json.dumps(results, indent=1, default=str))
    (args.out / "coverage_audit.md").write_text(markdown_summary(results))
    (args.out / "column_levels.json").write_text(json.dumps(column_levels(results), indent=1, default=str))
    print(f"wrote coverage_audit.json, coverage_audit.md and column_levels.json to {args.out}")


if __name__ == "__main__":
    main()
