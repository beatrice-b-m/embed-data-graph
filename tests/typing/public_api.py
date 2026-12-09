"""Static consumer journey: checked by mypy, not executed by pytest."""
from datetime import date
from typing import Any, Dict, List, Literal, Mapping, Optional, Set, Tuple, Union
from typing_extensions import assert_type

from mammo_aligner import Alignment, Edge

from embed_data_graph import (
    DbtForm, ViewModification, ViewPosition,
    DatasetGraph, Exam, Finding, Laterality, LoadReport,
    CancerRegistryEntry, MammogramImage, Patient, Pathology, RegionOfInterest,
    Provenance, Selection, SourceValues, TableInput, UnkeyedRegistryEntry, UnresolvedClinicalRecord, load_embed,
)
from embed_data_graph.core.tabular import SOURCE_PREFIX, TABLE_NAMES, Scalar, SourceColumns, TableName, TableSchema
from embed_data_graph.sources.embed.columns import ResolvedTable, resolve_columns
from embed_data_graph.sources.embed.specs import TABLE_SPECS, ColumnLevel, ColumnRule, EmbedTable, TableSpec
from embed_data_graph.sources.embed.views import VIEWS, View
from embed_data_graph.core.parsers import DICOM_MULTI_VALUE, PIXEL_SPACING, YES_NO, Parser, dicom_multi_value, pixel_spacing
from embed_data_graph.clinical.incomplete import InvalidAccessionRecord, UnkeyedFinding
from embed_data_graph.clinical.attributes import AttributeResolution
from embed_data_graph.clinical.histories import CancerHistoryObservation, PatientHistoryObservation
from embed_data_graph.clinical.procedures import Procedure, ProcedureIdentity
from embed_data_graph.clinical.pathology import PathologySeverity
from embed_data_graph.core.codes import Code
from embed_data_graph.core.primitives import PatientOrientation
from embed_data_graph.imaging.images import IMAGE_IDENTITY_BASES, ImageIdentityBasis
from embed_data_graph import AlignmentUnknownError, AmbiguousLookupError, RealignedImage
from embed_data_graph.core.identity import Space, SpaceIds
from embed_data_graph.sources.embed.spaces import PHI_EXCEPTIONS, TableSpaces, TableVersion, classify_columns


class ResearchPatient(Patient):
    pass


graph = DatasetGraph()
assert_type(graph.patient("P"), Optional[Patient])
assert_type(graph.exam("A"), Optional[Exam])
assert_type(graph.finding("A", "1"), Optional[Finding])
assert_type(Finding("A", "1~L", laterality=Laterality.LEFT, source_finding_number="1").source_finding_number, Optional[str])
assert_type(graph.source_image("SOP"), Optional[MammogramImage])
assert_type(graph.roi("I", "0"), Optional[RegionOfInterest])
assert_type(graph.get("exam", "A"), Optional[Exam])
assert_type(graph.exams, Tuple[Exam, ...])
patient = graph.register(ResearchPatient("P"))
assert_type(patient, ResearchPatient)
assert_type(patient.update(sex="F"), ResearchPatient)
assert_type(patient.rekey(patient_id="Q"), ResearchPatient)
assert_type(graph.update(patient, sex="F"), ResearchPatient)
assert_type(graph.pop(patient), ResearchPatient)
assert_type(graph.attach(patient, Exam("A")), Exam)
assert_type(Exam("B").findings, Tuple[Finding, ...])
selected = graph.select(level="exam", predicate=lambda exam: exam.description == "screening")
assert_type(selected, Selection[Exam])
assert_type(next(iter(selected)), Exam)
assert_type(graph.select(level="image", predicate=lambda image: image.is_dbt), Selection[MammogramImage])
parts = graph.partition(level="finding", key=lambda finding: finding.laterality)
assert_type(parts[Laterality.LEFT], DatasetGraph)
assert_type(graph.partition_by_validation(level="exam"), Tuple[DatasetGraph, DatasetGraph])
assert_type(graph.empty_like(), DatasetGraph)
assert_type(load_embed(patients=[{"empi_anon": "P"}], mode="merge"), LoadReport)
assert_type(load_embed(magview=[{"acc_anon": "A"}], levels={"magview": {"loc": "procedure"}}, release="v1c"),
            LoadReport)
