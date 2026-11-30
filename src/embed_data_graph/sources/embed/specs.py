"""Declarative table specs: the level each EMBED source column belongs to.

Each table that ``load_embed`` accepts has one ``TableSpec``. It declares the
table's default level, an optional column-to-level map (exact names or
patterns), the key columns of every level the table's rows can reach, and the
identity role and space of key, date and age columns. ``TABLE_SPECS`` holds
the shipped specs; ``TableSpec.with_levels`` returns a copy with columns moved
to other levels, and ``columns.resolve_columns(levels=...)`` applies such
overrides per call.

Specs are declarations. The loader keys entities and binds typed fields
through ``DEFAULT_COLUMNS``; storing every raw column at its spec level is the
level router's job. Until the router lands, a spec does not change what a load
produces. The MagView pathology key (procedure x finding) and the registry
key ``(empi_anon, TUMOR_RECORD_NUMBER)`` are declared here ahead of the loader.

Original-space partners of ``*_anon`` columns (for example MagView ``empi``)
are not listed: they take their partner's level and role through the identity
space pairing rule. Columns listed with ``space="orig"`` are original-space
attributes that have no anonymized partner, such as the site MRNs ``cmrn``,
``ejcmrn`` and ``euhmrn``; they are never keys.

Examples
--------
>>> from embed_data_graph.sources.embed.specs import TABLE_SPECS
>>> magview = TABLE_SPECS["magview"]
>>> magview.level_of("tissueden"), magview.level_of("path3"), magview.level_of("unlisted")
('exam', 'pathology', 'finding')
>>> magview.keys["pathology"]
('empi_anon', 'procdate_anon', 'type', 'bside', 'acc_anon', 'numfind')
>>> TABLE_SPECS["registry"].level_of("VITAL_STATUS")
'patient'
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Literal, Mapping, Optional, Tuple, get_args

EmbedTable = Literal[
    "patients",
    "exams",
    "findings",
    "images",
    "rois",
    "hormone_history",
    "procedure_history",
    "body_measurements",
    "cancer_history",
    "procedures",
    "pathology",
    "magview",
    "registry",
]
"""Names of the tables ``load_embed`` accepts, as its keyword arguments."""

ColumnLevel = Literal[
    "patient",
    "patient@exam",
    "exam",
    "finding",
    "procedure",
    "pathology",
    "registry",
    "image",
    "roi",
    "history",
    "measurement",
]
"""Levels a source column can be stored at.

``patient@exam`` is a patient attribute recorded per exam (for example age at
study); ``history`` and ``measurement`` are the patient-reported history and
dated body-measurement observations. ``pathology`` in MagView is one row per
procedure x finding.
"""

ColumnRole = Literal[
    "patient_id",
    "accession",
    "finding_number",
    "procedure_type",
    "laterality",
    "record_id",
    "path",
    "date",
    "age",
    "linked_accession",
    "registry_id",
    "sop_instance_uid",
    "series_instance_uid",
    "study_instance_uid",
]
"""What a classified column holds: an identity part, a date or an age."""

Space = Literal["anon", "orig"]
"""Identity space of a space-bound column: anonymized or original (PHI)."""

EMBED_TABLES: Tuple[EmbedTable, ...] = get_args(EmbedTable)
COLUMN_LEVELS: Tuple[ColumnLevel, ...] = get_args(ColumnLevel)

_PROCEDURE_KEY_ROLES: Tuple[ColumnRole, ...] = ("patient_id", "date", "procedure_type", "laterality")

LEVEL_KEY_ROLES: Mapping[ColumnLevel, Tuple[ColumnRole, ...]] = MappingProxyType({
    "patient": ("patient_id",),
    "patient@exam": ("patient_id", "accession"),
    "exam": ("accession",),
    "finding": ("accession", "finding_number"),
    "procedure": _PROCEDURE_KEY_ROLES,
    "pathology": (*_PROCEDURE_KEY_ROLES, "accession", "finding_number"),
    "registry": ("patient_id", "record_id"),
    "image": ("path",),
    "roi": ("path",),
    "history": ("patient_id",),
    "measurement": ("patient_id", "date"),
})
"""Roles of the key columns each level needs, in key order.

