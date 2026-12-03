# EMBED Data Graph

EMBED Data Graph is a small Python library that builds a graph of the clinical
and mammography objects that EMBED table rows describe: patients, exams,
findings, procedures, pathology, images and ROIs. It can load any supported
subset of EMBED tables, retain the relationships that the rows actually
establish, and leave project-specific analysis to downstream code.

It is not a common data model. Unlike OMOP-style schemas, it does not map EMBED
into a standard vocabulary or aggregate source values. Coded fields keep their
source code next to its meaning, conflicting values are reported rather than
silently resolved, and no diagnosis is inferred.

Its distribution name is `embed-data-graph` and its Python namespace is
`embed_data_graph`. The source repository is
[beatrice-b-m/embed-data-graph](https://github.com/beatrice-b-m/embed-data-graph);
releases are its [tags](https://github.com/beatrice-b-m/embed-data-graph/tags),
and `CHANGELOG.md` gives the migration steps between them.

## Install

Releases are git tags; pick the latest from the
[tag list](https://github.com/beatrice-b-m/embed-data-graph/tags) and use it
as `<tag>` below. From a clone, install the development environment at the
repository root:

```bash
git clone https://github.com/beatrice-b-m/embed-data-graph.git
cd embed-data-graph
git checkout <tag>
uv sync --frozen
uv run --frozen python -m examples.researcher_journeys
```

For a local consumer that needs an editable install, use:

```bash
python -m pip install -e /path/to/embed-data-graph
```

Add the `[pandas]` extra to any of these installs, for example
`"embed-data-graph[pandas] @ git+..."`, to get DataFrame output from
`graph.table` and `graph.tables`.

To install a tagged release into a downstream environment:

```bash
python -m pip install \
  "git+https://github.com/beatrice-b-m/embed-data-graph.git@<tag>"
```

The one required dependency,
[mammo-aligner](https://github.com/beatrice-b-m/mammo-aligner), installs with
it.

For a reproducible source install from another revision, pin the exact commit
you qualified:

```bash
python -m pip install \
  "git+https://github.com/beatrice-b-m/embed-data-graph.git@<commit-sha>"
```

Replace `<commit-sha>` with the qualified revision and record it in the downstream
lockfile. See [CONTRIBUTING.md](CONTRIBUTING.md) for development and versioning
expectations and [LICENSE](LICENSE) for the MIT license.

## Quickstart

This complete synthetic example uses only the public root facade. It creates a
graph from one MagView-like row, edits the live exam, and makes an independent
partition for a downstream analysis. It does not require private EMBED data.

```python
from embed_data_graph import DatasetGraph, Laterality, load_embed, validate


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

patient = graph.patient("P-001")
exam = graph.exam("A-001")
finding = graph.finding("A-001", "1")
assert patient is not None and exam is not None and finding is not None
assert finding.laterality is Laterality.LEFT
assert finding.interpretation.assessment.code == "S"
assert finding.interpretation.assessment.meaning == "Suspicious"
assert not report.issues

exam.update(description="reviewed")
assert graph.exam("A-001") is exam
assert validate(exam).valid

partitions = graph.partition(level="exam", key=lambda item: item.description)
reviewed_graph = partitions["reviewed"]
assert reviewed_graph.exam("A-001") is not exam
assert reviewed_graph.exam("A-001").description == "reviewed"
```

The [researcher journeys](examples/researcher_journeys.py) file contains a
small command-line runnable version of the same public surface. The longer
[user guide](docs/user-guide.md) covers source mappings, relationships,
images, ROIs, validation, and movement. The [documentation index](docs/README.md)
points to the contracts and downstream integration guide.

## What the library owns

The object graph is intentionally narrow:

```text
Patient -> Exam -> Finding -> Procedure -> Pathology
                  Exam -> Image -> ROI
                  Exam <-> linked Exam
                  Exam -> patient-scoped registry entry
```

`DatasetGraph` owns membership and indexes. `Patient`, `Exam`, `Finding`,
`Procedure`, `Pathology`, `CancerRegistryEntry`, `MammogramImage`, and
`RegionOfInterest` are mutable entities that can also be constructed without a
graph. `load_embed` accepts mappings, generators, or DataFrame-like tables and
returns a `LoadReport` containing the graph and issues from that invocation.

The loader groups rows by semantic identity before applying them. Patient,
exam, and finding IDs come from their mapped source fields; image identity is
separate from source SOP identity and source paths; ROI identity is scoped to
an image and an explicit collection key. DataFrame indexes and row order are
diagnostic details, never fallback clinical identity.

Refresh is the default load mode. For each addressed grain it replaces the
bound fields whose columns the rows supply, including an explicitly supplied
null. A column absent from the rows leaves its field unchanged, so tables and
extracts with different columns can be loaded one after another. It keeps object references, subclasses,
consumer-added attributes and metadata, unbound fields, and child grains that
were not supplied. `mode="merge"` fills gaps with supplied non-null scalar values. A value that
contradicts another supplied value, or a populated value already in the graph,
becomes unknown and is reported as an issue. A single invocation is one
snapshot, so callers assembling streamed data must group complete semantic
objects before calling refresh.

Validation is explicit and read-only. `validate(entity)` returns a
`ValidationResult`; errors make it invalid, while warnings remain usable unless
`warnings_invalid=True` is requested. Selection views are non-owning. Graph
partitions are independent owning copies with copied ancestor context, so a
partition can be handed to a consumer without sharing mutable objects with the
source graph.

## Scope boundaries

The core translates source rows and preserves supplied relationships. It does
not read pixel files, infer clinical diagnoses, choose a cohort definition, or
provide a mandatory validation pipeline. Finding localization, finding-to-ROI
matching, ROI transfer, patch extraction, and visualization policy belong in
downstream repositories or consumer code. Synthetic checks establish object
behavior; private-data, real-pixel, and scientific qualification require their
own evidence.

Start with the [documentation index](docs/README.md). The [library
contract](docs/contract.md) and [API reference](docs/api.md) define supported
behavior.
