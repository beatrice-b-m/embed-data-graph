# Identity spaces: anonymized and original identifiers in one graph (Q7)

Design for maintainer decision Q7 (§6 of [README.md](README.md)): the library
handles both the anonymized identifier space and the original (PHI) identifier
space in one graph representation. It is read-only design work against `main`
at `0b2a84f`. Probes ran with `uv run --frozen python` on synthetic rows only.
It must fit the core loading-model redesign (§5b),
[core-model-redesign.md](core-model-redesign.md), whose §9 confirms the
assumptions listed in §6.1 here.

**Revision 2 (2026-11-24)** records maintainer answers:

- **O2:** unrequested PHI columns are left out.
- **O3/O4:** PHI column names follow a default pairing rule with declared
  exceptions and easy per-load overrides. EMBED tables come in `anon`, `phi`
  and `phi_anon` versions.
- **Q10:** the Python floor is 3.12.

The new material is §4.2 (naming, versions and the `AccessionNumber` trap),
§4.5, ID-1 (audit), ID-12 and the new tests.

## 1. Summary and recommendation

**Problem.** Every entity holds one identity space today. That space is
whatever the `columns=` bindings point at. Original-space loads, which
embed-roi-curation does for every run, lose all anonymized identifiers (probe
P2). Loading both spaces into one graph builds two disconnected copies of each
patient, exam and image (P3). A row whose bindings mix spaces gives an image
whose patient is anonymized but whose series UID is original, and the only
signal is an issue about the patient (P4). `source_path` changes space
depending on mount prefixes (P5). Curation therefore rebuilds identity beside
the graph for every export and review (`identity_table`, `EXPORT_IDENTITIES`,
`anon_paths`).

**Identity spaces are more than identifiers.** Two facts from the internal
catalog change the shape of the problem:

1. **Anonymized dates are patient-shifted.** The maintainer clarification
   says "the same patient-specific date shift is applied consistently to every
   anonymized date value". So dates belong to a space as well. Procedure
   identity is `(patient_id, performed_date, type, side)`, which makes it
   space-bound in two components (P7).
2. **A column name does not always fix the space.** During anonymization
   `acc_anon` is written into the DICOM `AccessionNumber` element, and every
   DICOM element in the image metadata comes from the anonymized files. An
   `anon` metadata table therefore has DICOM-named columns that hold
   anonymized values. In `phi` and `phi_anon` tables, PHI identifiers
   generally use the DICOM tag names (`PatientID`, `AccessionNumber`), but
   not always. Only suffixed or prefixed names such as `*_anon`,
   `orig_dicom_path` and `original_dicom_path` are unambiguous.
3. **PHI names follow a rule, with exceptions (maintainer).** Stripping
   `_anon` usually gives the PHI name (`empi_anon`→`empi`,
   `procdate_anon`→`procdate`, `age_at_study_anon`→`age_at_study`). There
   are exceptions such as MagView `acc_anon`→`accession`. The anonymized
   accession itself is `acc_anon` in some metadata versions and
   `AccessionNumber_anon` in others. Names vary between table instances, so
   overrides must be easy (§4.2).

**Recommendation: option (a), named identity spaces on every entity, with
one primary space per graph.** Space becomes a provenance dimension of the
§5b source-value store.

- Every value read from a space-bound column (identifier or date) is stored
  with `space=` in its provenance.
- Each entity exposes a typed, read-only view per space: `image.ids["orig"]`.
- The graph keeps per-space alias indexes, so every lookup takes `space=`.
- Entity keys, `image_id`, `source_path` and every default projection stay
  in the **primary** space. The primary space is fixed when the graph is
  created, and the default is `"anon"`.
- A crosswalk (option b) is available as a derived, explicitly requested
  table rather than as a second store.
- Dual graphs (option c) are rejected.

**It can ship additively, which the curation freeze requires.** Today's
bindings already are primary-space bindings, so `columns=` identity overrides,
`source_paths`, `source_path`, `source_image(uid)` and the constructors keep
their meaning. The secondary space is new state that nothing reads unless
asked. One behavior change is needed later, after the freeze lifts. A
DICOM-named identity column that is not bound through `columns=` takes its
space from the table version and the pairing rule. When those cannot settle
it, the column needs a declared space (ID-4).

**Naming (§4.2).** Each space-bound column is classified in this order:

1. per-load overrides;
2. a reusable `SpaceNaming` instance;
3. the declared exceptions table;
4. the default rule: strip `_anon`.

The same pairing tells the loader which columns to leave out when `orig` is
not requested (O2). A table's version (`anon`, `phi`, `phi_anon`) is declared
or detected from the paired columns. Detection never counts DICOM-named
columns as evidence. The version settles most DICOM-named columns:

- in `anon` tables they are anonymized;
- in `phi` tables they are original;
- in `phi_anon` tables they are original when their anonymized partner is
  present.

Any remaining case needs one override.

**Safeguards, sized to the stated risk.**

- Secondary spaces are excluded from tables, `to_dict` and issue context
  unless requested by name.
- `graph.contains_phi` is a flag, it shows in `repr`, and the `LoadReport`
  carries one INFO issue when a PHI space is loaded.
- `graph.without_space("orig")` and `graph.anonymized()` drop or replace a
  space in one call, and `graph.require_no_phi()` is a one-line guard for
  export scripts.
- The space names are `"anon"` and `"orig"`, and the PHI-bearing space is
  marked as such in the space registry.

No encryption, access control, audit log, hashing, free-text scrubbing or
date-shifting is proposed (§5.3).

## 2. Today's identity model, with probes

### 2.1 Entity keys

| Entity | Key (`__key_fields__`) | Where the value comes from | Space-bound components |
|---|---|---|---|
| `Patient` | `patient_id` | `empi_anon` (`columns.py:31`) | `patient_id` |
| `Exam` | `accession_number` | `acc_anon` | `accession_number`; `exam_date` (`studydate_anon`) is shifted |
| `Finding` | `(accession_number, finding_number)` | `acc_anon`, `numfind` | accession only; `numfind` is space-free |
| `Procedure` | `ProcedureIdentity(patient_id, performed_date, procedure_type, laterality)` | `empi_anon`, `procdate_anon`, `type`, `bside` | patient **and date** |
| `Pathology` | `identity`, by default `(patient_id, record_id)`; derived from procedure identity in the loader | as procedures, plus `pdate_anon` | patient and dates |
| `CancerRegistryEntry` | `(patient_id, registry_id, record_id)` | `empi_anon`, `cancer_outcome_registry_id`, `TUMOR_RECORD_NUMBER` | `patient_id`; `DATE_OF_DIAGNOSIS_ANON` is shifted |
| `MammogramImage` | `image_id` | explicit ID, else SOP UID, else the `<SOP>.dcm` filename of `source_path` (`imaging.py:131-152`) | SOP UID, paths, patient, accession, study and series UIDs (from the `cohortN/patient/study/series/SOP.dcm` layout) |
| `RegionOfInterest` | `(image_id, roi_key)` with `roi_key = str(position)` | image key plus collection position | image key only |

Histories and body measurements key on the patient and carry shifted dates
(`collection_date_anon`). Patient attributes use `studydate_anon` as their
`context_date`.

### 2.2 Source aliases

- `MammogramImage._alias_fields = {source_sop_instance_uid, source_paths,
  derived_from}`. For originals (`derived_from is None`), `_source_aliases`
  yields a unique `("sop", uid)` alias and non-unique `("path", p)` aliases
  (`images.py:279-292`). Derivatives have no aliases.
- `RegionOfInterest` yields `("roi_source", (source_path, position))`.
- The graph holds one alias dictionary per index name (`graph._aliases`), so
  there is one SOP namespace. `graph.source_image(uid)`,
  `graph.image_at_path(path)` and `graph.roi_at_source(path, pos)` look up
  that namespace (`graph.py:225-245`).
- `source_path` is `min(source_paths)` (`images.py:300-303`). The choice is
  lexicographic and undocumented as a policy.
- `derived_from` is an explicit reference to the original's `image_id`, so it
  sits in the primary space by construction.

### 2.3 `SourceRef` and `source_scope`

- `SourceRef(source_scope, source_table, source_key)` locates one physical row
  and is "evidence, never a clinical identity" (`source.py:186-260`).
  `source_key` comes from the caller's `source_keys=` selector, so it can be
  any column, including a PHI column (P9).
- `source_scope` is a free-text materialization label on the graph and the
  `LoadReport` ("in-memory" by default). `partition` and `select` copy it.
  Nothing records which identity space a scope used.

### 2.4 How people load in original space today

Curation overrides the identity bindings (`run-curation.ipynb`,
`ORIGINAL_IDENTITY_COLUMNS`; `src/embed_roi_curation/identity.py`,
`IdentitySpace.columns`):

```python
{"images": {"source_path": "orig_dicom_path", "source_sop_instance_uid": "SOPInstanceUID",
            "patient_id": "PatientID", "accession": "AccessionNumber"},
 "rois":   {"source_path": "orig_dicom_path"}}
```