A table reaches a level only when its spec declares key columns with these
roles. ``roi`` rows are keyed by their image's path plus their position in the
image's ROI collection; ``history`` rows have no durable key beyond the
patient.
"""


@dataclass(frozen=True)
class ColumnRule:
    """Where one source column (or a family of columns) is stored.

    Parameters
    ----------
    column : str
        Physical column name. With ``pattern=True`` it is a regular expression
        that must match the whole name (``re.fullmatch``).
    level : ColumnLevel
        Level whose entity stores the raw value.
    role : ColumnRole or None, optional
        What the column holds when it is an identity part, a date or an age.
        Default None: an ordinary attribute.
    space : {"anon", "orig"} or None, optional
        Identity space of a space-bound column. Default None: space-free, or
        a DICOM-named column whose space follows the table version.
    pattern : bool, optional
        Default False matches ``column`` exactly.

    Raises
    ------
    ValueError
        Empty column, unknown level, role or space, or an invalid pattern.
    """

    column: str
    level: ColumnLevel
    role: Optional[ColumnRole] = None
    space: Optional[Space] = None
    pattern: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.column, str) or not self.column.strip():
            raise ValueError("ColumnRule.column must be a non-empty string")
        _check_choice("level", self.level, COLUMN_LEVELS)
        if self.role is not None:
            _check_choice("role", self.role, get_args(ColumnRole))
        if self.space is not None:
            _check_choice("space", self.space, get_args(Space))
        if self.pattern:
            re.compile(self.column)

    def matches(self, column: str) -> bool:
        """Return whether this rule covers the physical ``column`` name."""
        if self.pattern:
            return re.fullmatch(self.column, column) is not None
        return column == self.column


@dataclass(frozen=True)
class TableSpec:
    """Levels, keys and column map of one EMBED input table.

    Parameters
    ----------
    table : EmbedTable
        The ``load_embed`` table name.
    default_level : ColumnLevel
        Level of every column no rule covers.
    keys : mapping of ColumnLevel to tuple of str
        Key columns of each level the table's rows reach, in the role order
        of ``LEVEL_KEY_ROLES``. Copied into a read-only mapping.
    rules : tuple of ColumnRule, optional
        The column-to-level map. Exact rules win over patterns; patterns are
        tried in order. Default () sends every column to ``default_level``.
    fallback_level : ColumnLevel or None, optional
        Level for default-level columns of a row that lacks the default
        level's key: MagView rows without a finding store them on the exam.
        Default None.

    Raises
    ------
    ValueError
        A default, fallback or rule level the table cannot reach, a key
        column without an exact rule, or an exact column listed twice.

    Notes
    -----
    Specs are immutable; ``with_levels`` returns a new spec. Equality compares
    every field.
    """

    table: EmbedTable
    default_level: ColumnLevel
    keys: Mapping[ColumnLevel, Tuple[str, ...]]
    rules: Tuple[ColumnRule, ...] = ()
    fallback_level: Optional[ColumnLevel] = None
    _exact: Mapping[str, ColumnRule] = field(init=False, repr=False, compare=False)
    _patterns: Tuple[ColumnRule, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        _check_choice("table", self.table, EMBED_TABLES)
        keys = MappingProxyType({level: tuple(columns) for level, columns in self.keys.items()})
        object.__setattr__(self, "keys", keys)
        object.__setattr__(self, "rules", tuple(self.rules))
        exact: dict[str, ColumnRule] = {}
        for rule in self.rules:
            if not rule.pattern:
                if rule.column in exact:
                    raise ValueError(f"{self.table} spec lists column {rule.column!r} twice")
                exact[rule.column] = rule
        object.__setattr__(self, "_exact", MappingProxyType(exact))
        object.__setattr__(self, "_patterns", tuple(rule for rule in self.rules if rule.pattern))
        for level in keys:
            _check_choice("key level", level, COLUMN_LEVELS)
        named: list[tuple[str, Optional[ColumnLevel]]] = [
            ("default_level", self.default_level), ("fallback_level", self.fallback_level),
            *((f"rule {rule.column!r}", rule.level) for rule in self.rules)]
        for what, maybe_level in named:
            if maybe_level is not None:
                self._require_reachable(maybe_level, what)
        for level, columns in keys.items():
            for column in columns:
                if column not in exact:
                    raise ValueError(f"{self.table} key column {column!r} of {level!r} has no exact rule")

    @property
    def reachable_levels(self) -> Tuple[ColumnLevel, ...]:
        """Levels this table's rows can reach, in ``COLUMN_LEVELS`` order."""
        return tuple(level for level in COLUMN_LEVELS if level in self.keys)

    @property
    def key_columns(self) -> frozenset[str]:
        """Every column that is part of some level's key."""
        return frozenset(column for columns in self.keys.values() for column in columns)

    def rule_for(self, column: str) -> Optional[ColumnRule]:
        """Return the rule covering ``column``, or None when the default applies.

        An exact rule wins; otherwise the first matching pattern.
        """
        rule = self._exact.get(column)
        if rule is not None:
            return rule
        return next((rule for rule in self._patterns if rule.matches(column)), None)

    def level_of(self, column: str) -> ColumnLevel:
        """Return the level that stores ``column``: its rule's, else the default."""
        rule = self.rule_for(column)
        return self.default_level if rule is None else rule.level

    def with_levels(self, levels: Mapping[str, ColumnLevel]) -> "TableSpec":
        """Return a copy that stores the named columns at other levels.

        Parameters
        ----------
        levels : mapping of str to ColumnLevel
            Exact physical column name to level. A covered column keeps its
            rule's role and space; an uncovered one gets neither. The input is
            not retained.

        Returns
        -------
        TableSpec
            A new spec; this one is unchanged. An empty mapping returns self.

        Raises
        ------
        ValueError
            An unknown level (the message lists the valid ones), a level this
            table cannot reach (the message names the key roles it lacks), a
            key column moved to another level, or a mapping that looks
            reversed (``{level: column}``).
        TypeError
            ``levels`` is not a mapping, or a column name is not a string.
        """
        if not isinstance(levels, Mapping):
            raise TypeError(f"levels[{self.table!r}] must be a mapping of column names to levels")
        if not levels:
            return self
        _check_not_reversed(self.table, levels)
        replaced: dict[str, ColumnRule] = {}
        for column, level in levels.items():
            if not isinstance(column, str) or not column.strip():
                raise TypeError(f"levels[{self.table!r}] column names must be non-empty strings")
            _check_choice(f"levels[{self.table!r}][{column!r}]", level, COLUMN_LEVELS)
            self._require_reachable(level, f"levels[{self.table!r}][{column!r}]")
            current = self.rule_for(column)
            if column in self.key_columns and current is not None and current.level != level:
                raise ValueError(f"{column!r} is a key column of {self.table} stored at "
                                 f"{current.level!r}; it cannot move to {level!r}")
            role = None if current is None else current.role
            space = None if current is None else current.space
            replaced[column] = ColumnRule(column, level, role=role, space=space)
        rules = tuple(rule for rule in self.rules if rule.pattern or rule.column not in replaced)
        return TableSpec(self.table, self.default_level, self.keys,
                         (*replaced.values(), *rules), self.fallback_level)

    def _require_reachable(self, level: ColumnLevel, what: str) -> None:
        if level in self.keys:
            return
        roles = ", ".join(LEVEL_KEY_ROLES[level])
        reachable = ", ".join(self.reachable_levels)
        raise ValueError(f"{what}: {self.table} cannot reach level {level!r}; it has no key "
                         f"columns for {roles}. Reachable levels: {reachable}")


