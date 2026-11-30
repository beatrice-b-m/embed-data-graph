"""Narrow follow-up checks for the C0 coverage-audit review (2026-11-30).

Each check answers one question the review sessions could not settle from the
audit output. Output is aggregate only: counts, shares, masked patterns, and
values of controlled-code columns (DICOM SOP class UIDs and image types,
laterality, stage and receptor codes). Every string is scrubbed for dates,
person names, e-mail, phone numbers and long digit runs before it is written.
No identifier, date or name value is ever printed.

Usage (same ``--table`` names as the audit; only the tables a check needs are
read, and only the columns it needs)::

    python audit_followup_checks.py \
        --table magview=/path/magview_anon.parquet \
        --table magview_phi_anon=/path/magview_phi_anon.parquet \
        --table registry=/path/registry_anon.parquet \
        --table images_v1c=/path/metadata_v1c.csv \
        --table images_v1b_phi_anon=/path/metadata_pacs.pickle \
        --table images_mg_v2=/path/mg_v2_cleaned.csv \
        --table mg_v2_raw=/path/mg_v2_raw.csv \
        --table mr_v2=/path/mr_expanded_cohort01.parquet \
        --out followup_out/ [--only K1,K2] [--redo K5]

Each check writes ``followup_out/checks/<id>.json`` as soon as it finishes and
is skipped on a rerun unless ``--redo`` names it, so a crash or kill loses at
most the check in progress. A failing check is recorded and the rest run.
``followup_out/followup.md`` summarizes everything; ``followup.json`` holds it
all. Requires pandas; K13 also needs mammo-aligner (``--with
"mammo-aligner @ git+https://github.com/beatrice-b-m/mg-aligner.git@v0.4.0"``)
and is skipped without it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pandas as pd

# ---------------------------------------------------------------------------
# Scrubbing (same rules as redact_audit_outputs.py)

DATE_VALUE = re.compile(r"\b(19|20)\d\d[-/.]?(0?[1-9]|1[0-2])[-/.]?(0?[1-9]|[12]\d|3[01])\b"
                        r"|\b(0?[1-9]|1[0-2])[/.-](0?[1-9]|[12]\d|3[01])[/.-](19|20)?\d\d\b")
RISKY = (DATE_VALUE, re.compile(r"\^"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
         re.compile(r"\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b"), re.compile(r"\d{7,}"))


def mask(value: Any, limit: int = 60) -> str:
    text = re.sub(r"[A-Za-z]+", "A", re.sub(r"[0-9]", "9", str(value)))
    return text[:limit] + ("…" if len(text) > limit else "")


def scrub(node: Any) -> Any:
    if isinstance(node, dict):
        return {str(scrub(k)): scrub(v) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [scrub(v) for v in node]
    if isinstance(node, str):
        if re.fullmatch(r"1\.2\.840\.10008(\.\d+)+", node.strip()):  # public DICOM UID constants
            return node
        return mask(node) if any(p.search(node) for p in RISKY) else node
    return node


# ---------------------------------------------------------------------------
# Loading only what is needed


def read(path: Path, columns: Sequence[str]) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        header = pd.read_csv(path, nrows=0, dtype=str).columns
        use = [c for c in columns if c in header]
        return pd.read_csv(path, usecols=use, dtype=str, keep_default_na=False, na_values=[""], low_memory=False)
    if suffix == ".parquet":
        import pyarrow.parquet as pq
        names = pq.read_schema(path).names
        return pd.read_parquet(path, columns=[c for c in columns if c in names])
    if suffix == ".feather":
        df = pd.read_feather(path)
        return df[[c for c in columns if c in df.columns]]
    if suffix in (".pkl", ".pickle"):
        df = pd.read_pickle(path)
        return df[[c for c in columns if c in df.columns]].reset_index(drop=True)
    raise ValueError(f"unsupported file type {suffix}")


class Tables:
    def __init__(self, paths: Dict[str, Path], needs: Dict[str, set]) -> None:
        self.paths, self.needs, self.cache = paths, needs, {}

    def get(self, name: str, columns: Sequence[str]) -> pd.DataFrame:
        if name not in self.paths:
            raise LookupError(f"table {name!r} not given with --table")
        if name not in self.cache:
            print(f"  reading {name} ({len(self.needs[name])} columns) ...", flush=True)
            self.cache[name] = read(self.paths[name], sorted(self.needs[name]))
        df = self.cache[name]
        missing = [c for c in columns if c not in df.columns]
        if missing:
            raise LookupError(f"{name} lacks columns {missing}")
        return df


def text(series: pd.Series) -> pd.Series:
    """Normalized text for comparison: strip, drop a trailing '.0'."""
    out = series.astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    return out.mask(out == "")


def days(series: pd.Series) -> pd.Series:
    """Calendar day from ISO text, YYYYMMDD (with or without '.0'), MM/DD/YYYY or datetimes."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.normalize()
    raw = text(series)
    out = pd.to_datetime(raw.str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    for fmt, width in (("%Y%m%d", 8), ("%m/%d/%Y", 10)):
        missing = out.isna() & raw.notna()
        if missing.any():
            out[missing] = pd.to_datetime(raw[missing].str.slice(0, width), format=fmt, errors="coerce")
    return out


def counts(series: pd.Series, top: int = 60) -> List[List[Any]]:
    vc = series.astype("string").fillna("<null>").value_counts().head(top)
    return [[str(k), int(v)] for k, v in vc.items()]


def crosstab(df: pd.DataFrame, columns: Sequence[str], top: int = 80) -> List[List[Any]]:
    vc = df[list(columns)].astype("string").fillna("<null>").value_counts().head(top)
    return [[*map(str, k), int(v)] for k, v in vc.items()]


def constancy(df: pd.DataFrame, keys: Sequence[str], columns: Sequence[str]) -> Dict[str, Any]:
    grouped = df.dropna(subset=list(keys)).groupby(list(keys), sort=False)
    sizes = grouped.size()
    multi = sizes[sizes > 1].index
    out: Dict[str, Any] = {"groups": int(len(sizes)), "multi_row_groups": int(len(multi))}
    if len(multi):
        distinct = grouped[list(columns)].nunique(dropna=True).loc[multi]
        out["constancy"] = {c: round(float((distinct[c] <= 1).mean()), 4) for c in columns}
    return out


# ---------------------------------------------------------------------------
# Checks: (id, findings answered, {table: columns}, function)

Check = Tuple[str, str, Dict[str, List[str]], Callable[[Tables], Dict[str, Any]]]
PATH_COLS = ["technique", "biopsite", "loc", "bdistance", "path1", "path2", "path_severity"]
PROC_KEY = ["empi_anon", "procdate_anon", "type", "bside"]


def k1(t: Tables) -> Dict[str, Any]:
    df = t.get("magview", PROC_KEY + ["acc_anon", "numfind"] + PATH_COLS)
    df = df[df["procdate_anon"].notna()]
    return {key_name: constancy(df, keys, PATH_COLS) for key_name, keys in (
        ("procedure", PROC_KEY), ("procedure+exam", PROC_KEY + ["acc_anon"]),
        ("procedure+finding", PROC_KEY + ["acc_anon", "numfind"]))}


def k2(t: Tables) -> Dict[str, Any]:
    cols = ["empi_anon", "TUMOR_RECORD_NUMBER", "SEQUENCE_NUMBER", "DATE_OF_DIAGNOSIS_ANON", "cancer_outcome_registry_id"]
    df = t.get("registry", cols[:2])
    out: Dict[str, Any] = {"rows": int(len(df))}
    for extra in ([], ["SEQUENCE_NUMBER"], ["DATE_OF_DIAGNOSIS_ANON"]):
        keys = ["empi_anon", "TUMOR_RECORD_NUMBER"] + [c for c in extra if c in df.columns]
        out["duplicate_rows_on_" + "+".join(keys)] = int(df.duplicated(keys, keep=False).sum())
    if "cancer_outcome_registry_id" in df.columns:
        rid = df.dropna(subset=["cancer_outcome_registry_id"])
        per = rid.groupby(["empi_anon", "cancer_outcome_registry_id"])["TUMOR_RECORD_NUMBER"].nunique()
        out["registry_id_groups"] = int(len(per))
        out["registry_id_groups_with_several_tumor_records"] = int((per > 1).sum())
        out["registry_id_raw_forms"] = counts(df["cancer_outcome_registry_id"].astype("string"), 10)
    return out


def k3(t: Tables) -> Dict[str, Any]:
    mv = t.get("magview_phi_anon", ["empi_anon", "empi"])
    ids = mv.assign(empi_anon=text(mv["empi_anon"])).dropna(subset=["empi_anon"]).drop_duplicates("empi_anon").set_index("empi_anon")
    out: Dict[str, Any] = {}
    for table, cols in (("images_v1b_phi_anon", ["PatientID"]),
                        ("mg_v2_raw", ["PatientID", "0_OtherPatientIDsSequence_PatientID"])):
        try:
            df = t.get(table, ["empi_anon"] + cols[:1])
        except LookupError as exc:
            out[table] = {"skipped": str(exc)}
            continue
        # Join on normalized text: the same ID is int64 in one file and text in another.
        per = df.assign(empi_anon=text(df["empi_anon"])).dropna(subset=["empi_anon"]).drop_duplicates("empi_anon").set_index("empi_anon")
        joined = per.join(ids, how="inner")
        entry: Dict[str, Any] = {"patients": int(len(per)), "patients_in_magview": int(len(joined))}
        for col in [c for c in cols if c in joined.columns]:
            left = text(joined[col])
            for other in [c for c in ("empi", "cmrn", "ejcmrn", "euhmrn") if c in joined.columns]:
                entry[f"{col}_equals_{other}"] = int((left == text(joined[other])).sum())
        out[table] = entry
    return out


def k4(t: Tables) -> Dict[str, Any]:
    df = t.get("images_v1b_phi_anon", ["empi_anon", "acc_anon", "AccessionNumber", "study_date_anon", "StudyDate"])
    a, o = text(df["acc_anon"]), text(df["AccessionNumber"])
    both = pd.DataFrame({"a": a, "o": o}).dropna()
    out: Dict[str, Any] = {
        "acc_rows_both": int(len(both)),
        "acc_anon_with_multiple_originals": int((both.groupby("a")["o"].nunique() > 1).sum()),
        "original_with_multiple_acc_anon": int((both.groupby("o")["a"].nunique() > 1).sum()),
    }
    offsets = (days(df["StudyDate"]) - days(df["study_date_anon"])).dt.days
    per = pd.DataFrame({"p": df["empi_anon"], "d": offsets}).dropna().groupby("p")["d"].nunique()
    out.update({"date_rows_unparseable": int(offsets.isna().sum()), "date_rows_equal": int((offsets == 0).sum()),
                "patients_constant_offset": int((per <= 1).sum()), "patients_varying_offset": int((per > 1).sum())})
    return out


def k5(t: Tables) -> Dict[str, Any]:
    cols = ["StudyDate", "StudyDate_anon", "ContentDate", "SeriesDate", "AcquisitionDate"]
    df = t.get("mg_v2_raw", cols)
    study, anon = days(df["StudyDate"]), days(df["StudyDate_anon"])
    out = {}
    for col in cols[2:]:
        d = days(df[col])
        out[col] = {"rows": int(d.notna().sum()), "equals_StudyDate": int((d == study).sum()),
                    "equals_StudyDate_anon": int((d == anon).sum()), "unparseable": int((d.isna() & df[col].notna()).sum())}
    return out


def k6(t: Tables) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    plan = (("images_v1c", "anon_dicom_path", None), ("mr_v2", "anon_dicom_path", "_anon"),
            ("mg_v2_raw", "anon_dicom_path", "_anon"), ("mg_v2_raw", "original_dicom_path", None))
    for table, col, uid_suffix in plan:
        uid_cols = [f"{u}InstanceUID{uid_suffix}" for u in ("Study", "Series", "SOP")] if uid_suffix else []
        try:
            df = t.get(table, [col])
        except LookupError as exc:
            out[f"{table}.{col}"] = {"skipped": str(exc)}
            continue
        parts = df[col].dropna().astype(str).str.replace("\\", "/", regex=False).str.split("/")
        entry: Dict[str, Any] = {
            "rows": int(len(parts)),
            "ends_dcm": int(parts.str[-1].str.lower().str.endswith(".dcm").sum()),
            "component_counts": counts(parts.str.len(), 10),
            "fifth_from_last_masks": counts(parts.str[-5].map(lambda v: mask(v) if isinstance(v, str) else "<none>"), 10),
            "fifth_from_last_distinct": int(parts.str[-5].nunique()),
        }
        for offset, uid in zip((-3, -2, -1), uid_cols):
            if uid in df.columns:
                comp = parts.str[offset].str.replace(r"\.dcm$", "", regex=True, case=False)
                entry[f"component{offset}_equals_{uid}"] = int((comp == df.loc[parts.index, uid].astype(str)).sum())
        out[f"{table}.{col}"] = entry
    return out


def k7(t: Tables) -> Dict[str, Any]:
    df = t.get("magview", ["age_at_study_anon", "menarcheage_anon", "menopauseage_anon", "pregnancyage_anon", "livebirths"])
    out: Dict[str, Any] = {}
    age = pd.to_numeric(df["age_at_study_anon"], errors="coerce")
    out["age_at_study_anon"] = {"min": float(age.min()), "max": float(age.max()), "at_89": int((age == 89).sum()),
                                "at_90": int((age == 90).sum()), "above_90": int((age > 90).sum()),
                                "below_0": int((age < 0).sum()), "at_0": int((age == 0).sum())}
    for col in ("menarcheage_anon", "menopauseage_anon", "pregnancyage_anon", "livebirths"):
        v = pd.to_numeric(df[col], errors="coerce")
        out[col] = {"rows": int(v.notna().sum()), "zero": int((v == 0).sum()), "negative": int((v < 0).sum()),
                    "at_or_above_99": int((v >= 99).sum()), "max_below_99": float(v[v < 99].max())}
    return out


def _mg_join(t: Tables, raw_cols: List[str]) -> pd.DataFrame:
    clean = t.get("images_mg_v2", ["SOPInstanceUID_anon", "FinalImageType", "Manufacturer", "ImagesInAcquisition"])
    raw = t.get("mg_v2_raw", ["SOPInstanceUID_anon"] + raw_cols)
    return clean.merge(raw[["SOPInstanceUID_anon"] + raw_cols].drop_duplicates("SOPInstanceUID_anon"),
                       on="SOPInstanceUID_anon", how="left")


def k8(t: Tables) -> Dict[str, Any]:
    j = _mg_join(t, ["SOPClassUID", "ImageType"])
    iia = pd.to_numeric(j["ImagesInAcquisition"], errors="coerce")
    sel = j[j["Manufacturer"].astype(str).str.upper().str.contains("HOLOGIC") & (j["FinalImageType"].astype(str) == "3D") & (iia == 1)]
    return {"rows": int(len(sel)), "sopclass_x_imagetype": crosstab(sel, ["SOPClassUID", "ImageType"], 30)}


HIDDEN = ("ImageLateralityFinal", "ImageLaterality", "FinalImageType", "ImageType", "LossyImageCompression",
          "QualityControlImage", "patient_language", "stage", "T_Stage", "N_Stage", "M_Stage", "STAGE_GRP",
          "DERIVED_AJCC_6_STAGE_GRP", "DERIVED_AJCC_7_STAGE_GRP", "DERIVED_EOD_2018_STAGE_GROUP",
          "DERIVED_SUMMARY_STAGE_2018", "DATE_OF_DIAGNOSIS_MISSING_DATE_PART", "RX_SUMM_DATE_HORMONE_MISSING_DATE_PART",
          "RX_SUMM_DT_SURGERY_MISSING_DATE_PART", "RX_SUMM_DATE_CHEMO_MISSING_DATE_PART",
          "RX_SUMM_DATE_BRM_MISSING_DATE_PART", "RX_SUMM_DT_RADIATION_MISSING_DATE_PART",
          "RX_SUMM_DATE_OTHER_MISSING_DATE_PART", "DATE_OF_LAST_CONTACT_MISSING_DATE_PART")
HIDDEN_TABLES = ("images_v1c", "images_mg_v2", "mg_v2_raw", "mr_v2", "magview", "registry")


def k9(t: Tables) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for table in HIDDEN_TABLES:
        if table not in t.paths:
            continue
        df = t.get(table, [])
        for col in [c for c in HIDDEN if c in df.columns]:
            out[f"{table}.{col}"] = counts(df[col], 60)
        if "ImagesInAcquisition" in df.columns:
            v = pd.to_numeric(df["ImagesInAcquisition"], errors="coerce")
            out[f"{table}.ImagesInAcquisition"] = {"rows": int(v.notna().sum()), "equals_1": int((v == 1).sum()),
                                                   "above_1": int((v > 1).sum()), "max": float(v.max())}
    return out


def k10(t: Tables) -> Dict[str, Any]:
    pairs = (("ESTROGEN_RECEPTOR", "CS_SITE_SPECIFIC_FACTOR1_ER", "ESTROGEN_RECEPTOR_SUMMARY"),
             ("PROGESTERONE_RECEPTOR", "CS_SITE_SPECIFIC_FACTOR2_PR", "PROGESTERONE_RECEPTOR_SUMMARY"),
             ("HER2", "CS_SITE_SPECIFIC_FACTOR15_HER2", "HER2_OVERALL_SUMMARY"))
    df = t.get("registry", [c for p in pairs for c in p])
    out = {}
    for target, cs, summary in pairs:
        frame = pd.DataFrame({target: text(df[target]), cs: text(df[cs]), summary: text(df[summary])})
        out[target] = crosstab(frame, [target, cs, summary], 80)
    return out


def k11(t: Tables) -> Dict[str, Any]:
    df = t.get("magview", ["mdelayed", "mdelayed.1", "path_severity", "invsize", "tnmpn", "node_pos"])
    both = df[["mdelayed", "mdelayed.1"]].dropna()
    sev, inv = text(df["path_severity"]), pd.to_numeric(df["invsize"], errors="coerce")
    pn1a = text(df["tnmpn"]).str.upper() == "PN1A"
    npos = pd.to_numeric(df["node_pos"], errors="coerce")
    return {"mdelayed_rows_both": int(len(both)),
            "mdelayed_equal": int((text(both["mdelayed"]) == text(both["mdelayed.1"])).sum()),
            "severity0_rows": int((sev == "0").sum()), "severity0_invsize_0": int(((sev == "0") & (inv == 0)).sum()),
            "severity0_invsize_null": int(((sev == "0") & inv.isna()).sum()),
            "pn1a_rows": int(pn1a.sum()), "pn1a_node_pos_0": int((pn1a & (npos == 0)).sum()),
            "pn1a_node_pos_null": int((pn1a & npos.isna()).sum())}


def k12(t: Tables) -> Dict[str, Any]:
    df = t.get("mg_v2_raw", ["SOPClassUID", "Modality", "SecondaryCaptureDeviceManufacturer", "PresentationIntentType"])
    frame = df.assign(secondary_capture_device=df["SecondaryCaptureDeviceManufacturer"].notna().map({True: "present", False: "absent"}))
    return {"sopclass_x_modality_x_sc_device_x_intent":
            crosstab(frame, ["SOPClassUID", "Modality", "secondary_capture_device", "PresentationIntentType"], 60)}


def k13(t: Tables) -> Dict[str, Any]:
    from mammo_aligner import Alignment

    out: Dict[str, Any] = {}
    for table, lat in (("images_v1c", "ImageLateralityFinal"), ("mg_v2_raw", "ImageLaterality")):
        cols = ["PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", lat, "ViewPosition", "Manufacturer"]
        extra = [c for c in ("FinalImageType", "ImagesInAcquisition") if table == "images_v1c" or c == "ImagesInAcquisition"]
        try:
            df = t.get(table, cols + extra)
        except LookupError as exc:
            out[table] = {"skipped": str(exc)}
            continue

        def outcome(row: pd.Series) -> str:
            try:
                o = Alignment.from_orientation(row["PatientOrientation"], row[lat])
                f = Alignment.from_fov(row["FieldOfViewRotation"], row["FieldOfViewHorizontalFlip"], row[lat],
                                       row["ViewPosition"], row["Manufacturer"])
            except Exception as exc:
                return f"error: {type(exc).__name__}"
            if o.is_known and f.is_known:
                return "agree" if o == f else ("differ: chest wall" if o.chest_wall != f.chest_wall else "differ: superior")
            return f"orientation {'known' if o.is_known else 'unknown'} / fov {'known' if f.is_known else 'unknown'}"

        frame = df.copy()
        frame["outcome"] = frame.apply(outcome, axis=1)
        if table == "mg_v2_raw":
            frame["FinalImageType"] = pd.to_numeric(frame["ImagesInAcquisition"], errors="coerce").gt(1).map({True: "IIA>1", False: "IIA<=1"})
        out[table] = crosstab(frame, ["Manufacturer", "FinalImageType", "ViewPosition", "outcome"], 150)
    return out


def k14(t: Tables) -> Dict[str, Any]:
    j = _mg_join(t, ["ImageType"])
    j["single_acquisition"] = pd.to_numeric(j["ImagesInAcquisition"], errors="coerce").eq(1).map({True: "IIA=1", False: "IIA!=1"})
    return {"finaltype_x_manufacturer_x_imagetype_x_iia": crosstab(j, ["FinalImageType", "Manufacturer", "ImageType", "single_acquisition"], 80)}


def k15(t: Tables) -> Dict[str, Any]:
    df = t.get("images_v1c", ["Manufacturer", "FinalImageType", "PixelSpacing", "ImagerPixelSpacing"])
    frame = df.assign(PixelSpacing=df["PixelSpacing"].notna().map({True: "present", False: "null"}),
                      ImagerPixelSpacing=df["ImagerPixelSpacing"].notna().map({True: "present", False: "null"}))
    return {"manufacturer_x_type_x_spacing": crosstab(frame, ["Manufacturer", "FinalImageType", "PixelSpacing", "ImagerPixelSpacing"], 80)}


def k16(t: Tables) -> Dict[str, Any]:
    img = t.get("images_v1c", ["acc_anon", "empi_anon", "study_date_anon"])[["acc_anon", "empi_anon", "study_date_anon"]]
    mv = t.get("magview", ["acc_anon", "empi_anon", "studydate_anon"])[["acc_anon", "empi_anon", "studydate_anon"]]
    j = img.drop_duplicates("acc_anon").merge(mv.drop_duplicates("acc_anon"), on="acc_anon", suffixes=("_img", "_mv"))
    date_diff = days(j["study_date_anon"]) != days(j["studydate_anon"])
    empi_diff = text(j["empi_anon_img"]) != text(j["empi_anon_mv"])
    return {"shared_accessions": int(len(j)), "date_disagree": int(date_diff.sum()), "empi_disagree": int(empi_diff.sum()),
            "date_disagree_and_empi_disagree": int((date_diff & empi_diff).sum())}


def k18(t: Tables) -> Dict[str, Any]:
    mv = t.get("magview", ["empi_anon", "acc_anon"])
    patients, exams = set(text(mv["empi_anon"]).dropna()), set(text(mv["acc_anon"]).dropna())
    out: Dict[str, Any] = {}
    for table, pcol, acols in (("registry", "empi_anon", []), ("mr_v2", "empi_anon", ["acc_anon", "AccessionNumber_anon"]),
                               ("mg_v2_raw", "empi_anon", ["AccessionNumber_anon"]), ("images_mg_v2", "empi_anon", ["AccessionNumber_anon"]),
                               ("images_v1c", "empi_anon", ["acc_anon"])):
        try:
            df = t.get(table, [pcol])
        except LookupError as exc:
            out[table] = {"skipped": str(exc)}
            continue
        p = set(text(df[pcol]).dropna())
        entry = {"patients": len(p), "patients_in_magview": len(p & patients)}
        for col in [c for c in acols if c in df.columns]:
            a = set(text(df[col]).dropna())
            entry[f"{col}_exams"] = len(a)
            entry[f"{col}_exams_in_magview"] = len(a & exams)
        out[table] = entry
    return out


def k17(t: Tables) -> Dict[str, Any]:
    df = t.get("mr_v2", ["acc_anon", "empi_anon", "SeriesInstanceUID_anon"])
    per_acc = df.groupby("acc_anon")["empi_anon"].nunique()
    shared = per_acc[per_acc > 1].index
    sub = df[df["acc_anon"].isin(shared)]
    per_series = sub.groupby("SeriesInstanceUID_anon")["empi_anon"].nunique()
    return {"accessions": int(len(per_acc)), "accessions_with_several_patients": int(len(shared)),
            "their_series": int(len(per_series)), "series_with_several_patients": int((per_series > 1).sum())}


CHECKS: Tuple[Check, ...] = (
    ("K1", "S1-004/005 pathology grain", {"magview": PROC_KEY + ["acc_anon", "numfind"] + PATH_COLS}, k1),
    ("K2", "S1-024 registry key", {"registry": ["empi_anon", "TUMOR_RECORD_NUMBER", "SEQUENCE_NUMBER", "DATE_OF_DIAGNOSIS_ANON", "cancer_outcome_registry_id"]}, k2),
    ("K3", "S2-003 PatientID space", {"magview_phi_anon": ["empi_anon", "empi", "cmrn", "ejcmrn", "euhmrn"],
                                     "images_v1b_phi_anon": ["empi_anon", "PatientID"],
                                     "mg_v2_raw": ["empi_anon", "PatientID", "0_OtherPatientIDsSequence_PatientID"]}, k3),
    ("K4", "S2-002 v1b accession/date exceptions", {"images_v1b_phi_anon": ["empi_anon", "acc_anon", "AccessionNumber", "study_date_anon", "StudyDate"]}, k4),
    ("K5", "S2-009 DICOM dates unshifted", {"mg_v2_raw": ["StudyDate", "StudyDate_anon", "ContentDate", "SeriesDate", "AcquisitionDate"]}, k5),
    ("K6", "S2-015 path layout", {"images_v1c": ["anon_dicom_path"],
                                  "mr_v2": ["anon_dicom_path", "StudyInstanceUID_anon", "SeriesInstanceUID_anon", "SOPInstanceUID_anon"],
                                  "mg_v2_raw": ["anon_dicom_path", "original_dicom_path", "StudyInstanceUID_anon", "SeriesInstanceUID_anon", "SOPInstanceUID_anon"]}, k6),
    ("K7", "S3-015/017 age bounds and zero sentinels", {"magview": ["age_at_study_anon", "menarcheage_anon", "menopauseage_anon", "pregnancyage_anon", "livebirths"]}, k7),
    ("K8", "S5-025 Hologic 3D with ImagesInAcquisition 1", {"images_mg_v2": ["SOPInstanceUID_anon", "FinalImageType", "Manufacturer", "ImagesInAcquisition"],
                                                             "mg_v2_raw": ["SOPInstanceUID_anon", "SOPClassUID", "ImageType"]}, k8),
    ("K9", "audit 'age' regex: hidden value lists (S3-016, S4-003, S4-005, S5-028)", {t: list(HIDDEN) + ["ImagesInAcquisition"] for t in HIDDEN_TABLES}, k9),
    ("K10", "S4-002 receptor derivation", {"registry": ["ESTROGEN_RECEPTOR", "CS_SITE_SPECIFIC_FACTOR1_ER", "ESTROGEN_RECEPTOR_SUMMARY",
                                                       "PROGESTERONE_RECEPTOR", "CS_SITE_SPECIFIC_FACTOR2_PR", "PROGESTERONE_RECEPTOR_SUMMARY",
                                                       "HER2", "CS_SITE_SPECIFIC_FACTOR15_HER2", "HER2_OVERALL_SUMMARY"]}, k10),
    ("K11", "S4-011/012 zero fills, mdelayed.1", {"magview": ["mdelayed", "mdelayed.1", "path_severity", "invsize", "tnmpn", "node_pos"]}, k11),
    ("K12", "S5-013 secondary-capture rule", {"mg_v2_raw": ["SOPClassUID", "Modality", "SecondaryCaptureDeviceManufacturer", "PresentationIntentType"]}, k12),
    ("K13", "S5-004 orientation vs FOV agreement", {"images_v1c": ["PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "ImageLateralityFinal", "ViewPosition", "Manufacturer", "FinalImageType", "ImagesInAcquisition"],
                                                   "mg_v2_raw": ["PatientOrientation", "FieldOfViewRotation", "FieldOfViewHorizontalFlip", "ImageLaterality", "ViewPosition", "Manufacturer", "ImagesInAcquisition"]}, k13),
    ("K14", "S5-011 V2 synthetic 2D", {"images_mg_v2": ["SOPInstanceUID_anon", "FinalImageType", "Manufacturer", "ImagesInAcquisition"],
                                       "mg_v2_raw": ["SOPInstanceUID_anon", "ImageType"]}, k14),
    ("K15", "S5-026 v1 pixel spacing coverage", {"images_v1c": ["Manufacturer", "FinalImageType", "PixelSpacing", "ImagerPixelSpacing"]}, k15),
    ("K16", "S1-023 image vs MagView date/patient disagreement", {"images_v1c": ["acc_anon", "empi_anon", "study_date_anon"],
                                                                  "magview": ["acc_anon", "empi_anon", "studydate_anon"]}, k16),
    ("K17", "S1-017 MR accessions across patients", {"mr_v2": ["acc_anon", "empi_anon", "SeriesInstanceUID_anon"]}, k17),
    ("K18", "S2-014 patient/exam ID space of registry, V2 MG and MRI vs MagView",
     {"magview": ["empi_anon", "acc_anon"], "registry": ["empi_anon"], "mr_v2": ["empi_anon", "acc_anon", "AccessionNumber_anon"],
      "mg_v2_raw": ["empi_anon", "AccessionNumber_anon"], "images_mg_v2": ["empi_anon", "AccessionNumber_anon"],
      "images_v1c": ["empi_anon", "acc_anon"]}, k18),
)


def write_json(path: Path, payload: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=1, default=str))
    os.replace(tmp, path)


def markdown(results: Dict[str, Any]) -> str:
    lines = ["# C0 audit follow-up checks", ""]
    for cid, entry in results.items():
        lines += [f"## {cid}: {entry['question']}", ""]
        if "error" in entry:
            lines += [f"FAILED: `{entry['error']}`", ""]
            continue
        lines += ["```json", json.dumps(entry.get("result"), indent=1, default=str), "```", ""]
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--table", action="append", required=True, metavar="NAME=PATH")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", default=None, help="comma-separated check ids")
    parser.add_argument("--redo", action="append", default=[], metavar="ID")
    args = parser.parse_args(argv)
    paths = {}
    for spec in args.table:
        name, _, path = spec.partition("=")
        paths[name.split("@")[0]] = Path(path)
    only = set(args.only.split(",")) if args.only else None
    selected = [c for c in CHECKS if only is None or c[0] in only]
    needs: Dict[str, set] = {}
    for _, _, tables, _ in selected:
        for table, cols in tables.items():
            needs.setdefault(table, set()).update(cols)
    store = Tables(paths, needs)
    (args.out / "checks").mkdir(parents=True, exist_ok=True)
    results: Dict[str, Any] = {}
    failed = []
    for cid, question, _, run in selected:
        saved = args.out / "checks" / f"{cid}.json"
        if saved.exists() and cid not in args.redo:
            previous = json.loads(saved.read_text())
            if "error" not in previous:
                print(f"{cid}: reused", flush=True)
                results[cid] = previous
                continue
        print(f"{cid}: {question} ...", flush=True)
        started = time.time()
        try:
            entry = {"question": question, "result": scrub(run(store))}
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:
            message = re.sub(r"(['\"])(.*?)\1", lambda m: m.group(1) + mask(m.group(2)) + m.group(1), str(exc))[:300]
            entry = {"question": question, "error": f"{type(exc).__name__}: {message}",
                     "where": [ln for ln in traceback.format_exc().splitlines() if ln.startswith("  File ")][-3:]}
            failed.append(cid)
            print(f"  ! {cid} failed: {entry['error']}", file=sys.stderr, flush=True)
        entry["seconds"] = round(time.time() - started, 1)
        write_json(saved, entry)
        results[cid] = entry
        write_json(args.out / "followup.json", results)
        (args.out / "followup.md").write_text(markdown(results))
    write_json(args.out / "followup.json", results)
    (args.out / "followup.md").write_text(markdown(results))
    print(f"wrote {args.out}/followup.md and followup.json")
    if failed:
        print(f"failed: {', '.join(failed)} (rerun the same command to retry them)", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