assert_type(load_embed(exams=({"acc_anon": str(i)} for i in range(2))), LoadReport)
assert_type(load_embed(images=[{"acc_anon": "A"}], into=DatasetGraph(), parents="existing"), LoadReport)
rows: TableInput = [{"acc_anon": "A"}]
assert_type(load_embed(exams=rows), LoadReport)
assert_type(Pathology(patient_id="P", record_id="R"), Pathology)
assert_type(RegionOfInterest.from_embed_coordinates((0, 0, 9, 9), image_id="I", roi_key="0"), RegionOfInterest)


class ResearchROI(RegionOfInterest):
    pass


research_roi = ResearchROI.from_embed_coordinates((0, 0, 9, 9), image_id="I", roi_key="0")
assert_type(research_roi, ResearchROI)
assert_type(research_roi.update(annotation_source="manual"), ResearchROI)
assert_type(Exam("C").location_id, Optional[str])
assert_type(load_embed(body_measurements=[{"empi_anon": "P", "collection_date_anon": "2020-01-01"}]), LoadReport)
assert_type(Patient("P").attribute_resolution("sex", date(2020, 1, 1)), AttributeResolution)
assert_type(Patient("P").history_as_of(date(2020, 1, 1), kind="procedure"), Tuple[PatientHistoryObservation, ...])
assert_type(Patient("P").cancer_history, Tuple[CancerHistoryObservation, ...])
assert_type(load_embed(cancer_history=[{"empi_anon": "P", "patient": 0}]), LoadReport)
assert_type(MammogramImage("I").dbt_form, Optional[DbtForm])
assert_type(MammogramImage("I").identity_basis, ImageIdentityBasis)
assert_type(MammogramImage("I", identity_basis="locator").image_id, str)
assert_type(IMAGE_IDENTITY_BASES, Tuple[ImageIdentityBasis, ...])
assert_type(MammogramImage("I").view_modification, ViewModification)
assert_type(MammogramImage("I").recovered_view_position, ViewPosition)
assert_type(MammogramImage("I", spot_magnification=True).spot_magnification, Optional[bool])
c8_image = MammogramImage("I", pixel_spacing=(0.07, 0.07), breast_implant_present=False, series_number=1)
assert_type(c8_image.pixel_spacing, Optional[Tuple[float, float]])
assert_type(c8_image.imager_pixel_spacing, Optional[Tuple[float, float]])
assert_type(c8_image.breast_implant_present, Optional[bool])
assert_type(c8_image.series_number, Optional[int])
assert_type(c8_image.images_in_acquisition, Optional[int])
assert_type(c8_image.image_type_values, Tuple[str, ...])
assert_type(DICOM_MULTI_VALUE, Parser[str])
assert_type(dicom_multi_value(["ORIGINAL", "PRIMARY"]), Optional[str])
assert_type(c8_image.compression_force, Optional[float])
assert_type(PIXEL_SPACING, Parser[Tuple[float, float]])
assert_type(YES_NO.parse("YES"), Optional[bool])
assert_type(pixel_spacing("0.1\\0.1"), Optional[Tuple[float, float]])
assert_type(Pathology(patient_id="P", record_id="R").biopsy_location, Optional[Code])
assert_type(Exam("C").imaged_laterality, Laterality)
assert_type(Patient("P").registry_entries, Tuple[CancerRegistryEntry, ...])
assert_type(Patient("P").unkeyed_registry_entries, Tuple[UnkeyedRegistryEntry, ...])
assert_type(
    Patient("P").set_unkeyed_registry_entries([UnkeyedRegistryEntry({"site": "C50"})]),
    Tuple[UnkeyedRegistryEntry, ...],
)
assert_type(CancerRegistryEntry("P", "1").laterality, Laterality)
assert_type(UnkeyedRegistryEntry().icdo3, Optional[str])
assert_type(Patient("P").unresolved_clinical_records, Tuple[UnresolvedClinicalRecord, ...])
assert_type(Patient("P").procedures[0].identity.laterality, Laterality)

