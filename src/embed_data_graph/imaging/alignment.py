"""Anatomical alignment of mammography images, through mammo-aligner.

An image's alignment says which edge of its stored pixel array holds the chest
wall and which holds the superior side (the lateral side for CC-type views).
It is a ``mammo_aligner.Alignment``, inferred by
``Alignment.from_metadata`` from the image's DICOM attributes: Patient
Orientation first, then Field of View rotation and flip, then Image
Orientation (Patient) cosines. The library keeps no orientation arithmetic
of its own; :meth:`MammogramImage.realigned` and
:meth:`RegionOfInterest.realigned` hand the work to the aligner.

This module holds the types those methods return and raise. Import
``AlignmentUnknownError`` and ``RealignedImage`` from ``embed_data_graph``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Generic, Literal, Optional, Tuple, TypeVar

from mammo_aligner import Alignment

from embed_data_graph.core.primitives import Laterality
from embed_data_graph.core.source_store import SourceConflictError

if TYPE_CHECKING:
    from embed_data_graph.imaging.images import MammogramImage
    from embed_data_graph.imaging.rois import RegionOfInterest

__all__ = ["AlignmentUnknownError", "RealignedImage"]

_PixelsT = TypeVar("_PixelsT")

# What realigned() does with an ROI box that extends past its image.
_OutOfBounds = Literal["clip", "raise"]

# DICOM keywords read to infer an alignment, in the order they are reported.
_ALIGNMENT_INPUTS: Tuple[str, ...] = (
    "PatientOrientation",
    "ImageLateralityFinal",
    "ImageLaterality",
    "Laterality",
    "ViewPosition",
    "Manufacturer",
    "FieldOfViewRotation",
    "FieldOfViewHorizontalFlip",
    "ImageOrientationPatient",
)

_LATERALITY_INPUTS = ("ImageLateralityFinal", "ImageLaterality", "Laterality")


class AlignmentUnknownError(ValueError):
    """An image or ROI was realigned, but its image's alignment is unknown.

    Raised only by ``realigned()``; reading ``image.alignment`` never raises.
    Unknown alignment is expected for some EMBED images, for example GE
    Pristina DBT in v1 (no orientation, FOV or IOP column), Fuji images
    without Patient Orientation (no FOV) and Siemens DBT slices, and for MR
    images, which have no mammographic alignment.

    Parameters
    ----------
    image_id : str
        The image whose alignment is unknown.
    missing : tuple of str
        DICOM keywords of the alignment inputs the image does not have, in
        this order: ``PatientOrientation``, ``ImageLateralityFinal``,
        ``ViewPosition``, ``Manufacturer``, ``FieldOfViewRotation``,
        ``FieldOfViewHorizontalFlip``, ``ImageOrientationPatient``. Laterality
        is reported as ``ImageLateralityFinal``, and only when
        ``ImageLaterality`` and ``Laterality`` are absent too.
    conflicting : tuple of str, optional
        Inputs whose source values disagree, so they were read as missing.
        Default ().
    reason : str or None, optional
        Why there is no alignment when it is not a matter of missing inputs,
        such as an MR image. Default None.

    Attributes
    ----------
    image_id, missing, conflicting, reason
        As passed.

    Examples
    --------
    >>> from embed_data_graph import AlignmentUnknownError, MammogramImage
    >>> try:
    ...     MammogramImage("I1").realigned()
    ... except AlignmentUnknownError as error:
    ...     "PatientOrientation" in error.missing
    True
    """

    def __init__(self, image_id: str, missing: Tuple[str, ...], conflicting: Tuple[str, ...] = (),
                 reason: Optional[str] = None) -> None:
        self.image_id = image_id
        self.missing = tuple(missing)
        self.conflicting = tuple(conflicting)
        self.reason = reason
        parts = [f"Alignment of image {image_id!r} is unknown"]
        if reason:
            parts.append(reason)
        if self.missing:
            parts.append("missing inputs: " + ", ".join(self.missing))
        if self.conflicting:
            parts.append("conflicting inputs: " + ", ".join(self.conflicting))
        if not (reason or self.missing or self.conflicting):
            parts.append("the inputs present do not determine an alignment")
        super().__init__("; ".join(parts))

    def __reduce__(self) -> Any:
        return type(self), (self.image_id, self.missing, self.conflicting, self.reason)


@dataclass(frozen=True)
class RealignedImage(Generic[_PixelsT]):
    """An image's pixels, ROIs and geometry in a target alignment.

    Returned by :meth:`MammogramImage.realigned`. A snapshot: it does not
    follow later edits to the image or its ROIs. The source image is left
    unchanged.

    Attributes
    ----------
    image : MammogramImage
        The source image, still in its stored frame.
    pixels : array or None
        The realigned pixels when pixels were passed, else None. A NumPy
        view of the input (no copy); works on ``(rows, columns)`` and on
        ``(frames, rows, columns)`` arrays.
    rois : tuple of RegionOfInterest
        Detached copies of the image's ROIs, in graph order, with half-open
        coordinates in the target frame and ``coordinate_frame_id`` set to
        the target frame label. ``source_coordinates`` stay as EMBED gave
        them, in the stored frame.
    shape : tuple of (int, int) or None
        ``(rows, columns)`` in the target frame: the stored shape, swapped
        when the realignment transposes. None when the stored shape is
        unknown and no pixels were passed.
    pixel_spacing : tuple of (float, float) or None
        ``(row, column)`` spacing in mm in the target frame, swapped when the
        realignment transposes: the image's ``pixel_spacing``, else its
        ``imager_pixel_spacing``; None when it has neither.
    alignment : mammo_aligner.Alignment
        The target alignment.
    transform : tuple of (bool, bool, bool)
        ``(transpose, flip_x, flip_y)`` from the stored frame to the target,
        as ``Alignment.transform`` gives it.
    coordinate_frame_id : str
        Label of the target frame, ``"alignment:<chest_wall>,<superior>"``,
        for example ``"alignment:left,top"`` for the reference alignment.
    clipped_rois : tuple of str
        ``roi_key`` of every ROI whose box extended past the image and was
        clamped to it before realigning (``out_of_bounds="clip"``), in
        ``rois`` order. Empty when every box fit, or with ``"raise"``. A box
        wholly outside the image clamps to zero area on the nearest edge.
    """

    image: "MammogramImage"
    pixels: _PixelsT
    rois: Tuple["RegionOfInterest", ...]
    shape: Optional[Tuple[int, int]]
    pixel_spacing: Optional[Tuple[float, float]]
    alignment: Alignment
    transform: Tuple[bool, bool, bool]
    coordinate_frame_id: str
    clipped_rois: Tuple[str, ...] = ()


def _frame_label(alignment: Alignment) -> str:
    """Return the ``coordinate_frame_id`` of a frame in ``alignment``."""

    return f"alignment:{alignment.chest_wall.value},{alignment.superior.value}"


def _is_mr(image: "MammogramImage") -> bool:
    """Whether the image's source modality is MR, which has no mammographic alignment."""

    return (image.source_modality or "").strip().upper() == "MR"


