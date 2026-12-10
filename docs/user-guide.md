# EMBED Data Graph user guide

This guide describes the mutable object model and the source-table adapter.
The Python project is at the repository root and is installed as
`embed-data-graph`; import `embed_data_graph`. Start with
the repository [README](../README.md), then use the
[documentation index](README.md) for contracts and integration guidance.

The examples below are standalone unless a block says otherwise. They use
synthetic rows and public imports, so they do not require access to private
EMBED files.

## Task index

| I want to… | Call | Section |
|---|---|---|
| Load EMBED tables | `load_embed(magview=..., images=..., into=graph)` | [Load semantic snapshots](#load-semantic-snapshots) |
| Rename or unbind a source column | `load_embed(columns=...)`, `resolve_columns` | [DataFrames and column maps](#dataframes-and-column-maps) |
| Look up one entity | `graph.patient`, `exam`, `finding`, `source_image`, `image_at_path`, `get(kind, key)` | [Load semantic snapshots](#load-semantic-snapshots) |
| Read a code's meaning | `finding.interpretation.assessment.meaning` | [Coded values](#coded-values-and-their-meanings) |
| Get a patient attribute as of a date | `patient.attribute_as_of("sex", day)` | [Patient attributes over time](#patient-attributes-over-time) |
| Reload or combine tables | `mode="refresh"` / `mode="merge"` | [Refresh and merge](#refresh-and-merge) |
| Find an exam's pathology results | `exam.pathology`, table `exam_pathology` | [Clinical relationships](#clinical-relationships), [Flat tables](#flat-tables-for-analysis) |
| Find a finding's pathology results | `finding.pathology`, table `pathology_findings` | [Flat tables](#flat-tables-for-analysis), [Tabular projection](tabular.md#which-table-answers-my-question) |
| Read history known at a date | `patient.history_as_of(day)` | [Clinical relationships](#clinical-relationships) |
| Put images and ROIs in one orientation | `image.alignment`, `image.realigned(pixels)` | [Alignment and realignment](#alignment-and-realignment) |
| Read a DICOM time column | text read, then left-pad to six digits | [DataFrames and column maps](#dataframes-and-column-maps) |
| Choose a subset, or split into groups | `graph.select`, `graph.partition` | [Selection, validation, partitioning](#selection-validation-partitioning-and-movement) |
| Add later tables to a subset only | `load_embed(..., into=subset, parents="existing")` | [Load later tables into a subset](#load-later-tables-into-a-subset) |
| Work with original identifiers, or share without them | `spaces=("anon", "orig")`, `without_space("orig")` | [Anonymized and original identifiers](#anonymized-and-original-identifiers) |
| Find out what went wrong in a load | `report.issues`, `graph.unresolved_records`, `validate` | [Diagnostics](#diagnostics) |
| Get DataFrames or plain records | `graph.table`, `graph.tables`, `graph.records` | [Flat tables for analysis](#flat-tables-for-analysis) |
| Read a column the library does not parse | `entity.source_values`, `source_columns=` | [Raw source values](#raw-source-values) |
| Save a loaded graph | `pickle.dumps(graph)` | [Serialization](#serialization) |

## Public surface

The root facade exports the common working types. The complete list, with the
supported specialist modules, is the [public surface table](api.md#public-surface).

```python
from embed_data_graph import (
    BreastSide,
    Box,
    CancerRegistryEntry,
    DatasetGraph,
    Exam,
    Finding,
    ImageModality,
    Issue,
    Laterality,
    LoadReport,
    MammogramImage,
    Pathology,
    Patient,
    Procedure,
    ProcedureIdentity,
    RegionOfInterest,
    SourceRef,
    TableCounts,
    ValidationResult,
    ViewPosition,
    load_embed,
    validate,
)
```

The source adapter's complete default table map is intentionally available in
its specialist module rather than on the root facade:

```python
from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS

assert DEFAULT_COLUMNS["patients"]["patient_id"] == "empi_anon"
assert DEFAULT_COLUMNS["findings"]["finding_number"] == "numfind"
```

`DEFAULT_COLUMNS` is a read-only mapping of semantic names to physical source
columns. Pass partial overrides through `load_embed(columns=...)`; the map is
validated before rows are consumed. The full reference is summarized below.

## Construct and extend objects

Objects can be built without a graph. Each stores the keys of related objects
(a finding stores its exam's accession) and a `DatasetGraph` resolves those keys,
so relationships appear as soon as both ends are registered, in any order. Adding
a child to an object that has no graph yet creates one; registering the patient
into another graph moves the whole tree.

```python
from embed_data_graph import DatasetGraph, Exam, Finding, Laterality, Patient

class ResearchExam(Exam):
    pass

patient = Patient("P-001")
exam = patient.add_exam(ResearchExam("A-001", description="screening"))
exam.metadata["review"] = {"complete": False}
finding = exam.add_finding(Finding("A-001", "1", laterality=Laterality.LEFT))

graph = DatasetGraph()
graph.register(patient)
exam.update(description="reviewed")

assert graph.patient("P-001") is patient
assert graph.exam("A-001") is exam
assert graph.finding("A-001", "1") is finding
assert exam.metadata["review"] == {"complete": False}
```

`Patient -> Exam -> Finding` is the main clinical containment path. An exam
also contains images, procedures, pathology bundles, and patient-scoped
registry entries. An image contains its ROIs. Findings and images grouped under
the same exam or breast side are separate facts; the core does not infer a
finding-to-image or finding-to-ROI association from shared scope.

Collections such as `patient.exams`, `exam.findings`, `image.rois`, and
`exam.breast_sides` are computed on access from the graph's indexes.
`exam.breast_sides` lists the sides that have a finding, image or procedure,
with each side's `procedures` and `pathology` placed by the procedure's own
side; whatever cannot be placed (a procedure of unknown side, its pathology,
pathology attached to the exam, an image without a single side) is listed on
both sides as `possible_procedures`, `possible_pathology` and
`possible_images`, never dropped;
`exam.imaged_laterality` instead says which breasts the exam imaged, derived
from the exam description alone, never from findings or images:

```python
from embed_data_graph import Exam, Laterality

imaged = Exam("A-010", description="MG Diagnostic Left w/ Tomo").imaged_laterality
assert imaged is Laterality.LEFT and imaged.expand() == (Laterality.LEFT,)
assert Exam("A-011", description="MG Screening").imaged_laterality is Laterality.UNKNOWN
```

The description is searched for a leading `bi` token (after optional whitespace)
or `bil`, then `left`, then `right`, ignoring case; one that names none of them leaves the laterality UNKNOWN. Use
`add_*`, `attach`, `detach`, `replace_rois`, or an update of the stored keys to
change them. Changing a key (with `rekey`, `update` or plain assignment) is
propagated to every object that stored the old key, after checking the whole
change for collisions. `metadata` and consumer-added attributes remain editable.

Repeated registration of the same instance is idempotent. A distinct object at
an occupied key raises `ValueError`. Every entity belongs to zero or one graph.
Registering an object owned by another graph moves it with everything it
contains; a contained object that something staying behind also contains is
copied instead.

## Load semantic snapshots

`load_embed` accepts any combination of these optional inputs: `patients`,
`exams`, `findings`, `images`, `rois`, `hormone_history`, `procedure_history`,
`body_measurements`, `cancer_history`, `procedures`, `pathology`, `magview`,
and `registry`. It accepts iterables of mappings, one-shot
generators, and DataFrame-like values. It returns a `LoadReport` with:

- `report.graph`, the target `DatasetGraph`;
- `report.issues`, issues from this invocation;
- `report.source_scope`, the source scope used for optional diagnostics; and
- `report.counts`, a `TableCounts(rows, outside_graph)` per table passed.

Printing a report, graph, selection or entity shows keys and counts only.
Tally issue codes with `collections.Counter(i.code for i in report.issues)`.

This complete synthetic load creates one patient, one exam, and one finding:

```python
from embed_data_graph import DatasetGraph, Laterality, load_embed

graph = DatasetGraph()
report = load_embed(
    magview=[
        {
            "empi_anon": "P-001",
            "acc_anon": "A-001",
            "numfind": 1,
            "side": "L",
            "desc": "screening",
            "asses": "S",
            "recc": "B",
            "location": "W",
            "depth": "P",
        }
    ],
    into=graph,
)

exam = graph.exam("A-001")
finding = graph.finding("A-001", "1")
assert exam is not None and finding is not None
assert graph.patient("P-001") is not None
assert finding.laterality is Laterality.LEFT
assert finding.interpretation.assessment.matches("S")
assert finding.interpretation.assessment.meaning == "Suspicious"
assert finding.interpretation.recommendation.meaning == "Biopsy"
assert not report.issues
```

The loader groups rows by semantic identity before updating an object. A
patient is keyed by `patient_id`, an exam by accession, and a finding by
`(accession, finding_number)`. Numeric identifiers normalize to stable strings;
blank identifiers do not manufacture shared objects. Coded values such as
assessment, recommendation, procedure type, and pathology descriptors are
trimmed and uppercased, so `"b"` and `" B"` are the same code; no meaning
is assigned to unexplained tokens. A `magview` row projects
supported patient, exam, and finding grains while its procedure, pathology,
registry, and linked-accession columns are handled by their corresponding
adapters.

## Coded values and their meanings

Coded MagView fields load as `Code` values that carry both the source code and
its human-readable meaning from the EMBED data dictionary, so analyses do not
need to look codes up. This covers assessment and recommendation, exam density,
type, visit type and modality, the finding descriptors, procedure type and the
pathology descriptor slots:

```python
from embed_data_graph import load_embed

row = {"empi_anon": "P-1", "acc_anon": "A-1", "numfind": 1, "side": "L", "asses": "S",
       "recc": "B,U", "massshape": "O", "tissueden": 3}
graph = load_embed(magview=[row]).graph
finding = graph.finding("A-1", "1")

assert finding.interpretation.assessment.meaning == "Suspicious"
assert finding.interpretation.recommendation.meaning == "Biopsy; An ultrasound exam"
assert finding.descriptors["mass_shape"].code == "O"
assert str(finding.descriptors["mass_shape"]) == "Oval"
assert graph.exam("A-1").density.meaning == "Heterogeneously dense"
```

A `Code` compares by its code, never by meaning, and never equals a plain
string: use `matches`, or compare `.code` or `.meaning`. Comma-separated codes list their parts in
`tokens` and compare regardless of order. A code the dictionary does not explain
keeps its `code` with `meaning` None, and `is_known` is False. The tables live in
`embed_data_graph.sources.embed.vocabulary` and are generated from the EMBED
catalog by `tools/generate_embed_vocabulary.py`.

## Patient attributes over time

Patient attributes such as sex repeat on every exam row and can change over
time or disagree. The loader records one `PatientAttributeObservation` per
exam context (accession and exam date). `patient.sex` holds a value only when
every observation agrees; otherwise choose a value as of an explicit date so
later information does not leak into an earlier analysis:

```python
from datetime import date

from embed_data_graph import load_embed

rows = [
    {"empi_anon": "P-9", "acc_anon": "A-1", "numfind": 1, "studydate_anon": "2020-01-01", "GENDER_DESC": "F"},
    {"empi_anon": "P-9", "acc_anon": "A-2", "numfind": 1, "studydate_anon": "2022-01-01", "GENDER_DESC": "U"},
]
patient = load_embed(magview=rows).graph.patient("P-9")
assert patient.sex is None
assert patient.attribute_as_of("sex", date(2021, 1, 1)) == "F"
assert [item.value for item in patient.attribute_history("sex")] == ["F", "U"]
assert patient.attribute_resolution("sex", date(2019, 1, 1)).status.value == "not_reported"
```

`attribute_resolution` returns the same value with its status: reported, not
reported, or a conflict between reports on the latest qualifying date.

Intake answers (`menarche_age`, `menopause_age`, `pregnancy_age`,
`live_births`) are recorded the same way, per exam context, with no
patient-level scalar because they change over time. EMBED writes 0 for an age
that was not reported, so a life-event age of 0 is recorded as None (the 0
stays in `exam.source_values`); `live_births` 0 is an explicit no and null is
not reported. `Unknown` and `Not Recorded` answers are kept as written, never
merged into one missing value. Body
measures come from the dated `body_measurements` table, not from MagView
height and weight, which are unreliable and mostly missing:

```python
from datetime import date

from embed_data_graph import load_embed

graph = load_embed(
    body_measurements=[
        {"empi_anon": "P-30", "collection_date_anon": "2020-02-03", "height_inches": 64, "weight_pounds": 150},
        {"empi_anon": "P-30", "collection_date_anon": "2022-02-03", "weight_pounds": 158},
    ]
).graph
patient = graph.patient("P-30")
assert patient is not None
assert patient.attribute_as_of("weight_pounds", date(2021, 1, 1)) == 150
assert patient.attribute_as_of("height_inches", date(2023, 1, 1)) == 64
```

## Refresh and merge

One invocation is one complete grouped snapshot for each grain it addresses.
The default `mode="refresh"` replaces bound adapter-managed scalar fields whose
columns the rows supply, including explicitly null values. A column absent from
every row leaves its field unchanged, so a findings-only extract does not erase
exam or patient fields loaded earlier. It keeps
the same Python object, subclass, consumer attributes and metadata, unbound
fields, and child grains that were not supplied. A child-only load ensures
missing parent shells but does not refresh the parent's fields.

`mode="merge"` applies supplied non-null scalar values. Complementary rows
combine. When supplied values conflict with each other, or with a populated
value already in the graph, the field becomes unknown and the load report
contains an issue. Merge does not
guess equality for unkeyed history facts or for revised ROI collections.

```python
from embed_data_graph import load_embed

graph = load_embed(exams=[{"acc_anon": "A-001", "desc": "screening"}]).graph
exam = graph.exam("A-001")
exam.research_note = "keep this"

load_embed(exams=[{"acc_anon": "A-001", "desc": "reviewed"}], into=graph)
assert graph.exam("A-001") is exam
assert exam.description == "reviewed"
assert exam.research_note == "keep this"

load_embed(exams=[{"acc_anon": "A-001", "desc": None}], mode="merge", into=graph)
assert exam.description == "reviewed"

load_embed(exams=[{"acc_anon": "A-001", "desc": None}], into=graph)
assert exam.description is None
```

Assemble complete semantic groups before calling refresh on streamed chunks.
Two refresh calls for the same exam are two snapshots: the second replaces the
fields whose columns it supplies and leaves the others. A single generator is
consumed once. `source_scope` and `source_keys` add diagnostic source
references; they do not decide admission, identity, or replay. `report.issues`
holds the diagnostics of one invocation.

## DataFrames and column maps

The adapter accepts a pandas DataFrame or another object that supports
`to_dict(orient="records")`, `index`, and `columns`. DataFrame index values,
including a reset or duplicated index, are never used as semantic identity.
`source_keys` can name a physical diagnostic column or provide a callback. A
missing or duplicate diagnostic key produces an issue but does not prevent a
row with valid clinical identifiers from loading.

The semantic-to-physical direction is always
`columns[table][semantic] = "physical_column"`. Optional fields can be
explicitly unbound with `None`. Required identity fields cannot be unbound.

```python
import pandas as pd

from embed_data_graph import load_embed

patients = pd.DataFrame(
    {"research_patient_id": [101], "sex_at_birth": ["F"]},
    index=["source-row-7"],
)
report = load_embed(
    patients=patients,
    columns={
        "patients": {
            "patient_id": "research_patient_id",
            "sex": "sex_at_birth",
        }
    },
    source_keys={"patients": "source-row-id"},
)

patient = report.graph.patient("101")
assert patient is not None and patient.sex == "F"
assert report.graph.patient("source-row-7") is None
```

The requested source key above is absent, so it may produce a diagnostic
warning. The row still loads because `research_patient_id` is its semantic
identity. A DataFrame index is not a substitute for a missing `patient_id`.

The supported default map is:

| Input | Identity and default bindings |
| --- | --- |
| `patients` | `patient_id <- empi_anon`; exam context `acc_anon`/`studydate_anon`; `sex <- GENDER_DESC`; `race <- race`; `ethnicity <- ethnicity`; `birth_year` unbound; intake answers `menarche_age <- menarcheage_anon`, `menopause_age <- menopauseage_anon`, `pregnancy_age <- pregnancyage_anon`, `live_births <- livebirths` (attribute observations only; an age of 0 is not reported); MagView `height`/`weight` unbound |
| `exams` | `accession <- acc_anon`; `patient_id <- empi_anon`; `exam_date <- studydate_anon`; `exam_description <- desc`; `density <- tissueden`; `exam_type <- mg_exam_type`; `visit_type <- vtype`; `modality <- modality_desc`; `patient_age <- age_at_study_anon`; `location_id <- loc_num_anon` (opaque) |
| `body_measurements` | patient `empi_anon`; required date `collection_date_anon`; `height_inches`, `weight_pounds`, `bmi` as dated attribute observations of the same names |
| `findings` | `(accession, finding_number) <- (acc_anon, numfind)`; `patient_id <- empi_anon`; `laterality <- side` (a supplied null side is bilateral, like `B`); `assessment <- asses`; `recommendation <- recc`; `location <- location`; `depth <- depth`; `distance <- distance` (negative values are exceptional codes, kept raw only); descriptors `massshape`, `massmargin`, `massdens`, `calcfind`, `calcdistri`, `calcnumber`, `otherfind`, `implanfind` into `finding.descriptors` as source codes; the legacy derived flags `mass`, `asymmetry`, `arch_distortion` and `calc` are unbound |
| `images` | source path `anon_dicom_path`; patient/accession `empi_anon`/`acc_anon`; laterality/view `ImageLateralityFinal`/`ViewPosition`; modality `Modality`; derived type `FinalImageType`; dimensions `Rows`/`Columns`; frames `NumberOfFrames`, else `ImagesInAcquisition` on DBT images (also kept as `images_in_acquisition`); spacing `PixelSpacing`/`ImagerPixelSpacing`; `breast_implant_present <- BreastImplantPresent`; `bits_stored`, `series_number`, `instance_number`, `body_part_thickness`, `compression_force`, `slice_thickness`, `spacing_between_slices` from their DICOM keywords; study/series UIDs from the path; `manufacturer <- Manufacturer`; `series_description <- SeriesDescription`; `dicom_image_type <- ImageType`; `view_modifier <- 0_ViewCodeSequence_0_ViewModifierCodeSequence_CodeMeaning`; `spot_magnification <- spot_mag` |
| `rois` | source path `anon_dicom_path`; coordinates `ROI_coords`; frame facts `ROI_frames`; depth flag `ROI_depth_derived` |
| `procedures` | identity `(empi_anon, procdate_anon, type, bside)`; optional accession/finding `(acc_anon, numfind)` |
| `pathology` | optional record ID, otherwise the procedure `(empi_anon, procdate_anon, type, bside)` plus the finding `(acc_anon, numfind)`; procedure date `procdate_anon`; report date `pdate_anon`; severity `path_severity`; descriptors `path1` through `path10`; biopsy location `loc` (breast-location codes, comma-separated; a location alone creates no pathology); `diagnosis`, `result_category` and `malignant` unbound |
| `hormone_history` | patient `empi_anon`; category/code `type`/`code`; accession `acc_anon`; timing `first_age`, `mfirst`, `yfirst`, `last_age`, `mlast`, `ylast` |
| `procedure_history` | patient `empi_anon`; category/procedure `type`/`pcode`; accession `acc_anon`; laterality `side`; result `result` |
| `cancer_history` | patient `empi_anon`; accession `acc_anon`; subject `patient` (1 patient, 0 relative); relationship `rel`; category/code `type`/`cancercode` (source codes, no meanings); raw text `side`, `bilat`, `premen`, `diag_age`, `month`, `year`, `curr_age`, `brca1`, `brca2`, `comment` |
| `registry` | entry identity `(empi_anon, TUMOR_RECORD_NUMBER)` (a row without the tumor record ID is an unkeyed patient record); group ID `cancer_outcome_registry_id` (nullable, what MagView points at); payload `DATE_OF_DIAGNOSIS_ANON`, `LATERALITY`, `HISTOLOGY_ICDO3`, `BEHAVIOR_ICDO3`, `PRIMARY_SITE`, `T_Stage`, `N_Stage`, `M_Stage`, `STAGE_GRP`, `ESTROGEN_RECEPTOR`, `PROGESTERONE_RECEPTOR`, `HER2`, `VITAL_STATUS`, read through typed entry properties |
| `magview` | patient/accession/finding `empi_anon`/`acc_anon`/`numfind`; registry assignment `cancer_outcome_registry_id`; linked accession `linkedaccession_anon` |

`DEFAULT_COLUMNS` is the authoritative mapping object; the table above is a
quick reference. Image rows keep the manufacturer, series description and
ImageType as recorded, and derive the DBT form and whether a view is modified:

```python
from embed_data_graph import DbtForm, ViewModification, load_embed

(image,) = load_embed(
    images=[
        {
            "SOPInstanceUID_anon": "U-004", "anon_dicom_path": "cohort1/P-004/S/SE/U-004.dcm", "acc_anon": "A-004",
            "FinalImageType": "3D", "Manufacturer": "HOLOGIC, Inc.",
            "SeriesDescription": "L CC Tomosynthesis Projection",
            "ViewPosition": "CC", "ImageLateralityFinal": "L",
        }
    ]
).graph.images
assert image.dbt_form is DbtForm.PROJECTION
assert image.view_modification is ViewModification.STANDARD
```

A spot or magnification view loads with its base `view_position` but
`view_modification` MODIFIED, so it stays out of standard CC and MLO coverage.

DICOM acquisition fields load typed. Each pixel spacing is a `(row, column)`
pair in mm, read from either release's tuple text, and `realigned()` reports
`pixel_spacing`, else `imager_pixel_spacing`. Either may be None: v1 Hologic
DBT rows carry neither, and GE 2D rows only `ImagerPixelSpacing`. A missing
`BreastImplantPresent` is None, never False. `frame_count` reads
`NumberOfFrames`, else a DBT image's `ImagesInAcquisition`; a 2D image's
`ImagesInAcquisition` is kept only as `images_in_acquisition`. A DBT row whose
`ImagesInAcquisition` is 1 (GE DBT) or a Siemens one-file-per-slice DBT keeps
`frame_count` None and reports `unknown_frame_count`.

```python
from embed_data_graph import load_embed

(image,) = load_embed(
    images=[
        {
            "SOPInstanceUID_anon": "U-005", "anon_dicom_path": "cohort1/P-005/S/SE/U-005.dcm", "acc_anon": "A-005",
            "FinalImageType": "2D", "ImagerPixelSpacing": "('0.1', '0.1')",
            "BreastImplantPresent": "NO", "SeriesNumber": "71100000.0", "ImagesInAcquisition": "1.0",
        }
    ]
).graph.images
assert image.pixel_spacing is None and image.imager_pixel_spacing == (0.1, 0.1)
assert image.breast_implant_present is False and image.series_number == 71100000
assert image.frame_count is None and image.images_in_acquisition == 1
```

Time columns such as `ContentTime`, `SeriesTime` and `StudyTime` stay raw
text; the library parses no time of day. Upstream stored them as numbers, so
leading zeros were dropped (`93015.0` is 09:30:15). Read them as text
(`dtype=str` in pandas) and left-pad the whole-second part to six digits
before reading a clock time from them:

```python
raw = "93015.0"
whole, _, fraction = raw.partition(".")
hhmmss = whole.zfill(6)
assert (hhmmss[:2], hhmmss[2:4], hhmmss[4:]) == ("09", "30", "15")
```

The MagView `mass`, `asymmetry`, `arch_distortion` and `calc`
columns were computed by a legacy labeling rule rather than recorded by
radiologists, so they are not loaded as source flags. To load them as legacy
values, bind the `findings` fields `mass`, `asymmetry`,
`architectural_distortion` and `calcification` explicitly.

Registry entries read their payload through typed
properties such as `entry.laterality`, `entry.icdo3` and `entry.her2`; registry
laterality codes 3, 5 and 9 load as an UNKNOWN side rather than being dropped.
Map additional registry payload fields only when their source meanings are
established.

## Clinical relationships

An accession identifies one exam. Source patient claims are retained in
`exam.asserted_patient_ids`. If claims disagree, accession-addressed findings,
procedures, pathology, and registry assignments can still attach while
`exam.patient_id` remains unset. Choose ownership explicitly with
`graph.assign_patient(exam, "P-001")`; this preserves the source claims and does
not rewrite source patient IDs on associated facts.

Linked accessions and registry assignments are supplied relationships. They
resolve in either arrival order and can remain pending when an endpoint has not
been loaded:

```python
from embed_data_graph import load_embed

graph = load_embed(
    magview=[
        {
            "empi_anon": "P-001",
            "acc_anon": "A-001",
            "cancer_outcome_registry_id": 7,
            "linkedaccession_anon": "B-001",
        }
    ],
    registry=[{"empi_anon": "P-001", "cancer_outcome_registry_id": 7, "TUMOR_RECORD_NUMBER": 1}],
).graph

exam = graph.exam("A-001")
entry = graph.registry_entry("P-001", "1")
assert exam is not None and entry is not None
assert exam.registry_entries == (entry,)
assert graph.unresolved_references

load_embed(exams=[{"acc_anon": "B-001"}], into=graph)
assert graph.exam("B-001") in exam.linked_exams
```

MagView's `cancer_outcome_registry_id` is a group pointer: it is stored in
`exam.registry_group_references` as `(patient_id, registry_id)` and reaches
every registry entry of that patient with that group ID, including entries
loaded later (`graph.registry_group(patient_id, registry_id)` lists them).
`exam.registry_references` holds exact entry keys `(patient_id, record_id)`,
which `graph.attach(exam, entry)` adds.
`graph.set_linked_accessions(exam, values)` and
`graph.set_registry_assignments(exam, groups)` replace the addressed collection;
pass `merge=True` to union it. In source-table refresh, an absent or unbound
association preserves the existing set, a null clears it, and a supplied set
replaces it. A registry entry is patient-scoped and can be assigned to several
exams. A registry ID by itself does not create a diagnosis.

Every registry row is a registry record of its patient, including rows that no
MagView pointer reaches and rows without a tumor record ID:

```python
from embed_data_graph import load_embed

graph = load_embed(
    registry=[
        {"empi_anon": "P-002", "cancer_outcome_registry_id": 3, "TUMOR_RECORD_NUMBER": 1},
        {"empi_anon": "P-002", "cancer_outcome_registry_id": 3, "TUMOR_RECORD_NUMBER": None},
    ],
).graph

patient = graph.patient("P-002")
assert patient is not None
assert patient.registry_entries == (graph.registry_entry("P-002", "1"),)
assert len(patient.unkeyed_registry_entries) == 1
```

`patient.registry_entries` lists the keyed entries that name the patient
whether or not an exam is assigned to them. Rows without a tumor record ID are
`UnkeyedRegistryEntry` values in `patient.unkeyed_registry_entries`: no exam is
assigned to them, and refresh replaces the patient's unkeyed records while merge
preserves them.

Verified `procedures` use the identity `(patient_id, performed_date,
procedure_type, laterality)`. A procedure whose side is missing or unreadable
keeps laterality UNKNOWN (never the finding side) and stays a procedure, with
its pathology, so a breast that may have a result is never shown as having
none; the load reports `unknown_procedure_laterality`, and
`possible_duplicate_procedure` when a procedure of the same patient, day and
type has a known side. A row without a patient, date or type remains
accessible through `graph.unresolved_records` rather than becoming one
procedure per physical row, and the patient its row names reaches it as a
typed record:

```python
from embed_data_graph import Laterality, load_embed

row = {"empi_anon": "P-003", "acc_anon": "A-003", "numfind": 1, "side": "L",
       "procdate_anon": "2021-04-02", "type": "B", "bside": None, "path_severity": 0}
graph = load_embed(magview=[row]).graph
(procedure,) = graph.procedures
assert procedure.identity.laterality is Laterality.UNKNOWN  # never the finding side
(pathology,) = graph.patient("P-003").pathology
assert pathology.severity is not None and pathology.severity.name == "INVASIVE_BREAST_CANCER"

undated = load_embed(magview=[{**row, "procdate_anon": None}]).graph
(record,) = [r for r in undated.patient("P-003").unresolved_clinical_records if r.kind == "pathology"]
assert record.reason == "incomplete_pathology_identity"
```
Pathology prefers a supplied patient-scoped record ID. Without one, MagView
pathology is keyed by its procedure: MagView repeats one procedure's result on
each finding row it covers, so every finding and exam of the procedure reaches
the same bundle, once. Rows of one procedure that disagree on a value make the
typed value unknown with `conflicting_value` and keep every raw value in
`source_values`; an insufficient key remains unresolved. Descriptor slots retain
order and duplicate values. A report date is not substituted for the procedure
date or a diagnosis event date.

`hormone_history`, `procedure_history` and `cancer_history` are patient-owned
reported facts. `cancer_history` entries (`patient.cancer_history`) record
whether they are about the patient or a relative (`about_relative`); relative
history is never the patient's own diagnosis. Their relationship, category and
cancer codes keep source codes without meanings, because those dictionaries
are provisional, and BRCA, side and timing fields stay raw text.
They are distinct from performed procedures. Their category, code and result
are `Code` values, and a code is decoded within its category, so `O` under
hormone `H` reads "Other hormone" but under contraceptive `O` reads "Other
contraceptive". Identified history rows refresh
their existing object in place. Without an event ID, refresh replaces that
history kind as a patient snapshot; merge requires explicit record IDs and
preserves existing unkeyed facts while reporting the limitation.

History is captured at the intake of its context exam, so select it as of a
date with `history_as_of`:

```python
from datetime import date

from embed_data_graph import load_embed

graph = load_embed(
    exams=[{"acc_anon": "A-20", "empi_anon": "P-20", "studydate_anon": "2020-06-01"}],
    procedure_history=[{"empi_anon": "P-20", "acc_anon": "A-20", "type": "B", "pcode": "1"}],
).graph
patient = graph.patient("P-20")
assert patient is not None
assert patient.history_as_of(date(2020, 5, 31)) == ()
assert len(patient.history_as_of(date(2020, 6, 1), kind="procedure")) == 1
```

## Images and ROI collections

`MammogramImage.image_id` is the mutable model identity. The original
`source_sop_instance_uid` and `source_paths` are separate source facts.
The SOP UID comes from the `SOPInstanceUID_anon` column (its original partner
`SOPInstanceUID` in the original space), and study and series UIDs from
`StudyInstanceUID_anon` and `SeriesInstanceUID_anon`. Paths are never parsed.
A table without these columns still loads every image: a row without a SOP UID
or explicit image ID is keyed by an opaque hash of its whole path
(`identity_basis == "locator"`), or of its source row when it has no path
(`"row"`), and `missing_image_identity_columns` or
`incomplete_image_identity` says which columns were missing, once per table.
Check `image.identity_basis` before treating `image_id` as a SOP UID or
storing it. Relocating a
file adds a path alias; rekeying the model image does not break source lookup.

Image metadata automatically projects its `ROI_coords` collection. A row in
the explicit `rois` input overrides the automatic collection for the image it
addresses. Each collection is complete for that image: missing or null
coordinates preserve the current collection, `[]` clears it, and malformed or
conflicting collections preserve the previous collection with an issue. A
valid replacement creates image-local ROI objects, so manual annotations and
old ROI references should be saved before replacement. This behavior applies
in both refresh and merge modes. When image tables from several EMBED
releases load into one graph, take ROIs from v1c: load its table last, or drop
`ROI_coords` from the other releases' rows so they preserve the collection.

```python
from embed_data_graph import load_embed

path = "/data/cohort1/P-001/study-1/series-1/SOP-001.dcm"
report = load_embed(
    images=[
        {
            "SOPInstanceUID_anon": "SOP-001",
            "anon_dicom_path": path,
            "ROI_coords": "[(10, 20, 30, 50)]",
            "Rows": 100,
            "Columns": 120,
        }
    ]
)

graph = report.graph
image = graph.source_image("SOP-001")
assert image is not None and len(image.rois) == 1
roi = image.rois[0]
assert roi.identity == (image.image_id, "0")
assert roi.coordinates == (10.0, 20.0, 31.0, 51.0)

image.rekey(image_id="processed-SOP-001")
roi.update(annotation_source="manual")
assert graph.roi("processed-SOP-001", "0") is roi
assert graph.roi_at_source(path, 0) is roi
```

ROI coordinates are stored as half-open `(y_min, x_min, y_stop, x_stop)`
geometry. EMBED inclusive maxima are converted once; `source_coordinates`
retains the original values. `embed_box(roi.coordinates, height, width)`
converts back to the inclusive pixel box EMBED and embed-roi-curation use: it
snaps floating-point noise, covers every touched pixel, clamps to the image,
and returns `None` for non-finite or off-image boxes. The collection position is zero-based and is part
of the source lookup address. Equal boxes in different positions are distinct
ROIs. `ROI_frames` remains a tuple of supplied frame facts, and
`ROI_depth_derived` records whether depth was source-supplied or derived; the
loader does not invent frame indices or clinical correspondence.

Images with an accession can establish an exam shell and source patient
claim; an image row without clinical context remains image-local. A claim from
the image table sits beside claims from clinical tables: loading images later
cannot re-parent an exam, and a disagreement leaves the exam unowned.

### Alignment and realignment

`image.alignment` says which edge of the stored pixel array holds the chest
wall and which the superior side (the lateral side for CC-type views). It is a
[mammo-aligner](https://github.com/beatrice-b-m/mammo-aligner) `Alignment`,
inferred from Patient Orientation, then Field of View rotation and flip, then
Image Orientation (Patient) cosines. EMBED writes Patient Orientation as tuple
text such as `"('P', 'L')"`. An unknown alignment is an ordinary outcome for
some images (GE Pristina DBT in v1, Fuji images without Patient Orientation,
Siemens DBT slices); MR images have none (`None`).

`image.realigned(pixels=None, target=None, out_of_bounds="clip")` moves the
image's pixels, ROIs, shape and pixel spacing into a target frame, the reference frame (chest wall
left, superior top) by default. Without pixels it realigns only the geometry.
It raises `AlignmentUnknownError`, naming the missing inputs, when the
alignment is unknown. `roi.realigned(target)` does the same for one ROI.
Realigned ROIs are detached copies labeled with the target's
`coordinate_frame_id`; the graph keeps the stored frame.

```python
import numpy as np
from mammo_aligner import Alignment, Edge

from embed_data_graph import AlignmentUnknownError, DatasetGraph, MammogramImage, RegionOfInterest

graph = DatasetGraph()
image = graph.register(MammogramImage(
    "I1", laterality="L", patient_orientation="('P', 'L')", height=100, width=80))
roi = image.add_roi(RegionOfInterest((10, 20, 30, 40), "I1", "0"))
assert image.alignment == Alignment(Edge.RIGHT, Edge.BOTTOM)

view = image.realigned(np.zeros((100, 80)))
assert view.alignment == Alignment.reference()
assert view.shape == view.pixels.shape == (100, 80)
assert view.rois[0].coordinates == (70.0, 40.0, 90.0, 60.0)
assert view.rois[0].coordinate_frame_id == "alignment:left,top"
assert roi.coordinates == (10.0, 20.0, 30.0, 40.0)  # the graph is unchanged
assert roi.realigned().coordinates == view.rois[0].coordinates

wide = image.add_roi(RegionOfInterest((10, 70, 30, 95), "I1", "wide"))  # past width 80
assert wide.in_bounds is False
view = image.realigned()
assert view.clipped_rois == ("wide",)
assert view.rois[1].coordinates == (70.0, 0.0, 90.0, 10.0)
assert wide.coordinates == (10.0, 70.0, 30.0, 95.0)  # stored values unchanged

try:
    MammogramImage("I2", laterality="R", manufacturer="FUJIFILM Corporation").realigned()
except AlignmentUnknownError as error:
    assert "PatientOrientation" in error.missing
```

ROI boxes are realigned with mammo-aligner's `realign_box(...,
half_open=True)`. Boxes that extend past the image, common in EMBED, are
clamped to it on the copy by default and listed in `view.clipped_rois`
(`roi.in_bounds` is False for them); a box wholly outside becomes a zero-area
box on the nearest edge. Pass `out_of_bounds="raise"` to get a `ValueError`
naming the ROI instead. The ROIs in the graph keep their loaded coordinates.
A transpose swaps `shape` and `pixel_spacing`, which is the image's
`pixel_spacing`, else its `imager_pixel_spacing`, else None.

Scaling and comparing boxes stay in your code; ROIs have no `resize` or
overlap methods. Boxes are half-open (`y_stop` and `x_stop` are exclusive),
so scaling multiplies every bound by the same factor, and overlap is plain
arithmetic on the bounds:

```python
from embed_data_graph import RegionOfInterest

a = RegionOfInterest((10, 20, 30, 40), "I1", "a")
b = RegionOfInterest((20, 30, 40, 50), "I1", "b")

scale = 0.5  # pixels resized to half size
assert tuple(v * scale for v in a.coordinates) == (5.0, 10.0, 15.0, 20.0)

overlap_h = max(0.0, min(a.y_stop, b.y_stop) - max(a.y_min, b.y_min))
overlap_w = max(0.0, min(a.x_stop, b.x_stop) - max(a.x_min, b.x_min))
intersection = overlap_h * overlap_w
assert intersection / (a.area + b.area - intersection) == 100 / 700  # IoU
```

Realign before comparing boxes from images with different alignments, and
use `embed_box` when another tool expects EMBED's inclusive pixel boxes.

## Selection, validation, partitioning, and movement

`graph.select(level=..., predicate=...)` returns a live, non-owning selection.
Editing a selected object edits the source graph. `graph.partition(level=...,
key=...)` returns independent graphs of deep copies. A scalar key, including a
tuple, selects one output; a list or set key places the object in several
outputs. Each output holds the selected objects, everything they contain, and
their ancestors, for which `output.is_context(obj)` is True. A partitioned
patient also brings the registry entries, procedures and pathology that name it,
even when no exam reaches them. Supported levels include patient, exam, finding,
procedure, pathology, image, ROI, and registry.

Validation is separate from loading and selection:

```python
from embed_data_graph import load_embed

graph = load_embed(
    images=[
        {
            "SOPInstanceUID_anon": "SOP", "anon_dicom_path": "/data/cohort1/P/study/series/SOP.dcm",
            "Rows": 100,
            "Columns": 100,
            "ROI_coords": "[(1, 2, 10, 20)]",
        }
    ]
).graph

selected = graph.select(level="image", predicate=lambda image: image.height == 100)
assert len(selected) == 1
valid, invalid = graph.partition_by_validation(level="image")
assert valid.image("SOP") is not None
assert invalid.images == ()
```

`validate` is read-only. It reports represented quality facts such as
contradictory patient claims, dimension ranges, ROI ordering and
bounds, frame consistency, date plausibility, and pathology severity. Errors
make `ValidationResult.valid` false; warnings remain valid unless
`warnings_invalid=True`. Missing optional tables are not errors. Custom
validators can inspect consumer fields.

### Load later tables into a subset

Tables can arrive after a subset has been chosen. By default a row creates the
patient and exam it addresses, so a whole image table loaded into a partition
would add every exam in that table. Pass `parents="existing"` to attach rows to
the subset only:

```python
from embed_data_graph import load_embed

clinical = load_embed(
    magview=[
        {"empi_anon": "P1", "acc_anon": "A1", "numfind": 1, "side": "L", "desc": "screening"},
        {"empi_anon": "P2", "acc_anon": "A2", "numfind": 1, "side": "R", "desc": "diagnostic"},
    ]
).graph
screening = clinical.partition(level="exam", key=lambda exam: exam.description)["screening"]
exam = screening.exam("A1")

report = load_embed(
    images=[
        {"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "I1", "anon_dicom_path": "cohort1/P1/S/SE/I1.dcm"},
        {"empi_anon": "P2", "acc_anon": "A2", "SOPInstanceUID_anon": "I2", "anon_dicom_path": "cohort1/P2/S/SE/I2.dcm"},
    ],
    into=screening,
    parents="existing",
)

assert [item.accession_number for item in screening.exams] == ["A1"]
assert screening.exam("A1") is exam
assert [image.image_id for image in exam.images] == ["I1"]
(skipped,) = [issue for issue in report.issues if issue.code == "rows_outside_graph"]
assert (skipped.code, skipped.context["table"], skipped.context["rows"]) == ("rows_outside_graph", "images", 1)
```

Membership is read once, before the call loads anything, so rows of one call
cannot admit each other. Patient, history and registry rows are checked by
patient only; their accession is context rather than an exam they create.

`graph.pop(entity)` moves an entity and everything it contains into a new graph
and returns it; a patient also takes its patient-scoped entities. Exclusive descendants keep their Python identity; a descendant
that something staying behind also contains is copied. Keys pointing back into
the original graph, such as linked accessions, stay as unresolved references.
Register the popped entity in another graph to complete a move; `register`
applies the same rules to an entity owned by another graph.

## Anonymized and original identifiers

Graphs are keyed by anonymized identifiers unless you choose otherwise.
Original (PHI) columns are read only when you request the `orig` space; on a
`phi_anon` table that keys every entity in the primary space and keeps the other
space's identifiers in `entity.ids`:

```python
from embed_data_graph import DatasetGraph, load_embed

magview = [{"empi_anon": "P1", "empi": "M1", "acc_anon": "A1", "accession": "X1",
            "studydate_anon": "2019-01-04", "studydate": "2019-03-01"}]
images = [{"SOPInstanceUID_anon": "1.4", "anon_dicom_path": "cohort1/P1/1.2/1.3/1.4.dcm",
           "SOPInstanceUID": "9.4", "orig_dicom_path": "/phi/M1/9.2/9.3/9.4.dcm",
           "empi_anon": "P1", "PatientID": "M1", "acc_anon": "A1", "AccessionNumber": "X1"}]

graph = load_embed(magview=magview, images=images, spaces=("anon", "orig"),
                   table_versions={"images": "phi_anon"}).graph
image = graph.source_image("9.4", space="orig")
assert image.image_id == "1.4" and image.ids["orig"].path == "/phi/M1/9.2/9.3/9.4.dcm"
assert graph.contains_phi

# Key by original identifiers instead; anonymized-only tables, such as the
# registry, then resolve their patients through the pairs MagView taught.
original = DatasetGraph(primary_space="orig")
load_embed(magview=magview, images=images, into=original)
load_embed(registry=[{"empi_anon": "P1", "cancer_outcome_registry_id": "R1",
                      "TUMOR_RECORD_NUMBER": "1"}], into=original)
assert original.exam("X1").exam_date == "2019-03-01"
assert original.registry_entries[0].patient_id == "M1"
assert original.patient("P1", space="anon").patient_id == "M1"

# Raw values project the primary and anon spaces unless asked; without_space
# gives a copy to share with people who may not see PHI.
exam = graph.exam("A1")
assert "accession" not in exam.source_values.to_dict()
assert exam.source_values.to_dict(spaces=("anon", "orig"))["accession"] == "X1"
shared = graph.without_space("orig")
assert not shared.contains_phi and shared.source_image("9.4", space="orig") is None
print(shared)  # DatasetGraph(patient=1, ..., primary_space='anon', contains_phi=False)
```

Without `spaces=("anon", "orig")`, original columns are left out of every row,
and a `phi` table, which has no anonymized columns, raises. A row with an
identifier only in the other space resolves through pairs learned earlier, or is
reported with `missing_primary_identity`. Declare image table versions with
`table_versions=`, and name a non-standard original column with
`phi_pairs={"magview": {"acc_anon": "ACCESSION_NUM"}}`.

`without_space` is a convenience on approved servers, not a security
boundary: free text and unclassified columns are not inspected, so outputs
still go through the usual anonymization. The rules, including how an
ambiguous pair is reported, are in the [identity-spaces
contract](contract.md#identity-spaces).

## Diagnostics

Nothing a load cannot place is silently dropped. It lands in one of four
channels; each answers a different question.

| Channel | Read it with | What it holds |
|---|---|---|
| Load issues | `report.issues` (this call), `graph.load_issues` (every load, deduplicated), `graph.records("issues")` | One `Issue` per problem met while loading: `code`, `severity`, `subject` (the entity it concerns) and `context`. |
| Unresolved records | `graph.unresolved_records`, `graph.records("unresolved")`; per entity `exam.unkeyed_findings`, `patient.unresolved_clinical_records`, `patient.invalid_accession_records`, `patient.unkeyed_registry_entries` | Source rows kept without a complete identity, with what they reported. |
| Unresolved references | `graph.unresolved_references` | Stored keys whose target is not loaded, such as a linked accession or registry group not yet seen. They resolve when the target arrives. |
| Validation | `validate(entity)` | Plausibility checks (ranges, geometry, dates), only when you call it. |

The issue codes worth knowing first:

- `value_parse`: a populated value the parser cannot read. The typed field
  is None and the source text stays in `entity.source_values`.
- `conflicting_value`: rows (or a merge and the stored value) disagree. The
  typed field is unknown; every candidate is kept as a raw-value `Conflict`.
- `ambiguous_phi_pair` and `missing_primary_identity`: an identifier pairs
  with several partners in the other identity space, or with none. See the
  [identity-spaces contract](contract.md#identity-spaces).
- `rows_outside_graph`, `default_level_columns`, `invalid_accession_context`:
  INFO counts of expected handling.

The [issue-code table](api.md#issue-codes) lists every code with its
severity. A severity says what happened to the data (ERROR: a row or fact was
set aside; WARNING: a value became unknown or carries a caveat; INFO: counted
handling), not how much it matters to your study.

```python
from collections import Counter

from embed_data_graph import load_embed, validate

report = load_embed(magview=[
    {"empi_anon": "P", "acc_anon": "A", "numfind": 1, "studydate_anon": "2020-13-45",
     "linkedaccession_anon": "B"},
    {"empi_anon": "P", "acc_anon": "A", "numfind": None, "asses": "S"},
])
graph = report.graph
assert Counter(issue.code for issue in report.issues) == {
    "value_parse": 1, "missing_finding_identity": 1}
exam = graph.exam("A")
assert exam.exam_date is None and exam.source_values.raw("studydate_anon") == "2020-13-45"
assert len(exam.unkeyed_findings) == 1 and len(graph.records("unresolved")) == 1
assert [ref.target_id for ref in graph.unresolved_references] == ["B"]
assert validate(exam).valid
```

In the `issues` table, `kind` and `entity_key` join the issue to its entity's
row (or, for an unresolved record, to `unresolved.record_key`), and `context`
is canonical JSON text. These diagnostics never turn rows into clinical
identities; a stricter rejection policy belongs in your code, built on the
report and the unresolved collections.

## Serialization

`entity.to_dict()` returns one entity's fields as JSON-ready values, with
related entities as their stored keys; `graph.to_dict()` lists every registry.
`to_dict(source=True)` adds the raw values (see
[Raw source values](#raw-source-values)).

To reuse a loaded graph without reloading its tables, pickle it: `pickle.dumps(graph)`
keeps entities, load issues, unresolved records and partition context, and the
indexes are rebuilt on load. A pickle is valid only for the library version that
wrote it; after upgrading, rebuild the graph from its source tables.

## Flat tables for analysis

`records(name)` needs no pandas. `table(name)` returns one DataFrame and
`tables()` returns all tables from one snapshot, importing pandas only when
called: install the `pandas` extra (`embed-data-graph[pandas]`) for them;
without it they raise an `ImportError` that says so. Each grain has one row
per entity, string codes and parsed dates. Relationships, nested collections,
unresolved rows and diagnostics have separate tables. The [tabular schema reference](tabular.md) describes them, and the
generated [column reference](columns.md) lists every column and type.

```python
from embed_data_graph import load_embed

graph = load_embed(magview=[
    {"empi_anon": "P1", "acc_anon": "A1", "numfind": 1,
     "asses": "A", "studydate_anon": "2020-01-02"},
    {"empi_anon": "P1", "acc_anon": "A1", "numfind": None,
     "asses": "S", "studydate_anon": "2020-01-02"},
]).graph
findings = graph.table("findings")
assert findings.loc[findings.assessment == "A", "accession_number"].tolist() == ["A1"]
assert graph.records("exams")[0]["exam_date"].year == 2020
assert graph.records("unresolved")[0]["assessment"] == "S"
assert graph.table_schema("exams").columns["exam_date"] == "datetime"
```

Do not count only the keyed `findings` table when reviewing all assessments:
`unresolved` includes the unkeyed assessments and incomplete procedure/pathology
records. `exam_patients` preserves contested claims; `exams.patient_id` still
represents ownership. No projection reduces BI-RADS, chooses outcomes or defines
a cohort. For records without pandas, run `python -m examples.tabular_views`.

`exam_pathology` gives each exam's pathology results without a manual join;
it does not mean the result was known at exam time.
`pathology_findings` links each MagView result to the finding it was reported
for; do not join pathology to findings through `procedure_findings`, which
lists every finding of a shared procedure (see the
[tabular reference](tabular.md#which-table-answers-my-question)).

Incomplete records retain usable evidence without requiring address parsing:

```python
from embed_data_graph import load_embed

graph = load_embed(
    findings=[{"empi_anon": "P", "acc_anon": "A", "numfind": None,
               "side": "R", "asses": "A", "massshape": "R"}],
    pathology=[{"empi_anon": "P", "acc_anon": "A", "numfind": 1,
                "bside": None, "path_severity": 6}],
    registry=[{"empi_anon": "P", "DATE_OF_DIAGNOSIS_ANON": "2021-05-01",
               "HISTOLOGY_ICDO3": 8520.0, "BEHAVIOR_ICDO3": 2.0}],
).graph
rows = graph.records("unresolved")
finding = next(row for row in rows if row["kind"] == "finding")
assert finding["reported_laterality"] == "R"
assert finding["laterality"] == "UNKNOWN" and finding["finding_number"] is None
assert finding["mass_shape"] == "R"  # Same typed descriptors as `findings`.
pathology = next(row for row in rows if row["kind"] == "pathology")
assert (pathology["accession_number"], pathology["finding_number"]) == ("A", "1")
assert pathology["severity"] is None and pathology["raw_severity"] == 6
registry = next(row for row in rows if row["kind"] == "registry")
assert registry["icdo3"] == "8520/2" and registry["diagnosis_date"].year == 2021
```

Invalid-accession pathology remains usable without parsing raw mapped values:

```python
from embed_data_graph import load_embed

graph = load_embed(magview=[
    {"empi_anon": "P", "acc_anon": 999, "path_severity": 0.0,
     "bside": "L", "procdate_anon": "2018-06-10", "type": "BX"},
    {"empi_anon": "P", "acc_anon": "A", "numfind": None,
     "side": None, "asses": "A"},
]).graph
assert graph.exam("999") is None and graph.pathology == ()
pathology = next(row for row in graph.records("unresolved")
                 if row["kind"] == "pathology")
assert pathology["severity"] == 0 and pathology["performed_date"].year == 2018
assert pathology["laterality"] == "L" and pathology["reason"] == "invalid_accession"
finding = graph.exam("A").unkeyed_findings[0]
assert finding.reported_laterality.value == "B"  # Supplied null means bilateral.
assert finding.laterality.value == "UNKNOWN"    # No finding identity inferred.
```

## Raw source values

Typed attributes are one reading of a row; the row is kept too. Every column
a table supplied is stored raw on the entity at its level, whether or not
the library parses it, and read through `entity.source_values`:

```python
from embed_data_graph import load_embed

rows = [{"empi_anon": "P", "acc_anon": "A", "numfind": 1, "desc": "MG Left", "tissueden": 3},
        {"empi_anon": "P", "acc_anon": "A", "numfind": 2, "desc": "MG Right", "tissueden": 3.0}]
exam = load_embed(magview=rows, release="v1c").graph.exam("A")
assert exam.source_values.raw("tissueden") == 3  # 3 and 3.0 are one value
assert exam.source_values["tissueden"].provenance[0].release == "v1c"
assert exam.description is None  # the rows disagree, so the typed field is unknown
assert exam.source_values["desc"].conflict.candidates == ("MG Left", "MG Right")
```

`raw(column)` raises `SourceConflictError` for a column in conflict rather
than pick a candidate. `source_values.where(table=, release=)` narrows to
one table or release, and `to_dict(spaces=)` is the JSON-ready form, which
leaves out original identifiers unless asked for.

To see source columns next to the typed ones in a table, ask for them with
`source_columns=`: a list of names, or `True` for every column the projected
entities hold. They are opt-in because they change with the tables and
releases loaded. A value the sources disagree on is the JSON text
`{"conflict": [...]}`. `to_dict(source=True)` exports the same values per
entity.

```python
from embed_data_graph import load_embed

graph = load_embed(images=[
    {"empi_anon": "P1", "acc_anon": "A1", "SOPInstanceUID_anon": "1.2.3", "anon_dicom_path": "/d/cohort1/P1/S1/SE1/1.2.3.dcm",
     "PixelSpacing": "(0.07, 0.07)", "KVP": "29"},
]).graph
images = graph.table("images", source_columns=["PixelSpacing", "KVP"])
assert images.pixel_spacing_row.tolist() == [0.07]  # typed, from the view
assert images["src.PixelSpacing"].tolist() == ["(0.07, 0.07)"]  # raw text
assert images["src.KVP"].tolist() == ["29"]  # a column no view parses
everything = graph.records("images", source_columns=True)[0]
assert "src.anon_dicom_path" in everything
```

[`examples/source_values.py`](../examples/source_values.py) runs the whole
path, including `without_space`, and the [source values
contract](contract.md#source-values) states the rules.

## Repeated finding numbers on different sides

A source exam may number both its left and right findings `1`. The loader keeps
their assessments and descriptors separate and emits `duplicate_finding_number`.
The graph numbers are opaque; read `source_finding_number` for the reported number.

```python
from embed_data_graph import Laterality, load_embed

report = load_embed(findings=[
    {"acc_anon": "DUP", "numfind": 1, "side": "L", "asses": "B", "massshape": "O"},
    {"acc_anon": "DUP", "numfind": 1, "side": "R", "asses": "S", "calcfind": "A"},
])
exam = report.graph.exam("DUP")
left, = exam.breast_sides[Laterality.LEFT].findings
right, = exam.breast_sides[Laterality.RIGHT].findings
assert left.key != right.key
assert left.source_finding_number == right.source_finding_number == "1"
assert left.interpretation.assessment.code == "B"
assert right.interpretation.assessment.code == "S"
assert report.graph.finding("DUP", "1") is None
```

Same-side rows still combine with ordinary conflict diagnostics. One populated
side plus missing/null rows keeps the existing grouping. For an already split
number, missing/invalid sides stay in their own UNKNOWN group, and null sides in
a bilateral group. Partial reloads retain the other sides and live objects.
Clinical references to just `(accession, numfind)` remain unresolved and emit
`ambiguous_finding_reference`, including those in wide MagView rows. Review the
source before attaching those procedures or pathology bundles to a split finding.
What each `ambiguous_finding_reference` issue carries, and how it joins the
tables, is in the [contract](contract.md#tabular-projections).

## Multiple tumors under one registry ID

Registry entries are keyed by patient and tumor record number, and several
tumors can share one registry group ID. The exam's source pointer reaches every
tumor in its patient/registry group, whether the pointer or the tumors are
loaded first.

```python
from embed_data_graph import load_embed

report = load_embed(
    magview=[{"empi_anon": "P", "acc_anon": "A", "cancer_outcome_registry_id": "R"}],
    registry=[
        {"empi_anon": "P", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": 1,
         "LATERALITY": 2, "HISTOLOGY_ICDO3": 8500, "BEHAVIOR_ICDO3": 3},
        {"empi_anon": "P", "cancer_outcome_registry_id": "R", "TUMOR_RECORD_NUMBER": 2,
         "LATERALITY": 1, "HISTOLOGY_ICDO3": 8500, "BEHAVIOR_ICDO3": 2},
    ],
)
assert len(report.graph.exam("A").registry_entries) == 2
assert report.graph.registry_entry("P", "1").icdo3 == "8500/3"
assert report.graph.registry_entry("P", "2").icdo3 == "8500/2"
assert len(report.graph.registry_group("P", "R")) == 2
assert len(report.graph.records("exam_registry")) == 2
```

For a file whose documented tumor key is `SEQUENCE_NUMBER`, explicitly bind
`columns={"registry": {"record_id": "SEQUENCE_NUMBER"}}`. Neither diagnosis dates
nor row positions become identities. A row without a tumor ID is an unkeyed
patient record; its group ID is kept in its payload, and no identity is
imputed for it.