Curation's `IdentitySpace` docstring states the policy directly: "A run uses
exactly one space. Nothing here maps values between spaces." Its exports
rebuild identity from the source rows (`identity_table(rows, columns)` keyed by
`SOPInstanceUID`, `EXPORT_IDENTITIES[...]`). Its DICOM review rebuilds
`anon_paths = dict(zip(subset.SOPInstanceUID, subset.anon_dicom_path))`. The
`rois.source_path` override exists only to work around bug I-7, which is
Phase 0 step 15.

### 2.5 Probes

The script is at
`/private/tmp/claude-501/-Users-beatrice-data-projects-embed-embed-data-graph/fce42cbd-df91-492b-b223-6cf3b9b98a5a/scratchpad/probe_id.py`.
Every probe uses one synthetic PHI-table-shaped row that carries both spaces:
`orig_dicom_path=cohort1/MRN7/1.2.840.1/1.2.840.2/1.2.840.3.dcm`,
`anon_dicom_path=cohort1/EP1/9.9.1/9.9.2/9.9.3.dcm`, `SOPInstanceUID`,
`PatientID=MRN7`, `AccessionNumber=ACC7`, `empi_anon=EP1`, `acc_anon=EA1`,
`SeriesInstanceUID[_anon]` and one ROI.

| # | What | Result | Consequence |
|---|---|---|---|
| P1 | Default load | `image_id=9.9.3`, patient `EP1`, exam `EA1`, series `9.9.2`; `metadata={}`; `MRN7` is nowhere in `to_dict` | The original space is dropped silently (with every other unbound column, §0). |
| P2 | Original-space load through `columns=` | `image_id=1.2.840.3`, patient `MRN7`, exam `ACC7`; `EP1`, `EA1`, `9.9.3` and `9.9.2` are absent from `to_dict`; **no issues** | The anonymized space is lost. Nothing on the graph says it holds PHI. |
| P3 | Anonymized load, then an original load `into=` the same graph (`merge`) | images `['9.9.3', '1.2.840.3']`, exams `['EA1', 'ACC7']`, patients `['EP1', 'MRN7']`, 2 ROIs | Two disconnected copies of one patient, exam and image. |
| P4 | Only `source_path` remapped to `orig_dicom_path` | image `1.2.840.3` with patient `EP1`, accession `EA1`, series `1.2.840.2` (path-derived); one `source_patient_path_mismatch` ERROR | A mixed-space image. The series UID mix is not reported at all. |
| P5 | Anonymized image, original path added to `source_paths` | `source_path` stays anonymized for the `cohort1/...` pair, but becomes the **original** path when the mounts are `/z/anon/...` and `/a/phi/...`. `image_at_path(orig)` finds it; `source_image("1.2.840.3")` is `None` | Which path consumers read depends on string ordering. The original SOP cannot be looked up. |
| P6 | Anonymized exam table, then an original-space image table | exam `EA1` has no images; a second exam `ACC7` appears | One-space-per-table loads cannot be joined. |
| P7 | Same biopsy, anonymized row (`EP1`, `2019-01-10`) and original row (`MRN7`, `2019-03-02`) | two procedures | Procedure identity is space-bound through the date as well as the patient. |
| P8 | `table("images")` and `pickle` after P2 | `patient_id=MRN7`, `accession_number=ACC7`; the pickle contains `MRN7`; `source_scope="in-memory"` | PHI flows to every output, with no marker. |
| P9 | `source_keys={"findings": "AccessionNumber"}` | `finding.source.source_key = 'ACC7'` | A PHI value can enter `SourceRef` and its `to_dict` through a diagnostic channel. |

## 3. Options compared

- **(a) Named spaces on every entity.** Each entity stores identifiers per
  space, as views over the §5b store, with one primary space per graph. The
  graph indexes every loaded space.
- **(b) Crosswalk object.** Entities carry only the primary space. A
  `graph.crosswalk: IdentityCrosswalk` maps `(kind, space, key)` to and from
  the primary key, and holds per-space non-key facts such as paths and
  series UIDs.
- **(c) Dual graphs.** An anonymized `DatasetGraph` and an original
  `DatasetGraph`, joined by a mapping object
  (`GraphPair(anon, orig, mapping)`).

| Concern | (a) Spaces on entities | (b) Crosswalk object | (c) Dual graphs |
|---|---|---|---|
| Primary lookups | Unchanged | Unchanged | Per graph |
| Lookup in the other space (`graph.exam(acc, space="orig")`) | Per-space alias index; O(1) | `crosswalk.resolve` then a primary lookup; O(1) | `pair.mapping` then a lookup in the other graph |
| Derived keys (finding, ROI, procedure) | Finding and ROI derive from the parent's space view. Procedure and pathology store their own space identity. | The crosswalk must hold derived keys or recompute them from parents | Each graph has its own; the mapping must cover every kind |
| Non-key space facts (paths, study and series UIDs, shifted dates) | On the entity, as space-tagged store values | Crosswalk becomes a second per-entity store | Live in the matching graph, duplicated with all non-identity facts |
| `rekey` | Rekeys the primary space as today. `set_space_ids` changes a secondary space with the same collision rules. | Every rekey must also update the crosswalk | Rekey in one graph and update the mapping |
| Switching primary space | `with_primary_space("orig")` rebuilds keys from views | Swap crosswalk direction and rekey every entity | Pick the other graph |
| `partition` and `select` | Copies keep their spaces; no extra work | The crosswalk must be sliced alongside | Paired partitions; mapping sliced |
| Tables carrying both spaces | One pass writes both spaces | One pass writes entity and crosswalk | Each row writes two graphs, with reconcile run twice |
| Tables carrying one space, joined later | Resolved through any learned crosswalk pair; otherwise unresolved with a code | The same, through the crosswalk | Natural (each graph loads its own) but the join needs mapping rows |
| Tables, `to_dict`, pickle | A `spaces=` filter at one choke point | Separate export; entity outputs never contain it | Separate objects; easy to export the wrong one |
| Fits §5b "every column preserved with provenance" | **Yes:** space is one more provenance field | Partly: identifier columns are split out of the store into a side object | No: two stores per object, one of them mostly duplicated |
| Accidental PHI in an anonymized export | Prevented by default filters and the flag | Prevented structurally unless the crosswalk is exported | Prevented if the right graph is exported; mistakes are easy |
| Drop a space before export | `without_space("orig")` | Discard the crosswalk | Discard a graph |
| Curation's need (one graph, both paths per image) | Direct | Direct through the crosswalk | Two graphs to keep in step through edits and ROI transfers |
| Additive under the curation freeze | **Yes** | Yes | No; curation's single-graph code changes |
| Effort | M–L | M | L, with ongoing sync cost |

**Why (a).** The §5b model already puts every source value on its object with
provenance. With space as a provenance field, (a) needs no second store and no
second graph. (b)'s main advantage, that PHI sits in one place, is kept by
making the crosswalk a derived view (`graph.identity_table`) and making
`without_space` one call. (b) would also need to carry non-key facts such as
paths, series UIDs and shifted dates, so it would grow into a second entity
store. (c) duplicates every non-identity fact. It also requires every edit,
ROI transfer and partition to be mirrored, which is the side-stepping the
maintainer wants to stop.

## 4. Recommended design

Sketches target Python 3.12, the decided floor (Q10, CORE2-11). They use
`X | None`, built-in generics and `typing.Literal`.

### 4.1 Spaces

```python
# core/identity.py (new; root-exported: IdentitySpace, SpaceIds, SpaceNaming, TableVersion)
type SpaceName = str  # registered names; the built-ins are "anon" and "orig"
type TableVersion = Literal["anon", "phi", "phi_anon"]

@dataclass(frozen=True)
class IdentitySpace:
    """One identifier namespace that EMBED values can be expressed in.

    Attributes
    ----------
    name : str
        Short registry name used in every ``space=`` argument and as the
        column prefix of secondary-space projections.
    phi : bool
        True when values in this space are protected health information.
        It drives ``graph.contains_phi``, the default projection filter and
        ``anonymized()``. It is a label, not an access control.
    date_shifted : bool
        True when dates in this space are patient-shifted (EMBED anonymized
        dates). It is documentary: the library never shifts dates.
    """
    name: str
    phi: bool
    date_shifted: bool

ANON = IdentitySpace("anon", phi=False, date_shifted=True)
ORIG = IdentitySpace("orig", phi=True, date_shifted=False)
SPACES: Mapping[str, IdentitySpace]  # read-only {"anon": ANON, "orig": ORIG}
```

The space set is closed at two in 0.4 (open question O1). A closed set lets
`phi` drive safeguards without the caller labelling anything. The table
versions map onto it: `anon` tables carry the `anon` space, `phi` tables the
`orig` space, and `phi_anon` tables both.

### 4.2 Classifying space-bound columns

