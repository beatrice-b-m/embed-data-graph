# Contributing to EMBED Data Graph

This library supplies reusable clinical and imaging objects and EMBED table
adapters. Downstream repositories own research workflows, outcome definitions,
matching, ROI transfer, pixel processing, and scientific validation. Changes to
the core should serve that shared object model without introducing a consumer's
workflow policy.

## Development

From the repository root, with Python 3.12–3.13 and `uv` available:

```bash
uv sync --frozen
uv run --frozen pytest
uv run --frozen ruff check src/embed_data_graph tests examples benchmarks tools
uv run --frozen mypy
uv run --frozen python -m examples.researcher_journeys
uv run --frozen python -m build
```

The full suite includes a wheel built and installed into a fresh environment,
then exercised outside the checkout. Run the full suite for packaging, public
API, identity, ownership, and ingestion changes. Add regression tests that assert
observable behavior when fixing a defect. The CI workflow runs tests on each
declared Python minor version and checks the complete package with Ruff and mypy.
The only mandatory runtime dependency is mammo-aligner, pinned to a git tag
in `pyproject.toml`; the wheel test copies it into its offline environment.
Keep optional DataFrame support independent of a runtime pandas dependency.

Use synthetic fixtures in examples and tests. Keep private dataset rows and
credentials out of commits and issue reports. A useful defect report includes
the package version, Python version, a minimal synthetic reproduction, expected
behavior, and observed behavior.

## Public API and compatibility

Releases are the repository's git tags; `pyproject.toml` holds the version, and
the docs name no version, so a release needs no docs edit. Pin an exact tag,
source revision or qualified wheel and record that dependency in the
consumer's lockfile or environment specification. The [README](README.md)
documents installation from a tag.

Prefer the documented exports from `embed_data_graph`. Use documented specialist
modules when a type is not exported at the root. Undocumented implementation
helpers and private attributes are not supported extension points. Subclassing,
consumer attributes, and metadata follow the documented object and copy contracts.

For subsequent versions, record public behavior changes in `CHANGELOG.md` and
provide migration instructions for breaking changes. For 0.x versions,
breaking API changes should increment the minor version; patch versions should
preserve documented public behavior except for identified bug fixes. Changes to
identity, table bindings, refresh behavior, ROI coordinates, and partition copying
need particular care because they can change downstream results without an import
error. Python support changes also belong in the changelog and CI matrix.

A 1.0 release requires qualification of at least one downstream consumer against
a pinned dependency, resolution of material integration feedback, and review of
the public API and supported table mappings.
Synthetic library tests establish software behavior; consumer studies establish
their own scientific validity.

Inline API documentation follows [AGENTS.md](AGENTS.md). Tests are organized
by the behavior they protect:

- `tests/model/` covers values and objects on their own: coercion, anatomy,
  geometry, attributes and validation rules.
- `tests/graph/` covers membership, identity, relationships and partitions.
- `tests/loading/` covers EMBED source semantics and refresh/merge behavior,
  always through `load_embed` with small synthetic rows.
- `tests/packaging/` runs every docstring example and documented example,
  builds the wheel, installs it into a clean environment, and type-checks
  `tests/typing/public_api.py` against the installed package.

EMBED code meanings in `src/embed_data_graph/sources/embed/vocabulary.py` are
generated from the EMBED clinical-semantic catalog. After the catalog changes,
regenerate them with `python -m tools.generate_embed_vocabulary` (it needs the
`embed-context` command, 0.11 or newer; pass `--root <catalog-root>` to use a
specific catalog checkout) instead of editing the tables by hand.

Documentation code blocks fenced as `python` are executed by the test suite, one
test per block; fence illustrative snippets as `pycon` or `text`. Every module
in `examples/` is executed too.

Test observable behavior through the public API. Do not assert private
attributes, exact error-message text, docstring wording or module layout.

## Review and commits

Follow [AGENTS.md](AGENTS.md): each logical change requires a descriptive granular
commit, selective staging, and verification that the commit was recorded. Include
the behavior being changed and the reason in the commit body. Keep public docs
and runnable examples consistent with code changes.

The code is distributed under the [MIT license](LICENSE). This code license does
not grant access to EMBED data or replace the dataset's access conditions.