def _check_choice(what: str, value: object, choices: Iterable[str]) -> None:
    choices = tuple(choices)
    if value not in choices:
        raise ValueError(f"Unknown {what} {value!r}; valid choices: {', '.join(choices)}")


def _check_not_reversed(table: str, levels: Mapping[str, object]) -> None:
    flipped = [key for key, value in levels.items() if key in COLUMN_LEVELS and value not in COLUMN_LEVELS]
    if flipped:
        example = flipped[0]
        raise ValueError(
            f"levels[{table!r}] looks reversed: {example!r} is a level name, not a column. "
            f"Map column names to levels, for example {{{levels[example]!r}: {example!r}}}"
        )


def _anon(column: str) -> Optional[Space]:
    return "anon" if column.lower().endswith("_anon") or column == "anon_dicom_path" else None


def _rules(level: ColumnLevel, *columns: str, role: Optional[ColumnRole] = None,
           space: Optional[Space] = None) -> Tuple[ColumnRule, ...]:
    return tuple(ColumnRule(column, level, role=role, space=space or _anon(column)) for column in columns)


def _rule(column: str, level: ColumnLevel, role: Optional[ColumnRole] = None,
          space: Optional[Space] = None) -> ColumnRule:
    return ColumnRule(column, level, role=role, space=space or _anon(column))


