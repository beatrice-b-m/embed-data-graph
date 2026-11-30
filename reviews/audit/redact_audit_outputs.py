"""Redact coverage-audit outputs before they leave the server.

Reads an audit output directory (the ``--out`` of ``embed_coverage_audit.py``)
and writes a redacted copy to a new directory. The input is never modified.

What is removed
---------------
Value-bearing fields (``patterns_top``, ``values``, ``numeric``) are removed
from every column that matches a sensitive rule, in every table. Column
names, null fractions, distinct counts and level evidence stay, so reviewers
still see that the column exists. The rules:

* person names and staff: patient, operator, physician, surgeon, radiologist,
  technologist, reader and similar name or ID columns, including ``path_dr``,
  staff initials (``init``, ``tech_init``, ``binit``) and ``rnumber``;
* addresses and contact details, including institution addresses;
* device identifiers: serial numbers (anonymized ones too), station names,
  device and detector IDs;
* raw MagView location codes: ``loc_num``, ``path_loc``, ``biop_loc``,
  ``surg_loc`` and any other ``*_loc`` column; ``*_anon`` versions are kept;
* anonymization records: ``OriginalAttributesSequence`` and similar columns,
  which hold pre-anonymization values;
* DICOM free text: comments, patient history, reasons for study, occupation;
* paths and file names: DICOM paths (anonymized ones too; ``path_layout``
  keeps the layout counts), folders, file names;
* visit and order identifiers: MRN, other patient IDs, placer/filler order
  numbers, study and procedure-step IDs, admission and visit IDs;
* in ``phi`` or ``phi_anon`` tables, every identifier-like column whose name
  does not mark it as anonymized (except non-person DICOM names such as
  ``ProtocolName``, ``ManufacturerModelName`` and ``InstitutionName``), and
  every original column of an anon/original pair.

Every value that survives anywhere in the outputs is then scrubbed: a value
that looks like a date, a DICOM person name (``A^B``), an e-mail address, a
phone number or a long digit run is replaced by its masked pattern. Error
messages keep their exception type and code location; quoted text in them is
masked.

Outputs
-------
In ``--to`` (default: ``<input>_redacted``):

* ``coverage_audit.json``, ``column_levels.json``, ``identity_spaces.json``,
  and ``coverage_audit.md`` (rebuilt from the redacted JSON when
  ``embed_coverage_audit.py`` is importable next to this script or given by
  ``--audit-script``; otherwise left out);
* ``REDACTION_LOG.md``: every column redacted and the rule that matched, and
  every value the scrubber replaced (as its masked pattern).

In the input directory, never shared: ``SURVIVING_VALUES.txt``, every raw
value that remains in the redacted copy, grouped by table and column, so one
short file can be checked by eye instead of the full outputs.

The per-table checkpoints (``tables/``) are not copied; everything in them is
also in ``coverage_audit.json``.

Usage
-----
    python redact_audit_outputs.py audit_out/ [--to audit_out_redacted/]
        [--extra-column TABLE:COLUMN ...] [--extra-pattern REGEX ...]

``--extra-column`` redacts one more column (``*`` as TABLE for every table);
``--extra-pattern`` redacts every column whose name matches a regex.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

VALUE_FIELDS = ("patterns_top", "values", "numeric", "n_patterns")

# (rule, regex on the column name, whether an anonymized-looking name exempts it)
RULES: Tuple[Tuple[str, str, bool], ...] = (
    ("person name or staff", r"patient.?s?.?name|other.?patient.?names|birth.?name|physician|operator|surgeon|"
                             r"radiologist|technologist|reader|responsible.?person|person.?name|performing|"
                             r"referring|requesting|ordering|signed.?by|author|provider|staff|doctor|"
                             r"(^|_)dr($|_)|(^|_)(b|tech_)?init($|_)|initials|rnumber", False),
    ("address or contact", r"address|phone|e.?mail|(^|_)zip|postal|street|(^|_)city($|_)", False),
    ("device identifier", r"serial|station.?name|device.?uid|device.?id|detector.?id|gantry.?id", False),
    ("raw location code", r"loc_?num|_loc($|_)", True),
    ("anonymization record", r"original.?attributes|modified.?attributes|modifying.?system|"
                             r"source.?of.?previous.?values|deidentification|de.?identification", False),
    ("free text", r"comment|additional.?patient.?history|reason.?for|admitting|occupation|medical.?alert|"
                  r"allerg|special.?needs|narrative|impression|(^|_)report($|_)|(^|_)text($|_)", False),
    ("path or file name", r"dicom.?path|(^|_)path$|file.?name|folder|directory|file.?path|"
                          r"(^|_)uri($|_)|(^|_)url($|_)", False),
    ("visit or order identifier", r"mrn|medical.?record|other.?patient.?id|issuer.?of.?patient|placer|filler|"
                                  r"order.?number|study.?id$|procedure.?step.?id|requested.?procedure.?id|"
                                  r"admission.?id|visit|encounter", True),
)
ANON_NAME = re.compile(r"anon", re.IGNORECASE)
# Not identifiers, though the audit's identifier heuristic flags them for containing "name".
NOT_IDENTIFIERS = re.compile(r"protocol.?name|model.?name|institution.?name|code.?meaning|description|"
                             r"body.?part|code.?value|scheme", re.IGNORECASE)

DATE_VALUE = re.compile(r"\b(19|20)\d\d[-/.]?(0?[1-9]|1[0-2])[-/.]?(0?[1-9]|[12]\d|3[01])\b"
                        r"|\b(0?[1-9]|1[0-2])[/.-](0?[1-9]|[12]\d|3[01])[/.-](19|20)?\d\d\b")
PERSON_VALUE = re.compile(r"\^")
EMAIL_VALUE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_VALUE = re.compile(r"\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b")
LONG_DIGITS = re.compile(r"\d{7,}")


def mask(value: Any, limit: int = 60) -> str:
    """The audit's masking: each digit becomes 9, each run of letters becomes A."""
    text = re.sub(r"[A-Za-z]+", "A", re.sub(r"[0-9]", "9", str(value)))
    return text[:limit] + ("…" if len(text) > limit else "")


