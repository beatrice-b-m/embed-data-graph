# Documentation

Start with the repository [README](../README.md) for installation and a short
quickstart, then use the [user guide](user-guide.md) for runnable examples.

- [Library contract](contract.md) — scope, clinical structure, identity,
  loading, mutation, graph membership, and validation.
- [API reference](api.md) — method and field semantics, refresh/merge rules,
  image and ROI identities, pathology keys, and supplied relationships.
- [Tabular projection](tabular.md) and the generated [column reference](columns.md)
  — records, DataFrames, keys, link tables and every table's columns.
- [Downstream integration guide](downstream-integration.md) — dependency setup,
  table mappings, snapshot handling, and consumer acceptance checks.
- [Loading measurements](../benchmarks/README.md) — synthetic benchmark methodology
  and measured results.
- Breast coordinate systems, landmarks and localization are downstream processing.
  The former coordinate-system notes moved to the separate `mammo-landmark-pipeline`
  project.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for development checks and compatibility
policy, and [CHANGELOG.md](../CHANGELOG.md) for release notes.
