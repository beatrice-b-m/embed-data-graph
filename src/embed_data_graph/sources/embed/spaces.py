"""Which identity space each column of an EMBED table belongs to.

EMBED tables come in three versions: ``anon`` (anonymized identifiers only),
``phi`` (original identifiers only) and ``phi_anon`` (both). A column is
classified by these rules, first match wins:

1. **Declared spaces** in ``sources.embed.specs``: every ``*_anon`` column
   and ``anon_dicom_path`` is ``anon``; the site MRNs ``cmrn``, ``ejcmrn`` and
   ``euhmrn`` are ``orig``.
2. **Pairing.** An anonymized column's original partner is named by a
   per-load override (``phi_pairs=``), else by ``PHI_EXCEPTIONS`` for the
   table's family, else by stripping the ``_anon`` suffix. Names match
   case-insensitively. The partner is ``orig``. For a ``phi`` table, which has
   no anonymized columns, the *reverse map* recognizes the partners of the
   table's known anonymized columns (MagView ``empi``, ``accession``).
3. **Table version** for DICOM tag names, DICOM date elements and the other
   original-only names in ``VERSION_SETTLED_COLUMNS``: ``anon`` in an
   ``anon`` table, ``orig`` in a ``phi`` or ``phi_anon`` table, unsettled when
   the version is unknown.
4. Every other column is space-free.

A table's version is declared (``table_versions=``) or detected from
unambiguous evidence: anonymized columns, and original partners whose names
are not DICOM names. DICOM-named columns never count as evidence.

The site MRNs are original-space patient attributes that EMBED merged into
the single ``empi``; they are never pairing candidates or keys.

Examples
--------
>>> from embed_data_graph.sources.embed.spaces import classify_columns
>>> spaces = classify_columns("magview", ["empi_anon", "empi", "acc_anon", "accession", "numfind"])
>>> spaces.version, dict(spaces.pairs)
('phi_anon', {'empi_anon': 'empi', 'acc_anon': 'accession'})
>>> spaces.space_of("accession"), spaces.space_of("numfind")
('orig', None)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Literal, Mapping, Optional, Tuple

from embed_data_graph.core.identity import Space
from embed_data_graph.sources.embed.specs import TABLE_SPECS, EmbedTable

__all__ = [
    "DICOM_NAMED_COLUMNS",
    "PHI_EXCEPTIONS",
    "SITE_MRN_COLUMNS",
    "TableSpaces",
    "TableVersion",
    "VERSION_SETTLED_COLUMNS",
    "classify_columns",
]

TableVersion = Literal["anon", "phi", "phi_anon"]
"""Version of an EMBED table: anonymized, original (PHI) or both."""

PHI_EXCEPTIONS: Mapping[str, Mapping[str, Tuple[str, ...]]] = MappingProxyType({
    "clinical": MappingProxyType({
        "acc_anon": ("accession",),
    }),
    "images": MappingProxyType({
        "anon_dicom_path": ("orig_dicom_path", "original_dicom_path"),
        "acc_anon": ("AccessionNumber",),
        "study_date_anon": ("StudyDate",),
        # PatientID is the EMPI in the image metadata.
        "empi_anon": ("PatientID",),
    }),
})
"""Anonymized columns whose original partner is not the stripped name.

``{family: {anonymized column: candidate original columns}}``. The family is
``"images"`` for the ``images`` and ``rois`` tables and ``"clinical"`` for
every other table. Exactly one candidate present pairs; several present make
the pair ambiguous. Image ``acc_anon`` pairs with ``AccessionNumber``, the
image tables' own accession crosswalk; it is not one-to-one (one original
accession can pair with several ``acc_anon``), so a lookup that meets several
partners is reported as ambiguous and never picks one.
"""

DICOM_NAMED_COLUMNS: frozenset[str] = frozenset({
    "PatientID", "AccessionNumber", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID",
    "StudyDate", "SeriesDate", "AcquisitionDate", "ContentDate", "InstanceCreationDate",
    "PerformedProcedureStepStartDate", "AcquisitionDateTime", "PatientBirthDate",
    "DateOfLastCalibration", "DateOfLastDetectorCalibration",
})
"""DICOM identity tags and date elements: never evidence of a table's version."""

