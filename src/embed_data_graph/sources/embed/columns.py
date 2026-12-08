"""Small, table-local column maps for the EMBED source loader.

The maps bind only source facts that are established at this adapter boundary.
Every bound default names a column that exists in the internal EMBED MagView,
patient-history, body-measurement or V1c image-metadata tables; semantic fields without such a column default to
None and can be bound explicitly through ``columns``.
Registry payload defaults name the columns of the internal registry file
(``registryEMBEDPreprocessed_ANON``); its generic pathology-style fields and
future image identity fields remain explicitly configurable instead of being
guessed from similarly named columns.
Columns derived by a legacy rule rather than recorded at the source, such as
the MagView ``mass``, ``asymmetry``, ``arch_distortion`` and ``calc`` flags,
are unbound by default; bind them explicitly to load them as legacy values.
MagView ``height`` and ``weight`` are unreliable and mostly missing, so they
are not bound; the dated body-measurement table is the canonical source.

``resolve_columns`` is the supported column resolver: it merges ``columns=``
overrides with these defaults and ``levels=`` overrides with the table specs
in ``sources.embed.specs``, validating both, and returns one read-only
``ResolvedTable`` per input table.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Iterable, Iterator, Mapping, Optional

from embed_data_graph.sources.embed.specs import TABLE_SPECS, ColumnLevel, EmbedTable, TableSpec


ColumnMap = Mapping[str, Optional[str]]


DEFAULT_COLUMNS: Mapping[str, ColumnMap] = MappingProxyType(
    {
        "patients": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "accession": "acc_anon",
                "context_date": "studydate_anon",
                "sex": "GENDER_DESC",
                "race": "race",
                "ethnicity": "ethnicity",
                "birth_year": None,
                "cohort_number": "cohort_num",
                "menarche_age": "menarcheage_anon",
                "menopause_age": "menopauseage_anon",
                "pregnancy_age": "pregnancyage_anon",
                "live_births": "livebirths",
            }
        ),
        "exams": MappingProxyType(
            {
                "accession": "acc_anon",
                "patient_id": "empi_anon",
                "exam_date": "studydate_anon",
                "accession_type": "accession_type",
                "total_left_findings": "total_L_find",
                "total_right_findings": "total_R_find",
                "exam_description": "desc",
                "density": "tissueden",
                "exam_type": "mg_exam_type",
                "visit_type": "vtype",
                "modality": "modality_desc",
                "patient_age": "age_at_study_anon",
                "location_id": "loc_num_anon",
            }
        ),
        "findings": MappingProxyType(
            {
                "accession": "acc_anon",
                "finding_number": "numfind",
                "patient_id": "empi_anon",
                "laterality": "side",
                "finding_type": None,
                "assessment": "asses",
                "recommendation": "recc",
                "location": "location",
                "depth": "depth",
                "distance": "distance",
                "record_type": None,
                # MagView mass, asymmetry, arch_distortion and calc were
                # computed by a legacy labeling rule, not recorded by
                # radiologists, so they are not bound as source flags.
                "mass": None,
                "asymmetry": None,
                "architectural_distortion": None,
                "calcification": None,
                "mass_shape": "massshape",
                "mass_margin": "massmargin",
                "mass_density": "massdens",
                "calcification_morphology": "calcfind",
                "calcification_distribution": "calcdistri",
                "calcification_number": "calcnumber",
                "other_finding": "otherfind",
                "implant_finding": "implanfind",
            }
        ),
        "images": MappingProxyType(
            {
                "image_id": None,
                "source_path": "anon_dicom_path",
                "source_sop_instance_uid": "SOPInstanceUID_anon",
                "derived_from": None,
                "patient_id": "empi_anon",
                "accession": "acc_anon",
                "laterality": "ImageLateralityFinal",
                "view_position": "ViewPosition",
                "modality": "Modality",
                "derived_image_type": "FinalImageType",
                "height": "Rows",
                "width": "Columns",
                "frame_count": "NumberOfFrames",
                "study_instance_uid": "StudyInstanceUID_anon",
                "series_instance_uid": "SeriesInstanceUID_anon",
                "coordinate_frame_id": None,
                "manufacturer": "Manufacturer",
                "series_description": "SeriesDescription",
                "dicom_image_type": "ImageType",
                "view_modifier": "0_ViewCodeSequence_0_ViewModifierCodeSequence_CodeMeaning",
                "spot_magnification": "spot_mag",
                "images_in_acquisition": "ImagesInAcquisition",
                "pixel_spacing": "PixelSpacing",
                "imager_pixel_spacing": "ImagerPixelSpacing",
                "breast_implant_present": "BreastImplantPresent",
                "bits_stored": "BitsStored",
                "series_number": "SeriesNumber",
                "instance_number": "InstanceNumber",
                "body_part_thickness": "BodyPartThickness",
                "compression_force": "CompressionForce",
                "slice_thickness": "SliceThickness",
                "spacing_between_slices": "SpacingBetweenSlices",
            }
        ),
        "rois": MappingProxyType(
            {
                "image_id": None,
                "source_sop_instance_uid": "SOPInstanceUID_anon",
                "source_path": "anon_dicom_path",
                "roi_key": None,
                "coordinates": "ROI_coords",
                "frame_indices": "ROI_frames",
                "depth_derived": "ROI_depth_derived",
                "annotation_source": None,
                "confidence": None,
                "coordinate_frame_id": None,
            }
        ),
        "hormone_history": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "record_id": None,
                "accession": "acc_anon",
                "category": "type",
                "medication": "code",
                "continuous": "continuous",
                "current": "current",
                "duration": "duration",
                "start_age": "first_age",
                "start_month": "mfirst",
                "start_year": "yfirst",
                "stop_age": "last_age",
                "stop_month": "mlast",
                "stop_year": "ylast",
                "comment": "comment",
            }
        ),
        "procedure_history": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "record_id": None,
                "accession": "acc_anon",
                "category": "type",
                "procedure": "pcode",
                "laterality": "side",
                "result": "result",
            }
        ),
        "body_measurements": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "measured_date": "collection_date_anon",
                "height_inches": "height_inches",
                "weight_pounds": "weight_pounds",
                "bmi": "bmi",
            }
        ),
        "cancer_history": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "record_id": None,
                "accession": "acc_anon",
                "subject": "patient",
                "relationship": "rel",
                "category": "type",
                "cancer_code": "cancercode",
                "side": "side",
                "bilateral": "bilat",
                "premenopausal": "premen",
                "diagnosis_age": "diag_age",
                "diagnosis_month": "month",
                "diagnosis_year": "year",
                "current_age": "curr_age",
                "brca1": "brca1",
                "brca2": "brca2",
                "comment": "comment",
            }
        ),
        "procedures": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "record_id": None,
                "performed_date": "procdate_anon",
                "procedure_type": "type",
                "laterality": "bside",
                "accession": "acc_anon",
                "finding_number": "numfind",
            }
        ),
        "pathology": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "record_id": None,
                "accession": "acc_anon",
                "finding_number": "numfind",
                "laterality": "bside",
                "procedure_date": "procdate_anon",
                "procedure_type": "type",
                "diagnosis": None,
                "result_category": None,
                "malignant": None,
                "severity": "path_severity",
                "report_documented_date": "pdate_anon",
                "biopsy_location": "loc",
                **{f"descriptor_{index}": f"path{index}" for index in range(1, 11)},
            }
        ),
        "registry": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "registry_id": "cancer_outcome_registry_id",
                "record_id": "TUMOR_RECORD_NUMBER",
                "diagnosis_date": "DATE_OF_DIAGNOSIS_ANON",
                "laterality": "LATERALITY",
                "histology": "HISTOLOGY_ICDO3",
                "behavior": "BEHAVIOR_ICDO3",
                "primary_site": "PRIMARY_SITE",
                "t_stage": "T_Stage",
                "n_stage": "N_Stage",
                "m_stage": "M_Stage",
                "stage_group": "STAGE_GRP",
                "estrogen_receptor": "ESTROGEN_RECEPTOR",
                "progesterone_receptor": "PROGESTERONE_RECEPTOR",
                "her2": "HER2",
                "vital_status": "VITAL_STATUS",
                "diagnosis": None,
                "result_category": None,
                "malignant": None,
                "severity": None,
                "report_documented_date": None,
                **{f"descriptor_{index}": None for index in range(1, 11)},
            }
        ),
        "magview": MappingProxyType(
            {
                "patient_id": "empi_anon",
                "accession": "acc_anon",
                "finding_number": "numfind",
                "registry_assignment": "cancer_outcome_registry_id",
                "linked_accession": "linkedaccession_anon",
            }
        ),
    }
)


_REQUIRED = {
    "patients": frozenset({"patient_id"}),
    "exams": frozenset({"accession"}),
    "findings": frozenset({"accession", "finding_number"}),
    # Image identity can be supplied by toolkit ID, source path, or source
    # SOP UID.  The imaging adapter reports when none of those are bound.
    "images": frozenset(),
    "rois": frozenset({"coordinates"}),
    "hormone_history": frozenset({"patient_id", "category", "medication"}),
    "procedure_history": frozenset({"patient_id", "category", "procedure"}),
    "body_measurements": frozenset({"patient_id", "measured_date"}),
    "cancer_history": frozenset({"patient_id"}),
    "procedures": frozenset(
        {"patient_id", "performed_date", "procedure_type", "laterality"}
    ),
    "pathology": frozenset(),
    "registry": frozenset({"patient_id", "record_id"}),
    "magview": frozenset(),
}


class ResolvedTable(Mapping[str, Optional[str]]):
    """Column bindings and level spec of one input table for one load.

    A read-only mapping of semantic field name to physical column name (None
    when the field is unbound), merged from ``DEFAULT_COLUMNS`` and the
    caller's ``columns=`` overrides, plus the table's ``TableSpec`` with any
    ``levels=`` overrides applied. Instances come from ``resolve_columns``.

    Parameters
    ----------
    bindings : mapping of str to str or None
        Semantic field to physical column. Copied; the input is not retained.
    spec : TableSpec
        The table's level spec.

    Examples
    --------
    >>> from embed_data_graph.sources.embed.columns import resolve_columns
    >>> magview = resolve_columns()["magview"]
    >>> magview["finding_number"], magview.level_of("tissueden")
    ('numfind', 'exam')
    """

    __slots__ = ("_bindings", "_spec")

    def __init__(self, bindings: Mapping[str, Optional[str]], spec: TableSpec) -> None:
        self._bindings: Mapping[str, Optional[str]] = MappingProxyType(dict(bindings))
        self._spec = spec

    @property
    def table(self) -> EmbedTable:
        """The ``load_embed`` table name."""
        return self._spec.table

    @property
    def spec(self) -> TableSpec:
        """The table's level spec, with this load's ``levels=`` overrides."""
        return self._spec

    def level_of(self, column: str) -> ColumnLevel:
        """Return the level that stores physical ``column`` (``spec.level_of``)."""
        return self._spec.level_of(column)

    def __getitem__(self, field: str) -> Optional[str]:
        return self._bindings[field]

    def __iter__(self) -> Iterator[str]:
        return iter(self._bindings)

    def __len__(self) -> int:
        return len(self._bindings)

    def __repr__(self) -> str:
        return f"ResolvedTable({self.table!r}, {dict(self._bindings)!r})"


def resolve_columns(
    columns: Optional[Mapping[str, Mapping[str, Optional[str]]]] = None,
    *,
    levels: Optional[Mapping[str, Mapping[str, ColumnLevel]]] = None,
) -> dict[str, ResolvedTable]:
    """Resolve the physical columns and levels of every input table.

    This is the resolver ``load_embed`` applies to its ``columns=`` argument.
    Call it to learn which physical column a semantic field reads, or which
    level stores a column, under the same overrides.

    Parameters
    ----------
    columns : mapping or None, optional
        Table name to partial ``{semantic field: physical column}`` map.
        Default None keeps every default. A None binding unbinds an optional
        field. A resolved table may be passed back unchanged. No input is
        mutated or retained.
    levels : mapping or None, optional
        Table name to ``{physical column: level}`` overrides of that table's
        ``TableSpec`` (exact names). Default None keeps the shipped specs.
        Overrides apply to this call only; ``TABLE_SPECS`` never changes.

    Returns
    -------
    dict of str to ResolvedTable
        A new dict keyed by ``EmbedTable`` name with one read-only ``ResolvedTable`` per input table, in
        ``DEFAULT_COLUMNS`` order.

    Raises
    ------
    TypeError
        ``columns``, ``levels`` or a per-table map is not a mapping.
    ValueError
        An unknown table, semantic field or level (the message lists the valid
        choices); a blank column; an unbound required field; a level the table
        cannot reach (the message names the key roles it lacks); a key column
        moved to another level; or a map that looks reversed, such as
        ``{"empi_anon": "patient_id"}`` instead of
        ``{"patient_id": "empi_anon"}``.

    Examples
    --------
    >>> from embed_data_graph.sources.embed.columns import resolve_columns
    >>> resolved = resolve_columns({"patients": {"patient_id": "mrn"}},
    ...                            levels={"magview": {"loc": "procedure"}})
    >>> resolved["patients"]["patient_id"], resolved["exams"]["patient_id"]
    ('mrn', 'empi_anon')
    >>> resolved["magview"].level_of("loc")
    'procedure'
    >>> resolve_columns({"patients": {"empi_anon": "patient_id"}})
    Traceback (most recent call last):
    ...
    ValueError: columns['patients'] looks reversed: 'empi_anon' is a column name, not a semantic field. Map semantic fields to columns, for example {'patient_id': 'empi_anon'}
    """

    bindings = _bindings(columns)
    specs = _specs(levels)
    return {table: ResolvedTable(bindings[table], specs[table]) for table in _TABLES}


_TABLES: tuple[EmbedTable, ...] = tuple(sorted(TABLE_SPECS, key=list(DEFAULT_COLUMNS).index))


def _unknown_table(what: str, names: Iterable[object]) -> ValueError:
    listed = ", ".join(sorted(str(name) for name in names))
    return ValueError(f"Unknown {what} table(s): {listed}; valid tables: {', '.join(DEFAULT_COLUMNS)}")


def _bindings(
    overrides: Optional[Mapping[str, Mapping[str, Optional[str]]]],
) -> dict[str, dict[str, Optional[str]]]:
    resolved = {table: dict(fields) for table, fields in DEFAULT_COLUMNS.items()}
    if overrides is None:
        return resolved
    if not isinstance(overrides, Mapping):
        raise TypeError("columns must be a mapping of table names to field maps")
    unknown_tables = set(overrides).difference(DEFAULT_COLUMNS)
    if unknown_tables:
        raise _unknown_table("columns", unknown_tables)

    for table, field_overrides in overrides.items():
        if not isinstance(field_overrides, Mapping):
            raise TypeError(f"columns[{table!r}] must be a mapping")
        defaults = DEFAULT_COLUMNS[table]
        unknown_fields = set(field_overrides).difference(defaults)
        reversed_fields = sorted(str(name) for name in unknown_fields
                                 if isinstance(field_overrides[name], str) and field_overrides[name] in defaults)
        if reversed_fields:
            column = reversed_fields[0]
            raise ValueError(
                f"columns[{table!r}] looks reversed: {column!r} is a column name, not a "
                f"semantic field. Map semantic fields to columns, for example "
                f"{{{field_overrides[column]!r}: {column!r}}}"
            )
        if unknown_fields:
            names = ", ".join(sorted(str(name) for name in unknown_fields))
            raise ValueError(f"Unknown {table} semantic column(s): {names}; "
                             f"valid names: {', '.join(defaults)}")
        for semantic, physical in field_overrides.items():
            if physical is not None and (
                not isinstance(physical, str) or not physical.strip()
            ):
                raise ValueError(
                    f"columns[{table!r}][{semantic!r}] must be a "
                    "non-empty string or None"
                )
            if semantic in _REQUIRED[table] and physical is None:
                raise ValueError(
                    f"Required {table} semantic column {semantic!r} cannot be unbound"
                )
            resolved[table][semantic] = physical
    return resolved


def _specs(levels: Optional[Mapping[str, Mapping[str, ColumnLevel]]]) -> Mapping[EmbedTable, TableSpec]:
    if levels is None:
        return TABLE_SPECS
    if not isinstance(levels, Mapping):
        raise TypeError("levels must be a mapping of table names to column-level maps")
    unknown_tables = set(levels).difference(TABLE_SPECS)
    if unknown_tables:
        raise _unknown_table("levels", unknown_tables)
    return {table: spec.with_levels(levels[table]) if table in levels else spec
            for table, spec in TABLE_SPECS.items()}


__all__ = ["ColumnMap", "DEFAULT_COLUMNS", "ResolvedTable", "resolve_columns"]