# Tabular projections and incomplete contacts remain statically navigable.
assert_type(graph.records("exams"), List[Dict[str, Scalar]])
assert_type(graph.table_schema("exams"), TableSchema)
assert_type(selected.records("findings"), List[Dict[str, Scalar]])
assert_type(selected.table_schema("exams"), TableSchema)
assert_type(graph.records("images", source_columns=["KVP"], spaces=("anon",)), List[Dict[str, Scalar]])
assert_type(selected.records("images", source_columns=True), List[Dict[str, Scalar]])
assert_type(graph.records("exam_pathology"), List[Dict[str, Scalar]])
assert_type(Exam("A").to_dict(source=True, spaces=("anon", "orig")), Dict[str, Any])
assert_type(graph.to_dict(source=True), Dict[str, Any])
source_request: SourceColumns = ("KVP",)
assert_type(SOURCE_PREFIX, str)
assert_type(patient.claimed_exams, Tuple[Exam, ...])
assert_type(patient.invalid_accession_records, Tuple[InvalidAccessionRecord, ...])
assert_type(Exam("D").unkeyed_findings, Tuple[UnkeyedFinding, ...])
assert_type(Exam("D").replace_unkeyed_findings("findings", ()), None)
assert_type(Patient("P").replace_invalid_accession_records("magview", ()), None)
assert_type(Patient("P").replace_unresolved_clinical_records(("clinical", "pathology", None), ()), None)
assert_type(load_embed(invalid_accessions={"999", "invalid"}), LoadReport)

assert_type(UnresolvedClinicalRecord("pathology", "incomplete").accession_number, Optional[str])
assert_type(UnresolvedClinicalRecord("pathology", "incomplete").finding_number, Optional[str])
assert_type(Exam("E").unkeyed_findings[0].reported_laterality, Laterality)

registry_tumor = CancerRegistryEntry("P", "1", registry_id="R")
assert_type(registry_tumor.record_id, str)
assert_type(registry_tumor.registry_id, Optional[str])
assert_type(registry_tumor.identity, Union[Tuple[str, str], Tuple[str, str, str]])
assert_type(registry_tumor.identity_group, Optional[str])
assert_type(registry_tumor.record_key, Tuple[str, str])
assert_type(graph.registry_record_entries("P", "1"), Tuple[CancerRegistryEntry, ...])
try:
    graph.registry_entry("P", "1")
except AmbiguousLookupError as ambiguous:
    assert_type(ambiguous.candidates, Tuple[Any, ...])
assert_type(registry_tumor.group, Optional[Tuple[str, str]])
assert_type(registry_tumor.exams, Tuple[Exam, ...])
assert_type(graph.registry_entry("P", "1"), Optional[CancerRegistryEntry])
assert_type(graph.registry_group("P", "R"), Tuple[CancerRegistryEntry, ...])
assert_type(Exam("A", registry_references=[("P", "1")]).registry_entries, Tuple[CancerRegistryEntry, ...])
assert_type(Exam("A", registry_group_references=[("P", "R")]).registry_group_references, Set[Tuple[str, str]])

identity = ProcedureIdentity("P", "2020-01-01", "B", "L")
assert_type(identity.procedure_type, Code)
assert_type(identity.laterality, Laterality)
assert_type(RegionOfInterest((0, 0, 1, 1), "I", "0", frame_provenance="source_supplied").frame_provenance,
            Optional[Literal["source_supplied", "source_derived"]])

image = MammogramImage("I")
assert_type(image.exam, Optional[Exam])
assert_type(image.patient, Optional[Patient])
assert_type(RegionOfInterest((0, 0, 1, 1), "I", "0").image, Optional[MammogramImage])
assert_type(Pathology(patient_id="P", record_id="r").exams, Tuple[Exam, ...])
assert_type(Pathology(patient_id="P", record_id="r").procedure_identity, Optional[ProcedureIdentity])
side_view = Exam("A").breast_sides[Laterality.LEFT]
assert_type(Finding("A", "1", laterality="L").most_severe_pathology_severity, Optional[PathologySeverity])
assert_type(side_view.procedures, Tuple[Procedure, ...])
assert_type(side_view.possible_pathology, Tuple[Pathology, ...])
assert_type(side_view.possible_images, Tuple[MammogramImage, ...])
assert_type(Finding("A", "1", laterality="L").patient, Optional[Patient])

assert_type(TABLE_NAMES, Tuple[TableName, ...])

values = Exam("A").source_values
assert_type(values, SourceValues)
assert_type(values["acc_anon"].provenance, Tuple[Provenance, ...])

