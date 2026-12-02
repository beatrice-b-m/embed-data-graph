"""Image-local regions of interest and intrinsic ROI geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Literal, Mapping, Optional, Tuple, Type, TypeVar, Union, overload

from embed_data_graph.core.entity import MutableEntity, Reference



if TYPE_CHECKING:
    from mammo_aligner import Alignment

    from embed_data_graph.clinical.exams import Exam
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.imaging.images import MammogramImage

FrameProvenance = Literal["source_supplied", "source_derived"]
"""Where an ROI's frame indices came from: ``"source_supplied"`` when EMBED
listed them (``ROI_frames``), ``"source_derived"`` when EMBED derived them from
depth (``ROI_depth_derived``). None means no frame facts were supplied."""

CoordinateBox = Tuple[float, float, float, float]
_RoiT = TypeVar("_RoiT", bound="RegionOfInterest")


@dataclass(frozen=True)
class Box:
    """Immutable half-open image geometry.

    A box keeps four numeric coordinates in ``[y_min, x_min, y_stop,
    x_stop]`` order.  Bounds and ordering are inspected by optional
    validation; construction preserves those raw facts.

    Attributes
    ----------
    y_min : float
        Top coordinate in pixels.
    x_min : float
        Left coordinate in pixels.
    y_stop : float
        Exclusive vertical stop in pixels.
    x_stop : float
        Exclusive horizontal stop in pixels.
    """

    y_min: float
    """Top coordinate in pixels."""
    x_min: float
    """Left coordinate in pixels."""
    y_stop: float
    """Exclusive vertical stop in pixels."""
    x_stop: float
    """Exclusive horizontal stop in pixels."""

    def __post_init__(self) -> None:
        for attribute, value in zip(
            ("y_min", "x_min", "y_stop", "x_stop"),
            _numeric_box((self.y_min, self.x_min, self.y_stop, self.x_stop)),
        ):
            object.__setattr__(self, attribute, value)

    def as_tuple(self) -> CoordinateBox:
        """Return (y_min, x_min, y_stop, x_stop) in pixels with exclusive stops."""

        return self.y_min, self.x_min, self.y_stop, self.x_stop


class RegionOfInterest(MutableEntity):
    """One mutable, image-local ROI.

    ``(image_id, roi_key)`` is the toolkit identity.  Source location fields
    are optional lookup aliases and do not participate in identity.

    Parameters
    ----------
    coordinates : Union[CoordinateBox, Box]
        Four numeric pixel coordinates (y_min, x_min, y_stop, x_stop), with
        exclusive stops. Numeric arity is checked; bounds/order require
        validate.
    image_id : str
        Explicit non-empty model image identifier, independent of source SOP
        identity; surrounding whitespace is stripped.
    roi_key : str
        Explicit non-empty ROI identifier scoped to image_id; equal boxes can
        have distinct keys. Surrounding whitespace is stripped.
    source_path : Optional[str], optional
        Optional physical source location alias. Does not identify the clinical
        object. Default: None.
    collection_position : Optional[int], optional
        Optional zero-based position in a supplied source ROI collection.
        Default: None.
    annotation_source : Optional[str], optional
        Origin of the annotation, such as manual or a model label; None means
        unknown. Default: None.
    confidence : Optional[float], optional
        Optional numeric confidence; converted to float. validate checks the
        finite 0–1 range. Default: None.
    coordinate_frame_id : Optional[str], optional
        Caller-defined coordinate frame label; None means unspecified. Default:
        None.
    source_coordinates : Optional[CoordinateBox], optional
        Optional original four-coordinate box, retained separately from
        canonical geometry. Default: None.
    source_coordinate_convention : Optional[str], optional
        Label describing source coordinates; inclusive_maxima is used by the
        EMBED conversion. Default: None.
    source_frame_indices : Tuple[int, ...], optional
        Supplied zero-based frame indices in original order. Empty means no
        frame facts, not all frames. Default: ().
    frame_provenance : {"source_supplied", "source_derived"} or None, optional
        Where the frame indices came from: listed by EMBED, or derived by EMBED
        from depth (see ``FrameProvenance``). The value is not checked at
        runtime. Default: None.
    frame_derivation_method : Optional[str], optional
        Optional method used to derive frame assignments; no depth is inferred
        here. Default: None.
    metadata : Optional[Mapping[str, Any]], optional
        Consumer metadata, shallow-copied into a mutable dict. Nested values
        remain shared. Default: None.

    Notes
    -----
    Geometry is stored as supplied; ordering, bounds and confidence range are
    checked by ``validate``. Changing ``image_id`` or ``roi_key`` of a
    registered ROI goes through its graph.

    Raises
    ------
    ValueError
        Wrong coordinate arity, blank image_id/roi_key or unparseable confidence.
    TypeError
        Coordinates are not iterable/numeric or confidence cannot become float."""

    coordinates: CoordinateBox
    """Four numeric pixel coordinates (y_min, x_min, y_stop, x_stop), with
    exclusive stops. Numeric arity is checked; bounds/order require validate.
    """
    image_id: str
    """Explicit non-empty model image identifier, independent of source SOP identity."""
    roi_key: str
    """Explicit non-empty ROI identifier scoped to image_id; equal boxes can have
    distinct keys.
    """
    source_path: Optional[str]
    """Optional physical source location alias. Does not identify the clinical
    object. Default: None.
    """
    collection_position: Optional[int]
    """Optional zero-based position in a supplied source ROI collection. Default: None."""
    annotation_source: Optional[str]
    """Origin of the annotation, such as manual or a model label; None means
    unknown. Default: None.
    """
    confidence: Optional[float]
    """Optional numeric confidence; converted to float. validate checks the finite
    0–1 range. Default: None.
    """
    coordinate_frame_id: Optional[str]
    """Caller-defined coordinate frame label; None means unspecified. Default: None."""
    source_coordinates: Optional[CoordinateBox]
    """Optional original four-coordinate box, retained separately from canonical
    geometry. Default: None.
    """
    source_coordinate_convention: Optional[str]
    """Label describing source coordinates; inclusive_maxima is used by the EMBED
    conversion. Default: None.
    """
    source_frame_indices: Tuple[int, ...]
    """Supplied zero-based frame indices in original order. Empty means no frame
    facts, not all frames. Default: ().
    """
    frame_provenance: Optional[FrameProvenance]
    """``"source_supplied"``, ``"source_derived"``, or None when no frame facts were supplied."""
    frame_derivation_method: Optional[str]
    """Optional method used to derive frame assignments; no depth is inferred here.
    Default: None.
    """
    metadata: Dict[str, Any]
    """Consumer metadata, shallow-copied into a mutable dict. Nested values remain
    shared. Default: None.
    """

    kind = "roi"
    __key_fields__ = ("image_id", "roi_key")
    _references = (Reference("image_id", "image"),)
    _alias_fields = frozenset({"source_path", "collection_position"})

    def __init__(
        self,
        coordinates: Union[CoordinateBox, Box],
        image_id: str,
        roi_key: str,
        *,
        source_path: Optional[str] = None,
        collection_position: Optional[int] = None,
        annotation_source: Optional[str] = None,
        confidence: Optional[float] = None,
        coordinate_frame_id: Optional[str] = None,
        source_coordinates: Optional[CoordinateBox] = None,
        source_coordinate_convention: Optional[str] = None,
        source_frame_indices: Tuple[int, ...] = (),
        frame_provenance: Optional[FrameProvenance] = None,
        frame_derivation_method: Optional[str] = None,
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> None:
        super().__init__()
        self.coordinates = _numeric_box(coordinates)
        self.image_id = image_id
        self.roi_key = roi_key
        self.source_path = source_path
        self.collection_position = collection_position
        self.annotation_source = annotation_source
        self.confidence = confidence
        self.coordinate_frame_id = coordinate_frame_id
        self.source_coordinates = source_coordinates
        self.source_coordinate_convention = source_coordinate_convention
        self.source_frame_indices = source_frame_indices
        self.frame_provenance = frame_provenance
        self.frame_derivation_method = frame_derivation_method
        self.metadata = dict(metadata or {})

    def _coerce(self, name: str, value: Any) -> Any:
        if name == "image_id":
            _require_image_id(value)
            return value.strip()
        elif name == "roi_key":
            _require_roi_key(value)
            return value.strip()
        elif name == "coordinates":
            return _numeric_box(value)
        elif name == "source_coordinates" and value is not None:
            return _numeric_box(value)
        elif name == "source_frame_indices":
            return tuple(value or ())
        elif name == "confidence" and value is not None:
            return float(value)
        elif name == "metadata":
            return dict(value or {})
        return value

    def _source_aliases(self, overrides: Mapping[str, Any]) -> Iterable[Tuple[str, Any, bool]]:
        """Yield the ``(source_path, collection_position)`` lookup when both are set."""

        if self._space_ids or "_space_ids" in overrides:
            yield from self._space_aliases(overrides)
        path = overrides.get("source_path", self.source_path)
        position = overrides.get("collection_position", self.collection_position)
        if path is not None and position is not None:
            yield "roi_source", (path, position), False

    @property
    def image(self) -> Optional["MammogramImage"]:
        """The image with this ``image_id`` if registered, else None."""

        graph = self.graph
        return graph.image(self.image_id) if graph is not None else None

    @property
    def exam(self) -> Optional["Exam"]:
        """The exam of this ROI's image if both are registered, else None."""

        image = self.image
        return image.exam if image is not None else None

    @property
    def patient(self) -> Optional["Patient"]:
        """The patient owning this ROI's exam if all are registered, else None."""

        exam = self.exam
        return exam.patient if exam is not None else None

    @classmethod
    @overload
    def from_embed_coordinates(
        cls: Type[_RoiT], coordinates: CoordinateBox, *, image_id: str, roi_key: str,
        source_path: Optional[str] = None, collection_position: Optional[int] = None,
        annotation_source: Optional[str] = None, confidence: Optional[float] = None,
        coordinate_frame_id: Optional[str] = None,
        source_frame_indices: Tuple[int, ...] = (),
        frame_provenance: Optional[FrameProvenance] = None,
        frame_derivation_method: Optional[str] = None,
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> _RoiT: ...

    @classmethod
    @overload
    def from_embed_coordinates(
        cls: Type[_RoiT], coordinates: CoordinateBox, **options: Any,
    ) -> _RoiT: ...

    @classmethod
    def from_embed_coordinates(
        cls: Type[_RoiT],
        coordinates: CoordinateBox,
        **options: Any,
    ) -> _RoiT:
        """Construct an ROI from EMBED inclusive pixel maxima.

        Parameters
        ----------
        coordinates : tuple of four numbers
            Source (y_min, x_min, y_max, x_max). Adds 1 to each maximum to produce
            canonical exclusive stops; retains the source coordinates unchanged.
        image_id, roi_key : str
            Required non-empty identity keywords forwarded to the constructor.
        source_path, collection_position, annotation_source, confidence, coordinate_frame_id
            Optional constructor keywords with the same defaults and meanings.
        source_frame_indices, frame_provenance, frame_derivation_method, metadata
            Optional constructor keywords with the same defaults and meanings.
        **options : Any
            Additional keywords forwarded to cls for subclass compatibility. Do not
            pass source_coordinates or source_coordinate_convention: this method
            supplies those values and duplicate keywords raise TypeError.

        Returns
        -------
        RegionOfInterest
            New standalone instance of cls, with convention "inclusive_maxima".

        Raises
        ------
        ValueError
            Wrong coordinate arity or blank identifiers.
        TypeError
            Non-numeric coordinates, missing required identity, duplicate generated
            keywords or constructor-rejected options.

        Examples
        --------
        >>> from embed_data_graph import RegionOfInterest
        >>> roi = RegionOfInterest.from_embed_coordinates(
        ...     (0, 0, 9, 19), image_id="I1", roi_key="0")
        >>> roi.coordinates
        (0.0, 0.0, 10.0, 20.0)
        >>> roi.area
        200.0
        """

        y_min, x_min, y_max, x_max = _numeric_box(coordinates)
        return cls(
            coordinates=(y_min, x_min, y_max + 1.0, x_max + 1.0),
            source_coordinates=(y_min, x_min, y_max, x_max),
            source_coordinate_convention="inclusive_maxima",
            **options,
        )

    @property
    def frame_indices(self) -> Tuple[int, ...]:
        """Return supplied frame facts without inferring depth."""

        return self.source_frame_indices

    @property
    def identity(self) -> Tuple[str, str]:
        """Semantic identity used for equality of addresses, independent of Python object identity."""

        return self.image_id, self.roi_key

    @property
    def y_min(self) -> float:
        """Top coordinate in pixels in the declared image frame."""

        return _numeric_box(self.coordinates)[0]

    @property
    def x_min(self) -> float:
        """Left coordinate in pixels in the declared image frame."""

        return _numeric_box(self.coordinates)[1]

    @property
    def y_stop(self) -> float:
        """Exclusive vertical stop in pixels (the box covers rows up to, not including, it)."""

        return _numeric_box(self.coordinates)[2]

    @property
    def x_stop(self) -> float:
        """Exclusive horizontal stop in pixels (the box covers columns up to, not including, it)."""

        return _numeric_box(self.coordinates)[3]

    @property
    def box(self) -> Box:
        """The coordinates as a half-open ``Box``."""

        return Box(*_numeric_box(self.coordinates))

    @property
    def height(self) -> float:
        """Vertical extent y_stop - y_min in pixels; invalid ordering can make it negative."""

        return self.y_stop - self.y_min

    @property
    def width(self) -> float:
        """Horizontal extent x_stop - x_min in pixels; invalid ordering can make it negative."""

        return self.x_stop - self.x_min

    @property
    def area(self) -> float:
        """Height times width in square pixels; geometry is not validated by this property."""

        return self.height * self.width

    @property
    def centroid(self) -> Tuple[float, float]:
        """Box center as (y, x) in pixel coordinates."""

        return (self.y_min + self.y_stop) / 2.0, (self.x_min + self.x_stop) / 2.0

    @property
    def in_bounds(self) -> Optional[bool]:
        """Whether the box lies within its image, ``[0, height] x [0, width]``.

        False when any coordinate is outside, which is common in EMBED; such
        a box is clamped by :meth:`realigned` with ``out_of_bounds="clip"``.
        None when the ROI has no registered image or the image's height or
        width is unknown (so a detached ``realigned()`` copy reads None).
        Reads the stored coordinates and changes nothing.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph, MammogramImage
        >>> graph = DatasetGraph()
        >>> image = graph.register(MammogramImage("I1", height=100, width=80))
        >>> image.add_roi(RegionOfInterest((10, 70, 30, 95), "I1", "0")).in_bounds
        False
        >>> RegionOfInterest((10, 70, 30, 95), "I1", "1").in_bounds is None
        True
        """

        image = self.image
        size = image.image_shape if image is not None else None
        if size is None:
            return None
        from embed_data_graph.imaging.alignment import _clamp_box

        return not _clamp_box(self.coordinates, size)[1]

    def realigned(self: _RoiT, target: Optional["Alignment"] = None, *,
                  out_of_bounds: Literal["clip", "raise"] = "clip") -> _RoiT:
        """Return a detached copy of this ROI with its box in ``target``'s frame.

        The single-ROI form of :meth:`MammogramImage.realigned`: the box is
        realigned from its image's ``alignment`` with mammo-aligner's
        ``realign_box(..., half_open=True, size=(height, width))``.

        Parameters
        ----------
        target : mammo_aligner.Alignment, optional
            The frame to realign into. Default None: ``Alignment.reference()``,
            chest wall on the left and superior (lateral for CC) at the top.
        out_of_bounds : {"clip", "raise"}, optional
            What to do when the box extends past its image (``in_bounds`` is
            False), which is common in EMBED. ``"clip"`` (the default) clamps
            the copy's box to ``[0, height] x [0, width]`` before realigning;
            a box wholly outside becomes a zero-area box on the nearest edge.
            ``"raise"`` raises ValueError naming the ROI. Keyword-only. Read
            ``in_bounds`` on this ROI to know whether the copy was clipped.

        Returns
        -------
        RegionOfInterest
            A new ROI with no graph, the same keys and source fields, half-open
            ``coordinates`` in the target frame, and ``coordinate_frame_id``
            set to the target frame label (such as ``"alignment:left,top"``).
            ``source_coordinates`` stay as EMBED gave them, in the stored
            frame. This ROI, including its stored coordinates, is not changed.

        Raises
        ------
        AlignmentUnknownError
            The image's alignment is unknown, or it is an MR image.
        ValueError
            The ROI has no registered image, the image's height or width is
            unknown, ``target`` or ``out_of_bounds`` is invalid, the ROI is
            labeled with a frame other than its image's, the box is inverted
            (a minimum above its stop), or it extends past the image under
            ``out_of_bounds="raise"``.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph, MammogramImage
        >>> graph = DatasetGraph()
        >>> image = graph.register(MammogramImage(
        ...     "I1", laterality="L", patient_orientation="('P', 'L')", height=100, width=80))
        >>> roi = image.add_roi(RegionOfInterest((10, 20, 30, 40), "I1", "0"))
        >>> moved = roi.realigned()
        >>> moved.coordinates, moved.coordinate_frame_id, roi.coordinates
        ((70.0, 40.0, 90.0, 60.0), 'alignment:left,top', (10.0, 20.0, 30.0, 40.0))
        >>> wide = image.add_roi(RegionOfInterest((10, 70, 30, 95), "I1", "wide"))
        >>> wide.in_bounds, wide.realigned().coordinates, wide.coordinates
        (False, (70.0, 0.0, 90.0, 10.0), (10.0, 70.0, 30.0, 95.0))
        """

        from mammo_aligner import Alignment

        from embed_data_graph.imaging import alignment as _alignment

        image = self.image
        if image is None:
            raise ValueError(f"ROI {self.roi_key!r} needs its image {self.image_id!r} in a graph to be realigned")
        source = image.alignment
        if source is None or not source.is_known:
            raise _alignment._unknown_error(image)
        target = target or Alignment.reference()
        if not target.is_known:
            raise ValueError(f"Cannot realign into an unknown alignment: {target}")
        size = image.image_shape
        if size is None:
            raise ValueError(f"Realigning ROI {self.roi_key!r} needs image {image.image_id!r}'s height and width")
        _alignment._check_out_of_bounds(out_of_bounds)
        _alignment._check_same_frame(self, image)
        return _alignment._realign_roi(self, source, size, target, out_of_bounds)[0]

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "roi_key": self.roi_key,
            "image_id": self.image_id,
            "source_path": self.source_path,
            "collection_position": self.collection_position,
            "coordinates": list(_numeric_box(self.coordinates)),
            "annotation_source": self.annotation_source,
            "confidence": self.confidence,
            "coordinate_frame_id": self.coordinate_frame_id,
            "source_coordinates": (
                list(_numeric_box(self.source_coordinates))
                if self.source_coordinates is not None
                else None
            ),
            "source_coordinate_convention": self.source_coordinate_convention,
            "frame_indices": list(self.frame_indices),
            "frame_provenance": self.frame_provenance,
            "frame_derivation_method": self.frame_derivation_method,
            "metadata": dict(self.metadata),
        }