The core redesign's column map (`ColumnRule`, core §5.2) gives every **known
anonymized** column its level, `space="anon"` and its role (`patient_id`,
`accession`, `path`, `exam_date`, `performed_date`, `age`, ...). It replaces
revision 1's `IDENTITY_COLUMNS`. The column map does not list PHI names
column by column. Instead, a PHI column is classified by **pairing** it with
the anonymized column it mirrors, and it inherits that column's level and
role. This is the maintainer's model, and it means one rule per anonymized
column covers all three table versions.

#### 4.2.1 The pairing rule and its exceptions

The default rule applies to every column whose name ends in `_anon`,
matched case-insensitively. The PHI partner is the name with the suffix
removed and the rest of the name unchanged:

- `empi_anon`→`empi`;
- `studydate_anon`→`studydate`;
- `procdate_anon`→`procdate`;
- `age_at_study_anon`→`age_at_study`;
- `DATE_OF_DIAGNOSIS_ANON`→`DATE_OF_DIAGNOSIS`;
- `SeriesInstanceUID_anon`→`SeriesInstanceUID`;
- `AccessionNumber_anon`→`AccessionNumber`.

It covers ID, date and age columns alike: every `*_anon` column is
space-bound, whatever its role.

**Declared exceptions** cover anonymized names where stripping the suffix
gives the wrong PHI name, or where the suffix rule does not apply at all
(`anon_dicom_path`). Each exception is scoped to a **table family**:
`magview`, the clinical tables, `images` (V1c metadata), and later
`mr_images`. It lists **candidate** PHI names in order of preference.

```python
# sources/embed/space_naming.py (private data; read-only view exported)
PHI_EXCEPTIONS: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    # family -> anonymized column -> PHI candidates, first match wins
    "magview": {
        "acc_anon": ("accession",),                       # maintainer
    },
    "images": {
        "anon_dicom_path": ("orig_dicom_path", "original_dicom_path"),
        "acc_anon": ("AccessionNumber",),                 # some metadata versions
        "empi_anon": ("PatientID", "empi"),               # "generally DICOM tag names"
    },
    "mr_images": {
        "anon_dicom_path": ("original_dicom_path", "orig_dicom_path"),
        "acc_anon": ("AccessionNumber",),
        "empi_anon": ("PatientID", "empi"),
    },
}
```

These entries are the maintainer's stated cases plus curation's working
names. The ID-1 audit confirms or extends them on the server before ID-12
lands (§7, ID-1).

**Resolving a pair in one table:**

1. Take the candidates: the override if there is one (§4.2.2), else the
   family's exception, else the stripped name.
2. **Exactly one candidate present:** it is the PHI partner, with
   `space="orig"`, the anonymized column's level and role, and a slot note
   recording which rule matched (`"pair: rule"`, `"pair: exception magview"`
   or `"pair: override"`).
3. **No candidate present:** the anonymized column is unpaired in this table.
   That is normal for `anon` tables.
4. **Several candidates present:** none is used as identity. They are stored
   space-tagged `orig` if the `orig` space was requested and are otherwise
   left out (O2). One WARNING `ambiguous_phi_pair` names the anonymized
   column and the candidates, and asks for an override.

**`phi` tables have no anonymized columns to pair from.** For them the loader
uses the **reverse map**: every PHI name that some known anonymized column of
that family pairs to under the active rules. `empi`, `procdate` and
`accession` are therefore recognized in a MagView `phi` table, and
`orig_dicom_path`, `PatientID` and `AccessionNumber` in a metadata `phi`
table. The reverse map is computed from the column map, the exceptions and
any overrides. It is not a second hand-written list.

A stripped name can collide with a different, real space-free column: some
`X_anon` whose stripped `X` is a column with another meaning. That needs an
exception mapping `X_anon` to `()` (no PHI partner). ID-1 lists these
collisions.

#### 4.2.2 Overrides: per load and reusable

The maintainer asked for easy "instance-level overrides", because names vary
between the tables people actually load. There are two layers, and both are
plain mappings.

```python
@dataclass(frozen=True)
class SpaceNaming:
    """PHI pairing rules for one family of table instances.

    Reusable: build one per project or data snapshot and pass it to every
    ``load_embed`` call. Immutable; ``with_pairs`` returns a new instance.

    Attributes
    ----------
    pairs : Mapping[str, Mapping[str, str | None]]
        ``{table: {anonymized column: PHI column, or None for "no PHI partner"}}``.
        Beats the exceptions table and the default rule.
    column_spaces : Mapping[str, Mapping[str, SpaceName | None]]
        ``{table: {column: space}}`` for a column that pairs with nothing,
        such as a DICOM-named UID with no anonymized partner. None marks the
        column space-free.
    versions : Mapping[str, TableVersion]
        ``{table: version}`` declarations (§4.2.3).
    """
    pairs: Mapping[str, Mapping[str, str | None]] = MappingProxyType({})
    column_spaces: Mapping[str, Mapping[str, SpaceName | None]] = MappingProxyType({})
    versions: Mapping[str, TableVersion] = MappingProxyType({})

    def with_pairs(self, table: str, **pairs: str | None) -> "SpaceNaming": ...
    def with_spaces(self, table: str, **spaces: SpaceName | None) -> "SpaceNaming": ...
    def with_version(self, table: str, version: TableVersion) -> "SpaceNaming": ...

DEFAULT_NAMING = SpaceNaming()
```

On a single load, the same three mappings can be passed directly. They are
merged over `naming=`, and the per-load value wins per key:

```python
load_embed(magview=mv, images=meta,
           spaces=("anon", "orig"),
           naming=PROJECT_NAMING,                       # optional, reusable
           phi_pairs={"magview": {"acc_anon": "ACCESSION_NUM"}},
           column_spaces={"images": {"StudyInstanceUID": "orig"}},
           table_versions={"images": "phi_anon"})
```

`SourceTable` (core §10.3) gains the same three fields for one table:
`version`, `phi_pairs` and `column_spaces`. Its `header_space=` remains as
shorthand for "every DICOM-named identity column of this table not settled
by pairing is in this space". Precedence, highest first:

1. `columns=` qualified binding (`"orig.accession": "X"`), which names the
   field's PHI column for this load;
2. per-load `column_spaces` and `phi_pairs`;
3. `naming=`;
4. `header_space=` (DICOM-named columns only);
5. the exceptions table;
6. the default rule.

Every override that names a column absent from the table raises
`ValueError`, so a misspelled override is caught at load and never silently
ignored. An override that duplicates the default rule is accepted.

#### 4.2.3 Table versions: declared or detected

The version a table is loaded as is reported once per table as INFO
`table_version`, with `context={"table", "version", "how": "declared" |
"detected", "evidence": [column names]}`.

**Detection**, when nothing is declared, runs over **unambiguous** evidence
only:

- *anonymized evidence:* `*_anon` columns and `anon_dicom_path`;
- *original evidence:* PHI partners found by pairing or the reverse map that
  are **not** DICOM tag names, such as `orig_dicom_path`, `empi`, `procdate`
  and `accession`.

| Evidence | Detected version |
|---|---|
| Anonymized only | `anon` |
| Original only | `phi` |
| Both | `phi_anon` |
| Neither (for example a table whose only identifiers are DICOM-named) | **undetermined**. DICOM-named identity columns are not used, and WARNING `undetermined_table_version` asks for `table_versions=` |

A declared version that contradicts the evidence produces WARNING
`table_version_mismatch` with both versions. For example, `anon` might be
declared while `orig_dicom_path` is present. The declared version wins
(explicit beats inferred, as an explicit SOP UID beats the path today), but
the contradicting columns are still classified by their names. A column
named `orig_dicom_path` is therefore never stored as anonymized.

**What a version decides:**

| Version | Spaces present | Effect when `orig` is not requested | Effect when `orig` is requested |
|---|---|---|---|
| `anon` | `anon` | Normal load | Normal load; `orig` simply absent |
| `phi_anon` | both | Paired PHI columns are left out (O2), with INFO `phi_columns_not_loaded` (names only). Unclassified columns stay, with INFO `unclassified_columns_in_phi_table` listing their names, so the caller can add overrides. | Both spaces loaded; the row teaches the crosswalk |
| `phi` | `orig` | **`ValueError`**: a PHI-only table cannot contribute anything without its identity space, and silently loading its unclassified columns would be the riskiest outcome | `orig` loaded; primary keys resolved through learned pairs (§4.5 step 3) |

#### 4.2.4 DICOM tag names: the `AccessionNumber` trap

`PatientID`, `AccessionNumber`, `SOPInstanceUID`, `StudyInstanceUID` and
`SeriesInstanceUID` (`TableSpec.header_space_columns`, core §5.2) can name
either space. Their space is settled by the first applicable rule:

1. **An explicit override** (`column_spaces`, `header_space=`, or a
   `columns=` binding) wins.