resolved = resolve_columns({"patients": {"patient_id": "mrn"}}, levels={"magview": {"loc": "procedure"}})
assert_type(resolved, Dict[str, ResolvedTable])
assert_type(resolved["patients"]["patient_id"], Optional[str])
assert_type(resolved["magview"].level_of("loc"), ColumnLevel)
assert_type(resolved["magview"].spec, TableSpec)
assert_type(resolved["magview"].table, EmbedTable)
assert_type(TABLE_SPECS["magview"].keys["pathology"], Tuple[str, ...])
assert_type(TABLE_SPECS["magview"].rule_for("loc"), Optional[ColumnRule])
assert_type(TABLE_SPECS["magview"].with_levels({"loc": "procedure"}), TableSpec)

# Identity spaces: the primary space, per-space ids and space= lookups.
original_graph = DatasetGraph(primary_space="orig")
assert_type(original_graph.primary_space, Space)
assert_type(original_graph.contains_phi, bool)
assert_type(original_graph.patient("M", space="anon"), Optional[Patient])
assert_type(original_graph.exam("X", space="anon"), Optional[Exam])
assert_type(original_graph.finding("X", "1", space="anon"), Optional[Finding])
assert_type(original_graph.source_image("1.2", space="anon"), Optional[MammogramImage])
assert_type(original_graph.image_at_path("a/1.2.dcm", space="anon"), Optional[MammogramImage])
assert_type(Patient("P").ids, Mapping[Space, SpaceIds])
assert_type(MammogramImage("I").ids["orig"].path, Optional[str])
assert_type(load_embed(magview=[{"empi_anon": "P"}], spaces=("anon", "orig"),
                       table_versions={"images": "phi_anon"},
                       phi_pairs={"magview": {"acc_anon": "accession"}}), LoadReport)
table_spaces = classify_columns("images", ["anon_dicom_path", "PatientID"], version="phi_anon")
assert_type(table_spaces, TableSpaces)
assert_type(table_spaces.version, Optional[TableVersion])
assert_type(table_spaces.space_of("PatientID"), Optional[Space])
assert_type(table_spaces.partner("anon_dicom_path"), Optional[str])
assert_type(PHI_EXCEPTIONS["images"]["anon_dicom_path"], Tuple[str, ...])

# C11: space-aware projection and sharing.
assert_type(values.to_dict(spaces=("anon", "orig")), Dict[str, Any])
assert_type(DatasetGraph().without_space("orig"), DatasetGraph)

# C10: alignment through mammo-aligner.


class Pixels:
    """Stands in for an array type; realigned() keeps whatever type it is given."""


aligned_image = MammogramImage("I", laterality=Laterality.LEFT, patient_orientation=PatientOrientation.coerce("('P', 'L')"),
                               height=4, width=6)
assert_type(aligned_image.alignment, Optional[Alignment])
geometry = aligned_image.realigned()
assert_type(geometry, RealignedImage[None])
assert_type(geometry.pixels, None)
assert_type(geometry.shape, Optional[Tuple[int, int]])
assert_type(geometry.pixel_spacing, Optional[Tuple[float, float]])
assert_type(geometry.rois, Tuple[RegionOfInterest, ...])
assert_type(geometry.alignment, Alignment)
assert_type(geometry.transform, Tuple[bool, bool, bool])
assert_type(geometry.coordinate_frame_id, str)
assert_type(geometry.clipped_rois, Tuple[str, ...])
assert_type(aligned_image.realigned(out_of_bounds="raise"), RealignedImage[None])
assert_type(RegionOfInterest((0, 0, 1, 1), "I", "0").in_bounds, Optional[bool])
assert_type(research_roi.realigned(out_of_bounds="clip"), ResearchROI)
assert_type(geometry.image, MammogramImage)
pixel_view = aligned_image.realigned(Pixels(), target=Alignment(Edge.LEFT, Edge.TOP))
assert_type(pixel_view, RealignedImage[Pixels])
assert_type(pixel_view.pixels, Pixels)
assert_type(research_roi.realigned(), ResearchROI)
assert_type(RegionOfInterest((0, 0, 1, 1), "I", "0").realigned(Alignment.reference()), RegionOfInterest)
unknown_alignment = AlignmentUnknownError("I", ("PatientOrientation",))
assert_type(unknown_alignment.missing, Tuple[str, ...])
assert_type(unknown_alignment.conflicting, Tuple[str, ...])
assert_type(unknown_alignment.reason, Optional[str])
assert_type(unknown_alignment.image_id, str)
assert isinstance(unknown_alignment, ValueError)

exam_views: Tuple[View, ...] = VIEWS["exam"]
assert_type(exam_views[0].parser, Parser[Any])
assert_type(exam_views[0].attribute, str)
