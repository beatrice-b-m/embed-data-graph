"""Non-owning selections of live graph entities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Generic, Iterable, Iterator, List, Optional, Tuple, TypeVar

from embed_data_graph.core.identity import Space
from embed_data_graph.core.tabular import Scalar, SourceColumns, TableName, TableSchema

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

    def _projected_members(self) -> List[Any]:
        # Selected roots, their descendants and patient scope, plus ancestor context.
        members = self.graph._members(self.objects)  # type: ignore[arg-type]
        for obj in self.objects:
            for ancestor in self.graph.ancestors(obj):  # type: ignore[arg-type]
                members.setdefault(id(ancestor), ancestor)
        return list(members.values())

    def records(self, name: TableName, *, source_columns: SourceColumns = False,
                spaces: Optional[Iterable[Space]] = None) -> List[Dict[str, Scalar]]:
        """Project selected roots, descendants and ancestor context as flat rows.

        Parameters
        ----------
        name : TableName
            Table name accepted by DatasetGraph.records (see ``TABLE_NAMES``).
        source_columns, spaces : optional, keyword-only
            Raw ``src.<column>`` columns for an entity grain table, as in
            ``DatasetGraph.records``; True takes the columns the selected
            entities hold.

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
            Same table, key and ``source_columns`` errors as DatasetGraph.records.
        """

        from embed_data_graph.core.tabular import project, source_request, table_schema
        table_schema(name)
        request = source_request((name,), source_columns, spaces, strict=True)
        return project(self.graph, (name,), self._projected_members(), request, spaces)[name]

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

    def table(self, name: TableName, *, source_columns: SourceColumns = False,
              spaces: Optional[Iterable[Space]] = None) -> DataFrame:
        """Return selected records as a detached pandas DataFrame.

        Parameters
        ----------
        name : TableName
            Projection table name (see ``TABLE_NAMES``).
        source_columns, spaces : optional, keyword-only
            As in ``records``.

        Returns
        -------
        pandas.DataFrame
            Same rows as records, with graph.table dtypes. Raises ImportError
            without optional pandas; invalid names raise ValueError.
        """

        from embed_data_graph.core.tabular import frames
        return frames(self.graph, (name,), self._projected_members(), source_columns=source_columns,
                      spaces=spaces, strict=True)[name]

    def tables(self, names: Optional[Iterable[TableName]] = None, *, source_columns: SourceColumns = False,
               spaces: Optional[Iterable[Space]] = None) -> Dict[str, DataFrame]:
        """Return selection tables with DatasetGraph.tables semantics.

        Parameters
        ----------
        names : iterable of TableName, optional
            Tables to build, in order. Default None builds every table.
        source_columns, spaces : optional, keyword-only
            As in ``DatasetGraph.tables``: raw columns on the grain tables.

        Returns
        -------
        dict of str to pandas.DataFrame
            One snapshot of selected roots, descendants and ancestor context.
            Optional pandas is required; otherwise ImportError is raised.
            Unknown names raise ValueError.
        """

        from embed_data_graph.core.tabular import frames
        return frames(self.graph, names, self._projected_members(), source_columns=source_columns, spaces=spaces)

    def __iter__(self) -> Iterator[_SelectedT]:
        return iter(self.objects)

    def __len__(self) -> int:
        return len(self.objects)

    def __repr__(self) -> str:
        return f"Selection(level={self.level!r}, selected={len(self.objects)})"


__all__ = ["Selection"]