2. **The pairing rule.** If the column is the PHI partner of an anonymized
   column present in the same row set, it is `orig`. This covers the
   maintainer's metadata cases: `AccessionNumber` beside
   `AccessionNumber_anon` (rule), `AccessionNumber` beside `acc_anon`
   (`images` exception), `PatientID` beside `empi_anon` (exception), and
   `SeriesInstanceUID` beside `SeriesInstanceUID_anon` (rule).
3. **The table version:**
   - in an `anon` table it is `anon`, because the DICOM elements come from
     the anonymized files;
   - in a `phi` table it is `orig`;
   - in a `phi_anon` table, a DICOM-named column with no anonymized partner
     is **unsettled**. The maintainer's two statements point opposite ways:
     PHI identifiers generally use tag names, but the DICOM elements are
     anonymized.
4. **Unsettled or undetermined:** the value is stored with `space=None` only
   if `orig` was requested, and is left out otherwise. It is not used as
   identity. One WARNING `undeclared_identity_space` per table names the
   columns and the override to use.

The SOP UID has no column in the anonymized metadata. In each space it comes
from that space's path filename (rule 1 of §4.2.5). A `SOPInstanceUID`
column settled to a space is checked against that space's path-derived UID
with today's `source_sop_path_mismatch`. ID-1 measures how often each
`SOPInstanceUID` column equals each path's filename, which tells us its
space empirically.

#### 4.2.5 Rules that hold whatever the naming

1. **A path's space is the column's space.** The SOP UID, and when the
   cohort layout matches, the patient, study and series UIDs parsed from the
   path, belong to that **same** space. This is core §9's `embed_path(space)`
   parser. P4 cannot recur, because a path-parsed value never fills another
   space.
2. **Dates and ages follow the classification.** A typed view
   (`exam.exam_date`, `exam.patient_age`) reads the primary space. A
   secondary value is reached through `exam.ids["orig"].dates["exam_date"]`,
   or through `source_values` filtered by space.
3. **Unclassified columns** go into the store with `space=None`. The library
   does not try to detect PHI in them (§5.3). In `phi`/`phi_anon` tables
   their names are listed once (§4.2.3).
4. **`columns=` keeps its meaning.** A plain identity binding names the
   primary space's column. With `primary_space="orig"` and no explicit
   binding, the loader reads the PHI partner of the default anonymized
   binding. So a `phi_anon` MagView loads in original space without a
   column map. Curation's explicit `ORIGINAL_IDENTITY_COLUMNS` remains
   valid.

#### 4.2.6 Worked examples

| Table (version) | Columns (identity subset) | Classification |
|---|---|---|
| MagView `phi_anon` | `empi_anon`, `empi`, `acc_anon`, `accession`, `studydate_anon`, `studydate`, `age_at_study_anon`, `age_at_study` | Rule pairs `empi`, `studydate`, `age_at_study`; the exception pairs `accession`. Detected `phi_anon`. |
| MagView `phi` | `empi`, `accession`, `procdate` | Reverse map → all `orig`. Detected `phi`; needs `"orig"` in `spaces`. |
| Metadata `phi_anon`, version A | `anon_dicom_path`, `orig_dicom_path`, `empi_anon`, `PatientID`, `acc_anon`, `AccessionNumber`, `SeriesInstanceUID_anon`, `SeriesInstanceUID`, `StudyInstanceUID` | Paths by exception; `PatientID` and `AccessionNumber` by exception (§4.2.4 rule 2); `SeriesInstanceUID` by rule; `StudyInstanceUID` unsettled (WARNING; one `column_spaces` entry fixes it) |
| Metadata `phi_anon`, version B | as A but `AccessionNumber_anon` instead of `acc_anon` | `AccessionNumber` paired by rule. The accession role reaches `AccessionNumber_anon` because the column map lists both anonymized names with role `accession` |
| Metadata `anon` (V1c today) | `anon_dicom_path`, `empi_anon`, `acc_anon`, DICOM columns | All `anon`; DICOM-named columns `anon` by version |
| Curation header dump | `PatientID`, `AccessionNumber`, `SOPInstanceUID` only | Undetermined → WARNING. `table_versions={"headers": "anon"}` says they came from anonymized files |

### 4.3 Per-entity space views

```python
@dataclass(frozen=True)
class SpaceIds:
    """Identifiers and space-bound dates and ages of one entity in one space.

    Read-only view over the entity's source-value store entries whose
    provenance names this space. Fields the entity's level does not have are
    None. ``None`` means not loaded in this space; it never means absent from
    the source. Values are as reconciled at load: a conflict leaves None and
    an issue (§4.6).
    """
    space: str
    patient_id: str | None = None
    accession: str | None = None
    sop_instance_uid: str | None = None
    paths: frozenset[str] = frozenset()
    study_instance_uid: str | None = None
    series_instance_uid: str | None = None
    dates: Mapping[str, str] = MappingProxyType({})  # role -> ISO day as reported
    ages: Mapping[str, int | None] = MappingProxyType({})  # role -> age; anon ages may be top-coded

    @property
    def path(self) -> str | None:
        """The single path when exactly one is held, else the lexicographically
        first. Deterministic within a space; never mixes spaces."""
```

On every `MutableEntity`:

```python
@property
def ids(self) -> Mapping[str, SpaceIds]:
    """Read-only ``{space: SpaceIds}`` for every space this entity has values in.

    The primary space is always present for a registered entity. Mutate
    through ``graph.set_space_ids``; the mapping itself is immutable.
    """

def key_in(self, space: str | None = None) -> Hashable | None:
    """This entity's registry key expressed in ``space`` (None: primary).

    Finding and ROI keys derive from the parent's view:
    ``(exam.ids[space].accession, finding_number)`` and
    ``(image.key_in(space), roi_key)``. Procedure and pathology keys use their
    own stored space identity. Returns None when any component is unknown in
    that space.
    """
```

Image-specific members:

- `image.path(space=None) -> str | None` returns the path in one space.
- `image.source_path` remains `min(source_paths)`, where `source_paths` is the
  primary space's path set. **That is today's behavior for every load path
  that does not hand-mix aliases**, so it is unchanged under the freeze. The
  docstring states that it is primary-space only.
- `image.source_sop_instance_uid` is the primary SOP UID, unchanged.
- `image_id` stays the primary SOP UID or the explicit toolkit ID. Derivatives
  keep an explicit, space-free `image_id`, and `derived_from` names the
  primary `image_id`.

### 4.4 The graph

```python
class DatasetGraph:
    def __init__(self, source_scope: str | None = None, *,
                 primary_space: str = "anon") -> None: ...

    primary_space: str
    """Space of every key, typed view, default lookup and default projection.
    Fixed for the graph's lifetime; change it with ``with_primary_space``."""

    @property
    def spaces(self) -> frozenset[str]:
        """Spaces any entity holds values in, including the primary."""

    @property
    def contains_phi(self) -> bool:
        """True when any loaded space is marked ``phi``. Survives pickling,
        partition and select."""

    # Every existing lookup gains keyword-only ``space: str | None = None``.
    def patient(self, patient_id: str, *, space: str | None = None) -> Patient | None: ...
    def exam(self, accession: str, *, space: str | None = None) -> Exam | None: ...
    def finding(self, accession: str, finding_number: Any, *, space: str | None = None) -> Finding | None: ...
    def procedure(self, identity: ProcedureIdentity, *, space: str | None = None) -> Procedure | None: ...
    def image(self, image_id: str, *, space: str | None = None) -> MammogramImage | None: ...
    def source_image(self, sop_uid: str, *, space: str | None = None) -> MammogramImage | None: ...
    def image_at_path(self, path: str, *, space: str | None = None) -> MammogramImage | None: ...
    def roi(self, image_id: str, roi_key: Any, *, space: str | None = None) -> RegionOfInterest | None: ...

    def set_space_ids(self, entity: _EntityT, space: str, **ids: Any) -> _EntityT:
        """Set or clear (None) identifiers of ``entity`` in a non-primary space.

        Applies the same uniqueness checks as aliases today: a secondary SOP
        UID, patient ID or accession held by another entity of the same kind
        raises ValueError. Raises ValueError for the primary space; use
        ``rekey`` for that."""
```

Implementation note: `_aliases` becomes keyed by `(index, space)`. The
primary space's entries remain the registry keys and the existing `"sop"` and
`"path"` indexes. Secondary patient, exam and image identifiers get unique
indexes. Finding and ROI lookups in another space go through the parent's
index, so no per-child index is needed.

`rekey`, `update` and `remove` maintain secondary indexes through the same
`_index`/`_unindex` path that handles aliases today. A primary-space rekey does
not touch secondary views.

