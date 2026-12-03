# Documentation

Start with the repository [README](../README.md) for installation and a short
quickstart, then the [user guide](user-guide.md), which opens with a task index
and has runnable examples for each task.

- [User guide](user-guide.md) — tasks, recipes and the diagnostics map.
- [Library contract](contract.md) — scope, identity, identity spaces, source
  values, loading, mutation, graph membership and validation rules.
- [API reference](api.md) — the public surface, method and field semantics,
  and every issue code.
- [Tabular projection](tabular.md) — which table answers which question, and
  the rules all tables share; the generated [column reference](columns.md)
  lists every column.
- [Downstream integration guide](downstream-integration.md) — pinning,
  import boundaries and consumer acceptance checks.
- [Examples](../examples/) — runnable scripts: `researcher_journeys`,
  `tabular_views` and `source_values` (`python -m examples.<name>`).
- [Loading measurements](../benchmarks/README.md) — synthetic benchmark
  methodology and results.

Breast coordinate systems, landmarks and localization are downstream
processing, in the separate `mammo-landmark-pipeline` project.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for development checks and
compatibility policy, and [CHANGELOG.md](../CHANGELOG.md) for release notes.
