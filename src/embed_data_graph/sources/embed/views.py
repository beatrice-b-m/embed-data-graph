"""Typed views of EMBED source fields: which parser turns which field into which attribute.

A view declares that an entity's typed attribute is parsed, with one
``Parser`` from ``core.parsers``, from the raw value of one semantic source
field (a key of ``sources.embed.columns.DEFAULT_COLUMNS[grain]``, bound to a
physical column per load). After each load the loader parses the raw values
the load stored on each entity (``entity.source_values``) through these
declarations, so the typed attribute and the raw value cannot drift apart:

* a populated value the parser cannot read becomes ``parser.unknown`` with one
  WARNING ``value_parse`` naming the field and the raw value;
* raw values that differ only in spelling (``3`` and ``"3.0"``, a datetime64
  cell and its ISO text) agree through ``parser.compare``; values that really
  differ become ``parser.unknown`` with ``conflicting_value``;
* the load's ``mode`` then applies as for every other field: refresh applies
  each supplied field (a supplied null clears it), merge fills gaps and turns
  a contradiction of the stored value into unknown.

Several views may read one field: ``view_position`` feeds both the lenient
``ViewPosition`` enum and the verbatim ``source_view_position`` code.

``VIEWS`` covers the exam and image kinds. Some image attributes are derived
from views rather than declared, because they combine fields: ``modality``
(``FinalImageType`` first, then ``Modality``), ``frame_count``
(``NumberOfFrames``, else a DBT image's ``ImagesInAcquisition``, except where
that is 1 or the DBT is stored one file per slice) and the study and series
UIDs (from the path when their columns give none). Findings, patients, procedures, pathology and registry entries
are still typed by their adapters, through the same parsers.

Examples
--------
>>> [view.attribute for view in VIEWS["exam"]][:3]
['exam_date', 'accession_type', 'total_left_findings']
>>> next(view for view in VIEWS["image"] if view.attribute == "height").parser.name
'whole_number'
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Tuple

from embed_data_graph.core.parsers import (
    CLINICAL_DAY_TEXT,
    CODE,
    DICOM_MULTI_VALUE,
    EXAM_AGE,
    FLAG01,
    IDENTIFIER,
    NUMBER,
    PIXEL_SPACING,
    TEXT,
    WHOLE_NUMBER,
    YES_NO,
    Parser,
    lenient_enum_parser,
    vocabulary_parser,
)
from embed_data_graph.core.primitives import Laterality, ViewPosition
from embed_data_graph.sources.embed import vocabulary

__all__ = ["VIEWS", "View"]


@dataclass(frozen=True)
class View:
    """One typed attribute parsed from one semantic source field.

    Attributes
    ----------
    attribute : str
        The entity attribute the view sets, such as ``"exam_date"``.
    field : str
        The semantic field it reads, such as ``"exam_date"`` (bound by default
        to ``studydate_anon``). Differs from ``attribute`` where the field is
        named for its source (``exam_description`` sets ``description``).
    parser : Parser
        Reads one raw value; its ``logical_type`` is the attribute's
        projection type and its ``unknown`` the value on conflict or parse
        failure.

    Examples
    --------
    >>> View("height", "height", WHOLE_NUMBER).parser.parse("3062.0")
    3062
    """

    attribute: str
    field: str
    parser: Parser[Any]


_CODES: Mapping[str, Parser[Any]] = {
    "density": vocabulary_parser(vocabulary.DENSITY),
    "exam_type": vocabulary_parser(vocabulary.EXAM_TYPE, uppercase=False),
    "visit_type": vocabulary_parser(vocabulary.VISIT_TYPE),
    "modality": vocabulary_parser(vocabulary.EXAM_MODALITY),
}

VIEWS: Mapping[str, Tuple[View, ...]] = MappingProxyType({
    "exam": (
        View("exam_date", "exam_date", CLINICAL_DAY_TEXT),
        View("accession_type", "accession_type", TEXT),
        View("total_left_findings", "total_left_findings", NUMBER),
        View("total_right_findings", "total_right_findings", NUMBER),
        View("description", "exam_description", TEXT),
        View("density", "density", _CODES["density"]),
        View("exam_type", "exam_type", _CODES["exam_type"]),
        View("visit_type", "visit_type", _CODES["visit_type"]),
        View("modality", "modality", _CODES["modality"]),
        View("patient_age", "patient_age", EXAM_AGE),
        View("location_id", "location_id", IDENTIFIER),
    ),
    "image": (
        View("laterality", "laterality", lenient_enum_parser(Laterality)),
        View("view_position", "view_position", lenient_enum_parser(ViewPosition)),
        View("source_view_position", "view_position", CODE),
        View("source_modality", "modality", IDENTIFIER),
        View("derived_image_type", "derived_image_type", TEXT),
        View("height", "height", WHOLE_NUMBER),
        View("width", "width", WHOLE_NUMBER),
        View("frame_count", "frame_count", WHOLE_NUMBER),
        View("study_instance_uid", "study_instance_uid", IDENTIFIER),
        View("series_instance_uid", "series_instance_uid", IDENTIFIER),
        View("coordinate_frame_id", "coordinate_frame_id", IDENTIFIER),
        View("manufacturer", "manufacturer", TEXT),
        View("series_description", "series_description", TEXT),
        View("dicom_image_type", "dicom_image_type", DICOM_MULTI_VALUE),
        View("view_modifier", "view_modifier", TEXT),
        View("spot_magnification", "spot_magnification", FLAG01),
        View("images_in_acquisition", "images_in_acquisition", WHOLE_NUMBER),
        View("pixel_spacing", "pixel_spacing", PIXEL_SPACING),
        View("imager_pixel_spacing", "imager_pixel_spacing", PIXEL_SPACING),
        View("breast_implant_present", "breast_implant_present", YES_NO),
        View("bits_stored", "bits_stored", WHOLE_NUMBER),
        View("series_number", "series_number", WHOLE_NUMBER),
        View("instance_number", "instance_number", WHOLE_NUMBER),
        View("body_part_thickness", "body_part_thickness", NUMBER),
        View("compression_force", "compression_force", NUMBER),
        View("slice_thickness", "slice_thickness", NUMBER),
        View("spacing_between_slices", "spacing_between_slices", NUMBER),
    ),
})
"""Read-only map from entity kind to its declared views, in projection order."""