def embed_box(coordinates: Union[CoordinateBox, Box], height: int, width: int) -> Optional[List[int]]:
    """Convert a half-open box to EMBED's inclusive ``[y_min, x_min, y_max, x_max]`` pixels.

    This is the one shared conversion for writing ROIs in EMBED's format; the
    inverse of :meth:`RegionOfInterest.from_embed_coordinates`. It covers every
    pixel the box touches:

    1. Values within 1e-6 of an integer are snapped to it (round-trip noise).
    2. Starts are floored; exclusive stops are ceiled and reduced by one.
    3. A zero-extent axis (a point or an axis-aligned line) covers the pixel
       containing it, as does an inverted axis (stop before start).
    4. The result is clipped to the image.

    Parameters
    ----------
    coordinates : Box or tuple of four numbers
        Half-open ``(y_min, x_min, y_stop, x_stop)`` in the image's pixel frame.
    height, width : int
        Image size in pixels (``Rows``, ``Columns``).

    Returns
    -------
    list of four int or None
        Inclusive EMBED coordinates. None when a coordinate is not finite or
        the box lies wholly outside the image; these are expected data
        outcomes, not errors.

    Raises
    ------
    TypeError
        Coordinates that are not numbers.

    Examples
    --------
    >>> embed_box((10, 20, 31, 51), 100, 100)
    [10, 20, 30, 50]
    >>> embed_box((10.2, 20.0, 30.5, 50.000_000_1), 100, 100)
    [10, 20, 30, 49]
    >>> embed_box((5, 5, 5, 5), 100, 100)
    [5, 5, 5, 5]
    >>> embed_box((200, 200, 300, 300), 100, 100) is None
    True
    """

    values = coordinates.as_tuple() if isinstance(coordinates, Box) else tuple(coordinates)
    if len(values) != 4:
        raise TypeError("embed_box needs four coordinates")
    if not all(math.isfinite(v) for v in values):
        return None
    y0, x0, y1, x1 = (round(v) if abs(v - round(v)) < 1e-6 else v for v in values)

    def axis(lo: float, hi: float, size: int) -> Tuple[int, int]:
        first = math.floor(lo)
        last = first if hi <= lo else math.ceil(hi) - 1
        return max(0, first), min(size - 1, last)

    (top, bottom), (left, right) = axis(y0, y1, height), axis(x0, x1, width)
    if top > bottom or left > right:
        return None
    return [int(top), int(left), int(bottom), int(right)]


def _numeric_box(value: Union[CoordinateBox, Box, Any]) -> CoordinateBox:
    if isinstance(value, Box):
        values = value.as_tuple()
    else:
        try:
            values = tuple(value)
        except TypeError as exc:
            raise TypeError("ROI coordinates must be an iterable of four numbers") from exc
    if len(values) != 4:
        raise ValueError("ROI coordinates must contain four values")
    try:
        return tuple(float(item) for item in values)  # type: ignore[return-value]
    except (TypeError, ValueError) as exc:
        raise TypeError("ROI coordinates must contain numeric values") from exc


def _require_image_id(image_id: str) -> None:
    if not isinstance(image_id, str) or not image_id.strip():
        raise ValueError("image_id must be a non-empty string")


def _require_roi_key(roi_key: str) -> None:
    if not isinstance(roi_key, str) or not roi_key.strip():
        raise ValueError("roi_key must be an explicit non-empty string")