```python
def with_primary_space(self, space: str, *, missing: Literal["raise", "drop"] = "raise") -> "DatasetGraph":
    """Return a deep copy keyed in ``space``.

    Every entity's key is rebuilt from ``key_in(space)``; references follow
    (the ``_plan`` machinery that ``rekey`` uses). The old primary becomes a
    secondary space. ``missing="raise"`` raises ValueError naming counts by kind
    when any entity has no key in ``space``; ``"drop"`` omits those entities
    and records one WARNING ``dropped_without_space_identity`` per kind.
    The source graph is not modified."""

def without_space(self, space: str) -> "DatasetGraph":
    """Return a deep copy with every value of a non-primary ``space`` removed.

    It removes: space views and indexes; space-tagged entries in the source-value
    store; ``SourceRef`` keys read from that space's columns, which become
    ``None``; issue-context values tagged with that space, which become
    ``"<redacted:orig>"``; and unresolved records' values from that space. Raises
    ValueError for the primary space. ``contains_phi`` is recomputed."""

def anonymized(self) -> "DatasetGraph":
    """``with_primary_space("anon")`` then ``without_space`` for every PHI space.

    Raises ValueError (with counts by kind) when any entity lacks an anonymized
    identity; call ``with_primary_space("anon", missing="drop")`` first to opt
    into dropping them. Free text and unclassified columns are not inspected."""

def require_no_phi(self) -> None:
    """Raise ``PHIPresentError`` (a ValueError) when ``contains_phi``.

    For the last line of an export script. It checks the space labels only."""
```

### 4.5 Loading

`load_embed` gains keyword-only parameters. Their defaults reproduce today's
behavior. `SourceTable` (core §10.3) carries the per-table forms.

```python
def load_embed(..., *,
               spaces: Iterable[SpaceName] | None = None,
               naming: SpaceNaming | None = None,
               phi_pairs: Mapping[str, Mapping[str, str | None]] | None = None,
               column_spaces: Mapping[str, Mapping[str, SpaceName | None]] | None = None,
               table_versions: Mapping[str, TableVersion] | None = None,
               header_space: Mapping[str, SpaceName] | None = None,
               ...) -> LoadReport:
    """...
    spaces : iterable of str or None, optional
        Identity spaces to read from these tables. None reads the graph's
        primary space only, which matches 0.3 behavior. Columns classified
        to a space that is not requested are not stored (O2, decided); one
        INFO ``phi_columns_not_loaded`` names them. A ``phi`` table requires
        "orig" here (ValueError otherwise). Requesting a ``phi`` space adds
        one INFO ``phi_space_loaded`` issue.
    naming : SpaceNaming or None, optional
        Reusable pairing overrides, versions and column spaces (§4.2.2).
        None uses ``DEFAULT_NAMING``: the exceptions table and the strip-
        ``_anon`` rule.
    phi_pairs : mapping, optional
        ``{table: {anonymized column: PHI column or None}}`` for this load;
        merged over ``naming.pairs``. A named column missing from the table
        raises ValueError.
    column_spaces : mapping, optional
        ``{table: {column: space or None}}`` for columns that pair with
        nothing; merged over ``naming.column_spaces``.
    table_versions : mapping, optional
        ``{table: "anon" | "phi" | "phi_anon"}``. Undeclared tables are
        detected from unambiguous columns (§4.2.3); INFO ``table_version``
        reports the outcome either way.
    header_space : mapping of table name to space, optional
        Shorthand for the space of every DICOM-named identity column
        (``PatientID``, ``AccessionNumber``, ``SOPInstanceUID``,
        ``StudyInstanceUID``, ``SeriesInstanceUID``) the pairing rule does not
        settle (§4.2.4).
    ...
    A new graph takes ``primary_space`` from ``into`` when given, else the
    first name in ``spaces``, else "anon".
    """
```

**Unrequested PHI columns are not stored (O2, decided).** Under §5b they
would be preserved as raw values. Tagged `space="orig"`, they would stay out
of projection and `to_dict`, but they would still sit inside the pickle of a
graph the caller believes is anonymized. So the loader does not store values
from PHI columns, whether they are found by name, pairing, the reverse map or
an override, unless `orig` is requested. One INFO `phi_columns_not_loaded`
issue names the columns, with no values. This is the only exception to the
core design's G1, as core §9 records. `spaces=("anon", "orig")` loads them in
full.

**`columns=` stays.** An identity binding in `columns=` means "this column
supplies the field in the primary space". Curation's
`ORIGINAL_IDENTITY_COLUMNS` with `DatasetGraph(primary_space="orig")` is
therefore correct as written. Secondary-space columns come from pairing
(§4.2), and one can be pinned through a qualified binding:
`columns={"images": {"orig.source_path": "orig_dicom_path"}}`. Space-qualified
semantic names are the only new syntax in `columns=`.

**Space resolution per row**, run before today's grain adapters:

1. Classify the table's columns (§4.2) once per table, then read every
   requested space's identity columns for each row.
2. **Both spaces present:** key in the primary space and attach the secondary
   view. The row also teaches the crosswalk pair for each level it carries
   (patient, exam, image).
3. **Only a secondary space present:** resolve the primary key through the
   secondary indexes (`exam(acc, space="orig")`, and so on) using pairs
   learned from earlier tables in this call or earlier calls. Within one
   `load_embed` call, tables that carry both spaces are processed first.
4. **Not resolvable:** the row becomes an unresolved record with code
   `missing_primary_identity` (WARNING) and `context={"space", "grain"}`. A
   later load that supplies the pair and reloads the table resolves it.
   Nothing is keyed in a secondary space.
5. **Procedures and pathology:** the patient resolves through the crosswalk,
   but the date does not, because the library never applies or infers the
   date shift. A `phi_anon` table carries both dates (maintainer, O4), so its
   procedures key in the primary space and carry the secondary identity. An
   original-only row from a `phi` table resolves only when the procedure is
   already in the graph with that secondary identity (learned from a
   `phi_anon` load). Otherwise it is case 4. With `primary_space="orig"`,
   the same holds in mirror image for `anon` tables.

Today's reconcile semantics apply to every space (§4.6).

### 4.6 Conflicts

| Situation | Result |
|---|---|
| Two rows give one primary entity different secondary IDs | Secondary ID left unknown (None, not indexed); `conflicting_space_identity` WARNING with `context={"space", "kind", "key"}` and no values |
| One secondary ID claimed by two primary entities | Neither keeps it; `ambiguous_space_identity` WARNING. This mirrors `acc_anon` "belongs to exactly one patient". |
| A path's parsed SOP UID differs from that space's explicit UID | Today's `source_sop_path_mismatch`, now per space |
| Explicit patient differs from the path-parsed patient **in the same space** | Today's `source_patient_path_mismatch`. It can no longer fire across spaces. |
| `mode="merge"` against existing secondary IDs | The same rule as primary scalars: a conflict becomes unknown, with an issue |

Issue contexts that need to quote values, such as the path mismatch issues,
tag each value with its space. The redaction rule in §5.1 then applies.

### 4.7 Projection, serialization and pickle

- **Tables.** Every `records`/`table`/`tables` call takes keyword-only
  `spaces: Iterable[str] | None = None`. None means the primary space
  only, with today's column names (`patient_id`, `accession_number`,
  `image_id`, `source_sop_instance_uid`, `series_instance_uid`, ...). Each
  extra space appends prefixed columns (`orig_patient_id`,
  `orig_accession_number`, `orig_sop_instance_uid`, `orig_path`,
  `orig_series_instance_uid`, `orig_exam_date`, ...) after the existing
  columns, so the column-order guarantee of the existing part holds.
- **Crosswalk.** `graph.identity_table(kind, spaces=("anon", "orig")) ->
  DataFrame` returns one row per entity of `kind`, one column group per
  space, plus `space_complete` booleans. This is option (b) as a derived
  view. It replaces curation's `identity_table`. It requires `spaces=`, so a
  PHI crosswalk is never produced by default.
- **`to_dict`.** `entity.to_dict(*, spaces=None)` and
  `graph.to_dict(*, spaces=None)` follow the same rule. Secondary spaces
  appear under `"ids": {"orig": {...}}` only when requested. `SourceRef`
  serialization gains `"space"` (None when the key column is unclassified).
- **Issues and `unresolved`.** Projected issue contexts redact values tagged
  with a non-requested space. `issues` rows keep `entity_key` in the primary
  space.
- **Pickle and deepcopy.** These are full-fidelity caches: every loaded space
  is kept, with `primary_space` and the space registry state. A pickle is a
  same-version cache, not an export (§4 of the README). The docs say "pickle
  `graph.anonymized()` when the cache leaves the PHI environment". No warning
  is raised on pickling (§5.3).
- **`partition`, `select`, `partition_by_validation`.** The copies keep
  `primary_space`, every space view and `contains_phi`. A partition key
  callable can use `entity.ids`. The space a partition keeps is a test case
  (§7.2).
- **`repr(graph)`** gains `primary_space='orig', spaces={'anon','orig'},
  contains_phi=True`.

### 4.8 Validation

`validate` gains two checks: `space_incomplete` (INFO) for an entity with a
key in some but not all loaded spaces, and `phi_primary` (INFO) for a graph
whose primary space is PHI. Both are informational. A PHI graph is valid.

## 5. Safeguards