def risky_value(text: str) -> Optional[str]:
    for label, pattern in (("date", DATE_VALUE), ("person name", PERSON_VALUE), ("e-mail", EMAIL_VALUE),
                           ("phone", PHONE_VALUE), ("long digit run", LONG_DIGITS)):
        if pattern.search(text):
            return label
    return None


class Redactor:
    def __init__(self, extra_columns: Sequence[Tuple[str, str]], extra_patterns: Sequence[str]) -> None:
        self.extra_columns = set(extra_columns)
        self.extra_patterns = [re.compile(p, re.IGNORECASE) for p in extra_patterns]
        self.redacted: List[Tuple[str, str, str]] = []
        self.scrubbed: List[Tuple[str, str, str]] = []
        self.surviving: Dict[Tuple[str, str], List[str]] = {}

    # -- column rules ---------------------------------------------------------

    def column_rule(self, table: str, column: str, report: Dict[str, Any]) -> Optional[str]:
        if (table, column) in self.extra_columns or ("*", column) in self.extra_columns:
            return "--extra-column"
        for pattern in self.extra_patterns:
            if pattern.search(column):
                return f"--extra-pattern {pattern.pattern}"
        anonymized = bool(ANON_NAME.search(column))
        for label, regex, anon_exempt in RULES:
            if re.search(regex, column, re.IGNORECASE) and not (anon_exempt and anonymized):
                return label
        identity = report.get("identity") if isinstance(report.get("identity"), dict) else {}
        version = (identity.get("version") or {}) if isinstance(identity, dict) else {}
        table_version = version.get("declared") or version.get("guess")
        if table_version in ("phi", "phi_anon"):
            originals = {p.get("original") for p in (identity.get("pairs") or {}).values() if isinstance(p, dict)}
            if column in originals:
                return "original-space column of an anon/original pair"
            info = (report.get("columns") or {}).get(column)
            if (isinstance(info, dict) and info.get("identifier_like") and not anonymized
                    and not NOT_IDENTIFIERS.search(column)):
                return f"identifier-like column in a {table_version} table"
        return None

    def redact_tables(self, tables: Dict[str, Any]) -> None:
        for table, report in tables.items():
            if not isinstance(report, dict):
                continue
            for column, info in (report.get("columns") or {}).items():
                if not isinstance(info, dict):
                    continue
                rule = self.column_rule(table, column, report)
                if rule is not None:
                    for field in VALUE_FIELDS:
                        info.pop(field, None)
                    info["redacted"] = rule
                    self.redacted.append((table, column, rule))
                    continue
                self.scrub_column(table, column, info)
            for section in ("alignment", "stacks"):
                if section in report:
                    report[section] = self.scrub_tree(report[section], table, section)
            for error in report.get("errors") or []:
                self.scrub_error(error, table)
            if isinstance(report.get("fatal_error"), dict):
                self.scrub_error(report["fatal_error"], table)

    # -- value scrubbing -------------------------------------------------------

    def scrub_text(self, text: str, table: str, where: str) -> str:
        label = risky_value(text)
        if label is None:
            return text
        masked = mask(text)
        self.scrubbed.append((table, where, f"{label} → `{masked}`"))
        return masked

    def scrub_column(self, table: str, column: str, info: Dict[str, Any]) -> None:
        values = info.get("values")
        if isinstance(values, list):
            kept = []
            for entry in values:
                if isinstance(entry, list) and entry:
                    entry = [self.scrub_text(str(entry[0]), table, column), *entry[1:]]
                    self.surviving.setdefault((table, column), []).append(str(entry[0]))
                kept.append(entry)
            info["values"] = kept
        patterns = info.get("patterns_top")
        if isinstance(patterns, list):  # already masked; re-mask defensively in case of manual edits
            info["patterns_top"] = [[mask(p[0]), *p[1:]] if isinstance(p, list) and p else p for p in patterns]

    def scrub_tree(self, node: Any, table: str, where: str) -> Any:
        if isinstance(node, dict):
            return {key: self.scrub_tree(value, table, f"{where}.{key}") for key, value in node.items()}
        if isinstance(node, list):
            return [self.scrub_tree(value, table, where) for value in node]
        if isinstance(node, str):
            scrubbed = self.scrub_text(node, table, where)
            self.surviving.setdefault((table, where), []).append(scrubbed)
            return scrubbed
        return node

    def scrub_error(self, error: Dict[str, Any], table: str) -> None:
        def quoted(match: "re.Match[str]") -> str:
            return match.group(1) + mask(match.group(2)) + match.group(1)

        message = str(error.get("error", ""))
        error["error"] = re.sub(r"(['\"])(.*?)\1", quoted, message)
        lines = str(error.get("traceback", "")).splitlines()
        kept = [line for line in lines if line.startswith("  File ") or line.startswith("    ")]
        error["traceback"] = "\n".join(kept)
        self.surviving.setdefault((table, f"error[{error.get('section')}]"), []).append(error["error"])


