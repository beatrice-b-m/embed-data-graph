"""Mutable mammography image domain objects."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Literal, Mapping, Optional, Set, Tuple, TypeVar, TYPE_CHECKING, overload

from mammo_aligner import Alignment

from embed_data_graph.core.identity import Space, SpaceIds
from embed_data_graph.core.entity import MutableEntity, Reference
from embed_data_graph.core.graph import _ensure_graph
from embed_data_graph.imaging import alignment as _alignment
from embed_data_graph.imaging.alignment import RealignedImage
from embed_data_graph.core.primitives import (
    DbtForm,
    ImageModality,
    Laterality,
    PatientOrientation,
    ViewModification,
    ViewPosition,
)

if TYPE_CHECKING:
    from embed_data_graph.clinical.exams import Exam
    from embed_data_graph.clinical.patients import Patient
    from embed_data_graph.imaging.rois import RegionOfInterest

_PixelsT = TypeVar("_PixelsT")


ImageIdentityBasis = Literal["explicit", "sop", "locator", "row"]
"""The evidence an image's ``image_id`` was formed from, strongest first.

``"explicit"``
    A caller-supplied image ID. Never rekeyed by a load.
``"sop"``
    The image's SOP Instance UID column value; ``image_id`` is that UID.
``"locator"``
    No ID or SOP was available. ``image_id`` is an opaque hash of one whole
    recorded source path, never a parse of it. Stable for that exact path
    string; rekeyed to the SOP UID when a later load supplies one.
``"row"``
    No ID, SOP or path was available. ``image_id`` is an opaque hash of the
    source row's provenance (table, release and row position, or the
    caller's source key). It names that row only: do not persist it.
