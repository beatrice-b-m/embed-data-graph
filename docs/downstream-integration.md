# Downstream integration guide

Use this guide to integrate EMBED Data Graph into a research application.
The distribution is `embed-data-graph`, the Python namespace is `embed_data_graph`,
and the Python project lives at the repository root.

## Install and pin the dependency

For local development, install an editable checkout:

```bash
python -m pip install -e /path/to/embed-data-graph
```

For a reproducible source dependency, use a release tag from the
[tag list](https://github.com/beatrice-b-m/embed-data-graph/tags) or a
qualified commit SHA:

```bash
python -m pip install \
  "git+https://github.com/beatrice-b-m/embed-data-graph.git@<tag-or-sha>"
```

If the consumer uses `uv`, configure the repository URL and exact revision as its
source dependency, then lock it. Record the resolved commit and package version in
the consumer's environment specification and qualification notes.

## Choose public imports

The root facade is the preferred import boundary. The supported names, and
the specialist modules for everything else, are the
[public surface table](api.md#public-surface); a test keeps that table equal
to `embed_data_graph.__all__`.

Use specialist modules for mappings and types outside the root exports:

```python
from embed_data_graph import DatasetGraph, load_embed, validate
from embed_data_graph.clinical.findings import Finding
from embed_data_graph.sources.embed.columns import DEFAULT_COLUMNS

assert DEFAULT_COLUMNS["patients"]["patient_id"] == "empi_anon"
```

Use the same imports in application code, tests, examples, and notebooks. The
package's one mandatory runtime dependency is mammo-aligner, pinned by git tag
and installed with it; install pandas in the consumer's environment (or use
the `[pandas]` extra) if its own workflow uses DataFrames.

## Configure table and DataFrame mappings

`load_embed` accepts mappings, iterables of mappings, one-shot generators, and
pandas-like DataFrames. Identity is independent of the DataFrame index: a
reset index, duplicated index, or a slice with a different index must produce
the same entities when the mapped source fields are the same.

The `columns` argument maps semantic names to physical names
(`columns[table][semantic] = "physical_column"`). It is partial, `None`
unbinds an optional field, and required identity fields cannot be unbound.
The [user guide](user-guide.md#dataframes-and-column-maps) has a runnable
renamed-DataFrame example and the default map. To read the physical column a
field resolves to under your overrides, call
`embed_data_graph.sources.embed.columns.resolve_columns(columns)` rather than
re-deriving it; it validates the overrides exactly as `load_embed` does (see
[the API reference](api.md#column-bindings-table-specs-and-the-resolver)).

`source_keys` is available when a source row key is useful for diagnostics:
`source_keys={"patients": "source_row_id"}` or a callback. A bad or missing
diagnostic key produces an issue, while a valid semantic ID still admits the
row. It is not an alternate identity field.

## Preserve the policy boundary

The package owns source translation, mutable domain objects, explicit
containment, supplied associations, optional validation, and independent graph
movement. Downstream code owns study policy. Keep these decisions in the
consumer repository:

- cohort definitions, inclusion/exclusion rules, and outcome windows;
- pixel reading, preprocessing, alignment, and image-derived measurements;
- finding localization, finding-to-ROI matching, and cross-image
  correspondence;
- ROI transfer, patch extraction, visualization, and model-specific metadata;
- clinical/scientific interpretation and diagnosis inference.

The core does not infer a finding-to-image relationship because an exam or side
is shared. It does not turn a registry reference into a diagnosis. A registry
assignment supplied by the source remains a supplied relationship, and a
patient/exam conflict remains inspectable until a consumer explicitly chooses
ownership with `graph.assign_patient(...)`. `validate(...)` is an explicit
read-only quality report; loading representable but implausible facts is not an
automatic rejection policy.

Keep each workflow in the repository that owns its inputs and analysis policy,
and store the package revision used by that workflow.

## Avoid refresh and merge traps

Treat each call to `load_embed` as one complete grouped snapshot for every
semantic grain that it addresses. The refresh and merge rules are in the
[user guide](user-guide.md#refresh-and-merge) and the
[contract](contract.md#loading-and-refresh). A consumer test should pin the
cases it depends on, such as a merge conflict:

```python
from embed_data_graph import load_embed

graph = load_embed(exams=[{"acc_anon": "A-001", "desc": "screening"}]).graph
report = load_embed(
    exams=[{"acc_anon": "A-001", "desc": "one"}, {"acc_anon": "A-001", "desc": "two"}],
    mode="merge",
    into=graph,
)
assert graph.exam("A-001").description is None
assert any(i.code == "conflicting_value" and i.context.get("grain") == "exam" for i in report.issues)
```

Do not split one repeated MagView object across separate refresh calls when the
calls are meant to complement one another. Materialize and group streamed
chunks first. A child-only load, such as `findings=...` or `rois=...`, ensures a
missing parent shell but does not refresh parent scalar fields.

ROI collections, linked accessions, registry assignments and unkeyed history
have their own replacement rules, in the [contract](contract.md#loading-and-refresh)
and in the user guide's [ROI](user-guide.md#images-and-roi-collections) and
[clinical relationships](user-guide.md#clinical-relationships) sections.

## Confirm expected graph results

Use a synthetic repeated-row fixture to check that source-row multiplicity
does not become object multiplicity:

```python
from embed_data_graph import load_embed


rows = [
    {
        "empi_anon": "P-001",
        "acc_anon": "A-001",
        "numfind": 1,
        "side": "L",
        "bside": "L",
        "type": "B",
        "procdate_anon": "2024-01-10",
        "pdate_anon": "2024-01-11",
        "path1": "ADH",
    },
    {
        "empi_anon": "P-001",
        "acc_anon": "A-001",
        "numfind": 1,
        "side": "L",
        "bside": "L",
        "type": "B",
        "procdate_anon": "2024-02-10",
        "pdate_anon": "2024-02-11",
        "path1": "ADH",
    },
]
graph = load_embed(magview=rows).graph

assert len(graph.patients) == 1
assert len(graph.exams) == 1
assert len(graph.findings) == 1
assert len(graph.procedures) == 2
assert len(graph.pathology) == 2
finding = graph.finding("A-001", "1")
assert finding is not None
assert len(finding.procedures) == 2
assert len(finding.pathology) == 2
```

The expected cardinalities are one patient, one exam, one finding, two
complete procedures, and two pathology bundles. Reversing `rows` should keep
the same cardinalities and the same canonical object identities. An incomplete
procedure or ambiguous pathology key should remain visible in
`graph.unresolved_records` and in `patient.unresolved_clinical_records` instead
of being promoted using a row ordinal.

## Integration checklist

Before accepting a consumer integration:

1. Use `embed_data_graph` for runtime and test imports.
2. Run package development commands from the repository root, as documented in
   [CONTRIBUTING.md](../CONTRIBUTING.md).
3. Compare custom `columns` maps with `DEFAULT_COLUMNS`; verify semantic and
   physical directions.
4. Test one complete refresh snapshot and one explicit merge. Include absent,
   null, unbound, and conflicting fields where the consumer depends on them.
5. Test image/ROI collection replacement separately from scalar image metadata.
6. Keep downstream matching, transfer, pixel, and cohort policy in the
   consumer code.
7. Pin the exact source revision and record expected graph cardinalities and
   package version in the consumer's qualification notes.

Run the package's [researcher journey](../examples/researcher_journeys.py) and
the full root checks before accepting the integration. Synthetic library tests verify
object behavior; they do not qualify private EMBED data, real pixels, or the
consumer's scientific conclusions.
