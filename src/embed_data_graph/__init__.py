"""Mutable clinical and mammography objects with explicit loading and validation.

Start with ``load_embed`` to consume in-memory table rows, or construct Patient,
Exam, Finding and imaging objects directly. DatasetGraph owns membership;
lookups return live objects, while partition makes independent graph copies.
``validate`` is an explicit read-only quality check, never an ingestion gate.

Common entry points are listed in __all__. Specialist anatomy, history,
attribute and table types live in the specialist modules listed in
docs/api.md ("Public surface"); anything else, including underscored
modules, is internal. This package
has no mandatory pandas dependency, opens no pixel files and infers no diagnosis.

Examples
--------
>>> report = load_embed(patients=[{"empi_anon": "P1"}])
>>> report.graph.patient("P1").patient_id
'P1'
"""

from importlib.metadata import version

from embed_data_graph.clinical.exams import BreastSide, Exam
from embed_data_graph.clinical.findings import Finding
from embed_data_graph.clinical.patients import Patient
from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity
from embed_data_graph.clinical.pathology import Pathology, CancerRegistryEntry
from embed_data_graph.clinical.incomplete import UnkeyedRegistryEntry, UnresolvedClinicalRecord
from embed_data_graph.core.codes import Code
from embed_data_graph.core.primitives import DbtForm, Laterality, ImageModality, ViewModification, ViewPosition
from embed_data_graph.core.validation import ValidationResult, validate
from embed_data_graph.core.graph import AmbiguousLookupError, DatasetGraph
from embed_data_graph.core.selection import Selection
from embed_data_graph.core.source import Issue, IssueSeverity, SourceRef
from embed_data_graph.core.source_store import Conflict, Provenance, SourceValue, SourceValues
from embed_data_graph.imaging.alignment import AlignmentUnknownError, RealignedImage
from embed_data_graph.imaging.images import MammogramImage
from embed_data_graph.imaging.rois import Box, RegionOfInterest, embed_box
from embed_data_graph.sources.embed import LoadReport, TableCounts, TableInput, load_embed

__all__ = [
    "AlignmentUnknownError",
    "AmbiguousLookupError",
    "BreastSide",
    "Code",
    "Conflict",
    "Box",
    "DatasetGraph",
    "Exam",
    "Finding",
    "Issue",
    "IssueSeverity",
    "LoadReport",
    "MammogramImage",
    "Patient",
    "Procedure",
    "Provenance",
    "ProcedureIdentity",
    "RealignedImage",
    "Pathology",
    "CancerRegistryEntry",
    "UnkeyedRegistryEntry",
    "UnresolvedClinicalRecord",
    "Laterality",
    "ImageModality",
    "ViewPosition",
    "ViewModification",
    "DbtForm",
    "ValidationResult",
    "validate",
    "RegionOfInterest",
    "Selection",
    "SourceRef",
    "SourceValue",
    "SourceValues",
    "TableCounts",
    "TableInput",
    "embed_box",
    "load_embed",
]

__version__ = version("embed-data-graph")