"""

IMAGE_IDENTITY_BASES: Tuple[ImageIdentityBasis, ...] = ("explicit", "sop", "locator", "row")
"""Every ``ImageIdentityBasis``, strongest evidence first."""


class MammogramImage(MutableEntity):
    """Mutable metadata for one mammography image.

    ``image_id`` is the toolkit identity.  Source SOP identity and source
    locations are optional aliases.  No source path parsing occurs in this
    class.

    Parameters
    ----------
    image_id : str
        Explicit non-empty model image identifier, independent of source SOP
        identity; surrounding whitespace is stripped.
    laterality : Laterality, optional
        Breast side. Coercible values are normalized; unknown values become
        UNKNOWN where coercion is supported. Default: Laterality.UNKNOWN.
    view_position : ViewPosition, optional
        Mammography projection; UNKNOWN when unavailable or unrecognized.
        Collapses source views it has no member for (such as LMO, FB and
        SIO) to UNKNOWN, so give orientation tools ``source_view_position``
        instead. Default: ViewPosition.UNKNOWN.
    source_paths : Optional[Iterable[str]], optional
        Location aliases, copied into a set. No files are opened; ordering is
        not meaningful. Default: None.
    modality : ImageModality, optional
        Acquisition/derived image modality; UNKNOWN when unavailable or
        unrecognized. Default: ImageModality.UNKNOWN.
    source_sop_instance_uid : Optional[str], optional
        Original DICOM SOP identity; independent of model image_id. None means
        unknown. Default: None.
    identity_basis : Optional[ImageIdentityBasis], optional
        The evidence ``image_id`` was formed from: ``"explicit"``, ``"sop"``,
        ``"locator"`` or ``"row"`` (see ``ImageIdentityBasis``). Default
        None infers it: ``"sop"`` when ``image_id`` equals
        ``source_sop_instance_uid``, else ``"explicit"``. ``load_embed``
        always sets it. ``"locator"`` and ``"row"`` IDs are provisional.
    source_modality : Optional[str], optional
        Unnormalized source modality label; None means absent. Default: None.
    derived_image_type : Optional[str], optional
        Source description of derived image type; None means absent. Default:
        None.
    height : Optional[int], optional
        Stored-frame height in pixels, the DICOM ``Rows`` of the file as
        stored, not of any reoriented or aligned view; None means unknown. No
        pixel buffer is allocated. Default: None.
    width : Optional[int], optional
        Stored-frame width in pixels, the DICOM ``Columns``; same frame as
        ``height``. None means unknown. Default: None.
    frame_count : Optional[int], optional
        Number of frames in the file; None means unknown. ``load_embed``
        reads DICOM ``NumberOfFrames`` when populated, otherwise a DBT
        image's ``ImagesInAcquisition`` (the V1c frame count). It stays None
        for DBT rows whose ``ImagesInAcquisition`` is not the file's frame
        count (1, as GE DBT writes it; Siemens one-file-per-slice DBT), with
        an ``unknown_frame_count`` issue. ROI frame indices are zero-based and
        less than this count. Default: None.
    accession_number : Optional[str], optional
        Non-empty exam accession identifying the clinical examination. Default:
        None.
    patient_id : Optional[str], optional
        Patient identifier. Non-empty text; source patient claims and assigned
        exam ownership are separate facts. Default: None.
    study_instance_uid : Optional[str], optional
        DICOM study identifier; None means absent. Default: None.
    series_instance_uid : Optional[str], optional
        DICOM series identifier; None means absent. Default: None.
    patient_orientation : Optional[PatientOrientation], optional
        DICOM row/column orientation; None means absent. Default: None.
    coordinate_frame_id : Optional[str], optional
        Caller-defined coordinate frame label; None means unspecified. Default:
        None.
    metadata : Optional[Mapping[str, Any]], optional
        Consumer metadata, shallow-copied into a mutable dict. Nested values
        remain shared. Default: None.
    manufacturer : Optional[str], optional
        Acquisition device manufacturer as recorded; None means absent.
        Default: None.
    series_description : Optional[str], optional
        Free-text series description written by the modality; not a
        controlled vocabulary. Default: None.
    dicom_image_type : Optional[str], optional
        Source DICOM ImageType as backslash text (``ORIGINAL\\PRIMARY``);
        ``load_embed`` joins a list, tuple or array input with ``\\`` so every
        input format gives the same text. ``image_type_values`` splits it.
        The raw cell stays in ``source_values``. Default: None.
    view_modifier : Optional[str], optional
        Source view-modifier code meaning, such as a spot or magnification
        modifier; None means none is represented. Default: None.
    spot_magnification : Optional[bool], optional
        Derived spot-compression or magnification flag. Only True is a
        determination; None is not a negative one. Default: None.
    source_view_position : Optional[str], optional
        The view-position text as supplied, trimmed and uppercased, before
        coercion to ``view_position``; None when no view tag was supplied.
        It keeps every source view, so it is the value to give orientation
        tools such as mammo-aligner (DICOM ``ViewPosition``). Default: None.
    images_in_acquisition : Optional[int], optional
        DICOM ``ImagesInAcquisition`` as recorded, for every image type. On
        DBT images ``load_embed`` also uses it as ``frame_count``; read
        ``frame_count`` for the stack depth. Default: None.
    pixel_spacing : Optional[Tuple[float, float]], optional
        DICOM ``PixelSpacing`` as ``(row, column)`` mm in the stored frame;
        None when absent. Default: None.
    imager_pixel_spacing : Optional[Tuple[float, float]], optional
        DICOM ``ImagerPixelSpacing``, ``(row, column)`` mm at the detector in
        the stored frame; None when absent. Default: None.
    breast_implant_present : Optional[bool], optional
        DICOM ``BreastImplantPresent``. None means not recorded, never False.
        Default: None.
    bits_stored : Optional[int], optional
        DICOM ``BitsStored``. Default: None.
    series_number : Optional[int], optional
        DICOM ``SeriesNumber`` as recorded; sources write sentinels such as
        -1 and 999999999. Default: None.
    instance_number : Optional[int], optional
        DICOM ``InstanceNumber``. Default: None.
    body_part_thickness : Optional[float], optional
        DICOM ``BodyPartThickness``, compressed breast thickness in mm, as
        recorded (0 occurs). Default: None.
    compression_force : Optional[float], optional
        DICOM ``CompressionForce`` in newtons, as recorded (0 occurs).
        Default: None.
    slice_thickness : Optional[float], optional
        DICOM ``SliceThickness`` in mm. Default: None.
    spacing_between_slices : Optional[float], optional
        DICOM ``SpacingBetweenSlices`` in mm. Default: None.

    Notes
    -----
    ``rois`` are resolved by the owning graph from the ROIs' ``image_id``; an
    image without a graph has none. Images are indexed by source SOP UID
    (unique within a graph) and by path. No pixels are loaded.

    Raises
    ------
    ValueError
        Blank image_id, incompatible ROI identity, invalid orientation arity
        or an unknown identity_basis."""

    image_id: str
    """Explicit non-empty model image identifier, independent of source SOP identity."""
    laterality: Laterality
    """Breast side. Coercible values are normalized; unknown values become UNKNOWN
    where coercion is supported. Default: Laterality.UNKNOWN.
    """
    view_position: ViewPosition
    """Mammography projection; UNKNOWN when unavailable or unrecognized. Default:
    ViewPosition.UNKNOWN.
    """
    source_paths: Set[str]
    """Location aliases, copied into a set. No files are opened; ordering is not
    meaningful. Default: None.
    """
    modality: ImageModality
    """Acquisition/derived image modality; UNKNOWN when unavailable or
    unrecognized. Default: ImageModality.UNKNOWN.
    """
    source_sop_instance_uid: Optional[str]
    """Original DICOM SOP identity; independent of model image_id. None means
    unknown. Default: None.
    """
    identity_basis: ImageIdentityBasis
    """The evidence ``image_id`` was formed from; ``"locator"`` and ``"row"``
    IDs are provisional and may be rekeyed by a later load."""
    source_modality: Optional[str]
    """Unnormalized source modality label; None means absent. Default: None."""
    derived_image_type: Optional[str]
    """Source description of derived image type; None means absent. Default: None."""
    height: Optional[int]
    """Stored-frame height (DICOM ``Rows``), not an aligned shape; None means unknown."""
    width: Optional[int]
    """Stored-frame width (DICOM ``Columns``), not an aligned shape; None means unknown."""
    frame_count: Optional[int]
    """Frames in the file: ``NumberOfFrames``, else a DBT image's ``ImagesInAcquisition``; None if unknown."""
    accession_number: Optional[str]
    """Non-empty exam accession identifying the clinical examination. Default: None."""
    patient_id: Optional[str]
    """Patient identifier. Non-empty text; source patient claims and assigned exam
    ownership are separate facts. Default: None.
    """
    study_instance_uid: Optional[str]
    """DICOM study identifier; None means absent. Default: None."""
    series_instance_uid: Optional[str]
    """DICOM series identifier; None means absent. Default: None."""
    patient_orientation: Optional[PatientOrientation]
    """DICOM row/column orientation; None means absent. Default: None."""
    coordinate_frame_id: Optional[str]
    """Caller-defined coordinate frame label; None means unspecified. Default: None."""
    metadata: Dict[str, Any]
    """Consumer metadata, shallow-copied into a mutable dict. Nested values remain
    shared. Default: None.
    """
    manufacturer: Optional[str]
    """Acquisition device manufacturer as recorded; None means absent."""
    series_description: Optional[str]
    """Free-text series description written by the modality."""
    dicom_image_type: Optional[str]
    """Source DICOM ImageType as backslash text; ``image_type_values`` splits it."""
    view_modifier: Optional[str]
    """Source view-modifier code meaning; None means none is represented."""
    spot_magnification: Optional[bool]
    """Derived spot or magnification flag; None is not a negative determination."""
    source_view_position: Optional[str]
    """View-position text as supplied, trimmed and uppercased; None when absent.
    Pass this, not ``view_position``, to orientation tools."""
    images_in_acquisition: Optional[int]
    """DICOM ``ImagesInAcquisition`` as recorded; ``frame_count`` is the stack depth to read."""
    pixel_spacing: Optional[Tuple[float, float]]
    """DICOM ``PixelSpacing``, ``(row, column)`` mm in the stored frame; None when absent."""
    imager_pixel_spacing: Optional[Tuple[float, float]]
    """DICOM ``ImagerPixelSpacing``, ``(row, column)`` mm in the stored frame; None when absent."""
    breast_implant_present: Optional[bool]
    """DICOM ``BreastImplantPresent``; None is not a negative determination."""
    bits_stored: Optional[int]
    """DICOM ``BitsStored``."""
    series_number: Optional[int]
    """DICOM ``SeriesNumber`` as recorded, sentinels included."""
    instance_number: Optional[int]
    """DICOM ``InstanceNumber``."""
    body_part_thickness: Optional[float]
    """DICOM ``BodyPartThickness`` in mm, as recorded."""
    compression_force: Optional[float]
    """DICOM ``CompressionForce`` in newtons, as recorded."""
    slice_thickness: Optional[float]
    """DICOM ``SliceThickness`` in mm."""
    spacing_between_slices: Optional[float]
    """DICOM ``SpacingBetweenSlices`` in mm."""

    kind = "image"
    __key_fields__ = ("image_id",)
    _references = (Reference("accession_number", "exam"),)

    def _primary_ids(self, space: Space) -> SpaceIds:
        return SpaceIds(space, patient_id=self.patient_id, accession=self.accession_number,
                        sop_instance_uid=self.source_sop_instance_uid, paths=frozenset(self.source_paths),
                        study_instance_uid=self.study_instance_uid, series_instance_uid=self.series_instance_uid)
    _alias_fields = frozenset({"source_sop_instance_uid", "source_paths"})

    def __init__(
        self,
        image_id: str,
        laterality: Laterality = Laterality.UNKNOWN,
        view_position: ViewPosition = ViewPosition.UNKNOWN,
        source_paths: Optional[Iterable[str]] = None,
        *,
        modality: ImageModality = ImageModality.UNKNOWN,
        source_sop_instance_uid: Optional[str] = None,
        identity_basis: Optional[ImageIdentityBasis] = None,
        source_modality: Optional[str] = None,
        derived_image_type: Optional[str] = None,
        height: Optional[int] = None,
        width: Optional[int] = None,
        frame_count: Optional[int] = None,
        accession_number: Optional[str] = None,
        patient_id: Optional[str] = None,
        study_instance_uid: Optional[str] = None,
        series_instance_uid: Optional[str] = None,
        patient_orientation: Optional[PatientOrientation] = None,
        coordinate_frame_id: Optional[str] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        manufacturer: Optional[str] = None,
        series_description: Optional[str] = None,
        dicom_image_type: Optional[str] = None,
        view_modifier: Optional[str] = None,
        spot_magnification: Optional[bool] = None,
        source_view_position: Optional[str] = None,
        images_in_acquisition: Optional[int] = None,
        pixel_spacing: Optional[Tuple[float, float]] = None,
        imager_pixel_spacing: Optional[Tuple[float, float]] = None,
        breast_implant_present: Optional[bool] = None,
        bits_stored: Optional[int] = None,
        series_number: Optional[int] = None,
        instance_number: Optional[int] = None,
        body_part_thickness: Optional[float] = None,
        compression_force: Optional[float] = None,
        slice_thickness: Optional[float] = None,
        spacing_between_slices: Optional[float] = None,
    ) -> None:
        super().__init__()
        self.image_id = image_id
        self.laterality = laterality
        self.view_position = view_position
        self.modality = modality
        self.source_sop_instance_uid = source_sop_instance_uid
        self.identity_basis = identity_basis if identity_basis is not None else (
            "sop" if source_sop_instance_uid is not None and self.image_id == source_sop_instance_uid
            else "explicit")
        self.source_paths = _source_path_set(source_paths)
        self.source_modality = source_modality
        self.derived_image_type = derived_image_type
        self.height = height
        self.width = width
        self.frame_count = frame_count
        self.accession_number = accession_number
        self.patient_id = patient_id
        self.study_instance_uid = study_instance_uid
        self.series_instance_uid = series_instance_uid
        self.patient_orientation = patient_orientation
        self.coordinate_frame_id = coordinate_frame_id
        self.metadata = dict(metadata or {})
        self.manufacturer = manufacturer
        self.series_description = series_description
        self.dicom_image_type = dicom_image_type
        self.view_modifier = view_modifier
        self.spot_magnification = spot_magnification
        self.source_view_position = source_view_position
        self.images_in_acquisition = images_in_acquisition
        self.pixel_spacing = pixel_spacing
        self.imager_pixel_spacing = imager_pixel_spacing
        self.breast_implant_present = breast_implant_present
        self.bits_stored = bits_stored
        self.series_number = series_number
        self.instance_number = instance_number
        self.body_part_thickness = body_part_thickness
        self.compression_force = compression_force
        self.slice_thickness = slice_thickness
        self.spacing_between_slices = spacing_between_slices

    def _coerce(self, name: str, value: Any) -> Any:
        if name == "image_id":
            _require_image_id(value)
            return value.strip()
        elif name == "laterality":
            return Laterality.coerce(value)
        elif name == "view_position":
            return ViewPosition.coerce(value)
        elif name == "modality":
            return ImageModality.coerce(value)
        elif name == "patient_orientation" and value is not None:
            return PatientOrientation.coerce(value)
        elif name == "identity_basis":
            if value not in IMAGE_IDENTITY_BASES:
                raise ValueError(f"identity_basis must be one of {', '.join(IMAGE_IDENTITY_BASES)}")
            return value
        elif name == "source_paths":
            return _source_path_set(value)
        elif name == "metadata":
            return dict(value or {})
        elif name in {"spot_magnification", "breast_implant_present"} and value is not None \
                and not isinstance(value, bool):
            raise TypeError(f"{name} must be a bool or None")
        elif name in {"pixel_spacing", "imager_pixel_spacing"} and value is not None:
            return _spacing_pair(name, value)
        elif name == "source_view_position" and value is not None:
            return str(value).strip().upper() or None
        return value

    def _source_aliases(self, overrides: Mapping[str, Any]) -> Iterable[Tuple[str, Any, bool]]:
        """Yield ``(index, alias, unique)`` lookups for this image."""

        def value(name: str) -> Any:
            return overrides.get(name, getattr(self, name))

        if self._space_ids or "_space_ids" in overrides:
            yield from self._space_aliases(overrides)
        uid = value("source_sop_instance_uid")
        if uid:
            yield "sop", uid, True
        for path in value("source_paths"):
            yield "path", path, False

    @property
    def identity(self) -> str:
        """Return ``image_id``."""

        return self.image_id

    @property
    def source_path(self) -> Optional[str]:
        """The lexicographically first source path, or None."""

        return min(self.source_paths) if self.source_paths else None

    @property
    def exam(self) -> Optional["Exam"]:
        """The exam with this accession if registered, else None."""

        graph = self.graph
        return graph.exam(self.accession_number) if graph is not None and self.accession_number else None

    @property
    def patient(self) -> Optional["Patient"]:
        """The patient owning this image's exam if both are registered, else None."""

        exam = self.exam
        return exam.patient if exam is not None else None

    @property
    def rois(self) -> Tuple["RegionOfInterest", ...]:
        """Regions of interest on this image."""

        graph = self.graph
        return graph.children(self, "roi") if graph is not None else ()

    def add_roi(self, roi: "RegionOfInterest") -> "RegionOfInterest":
        """Attach an ROI with this image's ``image_id`` and return it.

        Raises
        ------
        ValueError
            The ROI names another image, or its key is already taken.
        """

        return _ensure_graph(self).attach(self, roi)

    @property
    def image_shape(self) -> Optional[Tuple[int, int]]:
        """(height, width) in pixels, or None unless both dimensions are supplied."""

        if self.height is None or self.width is None:
            return None
        return self.height, self.width

    @property
    def alignment(self) -> Optional[Alignment]:
        """Where the anatomy sits in the stored pixel array, or None for MR.

        A ``mammo_aligner.Alignment`` giving the edge that holds the chest
        wall and the edge that holds the superior side (lateral for CC-type
        views). Computed on each read by ``Alignment.from_metadata`` in its
        own order: Patient Orientation, then Field of View rotation and flip,
        then Image Orientation (Patient) cosines.

        The inputs are the typed attributes ``patient_orientation``,
        ``laterality``, ``source_view_position`` and ``manufacturer``, then
        the raw ``source_values`` columns of the DICOM keywords
        (``PatientOrientation``, ``ImageLateralityFinal``, ``ImageLaterality``,
        ``Laterality``, ``ViewPosition``, ``Manufacturer``,
        ``FieldOfViewRotation``, ``FieldOfViewHorizontalFlip``,
        ``ImageOrientationPatient``). EMBED stores Patient Orientation as
        tuple text such as ``"('P', 'L')"``, which the aligner reads. A
        column whose sources conflict counts as missing.

        An unknown alignment (``alignment.is_known`` is False) is expected for
        some images, such as GE Pristina DBT in v1, Fuji images without
        Patient Orientation and Siemens DBT slices; it is not a load error.
        Only :meth:`realigned` raises for it. Images whose
        ``source_modality`` is ``MR`` have no mammographic alignment: None.

        Examples
        --------
        >>> image = MammogramImage("I1", laterality="L", patient_orientation="('P', 'L')")
        >>> str(image.alignment)
        'chest wall right, superior bottom'
        >>> MammogramImage("I2").alignment.is_known
        False
        """

        if _alignment._is_mr(self):
            return None
        record, _ = _alignment._alignment_inputs(self)
        return Alignment.from_metadata(record)

    @overload
    def realigned(self, pixels: None = None, target: Optional[Alignment] = None, *,
                  out_of_bounds: Literal["clip", "raise"] = "clip") -> RealignedImage[None]: ...

    @overload
    def realigned(self, pixels: _PixelsT, target: Optional[Alignment] = None, *,
                  out_of_bounds: Literal["clip", "raise"] = "clip") -> RealignedImage[_PixelsT]: ...

    def realigned(self, pixels: Any = None, target: Optional[Alignment] = None, *,
                  out_of_bounds: Literal["clip", "raise"] = "clip") -> RealignedImage[Any]:
        """Return this image's pixels, ROIs, shape and spacing in ``target``'s frame.

        Parameters
        ----------
        pixels : array, optional
            The image's pixels in the stored frame, with ``(rows, columns)``
            as the last two axes, so DBT ``(frames, rows, columns)`` works.
            Any object with ``shape``, ``swapaxes`` and NumPy slicing. None
            (the default) realigns only the geometry and ROIs, which needs no
            pixel data.
        target : mammo_aligner.Alignment, optional
            The frame to realign into. Default None: ``Alignment.reference()``,
            chest wall on the left and superior (lateral for CC) at the top.
        out_of_bounds : {"clip", "raise"}, optional
            What to do with an ROI box that extends past ``[0, height] x
            [0, width]``, which is common in EMBED. ``"clip"`` (the default)
            clamps the copy's box to the image before realigning it and lists
            the ROI in ``clipped_rois``; a box wholly outside the image becomes
            a zero-area box on the nearest edge. ``"raise"`` raises ValueError
            naming the ROI. Keyword-only.

        Returns
        -------
        RealignedImage
            A snapshot with ``pixels`` (a NumPy view, or None), ``rois`` (detached
            copies in the target frame, labeled with its
            ``coordinate_frame_id``), ``shape`` and ``pixel_spacing``
            (swapped when the realignment transposes), ``alignment`` (the
            target), ``transform`` and ``clipped_rois`` (keys of the ROIs
            that were clamped to the image). The image and its ROIs, including
            their stored coordinates, are not changed.

        Raises
        ------
        AlignmentUnknownError
            This image's alignment is unknown or it is an MR image. The
            error names the missing inputs.
        ValueError
            ``target`` is unknown; ``pixels`` do not match the stored
            ``height``/``width``; the image has ROIs but no known shape;
            ``out_of_bounds`` is not ``"clip"`` or ``"raise"``; or an ROI box
            is inverted (a minimum above its stop), extends past the image
            under ``"raise"``, or is labeled with a frame other than the
            image's (the error names the ROI).

        Notes
        -----
        ROIs are realigned with mammo-aligner's
        ``realign_box(..., half_open=True, size=(height, width))``, so a flip
        maps ``v`` to ``n - v`` on their half-open coordinates.

        Examples
        --------
        >>> from embed_data_graph import DatasetGraph, RegionOfInterest
        >>> graph = DatasetGraph()
        >>> image = graph.register(MammogramImage(
        ...     "I1", laterality="L", patient_orientation="('P', 'L')", height=100, width=80))
        >>> _ = image.add_roi(RegionOfInterest((10, 20, 30, 40), "I1", "0"))
        >>> view = image.realigned()
        >>> view.transform, view.shape, view.coordinate_frame_id
        ((False, True, True), (100, 80), 'alignment:left,top')
        >>> view.rois[0].coordinates
        (70.0, 40.0, 90.0, 60.0)
        >>> _ = image.add_roi(RegionOfInterest((10, 70, 30, 95), "I1", "wide"))
        >>> view = image.realigned()
        >>> view.clipped_rois, view.rois[1].coordinates
        (('wide',), (70.0, 0.0, 90.0, 10.0))
        """

        source = self.alignment
        if source is None or not source.is_known:
            raise _alignment._unknown_error(self)
        target = target or Alignment.reference()
        if not target.is_known:
            raise ValueError(f"Cannot realign into an unknown alignment: {target}")
        transpose, flip_x, flip_y = source.transform(target)
        size = self.image_shape
        realigned_pixels = None
        if pixels is not None:
            stored = tuple(pixels.shape[-2:])
            if size is not None and stored != size:
                raise ValueError(f"pixels have shape {stored} but image {self.image_id!r} is {size}")
            size = size or (int(stored[0]), int(stored[1]))
            realigned_pixels = source.realign_image(pixels, target)
        label = _alignment._frame_label(target)
        rois = self.rois
        _alignment._check_out_of_bounds(out_of_bounds)
        copies: List["RegionOfInterest"] = []
        clipped: List[str] = []
        if rois:
            if size is None:
                raise ValueError(f"Realigning the ROIs of image {self.image_id!r} needs its height and width")
            for roi in rois:
                _alignment._check_same_frame(roi, self)
            for roi in rois:
                moved, was_clipped = _alignment._realign_roi(roi, source, size, target, out_of_bounds)
                copies.append(moved)
                if was_clipped:
                    clipped.append(roi.roi_key)
        spacing = self._stored_pixel_spacing()
        if transpose:
            size = (size[1], size[0]) if size is not None else None
            spacing = (spacing[1], spacing[0]) if spacing is not None else None
        return RealignedImage(self, realigned_pixels, tuple(copies), size, spacing, target,
                              (transpose, flip_x, flip_y), label, tuple(clipped))

    def _stored_pixel_spacing(self) -> Optional[Tuple[float, float]]:
        """``(row, column)`` pixel spacing in mm in the stored frame, or None.

        ``pixel_spacing`` when present, else ``imager_pixel_spacing`` (GE 2D
        images carry only the detector spacing), else None.
        """

        return self.pixel_spacing if self.pixel_spacing is not None else self.imager_pixel_spacing

    @property
    def image_type_values(self) -> Tuple[str, ...]:
        r"""The values of ``dicom_image_type``, split on the DICOM separator ``\``.

        Empty when ``dicom_image_type`` is None. ``load_embed`` stores
        ``ImageType`` as backslash text whatever its input format (text, list,
        tuple or array), so this tuple is the same for each. Values are
        stripped and keep their case.

        Examples
        --------
        >>> MammogramImage("I", dicom_image_type="ORIGINAL\\PRIMARY\\TOMO_PROJ").image_type_values
        ('ORIGINAL', 'PRIMARY', 'TOMO_PROJ')
        """

        if self.dicom_image_type is None:
            return ()
        return tuple(part.strip() for part in self.dicom_image_type.split("\\"))

    @property
    def is_dbt(self) -> bool:
        """True exactly when modality is ImageModality.DBT; no inference from frame count."""

        return self.modality is ImageModality.DBT

    @property
    def dbt_form(self) -> Optional[DbtForm]:
        """Projection or reconstruction for a DBT image; None for other images.

        Read from words in ``series_description`` (PROJ, PROJECTION; RECON,
        RECONSTRUCTION, RECONSTRUCTED, SLICES, VOLUME) and in the tokens of
        ``dicom_image_type`` (such as TOMO_PROJ). When exactly one form is
        named, that is the form; naming both, or the two sources disagreeing,
        is UNKNOWN. Hologic projections always name a projection in their
        series description, so a Hologic DBT image whose series description
        names neither form, such as ``L MLO Breast Tomosynthesis Image``, is a
        RECONSTRUCTION. Other manufacturers word their series differently, so
        theirs stay UNKNOWN unless a form is named, as does an image without a
        series description.

        Examples
        --------
        >>> MammogramImage("I", modality="3D", series_description="L CC Tomosynthesis Projection").dbt_form
        <DbtForm.PROJECTION: 'PROJECTION'>
        >>> MammogramImage("I", modality="3D", manufacturer="HOLOGIC, Inc.",
        ...                series_description="L MLO Breast Tomosynthesis Image").dbt_form
        <DbtForm.RECONSTRUCTION: 'RECONSTRUCTION'>
        """

        if not self.is_dbt:
            return None
        words = set(_words(self.series_description)) | set(_words(self.dicom_image_type))
        projection, reconstruction = bool(words & _PROJECTION_WORDS), bool(words & _RECONSTRUCTION_WORDS)
        if projection or reconstruction:
            if projection and reconstruction:
                return DbtForm.UNKNOWN
            return DbtForm.PROJECTION if projection else DbtForm.RECONSTRUCTION
        hologic = (self.manufacturer or "").strip().upper().startswith("HOLOGIC")
        return DbtForm.RECONSTRUCTION if hologic and self.series_description else DbtForm.UNKNOWN

    @property
    def view_modification(self) -> ViewModification:
        """Whether this image's view is a standard or a modified acquisition.

        MODIFIED when ``spot_magnification`` is True, a ``view_modifier`` is
        represented, or ``source_view_position`` carries words besides the base
        view and side (such as ``SPOT CC``). Otherwise UNKNOWN when the view is
        unknown and STANDARD when it is known. STANDARD means no modification is
        represented; the spot flag records only affirmative determinations.
        A modified view is never standard CC or MLO coverage.
        """

        modifier = (self.view_modifier or "").strip()
        if self.spot_magnification is True or modifier:
            return ViewModification.MODIFIED
        extra = [
            word
            for word in _words(self.source_view_position)
            if word not in _VIEW_WORDS and word not in _SIDE_WORDS and not _SIDE_VIEW.fullmatch(word)
        ]
        if extra:
            return ViewModification.MODIFIED
        if self.view_position is ViewPosition.UNKNOWN:
            return ViewModification.UNKNOWN
        return ViewModification.STANDARD

    @property
    def recovered_laterality(self) -> Laterality:
        """``laterality``, or when it is UNKNOWN the side parsed from ``series_description``.

        A value parsed from the series description is recovered, not recorded:
        it is used only when the laterality tag gave none, and a description
        naming no side, or both sides, leaves it UNKNOWN. ``laterality`` itself
        is never changed.
        """

        if self.laterality is not Laterality.UNKNOWN:
            return self.laterality
        return _series_side_and_view(self.series_description)[0]

    @property
    def recovered_view_position(self) -> ViewPosition:
        """``view_position``, or when no view tag was supplied the view parsed from ``series_description``.

        A populated view tag is never overridden, even when it did not coerce to
        a known view; a description naming no view, or several, leaves it
        UNKNOWN. ``view_position`` itself is never changed.
        """

        if self.view_position is not ViewPosition.UNKNOWN or self.source_view_position is not None:
            return self.view_position
        return _series_side_and_view(self.series_description)[1]

    def _to_dict_data(self) -> Dict[str, Any]:
        return {
            "image_id": self.image_id,
            "accession_number": self.accession_number,
            "patient_id": self.patient_id,
            "source_sop_instance_uid": self.source_sop_instance_uid,
            "source_paths": self.source_paths,
            "laterality": self.laterality,
            "view_position": self.view_position,
            "modality": self.modality,
            "source_modality": self.source_modality,
            "derived_image_type": self.derived_image_type,
            "height": self.height,
            "width": self.width,
            "frame_count": self.frame_count,
            "study_instance_uid": self.study_instance_uid,
            "series_instance_uid": self.series_instance_uid,
            "patient_orientation": (
                list(self.patient_orientation.as_tuple()) if self.patient_orientation is not None else None
            ),
            "coordinate_frame_id": self.coordinate_frame_id,
            "manufacturer": self.manufacturer,
            "series_description": self.series_description,
            "dicom_image_type": self.dicom_image_type,
            "view_modifier": self.view_modifier,
            "spot_magnification": self.spot_magnification,
            "source_view_position": self.source_view_position,
            "images_in_acquisition": self.images_in_acquisition,
            "pixel_spacing": list(self.pixel_spacing) if self.pixel_spacing is not None else None,
            "imager_pixel_spacing": (list(self.imager_pixel_spacing)
                                     if self.imager_pixel_spacing is not None else None),
            "breast_implant_present": self.breast_implant_present,
            "bits_stored": self.bits_stored,
            "series_number": self.series_number,
            "instance_number": self.instance_number,
            "body_part_thickness": self.body_part_thickness,
            "compression_force": self.compression_force,
            "slice_thickness": self.slice_thickness,
            "spacing_between_slices": self.spacing_between_slices,
            "metadata": self.metadata,
        }