SITE_MRN_COLUMNS: frozenset[str] = frozenset({"cmrn", "ejcmrn", "euhmrn"})
"""Site-level MRNs merged into ``empi``: original-space attributes, never keys or pairs."""

VERSION_SETTLED_COLUMNS: frozenset[str] = DICOM_NAMED_COLUMNS | SITE_MRN_COLUMNS | {
    "OtherPatientIDs", "SOPInstanceUID_original",
}
"""Original-only names whose space follows the table version when nothing pairs them."""

_VERSION_SPACE: Mapping[TableVersion, Space] = {"anon": "anon", "phi": "orig", "phi_anon": "orig"}
_DICOM_LOWER = frozenset(name.lower() for name in DICOM_NAMED_COLUMNS)
_SETTLED_LOWER = frozenset(name.lower() for name in VERSION_SETTLED_COLUMNS)
_MRN_LOWER = frozenset(name.lower() for name in SITE_MRN_COLUMNS)


@dataclass(frozen=True)
class TableSpaces:
    """The identity-space classification of one table's columns.

    Instances come from ``classify_columns``; every mapping is read-only.

    Attributes
    ----------
    table : str
        The ``load_embed`` table name.
    version : {"anon", "phi", "phi_anon"} or None
        The version the table is read as: the declared one, else the detected
        one; None when neither is known.
    detected : {"anon", "phi", "phi_anon"} or None
        The version the column names show, whatever was declared.
    declared : {"anon", "phi", "phi_anon"} or None
        The version passed in, or None.
    pairs : mapping of str to str
        Anonymized column to its original partner, for pairs present in the
        table.
    reverse : mapping of str to str
        Original column present in the table to the absent anonymized column
        it pairs with (the reverse map, for ``phi`` tables).
    spaces : mapping of str to {"anon", "orig"} or None
        Every column's space, in column order; None is space-free.
    ambiguous : mapping of str to tuple of str
        Anonymized column to the original candidates that made its pairing
        ambiguous: several present, or one another anonymized column also
        claims. None of them is used as a pair.
    unsettled : tuple of str
        Version-settled columns whose space is unknown because the version
        is.
    """

    table: str
    version: Optional[TableVersion]
    detected: Optional[TableVersion]
    declared: Optional[TableVersion]
    pairs: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    reverse: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    spaces: Mapping[str, Optional[Space]] = field(default_factory=lambda: MappingProxyType({}))
    ambiguous: Mapping[str, Tuple[str, ...]] = field(default_factory=lambda: MappingProxyType({}))
    unsettled: Tuple[str, ...] = ()

    @property
    def mismatch(self) -> bool:
        """True when a declared version contradicts the detected one."""
        return self.declared is not None and self.detected is not None and self.declared != self.detected

    def space_of(self, column: str) -> Optional[Space]:
        """Return a column's space, classifying an absent column by its name.

        An absent ``*_anon`` name (or ``anon_dicom_path``) is ``anon``; any
        other absent name is space-free (None).
        """
        if column in self.spaces:
            return self.spaces[column]
        return "anon" if _is_anon_name(column) else None

    def partner(self, column: str) -> Optional[str]:
        """Return the column paired with ``column`` in the other space, or None.

        Covers present pairs in both directions and the reverse map, so the
        partner may be absent from the table.
        """
        if column in self.pairs:
            return self.pairs[column]
        for anonymized, original in self.pairs.items():
            if original == column:
                return anonymized
        if column in self.reverse:
            return self.reverse[column]
        for original, anonymized in self.reverse.items():
            if anonymized == column:
                return original
        return None