def _pattern(regex: str, level: ColumnLevel, role: Optional[ColumnRole] = None,
             space: Optional[Space] = None) -> ColumnRule:
    return ColumnRule(regex, level, role=role, space=space, pattern=True)


_PATIENT = "empi_anon"
_ACCESSION = "acc_anon"
_PROCEDURE_KEY = ("empi_anon", "procdate_anon", "type", "bside")
_CLINICAL_KEYS: Mapping[ColumnLevel, Tuple[str, ...]] = {
    "patient": (_PATIENT,),
    "patient@exam": (_PATIENT, _ACCESSION),
    "exam": (_ACCESSION,),
    "finding": (_ACCESSION, "numfind"),
    "procedure": _PROCEDURE_KEY,
    "pathology": (*_PROCEDURE_KEY, _ACCESSION, "numfind"),
}


def _clinical_keys(*levels: ColumnLevel) -> Mapping[ColumnLevel, Tuple[str, ...]]:
    return {level: _CLINICAL_KEYS[level] for level in levels}


_CLINICAL_KEY_RULES = (
    _rule(_PATIENT, "patient", "patient_id"),
    _rule(_ACCESSION, "exam", "accession"),
    _rule("numfind", "finding", "finding_number"),
    _rule("procdate_anon", "procedure", "date"),
    _rule("type", "procedure", "procedure_type"),
    _rule("bside", "procedure", "laterality"),
)

