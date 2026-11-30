"""Identity spaces: the anonymized and original identifiers of one entity.

EMBED tables carry anonymized identifiers (``*_anon`` columns, the ``anon``
space) and, on PHI-approved servers, original identifiers (the ``orig``
space). A graph keys every entity in one primary space
(``DatasetGraph(primary_space=...)``); identifiers read in the other space are
kept on the entity as a ``SpaceIds`` value and indexed separately, so a lookup
in one space never matches a value from the other.

``entity.ids`` returns ``{space: SpaceIds}``. The primary entry is derived from
the entity's own fields; a secondary entry exists only when a load paired the
entity's identifiers across spaces (``load_embed(spaces=...)``).

Examples
--------
>>> from embed_data_graph import DatasetGraph, Patient
>>> graph = DatasetGraph()
>>> graph.register(Patient("P1")).ids["anon"].patient_id
'P1'
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, Literal, Optional, Tuple, get_args

__all__ = ["PHI_SPACES", "SPACES", "Space", "SpaceIds"]

Space = Literal["anon", "orig"]
"""Identity space of an identifier: anonymized (``anon``) or original PHI (``orig``)."""

SPACES: Tuple[Space, ...] = get_args(Space)
"""The two identity spaces, ``("anon", "orig")``."""

PHI_SPACES: FrozenSet[Space] = frozenset({"orig"})
"""Spaces whose values are protected health information."""


@dataclass(frozen=True)
class SpaceIds:
    """Identifiers of one entity expressed in one identity space.

    Fields that do not apply to the entity's kind, or that were not loaded in
    this space, are None (or empty). None means "not known in this space", not
    "absent from the source".

    Parameters
    ----------
    space : {"anon", "orig"}
        The space these identifiers belong to.
    patient_id : str or None, optional
        Patient identifier (patients, images, and patient-scoped clinical
        entities).
    accession : str or None, optional
        Accession number (exams and findings).
    sop_instance_uid : str or None, optional
        SOP Instance UID of an original image: the ``<SOP>.dcm`` filename of
        its path in this space.
    paths : frozenset of str, optional
        Image file paths in this space. Default empty.
    study_instance_uid, series_instance_uid : str or None, optional
        Study and series UIDs, from the path's directories in this space.

    Examples
    --------
    >>> from embed_data_graph.core.identity import SpaceIds
    >>> SpaceIds("orig", paths=frozenset({"b/1.dcm", "a/1.dcm"})).path
    'a/1.dcm'
    """

    space: Space
    patient_id: Optional[str] = None
    accession: Optional[str] = None
    sop_instance_uid: Optional[str] = None
    paths: FrozenSet[str] = field(default_factory=frozenset)
    study_instance_uid: Optional[str] = None
    series_instance_uid: Optional[str] = None

    def __post_init__(self) -> None:
        check_space(self.space)
        object.__setattr__(self, "paths", frozenset(self.paths))

    @property
    def path(self) -> Optional[str]:
        """The lexicographically first path, or None. Never mixes spaces."""
        return min(self.paths) if self.paths else None


def check_space(space: object, what: str = "space") -> Space:
    """Return ``space`` when it names an identity space, else raise ValueError."""

    if space not in SPACES:
        raise ValueError(f"Unknown {what} {space!r}; valid spaces: {', '.join(SPACES)}")
    return space  # type: ignore[return-value]


def other_space(space: Space) -> Space:
    """Return the identity space that is not ``space``."""

    return "orig" if space == "anon" else "anon"
