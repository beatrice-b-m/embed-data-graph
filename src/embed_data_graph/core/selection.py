"""Non-owning selections of live graph entities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, Generic, Iterable, Iterator, List, Optional, Tuple, TypeVar

from embed_data_graph.core.tabular import Scalar, TableName, TableSchema

if TYPE_CHECKING:
    from pandas import DataFrame  # type: ignore[import-untyped]
    from embed_data_graph.core.graph import DatasetGraph

_SelectedT = TypeVar("_SelectedT")


@dataclass(frozen=True)
class Selection(Generic[_SelectedT]):
    """A snapshot of live entities chosen by ``DatasetGraph.select``.

    The selection does not own its entities: editing one edits the graph, and
    membership is not recomputed when entities or the graph change. Use
    ``DatasetGraph.partition`` for independent copies.

    Attributes
    ----------
    graph : DatasetGraph
        Graph the entities belong to.
    level : str
        Registry kind that was selected.
    objects : tuple
        Selected live entities in registration order.
    """

    graph: "DatasetGraph"
    """Graph the entities belong to."""
    level: str
    """Registry kind that was selected."""
    objects: Tuple[_SelectedT, ...]
    """Selected live entities in registration order."""

    def _projection(self) -> DatasetGraph:
        # A non-owning temporary registry: no graph pointers or entities mutate.
        from embed_data_graph.core.graph import DatasetGraph, KINDS
        from embed_data_graph.core.tabular import _encode, _issue_row
        members = self.graph._members(self.objects)  # type: ignore[arg-type]
        for obj in self.objects:
            for ancestor in self.graph.ancestors(obj):  # type: ignore[arg-type]
                members.setdefault(id(ancestor), ancestor)
        result = DatasetGraph(source_scope=self.graph.source_scope)
        result._entities = {kind: {obj.key: obj for obj in members.values() if obj.kind == kind} for kind in KINDS}
        for entry in result.registry_entries:
            result._registry_groups[(entry.patient_id, entry.registry_id)][id(entry)] = entry
        addresses = {(obj.kind, obj.key) for obj in members.values()}
        record_index = self.graph._record_index()
        matched = {entry for address in addresses for entry in record_index.get(address, ())}
        result.unresolved_records = {address: self.graph.unresolved_records[address]
                                     for _, address in sorted(matched, key=lambda entry: entry[0])}
        keys = {(kind, _encode(key)) for kind, key in addresses}
        result.load_issues = tuple(issue for issue in self.graph.load_issues
                                  if (_issue_row(issue)["kind"], _issue_row(issue)["entity_key"]) in keys
                                  or issue.context.get("unresolved_address") in result.unresolved_records)
        return result

    def records(self, name: TableName) -> List[Dict[str, Scalar]]:
        """Project selected roots, descendants and ancestor context as flat rows.

        Parameters
        ----------
        name : TableName
            Table name accepted by DatasetGraph.records (see ``TABLE_NAMES``).

        Returns
        -------
        list of dict
            Fresh scalar rows with the graph projection schema and ordering.
            Patient roots include patient-scoped and claimed entities. Selection
            membership remains a snapshot; values reflect the current live
            objects. No copying of consumer metadata or graph mutation occurs.

        Raises
        ------
        ValueError, TypeError
            Same table/key errors as DatasetGraph.records.
        """

        return self._projection().records(name)

    def table_schema(self, name: TableName) -> TableSchema:
        """Return a graph-compatible schema, including for an empty selection.

        Parameters
        ----------
        name : TableName
            Projection table name (see ``TABLE_NAMES``).

        Returns
        -------
        TableSchema
            Ordered columns and key. Unknown names raise ValueError.
        """

        return self.graph.table_schema(name)

    def table(self, name: TableName) -> DataFrame:
        """Return selected records as a detached pandas DataFrame.

        Parameters
        ----------
        name : TableName
            Projection table name (see ``TABLE_NAMES``).

        Returns
        -------
        pandas.DataFrame
            Same rows as records, with graph.table dtypes. Raises ImportError
            without optional pandas; invalid names raise ValueError.
        """

        return self._projection().table(name)

    def tables(self, names: Optional[Iterable[TableName]] = None) -> Dict[str, DataFrame]:
        """Return selection tables with DatasetGraph.tables semantics.

        Parameters
        ----------
        names : iterable of TableName, optional
            Tables to build, in order. Default None builds every table.

        Returns
        -------
        dict of str to pandas.DataFrame
            One snapshot of selected roots, descendants and ancestor context.
            Optional pandas is required; otherwise ImportError is raised.
            Unknown names raise ValueError.
        """

        return self._projection().tables(names)

    def __iter__(self) -> Iterator[_SelectedT]:
        return iter(self.objects)

    def __len__(self) -> int:
        return len(self.objects)

    def __repr__(self) -> str:
        return f"Selection(level={self.level!r}, selected={len(self.objects)})"


__all__ = ["Selection"]