_MAGVIEW_RULES: Tuple[ColumnRule, ...] = (
    *_CLINICAL_KEY_RULES,
    # Patient demographics; the site MRNs are original-space attributes (D-e).
    *_rules("patient", "GENDER_DESC", "race", "ethnicity", "ethnic", "patient_language",
            "cohort_num", "open_data_flag", "ASHKENAZI"),
    _rule("PATIENT_BIRTH_DT_anon", "patient", "date"),
    *_rules("patient", "cmrn", "ejcmrn", "euhmrn", space="orig"),
    # Patient attributes recorded per exam.
    *_rules("patient@exam", "age_at_study_anon", "menarcheage_anon", "menopauseage_anon",
            "pregnancyage_anon", role="age"),
    *_rules("patient@exam", "livebirths", "height", "weight"),
    # Exam.
    *_rules("exam", "desc", "modality_desc", "modality", "loc_num_anon", "accession_type",
            "mg_exam_type", "vtype", "tissueden", "total_L_find", "total_R_find", "dstatus",
            "version", "linked_study_flag", "extract_flag", "proc_flag", "biopsy_flag",
            "addendum_flag", "linkedaccession_type", "rnumber", "init", "tech_init", "sprocs"),
    *_rules("exam", "studydate_anon", "dt_final_anon", "dt_rel_anon", role="date"),
    _rule("linkedaccession_anon", "exam", "linked_accession"),
    _rule("cancer_outcome_registry_id", "exam", "registry_id"),
    # Finding: mammography, ultrasound and MRI descriptors.
    *_rules("finding", "side", "asses", "recc", "location", "depth", "distance", "size",
            "stable", "new", "changed", "consistent", "mass", "asymmetry", "arch_distortion",
            "calc", "massshape", "massmargin", "massdens", "calcfind", "calcdistri",
            "calcnumber", "otherfind", "implanfind", "secondaryfindings", "USFinding", "shape",
            "orientation", "margins", "modifers", "echotexture", "posteriorfeatures",
            "vascularity", "surroundingtissue", "mfocus", "mshape", "mmargin", "menhance",
            "mdist", "mpattern", "msym", "massoc", "mother", "minitial", "mdelayed",
            "mdelayed.1", "msize", "mbpe_level", "MBPE_SYM"),
    # Procedure session.
    *_rules("procedure", "bcomp", "surgery", "lymphsurg", "diag_out", "bdepth", "binit",
            "surgeon", "biop_loc", "surg_loc"),
    # Pathology: one procedure x finding (D-b), including the per-target
    # technique, biopsy site and location columns.
    *_rules("pathology", "technique", "biopsite", "loc", "bdistance", "path_severity",
            "concord", "hgrade", "stage", "focality", "nfocal", "dcissize", "invsize",
            "superior", "inferior", "anterior", "posterior", "medial", "lateral", "est",
            "estp", "her2", "fish", "ki67", "extracap", "eic", "methodevl", "snode_rem",
            "node_rem", "node_pos", "macrometa", "micrometa", "isocell", "largedp", "path_dr",
            "path_loc"),
    _rule("pdate_anon", "pathology", "date"),
    _pattern(r"path\d+", "pathology"),
    _pattern(r"tnm.*", "pathology"),
    _pattern(r"spec.*", "pathology"),
)

_IMAGE_KEYS: Mapping[ColumnLevel, Tuple[str, ...]] = {
    "patient": (_PATIENT,),
    "patient@exam": (_PATIENT, _ACCESSION),
    "exam": (_ACCESSION,),
    "image": ("anon_dicom_path",),
}
_IMAGE_RULES: Tuple[ColumnRule, ...] = (
    _rule(_PATIENT, "patient", "patient_id"),
    _rule(_ACCESSION, "exam", "accession"),
    _rule("anon_dicom_path", "image", "path"),
    *_rules("patient", "cohort_num", "PatientSex", "PatientName"),
    _rule("PatientID", "patient", "patient_id"),
    _rule("PatientAge", "patient@exam", "age"),
    *_rules("patient@exam", "PatientAddress"),
    *_rules("exam", "StudyDescription", "StudyID", "StudyTime"),
    _rule("study_date_anon", "exam", "date"),
    _rule("StudyDate", "exam", "date"),
    _rule("AccessionNumber", "exam", "accession"),
    # Image UIDs are identity roles, not keys: the anonymized v1 releases have
    # none, and StudyInstanceUID is not unique per accession.
    _rule("SOPInstanceUID", "image", "sop_instance_uid"),
    _rule("SeriesInstanceUID", "image", "series_instance_uid"),
    _rule("StudyInstanceUID", "image", "study_instance_uid"),
)

_HISTORY_KEYS: Mapping[ColumnLevel, Tuple[str, ...]] = {"patient": (_PATIENT,), "history": (_PATIENT,)}
_HISTORY_RULES = (_rule(_PATIENT, "patient", "patient_id"),)