### 5.1 What is proposed

| Safeguard | Mechanism | Prevents |
|---|---|---|
| Default projection is primary-only | `spaces=None` on tables, `to_dict`, `identity_table` requires names | An anonymized-primary graph that also holds original IDs leaking them into a CSV or JSON export |
| PHI columns not requested are not stored | §4.5, with one INFO issue listing names only | A default load of the PHI table quietly carrying PHI in an "anonymized" graph's pickle |
| DICOM tag names are settled by pairing, then version, then an override | §4.2.4; WARNING `undeclared_identity_space` otherwise | Anonymized header tables mislabelled as original, or the reverse (the `AccessionNumber` trap) |
| Pairing doubles as the PHI-column finder | §4.2.1 pairs and the reverse map decide which columns to leave out (O2) | PHI columns with non-DICOM names (`empi`, `accession`, `procdate`) slipping into an anonymized load of a `phi_anon` table |
| Table versions are reported, and a mismatch warns | INFO `table_version`, WARNING `table_version_mismatch` | Loading a `phi_anon` file believing it is `anon` without any signal |
| A `phi` table needs `"orig"` requested | `ValueError` | Loading a PHI-only table into an anonymized graph, where only its unclassified columns would survive |
| Unclassified columns in PHI tables are named | INFO `unclassified_columns_in_phi_table` (names only) | PHI under an unexpected name going unnoticed; the fix is one `phi_pairs` or `column_spaces` entry |
| Misspelled overrides raise | `ValueError` for an override naming an absent column | A typo silently disabling a pairing |
| Path-derived facts stay in the path's space | §4.2 rule 1 | Mixed-space images (P4) |
| `contains_phi` flag, `repr`, one INFO `phi_space_loaded` issue | Graph state, survives copies | Not knowing a graph holds PHI |
| `without_space`, `anonymized()` | One call, returns a copy | Hand-written column dropping that misses issue contexts or `SourceRef` keys |
| `require_no_phi()` | One line at the end of an export script | Exporting the wrong graph |
| Redacted issue contexts | Space-tagged context values | PHI in the `issues` table through diagnostics (P9-style) |
| Clear names | `"orig"` and `"anon"`; `orig_` column prefix; `phi=True` on the space | Ambiguity about which identifiers a column holds |

### 5.2 Where PHI can still appear, by design

- Primary-space outputs when the primary space is `orig`. The caller chose
  that, and `contains_phi`, `repr` and the INFO issue say so.
- Unclassified columns, free text (`comment`, `desc`, `SeriesDescription`,
  `StudyDescription`, report text) and DICOM-header columns not in the
  registry. The library does not scan content. In `phi`/`phi_anon` tables
  the unclassified column names are listed in an INFO issue, and that is the
  extent of it.
- A PHI column whose name neither pairs nor matches the reverse map, in a
  table whose version was mis-declared as `anon`. The version mismatch
  warning fires only when some other column is unambiguous evidence.
- Pickles of a graph that holds an `orig` space.

### 5.3 What is deliberately not done

The maintainer's calibration: PHI exists only on approved servers, and using
the library is equivalent to approved direct pandas work. So the library
guards against **accidents in anonymized outputs**, not against approved
users.

- **No access control, encryption or audit logging.** The environment
  already provides them, and pandas has none.
- **No hashing or pseudonymizing of original IDs.** That would change EMBED's
  values and make round trips to PHI systems impossible.
- **No automatic date shifting, and no inference of the shift.** That is
  anonymization pipeline logic, so it is out of scope (§0), and a wrong
  inference would silently mis-join.
- **No free-text or unclassified-column PHI detection.** It is heuristic, it
  would be noisy, and it would give a false sense of completeness.
- **No Python `warnings` on every load, projection or pickle.** Approved PHI
  pipelines would drown in them. The INFO issue and the flag are enough.
- **No refusal to load PHI, and no separate "PHI graph" type.** The same
  representation must serve both pipelines (Q7).
- **No environment checks** (hostnames, mounts).

## 6. Interaction with the core redesign and with curation

### 6.1 Assumptions about §5b

[core-model-redesign.md](core-model-redesign.md) §9 confirms all six
assumptions below and agrees with point (ii) (O2, now decided). Revision 2
changes three things on the core side:

- **`ColumnRule` lists anonymized columns only, for identity.** PHI partners
  are classified by pairing (§4.2.1). They are not separate rules, which
  keeps the map from doubling.
- **`SourceTable` gains three fields:** `version: TableVersion | None`,
  `phi_pairs` and `column_spaces`. `header_space` stays, as shorthand.
- **Classification needs the table's whole column set.** It runs once per
  table, before identity resolution and level routing (core §9 "Ordering").
  Detection and pairing need to see every column of the table.

The original assumptions:

1. Each entity has one source-value store. Entries carry provenance
   `(table, release, column, space)`. This design needs only the `space`
   field to exist and to be settable by the column classifier.
2. The per-table column→level map (§5b item 2) is the same mechanism as
   revision 1's `IDENTITY_COLUMNS`. Identity classification is **one map
   with a `space` field** (`ColumnRule.space` and `role`), plus the pairing
   rules of §4.2.
3. Typed attributes are parsed views (§5b item 1). `SpaceIds` is a parsed view
   over space-tagged entries, and typed date views read the primary space.
   The parser registry (§5b item 3) parses every space's dates with D2.
4. Raw-column projection (§5b item 4) applies the same `spaces=` filter. A raw
   `orig_dicom_path` column in an anonymized-primary table appears only with
   `spaces=` including `"orig"`.
5. Reconcile across rows (§5b item 2) is per `(column, space)`.
6. `header_space=`, `version`, `phi_pairs` and `column_spaces` are per-table
   load options, like `release` (`SourceTable`, core §10.3).

**Coordination points for the review lead:**

- (i) The store's provenance must include `space`, and the column map must
  carry it.
- (ii) The unrequested-PHI-column exception to "preserve every column" (O2):
  agreed in core §9 and decided by the maintainer.
- (iii) The alignment parsed at load (Q-A3) is space-free, because it is
  computed from orientation and FOV columns, which are not identifiers.
- (iv) MR and ultrasound (Q9) have the same identity roles. The path roles
  for `original_dicom_path` are already listed.

### 6.2 Curation exports (I-6, I-7, I-9)