def classify_columns(
    table: EmbedTable,
    columns: Iterable[str],
    *,
    version: Optional[TableVersion] = None,
    phi_pairs: Optional[Mapping[str, Optional[str]]] = None,
) -> TableSpaces:
    """Classify the identity space of every column of one table.

    This is the classification ``load_embed`` applies to each table; call it
    to see how a table will be read, or to check a ``phi_pairs`` override.

    Parameters
    ----------
    table : EmbedTable
        The ``load_embed`` table name; it selects the exceptions family and
        the known anonymized columns for the reverse map.
    columns : iterable of str
        The table's column names, in order. Consumed once.
    version : {"anon", "phi", "phi_anon"} or None, optional
        Declared version. Default None detects it from the columns.
    phi_pairs : mapping of str to str or None, optional
        ``{anonymized column: original column, or None for no partner}``.
        Beats ``PHI_EXCEPTIONS`` and the strip rule for this table. Not
        retained.

    Returns
    -------
    TableSpaces
        The classification.

    Raises
    ------
    ValueError
        An unknown table or version; an override whose key is not an
        anonymized column, that names neither a column of the table nor a
        present partner, or that pairs with a site MRN (``cmrn``, ``ejcmrn``,
        ``euhmrn``).
    TypeError
        ``phi_pairs`` is not a mapping of strings to strings or None.

    Examples
    --------
    >>> from embed_data_graph.sources.embed.spaces import classify_columns
    >>> classify_columns("magview", ["empi", "accession"]).version
    'phi'
    >>> images = classify_columns("images", ["anon_dicom_path", "orig_dicom_path", "PatientID"])
    >>> images.version, images.space_of("PatientID")
    ('phi_anon', 'orig')
    >>> classify_columns("images", ["PatientID"]).unsettled
    ('PatientID',)
    """

    if table not in TABLE_SPECS:
        raise ValueError(f"Unknown table {table!r}; valid tables: {', '.join(TABLE_SPECS)}")
    if version is not None and version not in _VERSION_SPACE:
        raise ValueError(f"Unknown table version {version!r} for {table}; valid versions: anon, phi, phi_anon")
    names = list(dict.fromkeys(columns))
    by_lower: dict[str, str] = {}
    for name in names:
        by_lower.setdefault(name.lower(), name)
    overrides = _checked_overrides(table, phi_pairs, by_lower)
    exceptions = PHI_EXCEPTIONS[_family(table)]
    exceptions_lower = {key.lower(): value for key, value in exceptions.items()}

    def candidates(anonymized: str) -> Tuple[str, ...]:
        if anonymized in overrides:
            partner = overrides[anonymized]
            return () if partner is None else (partner,)
        listed = exceptions_lower.get(anonymized.lower())
        if listed is not None:
            return listed
        return (anonymized[:-5],) if anonymized.lower().endswith("_anon") else ()

    def present(name: str) -> Optional[str]:
        found = by_lower.get(name.lower())
        return None if found is None or found.lower() in _MRN_LOWER else found

    anonymized = [name for name in names if _declared_space(table, name) == "anon"]
    pairs: dict[str, str] = {}
    ambiguous: dict[str, Tuple[str, ...]] = {}
    for name in anonymized:
        found = tuple(dict.fromkeys(column for candidate in candidates(name)
                                    if (column := present(candidate)) is not None))
        if len(found) == 1:
            pairs[name] = found[0]
        elif found:
            ambiguous[name] = found
    claimed: dict[str, list[str]] = {}
    for name, original in pairs.items():
        claimed.setdefault(original, []).append(name)
    for original, names_claiming in claimed.items():
        if len(names_claiming) > 1:
            for name in names_claiming:
                del pairs[name]
                ambiguous[name] = (original,)

    reverse: dict[str, str] = {}
    paired = set(pairs.values())
    for name in _known_anonymized(table, overrides):
        if name.lower() in by_lower:
            continue
        for candidate in candidates(name):
            column = present(candidate)
            if column is not None and column not in paired and _declared_space(table, column) != "anon":
                reverse.setdefault(column, name)

    evidence_anon = bool(anonymized)
    candidates_found = (*pairs.values(), *reverse, *(column for found in ambiguous.values() for column in found))
    evidence_orig = any(column.lower() not in _DICOM_LOWER for column in candidates_found) or any(
        name.lower() in _SETTLED_LOWER - _DICOM_LOWER for name in names)
    detected: Optional[TableVersion] = (
        "phi_anon" if evidence_anon and evidence_orig else "anon" if evidence_anon
        else "phi" if evidence_orig else None)
    effective = version or detected
    if effective == "anon":
        # An anonymized table has no original columns: DICOM-named partners
        # hold anonymized values there (the DICOM elements of anonymized files).
        pairs = {name: original for name, original in pairs.items() if original.lower() not in _SETTLED_LOWER}
    if effective not in ("phi", "phi_anon"):
        # A DICOM-named column is original only once the version says so.
        reverse = {original: name for original, name in reverse.items() if original.lower() not in _SETTLED_LOWER}

    originals = set(pairs.values()) | set(reverse) | {column for found in ambiguous.values() for column in found}
    spaces: dict[str, Optional[Space]] = {}
    unsettled: list[str] = []
    for name in names:
        declared = _declared_space(table, name)
        if declared is not None:
            spaces[name] = declared
        elif name in originals:
            spaces[name] = "orig"
        elif name.lower() in _SETTLED_LOWER:
            spaces[name] = None if effective is None else _VERSION_SPACE[effective]
            if effective is None:
                unsettled.append(name)
        else:
            spaces[name] = None
    return TableSpaces(
        table=table, version=effective, detected=detected, declared=version,
        pairs=MappingProxyType(pairs), reverse=MappingProxyType(reverse),
        spaces=MappingProxyType(spaces), ambiguous=MappingProxyType(ambiguous), unsettled=tuple(unsettled),
    )