_REGISTRY_RULES: Tuple[ColumnRule, ...] = (
    _rule(_PATIENT, "patient", "patient_id"),
    _rule("TUMOR_RECORD_NUMBER", "registry", "record_id"),
    # A nullable group ID that MagView points at; not part of the key (D-a).
    _rule("cancer_outcome_registry_id", "registry", "registry_id"),
    *_rules("patient", "VITAL_STATUS", "PRIMARY_CAUSE_OF_DEATH", "RACE_1", "NHIA",
            "DATE_OF_LAST_CONTACT_MISSING_DATE_PART"),
    _rule("DATE_OF_LAST_CONTACT_ANON", "patient", "date"),
    _rule("DATE_OF_DIAGNOSIS_ANON", "registry", "date"),
    _rule("AGE_AT_DIAGNOSIS_ANON", "registry", "age"),
    _pattern(r"RX_SUMM_(?:DT|DATE)_[A-Z]+_ANON", "registry", "date", "anon"),
)


def _spec(table: EmbedTable, default: ColumnLevel, keys: Mapping[ColumnLevel, Tuple[str, ...]],
          rules: Tuple[ColumnRule, ...], fallback: Optional[ColumnLevel] = None) -> TableSpec:
    return TableSpec(table, default, keys, rules, fallback)


TABLE_SPECS: Mapping[EmbedTable, TableSpec] = MappingProxyType({
    "patients": _spec("patients", "patient", {"patient": (_PATIENT,), "patient@exam": (_PATIENT, _ACCESSION)}, (
        _rule(_PATIENT, "patient", "patient_id"),
        _rule(_ACCESSION, "patient@exam", "accession"),
        _rule("studydate_anon", "patient@exam", "date"),
        *_rules("patient@exam", "age_at_study_anon", "menarcheage_anon", "menopauseage_anon",
                "pregnancyage_anon", role="age"),
        *_rules("patient@exam", "livebirths"),
    )),
    "exams": _spec("exams", "exam", _clinical_keys("patient", "patient@exam", "exam"), (
        _rule(_PATIENT, "patient", "patient_id"),
        _rule(_ACCESSION, "exam", "accession"),
        _rule("studydate_anon", "exam", "date"),
        _rule("age_at_study_anon", "patient@exam", "age"),
    )),
    "findings": _spec("findings", "finding",
                      _clinical_keys("patient", "exam", "finding"),
                      _CLINICAL_KEY_RULES[:3]),
    "images": _spec("images", "image", _IMAGE_KEYS, _IMAGE_RULES),
    "rois": _spec("rois", "roi", {"image": ("anon_dicom_path",), "roi": ("anon_dicom_path",)},
                  (_rule("anon_dicom_path", "image", "path"),)),
    "hormone_history": _spec("hormone_history", "history", _HISTORY_KEYS, _HISTORY_RULES),
    "procedure_history": _spec("procedure_history", "history", _HISTORY_KEYS, _HISTORY_RULES),
    "cancer_history": _spec("cancer_history", "history", _HISTORY_KEYS, _HISTORY_RULES),
    "body_measurements": _spec(
        "body_measurements", "measurement",
        {"patient": (_PATIENT,), "measurement": (_PATIENT, "collection_date_anon")},
        (_rule(_PATIENT, "patient", "patient_id"), _rule("collection_date_anon", "measurement", "date")),
    ),
    "procedures": _spec("procedures", "procedure",
                        _clinical_keys("patient", "exam", "finding", "procedure"),
                        _CLINICAL_KEY_RULES),
    "pathology": _spec("pathology", "pathology", _CLINICAL_KEYS,
                       (*_CLINICAL_KEY_RULES, _rule("pdate_anon", "pathology", "date"))),
    "magview": _spec("magview", "finding", _CLINICAL_KEYS, _MAGVIEW_RULES, fallback="exam"),
    "registry": _spec("registry", "registry",
                      {"patient": (_PATIENT,), "registry": (_PATIENT, "TUMOR_RECORD_NUMBER")},
                      _REGISTRY_RULES),
})
"""The shipped spec of every ``load_embed`` table, read-only."""


__all__ = [
    "COLUMN_LEVELS",
    "ColumnLevel",
    "ColumnRole",
    "ColumnRule",
    "EMBED_TABLES",
    "EmbedTable",
    "LEVEL_KEY_ROLES",
    "Space",
    "TABLE_SPECS",
    "TableSpec",
]