def _spacing_pair(name: str, value: Any) -> Tuple[float, float]:
    """Return ``value`` as a ``(row, column)`` pair of floats; ValueError otherwise."""

    try:
        if isinstance(value, (str, bytes)):
            raise TypeError
        row, column = (float(part) for part in value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a (row, column) pair of numbers or None, not {value!r}") from None
    return row, column


_VIEW_WORDS = frozenset(member.value for member in ViewPosition if member is not ViewPosition.UNKNOWN)
_SIDE_WORDS = {"L": Laterality.LEFT, "LT": Laterality.LEFT, "LEFT": Laterality.LEFT,
               "R": Laterality.RIGHT, "RT": Laterality.RIGHT, "RIGHT": Laterality.RIGHT}
_PROJECTION_WORDS = frozenset({"PROJ", "PROJECTION", "PROJECTIONS"})
_RECONSTRUCTION_WORDS = frozenset({"RECON", "RECONSTRUCTION", "RECONSTRUCTIONS", "RECONSTRUCTED", "SLICE", "SLICES", "VOLUME"})
_SIDE_VIEW = re.compile(r"(L|R)(XCCL|MLO|CC|ML|LM)")


def _words(text: Optional[str]) -> Tuple[str, ...]:
    return tuple(re.findall(r"[A-Z0-9]+", (text or "").upper()))


def _series_side_and_view(text: Optional[str]) -> Tuple[Laterality, ViewPosition]:
    """Best-effort side and view named by a series description; UNKNOWN unless exactly one."""

    sides: Set[Laterality] = set()
    views: Set[ViewPosition] = set()
    for word in _words(text):
        joined = _SIDE_VIEW.fullmatch(word)
        if word in _SIDE_WORDS:
            sides.add(_SIDE_WORDS[word])
        elif word in _VIEW_WORDS:
            views.add(ViewPosition(word))
        elif joined:
            sides.add(_SIDE_WORDS[joined.group(1)])
            views.add(ViewPosition(joined.group(2)))
    side = sides.pop() if len(sides) == 1 else Laterality.UNKNOWN
    view = views.pop() if len(views) == 1 else ViewPosition.UNKNOWN
    return side, view


def _require_image_id(image_id: str) -> None:
    if not isinstance(image_id, str) or not image_id.strip():
        raise ValueError("image_id must be a non-empty string")


def _source_path_set(paths: Optional[Iterable[str]]) -> Set[str]:
    if paths is None:
        return set()
    if isinstance(paths, str):
        return {paths}
    result = set(paths)
    if any(not isinstance(path, str) for path in result):
        raise TypeError("source_paths must contain strings")
    return result