| Curation today | After |
|---|---|
| `IdentitySpace` and `ORIGINAL_IDENTITY_COLUMNS` (`columns=` remap) | Keep working unchanged under the freeze. After the freeze: `load_embed(images=phi_anon_table, into=DatasetGraph(primary_space="orig"), spaces=("orig", "anon"))`. The `phi_anon` version is detected from `orig_dicom_path` and `anon_dicom_path`. `PatientID` and `AccessionNumber` pair with `empi_anon` and `acc_anon` through the `images` exceptions, and the original SOP UID comes from the `orig_dicom_path` filename. No column map is needed. Curation keeps one project `SpaceNaming` for its table instances (for example MR's `original_dicom_path`). |
| `identity_table(rows, EXPORT_IDENTITIES[...])` | `graph.identity_table("image", spaces=("orig",))` or `("anon",)`, or the I-9 writer `embed_image_rows(images, identity="anon")`, which reads `image.ids[space]`. |
| `anon_paths = dict(zip(SOPInstanceUID, anon_dicom_path))` for dcmview | `image.path(space="anon")` |
| MR review mapping anonymized paths back to slices | `graph.image_at_path(p, space="anon")` |
| `rois.source_path` override (I-7 workaround) | Gone after Phase 0 step 15; ROIs follow their image's primary path. |
| `IDENTITY_SPACE_KEY` in image metadata | `graph.primary_space` |
| `ANONYMIZED.supplied_group_column = "acquisition_group_id"` | Not identity. It is a derived output, not EMBED data (§6 decision), so it stays in curation. |

Exports meant to leave the PHI environment end with
`graph.anonymized()` then `require_no_phi()`, or with an explicit
`spaces=("anon",)` on the writer.

## 7. Roadmap items

Phases follow §5 of the README. ◆ marks an observable change with a migration
row. Effort: S is under a day, M is one to three days, L is more than three
days.

| ID | Phase | ◆ | Effort | Item |
|---|---|---|---|---|
| ID-1 | P1 (with C0) | | M | Extend `reviews/audit/embed_coverage_audit.py` to validate the pairing rule, the exceptions and the version detection on the server (§7.3). Aggregate output only. It must land before the maintainer runs the audit, together with CORE2-0. |
| ID-2 | S | | S | Synthetic both-space fixtures (fake values in the PHI shape) and the §7.2 golden tests, marked `xfail` until ID-4/5/12. Add the curation-surface smoke test from interop §7.3 if it is not already there. |
| ID-3 | 2 (with §5b store) | | M | `core/identity.py` (`IdentitySpace`, `SPACES`, `SpaceIds`). Add the `space` provenance field to the source-value store, and `space`/`role` on `ColumnRule` for anonymized identity, date and age columns. Internal only. |
| ID-4 | 2 | ◆ | M | Loader space resolution (§4.5 steps 1–4) and `spaces=`. Path-derived facts stay in the path's space (fixes P4, the mixed-space series). Unrequested PHI columns are not stored (O2, decided). A `phi` table without `"orig"` raises. New issue codes go in the LOAD-6 registry. Depends on ID-12. |
| ID-5 | 2 | | M–L | Per-space alias indexes. `space=` on every lookup. `entity.ids`, `key_in`, `image.path(space=)` and `set_space_ids`. `DatasetGraph(primary_space=)`, `spaces` and `contains_phi`. Additive. |
| ID-6 | 2 | ◆ | M | Procedure, pathology and registry space identity (§4.5 step 5), including `missing_primary_identity` unresolved records. |
| ID-7 | 2 (after TAB-6) | ◆ | M | `spaces=` on `records`/`table`/`tables`/`to_dict`, `identity_table`, `SourceRef.space`, and issue-context redaction. The issue redaction is a ◆ silent change for anyone already passing PHI `source_keys`. |
| ID-8 | 2 | | M | `with_primary_space`, `without_space`, `anonymized`, `require_no_phi`, `repr`, and the `phi_space_loaded` INFO issue. `partition`/`select`/pickle and deepcopy keep spaces (the latter with UX-8b). |
| ID-9 | 2 | | S | `validate`: `space_incomplete` and `phi_primary` (INFO). |
| ID-10 | 2 | | S | Docs: an identity-spaces section in `docs/contract.md`, an `api.md` entry, a user-guide recipe ("load the PHI table, export anonymized"), and a runnable example in `examples/` with synthetic values. Docstrings are NumPy style, per AGENTS.md. |
| ID-12 | 2 (with ID-3, before ID-4) | ◆ | M | Space naming (§4.2): the strip-`_anon` rule, `PHI_EXCEPTIONS` by table family (seeded from ID-1 output), the reverse map, `SpaceNaming`, the `phi_pairs`/`column_spaces`/`table_versions`/`header_space` load options and their `SourceTable` fields, version detection, and the settling of DICOM tag names. Issues: `table_version`, `table_version_mismatch`, `undetermined_table_version`, `ambiguous_phi_pair`, `undeclared_identity_space`, `unclassified_columns_in_phi_table`. Read-only `PHI_EXCEPTIONS` view exported beside `COLUMN_MAP`. |
| ID-11 | 3 (after the curation freeze lifts) | ◆ | S | Curation migration: replace `ORIGINAL_IDENTITY_COLUMNS` with `primary_space="orig"` plus `spaces=`, and drop `identity_table`/`anon_paths`. Consider whether an identity binding in `columns=` that conflicts with a space-classified column (for example `patient_id: "acc_anon"`) should raise. |

The I-7 fix stays Phase 0 step 15. I-9's writer takes
`identity: str = "anon"` and reads `image.ids[identity]`.

### 7.1 CHANGELOG migration rows

| Kind | Old | New | Action | Item |
|---|---|---|---|---|
| behavior | An image row's path-parsed study and series UIDs fill those fields whatever the bindings' space | Path-parsed facts fill only the path's space | Bind the space's series column explicitly if it was relied on | ID-4 |
| behavior | `PatientID`/`AccessionNumber`/`SOPInstanceUID`/... used as identity whenever bound | Still used when bound through `columns=` (primary). When unbound, their space comes from pairing, then the table version; otherwise they are not identity (WARNING `undeclared_identity_space`). | Declare `table_versions=` or `column_spaces=`, or use `header_space=` | ID-12 |
| behavior | A `phi`-only table loaded with an `orig` remap (0.3) | Unchanged when bound through `columns=`. Without bindings, the table needs `spaces` including `"orig"` (ValueError otherwise). | Pass `spaces=("orig",)` and `primary_space="orig"`, or `spaces=("anon", "orig")` | ID-12 |
| behavior | Unbound PHI columns (`orig_dicom_path`, ...) silently ignored (0.3), or preserved raw (§5b) | Not stored unless `spaces` includes `"orig"`; INFO `phi_columns_not_loaded` | Pass `spaces=("anon", "orig")` | ID-4 |
| identity | An original-only procedure or pathology row creates a procedure keyed in original space next to the anonymized one (P7) | Resolved to the primary procedure when the row is from a `phi_anon` table, or when a `phi_anon` load already taught that procedure's secondary identity; otherwise an unresolved `missing_primary_identity` | Load the `phi_anon` version, or use `primary_space="orig"` for `phi` tables | ID-6 |
| schema | — | `SourceRef.to_dict()` gains `"space"` | None (additive) | ID-7 |
| behavior | Issue-context values from PHI columns projected verbatim | Redacted unless `spaces=` includes their space | Pass `spaces=` to `table("issues")` | ID-7 |
| schema | — | New issue codes: `undeclared_identity_space`, `phi_columns_not_loaded`, `phi_space_loaded`, `conflicting_space_identity`, `ambiguous_space_identity`, `missing_primary_identity`, `dropped_without_space_identity`, plus the ID-12 codes | Add to filters | ID-4–8, ID-12 |
| schema | — | `repr(DatasetGraph)` text | None | ID-8 |
| import | `embed_roi_curation.identity.IdentitySpace` (downstream) | `embed_data_graph.IdentitySpace` (different fields: `phi`, `date_shifted`) | Downstream rewrite, ID-11 | ID-11 |

Everything else (`space=` keywords, `ids`, `key_in`, `primary_space`,
`identity_table`, `without_space`, `anonymized`, `require_no_phi`) is additive
and gets a feature entry, not a migration row.

### 7.2 Tests, all through `load_embed`, all synthetic

Both spaces in one table:

1. A PHI-shaped image row, `spaces=("anon", "orig")`, primary `anon`.
   `image_id` is the anonymized SOP UID. `ids["orig"]` holds the original
   SOP, path, patient, accession and series. `source_image(orig_sop,
   space="orig") is image`. `graph.exam("ACC7", space="orig")` is exam `EA1`.
   `graph.finding("ACC7", 1, space="orig")` resolves. `roi.key_in("orig")`
   is `(orig_sop, "0")`.
2. The same row with `primary_space="orig"` gives the mirror image, plus
   `contains_phi` and the INFO issue.
3. The default load of the same row (no `spaces=`) leaves `ids` with `"anon"`
   only. No original value appears in `to_dict`, any table or `pickle.dumps`,
   and `phi_columns_not_loaded` names the columns.
4. Two rows give one anonymized image two original SOP UIDs:
   `conflicting_space_identity`, `ids["orig"].sop_instance_uid is None`, and
   it is not indexed.
5. A both-space row binding the `orig` path with anonymized patient columns
   (P4 shape): the series UID is not mixed across spaces.
6. A header-only table with `AccessionNumber` and no declaration:
   `undetermined_table_version` and `undeclared_identity_space` WARNINGs,
   and no identity use. With `table_versions={...: "anon"}`, the column is
   the anonymized accession.

Naming and versions (ID-12):

6a. A MagView `phi_anon` table with `empi`/`empi_anon`,
    `accession`/`acc_anon`, `procdate`/`procdate_anon` and
    `age_at_study`/`age_at_study_anon`. Detected as `phi_anon`. Pairs by rule
    and by the MagView exception, with each slot note naming the rule.
    `exam.ids["orig"].accession` is the `accession` value, and
    `ids["orig"].ages["patient_age"]` is the PHI age.
6b. The same table with `spaces=None`: none of the four PHI columns is in
    the store, the pickle or `to_dict`, and `phi_columns_not_loaded` lists
    exactly those four names.
6c. A MagView `phi` table (`empi`, `accession`, `procdate` only) with
    `spaces=None` raises `ValueError`. With `spaces=("orig",)` and an
    `orig`-primary graph it loads through the reverse map.
6d. Metadata `phi_anon` in both variants (`acc_anon` + `AccessionNumber`;
    `AccessionNumber_anon` + `AccessionNumber`). Both give the same exam
    with the same `ids["orig"].accession`.
6e. Metadata `anon` with a `PatientID` column: the column is anonymized (by
    version) and agrees with `empi_anon`. With `table_versions={"images":
    "phi"}` declared, `table_version_mismatch` fires and the declared version
    wins for DICOM tag names only.
6f. `phi_pairs={"magview": {"acc_anon": "ACCESSION_NUM"}}` on a table with
    `ACCESSION_NUM` pairs it. The same override on a table without that
    column raises `ValueError`. `phi_pairs={...: {"acc_anon": None}}` leaves
    `accession` unclassified, and the INFO issue lists it.
6g. A table with both `orig_dicom_path` and `original_dicom_path`:
    `ambiguous_phi_pair`, and neither is used as identity.
6h. One `SpaceNaming` instance reused across two loads, with a per-load
    `phi_pairs` overriding one of its entries: the per-load value wins for
    that load only.
6i. A `phi_anon` metadata table with an unpaired `StudyInstanceUID`:
    `undeclared_identity_space`. With `column_spaces={"images":
    {"StudyInstanceUID": "orig"}}` it fills `ids["orig"].study_instance_uid`.

One space per table, joined later:

7. Anonymized exams/findings tables, then a both-space image table `into=`
   the graph: one exam, one patient, and images attached to `EA1` (the P6
   regression).
8. Then an original-only image table (e.g. new rows): resolved through the
   learned exam and patient pairs, with no duplicate exam or patient (P3
   regression).
9. An original-only image table into a graph with no pairs:
   `missing_primary_identity` unresolved records. Reloading after a both-space
   table resolves them.
10. A `phi` procedure table, with patient pairs learned but no anonymized
    dates, gives unresolved records (P7). The `phi_anon` version gives one
    procedure with both space identities. Loading the `phi` table after it
    resolves to that procedure.

Partition, select and copies:

11. `partition(level="image", key=...)` on a both-space graph: each part keeps
    `primary_space`, `spaces`, `contains_phi`, `ids` and each slot's pairing
    note. It does not keep the load-time naming, which is not graph state. A key using
    `img.ids["orig"].patient_id` works.
12. `without_space("orig")` on a part sets `contains_phi` to False, returns
    `None` from `space="orig"` lookups, and no original value remains in
    `pickle.dumps`.
13. `anonymized()` on an `orig`-primary graph: keys become anonymized, and
    original values are gone from pickle and every table. With one image
    lacking an anonymized path it raises; with
    `with_primary_space("anon", missing="drop")` first, the image is dropped
    with a WARNING.

Round trips:

14. Pickle, then load: the indexes for both spaces work, and `contains_phi`
    and `primary_space` are kept (with UX-8b).
15. `with_primary_space("orig")` then `with_primary_space("anon")` yields
    equal `identity_table("image", spaces=("anon", "orig"))` and equal
    primary tables.
16. `to_dict(spaces=("anon", "orig"))` is JSON-safe (UX-8a), and secondary
    IDs sit under `"ids"`.
17. `table("images", spaces=("anon", "orig"))`: existing columns are
    unchanged and in order, with the `orig_*` columns appended.
18. The I-9 writer with `identity="anon"` and with `identity="orig"`
    round-trips through `load_embed` with the matching `spaces=` and gives
    the same ROI sets.
19. The curation-surface smoke test still passes: `columns=` original remap,
    `source_paths`, `source_path`, `source_image(uid)`.

### 7.3 What the C0 audit collects for identity spaces (ID-1)

The maintainer runs the audit once on the server, with CORE2-0's extensions.
It follows the script's existing output policy: aggregate counts, column
names and masked format patterns only, never values, shifts or ages. It
writes `identity_spaces.json` per table and one cross-table summary. The
audit imports the library's pairing code (ID-12) when available, so the
server tests the rule that will ship, not a copy of it. Without the library
it falls back to a copy of the rule, and the output records which one ran.

**Per table:**

1. **Version.** The detected version, the evidence columns behind it, and
   the version the maintainer passes on the command line
   (`--table magview:phi_anon=...`). A mismatch is reported.
2. **Pairing, by rule.** For every column matching `(?i)_anon$`:
   - the stripped name, and whether it exists in the table;
   - whether a family exception applies, which candidates exist, and how
     many;
   - the outcome: `paired:rule`, `paired:exception`, `unpaired` or
     `ambiguous`.
3. **Collisions.** For each pair, whether the stripped name is also a known
   space-free column in the column map, or in the catalog under another
   meaning.
4. **Reverse map coverage, for `phi` tables.** Which reverse-map names are
   present. Also every identifier-like column (the script's
   `IDENTIFIER_PATTERN`) and every date-like column (masked pattern looks
   like a date) that is **not** classified. These are candidate exceptions,
   reported by name.
5. **Pair consistency for identifier pairs** (patient, accession, path, UIDs),
   all as counts:
   - rows with both values, with only the anonymized value, with only the
     PHI value, and with neither;
   - anonymized values that map to more than one PHI value, and the reverse;
   - the number of distinct pairs.

   A clean 1:1 count confirms the pair. A many-to-one count is either a data
   defect or a wrong pairing.
6. **Pair consistency for date pairs.** Per patient, whether
   `phi_date − anon_date` (in days) is constant across that patient's rows.
   The output is a count of patients with a constant offset and a count
   without, plus the count of rows where the two dates are equal. Offsets
   themselves are never written. This checks two things: that the pair is
   really one date in two spaces, and the "same patient-specific shift"
   claim.
7. **Pair consistency for age pairs.** Counts of rows where the anonymized
   age equals the PHI age, where they differ only because the anonymized age
   is top-coded (anonymized age 89 or 90 with PHI age above it), and where
   they differ otherwise.
8. **The `AccessionNumber` trap, measured.** For each DICOM tag-named column
   present (`PatientID`, `AccessionNumber`, `SOPInstanceUID`,
   `StudyInstanceUID`, `SeriesInstanceUID`), count rows where its value
   equals:
   - the anonymized partner (`empi_anon`, `acc_anon`/`AccessionNumber_anon`,
     the `anon_dicom_path` filename, or the matching `cohortN/...` path
     component);
   - the PHI partner (`orig_dicom_path` filename or path component).

   Mostly equal to one side settles that column's space for this table
   version. This answers O8 per table.
9. **Path layout.** For each path column, how many rows match the
   `cohortN/patient/study/series/SOP.dcm` layout, and whether the path's
   patient component equals the same space's patient column (count). This
   checks rule 1 of §4.2.5.

**Cross-table summary:**

- The proposed `PHI_EXCEPTIONS` as JSON: every `unpaired` or `ambiguous`
  `*_anon` column, with the candidate names found nearby (names that differ
  only in case, prefix or `_`). This gives the maintainer a reviewable seed
  for ID-12.
- For each level, the number of anonymized keys seen in `phi_anon` tables
  that also appear in the `anon` tables of the same family (counts). This
  shows whether a crosswalk learned from `phi_anon` covers the `anon`
  tables.

**Status against the script at `d98e3c7`.** Its `identity_pairs` already
covers the following items:

- item 1, as `table_version_guess`, without the declared-version comparison;
- item 2, though the first present candidate wins, so multiple candidates are
  never reported as `ambiguous`;
- item 4, through `ORIGINAL_ID_HINTS`;
- item 5.

These items are still missing:

- items 3 and 6–9;
- the proposed-exceptions seed and the crosswalk-coverage summary.

Two details also differ from §4.2:

- The suffix match is case-sensitive. `DATE_OF_DIAGNOSIS_ANON` is skipped,
  while §4.2.1 matches case-insensitively.
- The version guess counts DICOM tag names (`PatientID`, `AccessionNumber`)
  as original evidence through `ORIGINAL_ID_HINTS`. §4.2.3 excludes them,
  because they are anonymized in `anon` metadata, so an `anon` metadata
  table with a `PatientID` column would be guessed `phi_anon`.

Close these gaps before the maintainer runs the script.

## 8. Open questions for the maintainer

- **O1. A closed space set?** Only `anon` and `orig` exist in 0.4, so `phi`
  can be built in. Is any other namespace expected, such as a later EMBED
  release's re-anonymization with different `acc_anon` values, or a
  collaborator's pseudonyms? If yes, add `register_space(IdentitySpace)` now.
- **O2, O3, O4: answered (2026-11-24).** Unrequested PHI columns are left
  out. PHI names follow the strip-`_anon` rule with declared exceptions and
  per-instance overrides. `phi_anon` tables carry both spaces' dates.
  §4.2 and §4.5 implement these answers.
- **O5. Default primary space for a graph loaded only from PHI tables.** The
  proposal takes it from the first name in `spaces=`, else `"anon"`. Should a
  load whose only identity columns are original-space raise instead of
  producing an anonymized-primary graph full of unresolved rows?
- **O6. `columns=` identity remaps after the freeze.** Keep them as
  "primary-space binding" (proposed) or retire them in favor of space
  bindings only (one more ◆ row)?
- **O7. Issue redaction.** Is redacting space-tagged issue-context values
  wanted, or is it more machinery than the calibration calls for? Dropping it
  leaves PHI in the `issues` table whenever original space is loaded.
- **O8. DICOM tag names without a partner in `phi_anon` tables.** The
  proposal leaves them unsettled, with a WARNING. You said both that the
  DICOM elements are anonymized and that PHI identifiers generally use tag
  names. If one reading always holds for unpaired tag names in your
  `phi_anon` tables, it can become the default. ID-1's equality counts
  (§7.3) will show which.
- **O9. Exceptions for other tables.** Beyond MagView `acc_anon`→`accession`
  and the metadata cases, are there known exceptions, such as
  `linkedaccession_anon`, `loc_num_anon`, registry columns or MR tables? ID-1
  reports every unpaired `*_anon` column, so this can also wait for the
  audit.