def _alignment_inputs(image: "MammogramImage") -> Tuple[Dict[str, Any], Tuple[str, ...]]:
    """Return ``({keyword: value}, conflicting keywords)`` for ``Alignment.from_metadata``.

    Typed attributes come first (``patient_orientation``, ``laterality``,
    ``source_view_position``, ``manufacturer``), so a caller's edits count;
    the raw ``source_values`` columns of the same DICOM keywords fill the
    rest. A conflicted raw column is left out and reported.
    """

    record: Dict[str, Any] = {}
    conflicting = []
    raw = image.source_values
    for keyword in _ALIGNMENT_INPUTS:
        try:
            record[keyword] = raw.raw(keyword)
        except SourceConflictError:
            record[keyword] = None
            conflicting.append(keyword)
    orientation = image.patient_orientation
    if orientation is not None and orientation.exact:
        record["PatientOrientation"] = orientation.as_tuple()
    if image.laterality in (Laterality.LEFT, Laterality.RIGHT):
        record["ImageLateralityFinal"] = image.laterality.value
    if image.source_view_position:
        record["ViewPosition"] = image.source_view_position
    if image.manufacturer:
        record["Manufacturer"] = image.manufacturer
    filled = {keyword for keyword, value in record.items() if not _missing(value)}
    return record, tuple(k for k in conflicting if k not in filled)