def load_audit_module(path: Optional[Path]) -> Any:
    candidates = [path] if path else [Path(__file__).with_name("embed_coverage_audit.py")]
    for candidate in candidates:
        if candidate and candidate.exists():
            spec = importlib.util.spec_from_file_location("embed_coverage_audit", candidate)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                try:
                    spec.loader.exec_module(module)
                    return module
                except Exception as exc:  # pandas missing, for example
                    print(f"note: could not import {candidate.name} ({type(exc).__name__}); "
                          "coverage_audit.md will be left out", file=sys.stderr)
    return None


def write(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=1, default=str))


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("audit_dir", type=Path)
    parser.add_argument("--to", type=Path, default=None, help="output directory (default: <audit_dir>_redacted)")
    parser.add_argument("--extra-column", action="append", default=[], metavar="TABLE:COLUMN")
    parser.add_argument("--extra-pattern", action="append", default=[], metavar="REGEX")
    parser.add_argument("--audit-script", type=Path, default=None,
                        help="embed_coverage_audit.py, to rebuild coverage_audit.md")
    args = parser.parse_args(argv)

    source = args.audit_dir
    target = args.to or source.with_name(source.name.rstrip("/") + "_redacted")
    if target.resolve() == source.resolve():
        raise SystemExit("--to must differ from the input directory")
    results = json.loads((source / "coverage_audit.json").read_text())
    extra = []
    for spec in args.extra_column:
        table, _, column = spec.partition(":")
        if not (table and column):
            raise SystemExit(f"--extra-column expects TABLE:COLUMN, got {spec!r}")
        extra.append((table, column))

    redactor = Redactor(extra, args.extra_pattern)
    redactor.redact_tables(results.get("tables") or {})
    for error in results.get("cross_table_errors") or []:
        redactor.scrub_error(error, "cross-table")

    target.mkdir(parents=True, exist_ok=True)
    write(target / "coverage_audit.json", results)
    module = load_audit_module(args.audit_script)
    if module is not None:
        (target / "column_levels.json").write_text(json.dumps(module.column_levels(results), indent=1, default=str))
        (target / "coverage_audit.md").write_text(module.markdown_summary(results))
    else:
        stale = target / "coverage_audit.md"
        if stale.exists():
            stale.unlink()
    identity: Dict[str, Any] = {name: (table or {}).get("identity") for name, table in (results.get("tables") or {}).items()}
    identity["_summary"] = results.get("identity_summary", {})
    write(target / "identity_spaces.json", identity)

    log = ["# Redaction log", "", f"Source: `{source.name}`", "",
           "## Columns redacted (patterns, values and numeric summaries removed)", "",
           "| table | column | rule |", "|---|---|---|"]
    log += [f"| {t} | `{c}` | {r} |" for t, c, r in redactor.redacted]
    log += ["", "## Values scrubbed (replaced by their masked pattern)", "",
            "| table | where | what |", "|---|---|---|"]
    log += [f"| {t} | `{w}` | {x} |" for t, w, x in redactor.scrubbed] or ["| — | — | none |"]
    (target / "REDACTION_LOG.md").write_text("\n".join(log) + "\n")

    lines = ["Every raw value left in the redacted copy, by table and column.",
             "Check these by eye; add --extra-column TABLE:COLUMN for anything that should go.", ""]
    for (table, where), values in sorted(redactor.surviving.items()):
        unique = list(dict.fromkeys(values))
        lines.append(f"[{table}] {where} ({len(unique)}): " + " | ".join(unique[:80])
                     + (" | …" if len(unique) > 80 else ""))
    (source / "SURVIVING_VALUES.txt").write_text("\n".join(lines) + "\n")

    print(f"redacted {len(redactor.redacted)} column(s); scrubbed {len(redactor.scrubbed)} value(s)")
    print(f"wrote {target}/ (coverage_audit.json, column_levels.json, identity_spaces.json"
          f"{', coverage_audit.md' if module is not None else ''}, REDACTION_LOG.md)")
    print(f"check {source / 'SURVIVING_VALUES.txt'} before sharing")


if __name__ == "__main__":
    main()