def _family(table: str) -> str:
    return "images" if table in ("images", "rois") else "clinical"


def _is_anon_name(column: str) -> bool:
    return column.lower().endswith("_anon") or column.lower() == "anon_dicom_path"


def _declared_space(table: str, column: str) -> Optional[Space]:
    """The space the table spec declares, else ``anon`` for an anonymized name."""

    rule = TABLE_SPECS[table].rule_for(column)  # type: ignore[index]
    if rule is not None and rule.space is not None:
        return rule.space
    if column.lower() in _MRN_LOWER:
        return "orig"
    return "anon" if _is_anon_name(column) else None


def _known_anonymized(table: str, overrides: Mapping[str, Optional[str]]) -> list[str]:
    """Anonymized columns the table is known to carry, for the reverse map."""

    from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS

    grains = ("patients", "exams", "findings", "procedures", "pathology", "magview") if table == "magview" else (table,)
    known: list[str] = list(overrides)
    known += [rule.column for rule in TABLE_SPECS[table].rules  # type: ignore[index]
              if not rule.pattern and rule.space == "anon"]
    known += [column for grain in grains for column in DEFAULT_COLUMNS[grain].values()
              if column is not None and _is_anon_name(column)]
    known += list(PHI_EXCEPTIONS[_family(table)])
    return list(dict.fromkeys(known))


def _checked_overrides(
    table: str, phi_pairs: Optional[Mapping[str, Optional[str]]], by_lower: Mapping[str, str],
) -> dict[str, Optional[str]]:
    if phi_pairs is None:
        return {}
    if not isinstance(phi_pairs, Mapping):
        raise TypeError(f"phi_pairs[{table!r}] must be a mapping of anonymized columns to original columns")
    checked: dict[str, Optional[str]] = {}
    for anonymized, original in phi_pairs.items():
        if not isinstance(anonymized, str) or not (original is None or isinstance(original, str)):
            raise TypeError(f"phi_pairs[{table!r}] must map column names to a column name or None")
        if _declared_space(table, anonymized) != "anon":
            raise ValueError(f"phi_pairs[{table!r}] key {anonymized!r} is not an anonymized column; "
                             "keys name *_anon columns (or anon_dicom_path), values their original partner")
        if original is not None and original.lower() in _MRN_LOWER:
            raise ValueError(f"phi_pairs[{table!r}][{anonymized!r}]: {original!r} is a site MRN; "
                             "MRNs are original-space attributes, never pairing partners")
        if anonymized.lower() not in by_lower and (original is None or original.lower() not in by_lower):
            raise ValueError(f"phi_pairs[{table!r}] names {anonymized!r}"
                             f"{'' if original is None else f' and {original!r}'}, but the table has "
                             "neither column")
        checked[anonymized] = original
    return checked