def _unknown_error(image: "MammogramImage") -> AlignmentUnknownError:
    """Build the error that names what kept ``image``'s alignment unknown."""

    if _is_mr(image):
        return AlignmentUnknownError(image.image_id, (), reason="MR images have no mammographic alignment")
    record, conflicting = _alignment_inputs(image)
    absent = {keyword for keyword, value in record.items() if _missing(value)}
    no_laterality = absent.issuperset(_LATERALITY_INPUTS)
    absent.difference_update(_LATERALITY_INPUTS)
    if no_laterality:
        absent.add("ImageLateralityFinal")
    absent.difference_update(conflicting)
    return AlignmentUnknownError(image.image_id, tuple(k for k in _ALIGNMENT_INPUTS if k in absent), conflicting)


def _check_same_frame(roi: "RegionOfInterest", image: "MammogramImage") -> None:
    """Raise ValueError unless ``roi`` is labeled with its image's coordinate frame."""

    if roi.coordinate_frame_id != image.coordinate_frame_id:
        raise ValueError(f"ROI {roi.roi_key!r} is in frame {roi.coordinate_frame_id!r}, "
                         f"not image {image.image_id!r}'s frame {image.coordinate_frame_id!r}")


def _clamp_box(box: Tuple[float, float, float, float], size: Tuple[int, int]) -> Tuple[Tuple[float, float, float, float], bool]:
    """Clamp a half-open ``(y_min, x_min, y_stop, x_stop)`` box to ``[0, height] x [0, width]``.

    Returns the clamped box and whether any coordinate moved. A box wholly
    outside the image becomes a zero-area box on the nearest edge.
    """

    height, width = size
    limits = (height, width, height, width)
    clamped = tuple(min(max(value, 0.0), float(limit)) for value, limit in zip(box, limits))
    return clamped, clamped != tuple(box)  # type: ignore[return-value]


def _check_out_of_bounds(out_of_bounds: str) -> None:
    if out_of_bounds not in ("clip", "raise"):
        raise ValueError(f"out_of_bounds must be 'clip' or 'raise', got {out_of_bounds!r}")


def _realign_roi[R: RegionOfInterest](roi: R, source: Alignment, size: Tuple[int, int], target: Alignment,
                                      out_of_bounds: _OutOfBounds) -> Tuple[R, bool]:
    """Return a detached copy of ``roi`` realigned from ``source`` to ``target``, and whether it was clipped.

    ``roi`` itself is never changed; clipping applies to the copy's box only.
    """

    box = roi.coordinates
    clipped = False
    if out_of_bounds == "clip":
        box, clipped = _clamp_box(box, size)
    try:
        realigned = source.realign_box(box, size=size, half_open=True, target=target)
    except ValueError as error:
        raise ValueError(f"ROI {roi.roi_key!r} of image {roi.image_id!r} cannot be realigned: {error}") from error
    result = copy.deepcopy(roi)
    result.update(coordinates=realigned, coordinate_frame_id=_frame_label(target))
    return result, clipped


def _missing(value: Any) -> bool:
    if value is None or type(value).__name__ == "NAType":
        return True
    if isinstance(value, float) and value != value:
        return True
    return isinstance(value, str) and not value.strip()
