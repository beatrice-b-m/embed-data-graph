"""The one order in which an image row names its image.

Every consumer of an image row (the image adapter, explicit ROI rows, the
level router and the series-conflict check) resolves it here, so one row's
facts never land on two images.

Evidence is read strongest first:

1. an explicit image ID;
2. the SOP Instance UID column value;
3. a source path already recorded on an image, matched as one whole value
   and never parsed. A path names an image for a row that carries no ID or
   SOP. For a row that does, it names only a provisionally keyed image
   (``identity_basis`` ``"locator"`` or ``"row"``), which the row then
   upgrades (``ImageResolution.upgrade``); an image keyed by its own SOP or
   ID at that path is a different image.

When weaker evidence finds a different image than the chosen one, the choice
stands and the disagreement is returned for the caller to report as
``conflicting_image_identity``. A path several images record names none of
them; it is returned for the caller to report as ``ambiguous_image_locator``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from embed_data_graph.core.graph import AmbiguousLookupError


@dataclass(frozen=True)
class ImageResolution:
    """The image a row names, and any evidence that named another one.

    ``image`` is None when no registered image matches; the caller may then
    register one from the row's ID or SOP. ``conflicts`` maps each column
    role whose lookup found a different image to ``(value, image_id)``.
    ``ambiguous_path`` is ``(path, image_ids)`` when the row's path is
    recorded on several images, so it named none of them. ``upgrade`` is True
    when ``image`` is a provisionally keyed image found by path for a row
    that carries a stronger identifier, which the caller should rekey to.
    """

    image: Any
    conflicts: dict[str, tuple[str, str]] = field(default_factory=dict)
    ambiguous_path: Optional[tuple[str, tuple[str, ...]]] = None
    upgrade: bool = False


def resolve_image(graph: Any, *, image_id: Optional[str], sop: Optional[str],
                  path: Optional[str]) -> ImageResolution:
    """Return the registered image a row names; see the module docstring."""

    found: list[tuple[str, str, Any]] = []
    ambiguous: Optional[tuple[str, tuple[str, ...]]] = None
    if image_id is not None:
        found.append(("image_id", image_id, graph.image(image_id)))
    if sop is not None:
        found.append(("source_sop_instance_uid", sop, graph.source_image(sop)))
    if path is not None:
        try:
            found.append(("source_path", path, graph.image_at_path(path)))
        except AmbiguousLookupError as exc:
            ambiguous = (path, tuple(sorted(image.image_id for image in exc.candidates)))
    upgrade = False
    if image_id is not None or sop is not None:
        chosen = next((image for role, _, image in found if role != "source_path" and image is not None), None)
        by_path = next((image for role, _, image in found if role == "source_path" and image is not None), None)
        if chosen is None and by_path is not None and by_path.identity_basis in PROVISIONAL_BASES:
            chosen, upgrade = by_path, True
    else:
        chosen = next((image for _, _, image in found if image is not None), None)
    conflicts = {role: (value, image.image_id) for role, value, image in found
                 if image is not None and image is not chosen}
    return ImageResolution(chosen, conflicts, ambiguous, upgrade)


PROVISIONAL_BASES = frozenset({"locator", "row"})
"""Identity bases whose ``image_id`` a later, stronger identifier replaces."""


__all__ = ["PROVISIONAL_BASES", "ImageResolution", "resolve_image"]
