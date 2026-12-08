"""Source-SOP image normalization and image-local ROI snapshot replacement."""
from __future__ import annotations

import ast
from collections import defaultdict
from numbers import Real
from typing import Any, Iterable, Mapping, Optional, Tuple

from embed_data_graph.clinical.exams import Exam
from embed_data_graph.clinical.patients import Patient
from embed_data_graph.core.source import Issue
from embed_data_graph.imaging.images import MammogramImage
from embed_data_graph.imaging.rois import RegionOfInterest
from embed_data_graph.sources.embed._values import (
    Claims, cell, identifier, is_missing, outside_graph_issue, record_claims)
from embed_data_graph.sources.embed.issue_codes import IssueCode, issue


def _load_imaging(*, images: list[Mapping[str, Any]], rois: Optional[list[Mapping[str, Any]]],
                 graph: Any, columns: Mapping[str, Mapping[str, Optional[str]]],
                 mode: str, issues: list[Issue], claims: Claims,
                 create_images: bool = True) -> None:
    """Each ROI-bearing row supplies a complete collection, never a row identity.

    Automatic metadata collections are overridden only for images addressed by
    explicit rois rows. Missing/null input preserves; [] clears; malformed or
    conflicting replacements preserve the previous collection, including in merge.
    Without ``create_images``, ROI rows whose image is absent are skipped and
    counted instead of registering a bare image.
    """
    image_columns, roi_columns = columns["images"], columns["rois"]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    observed: list[tuple[Mapping[str, Any], dict[str, Any]]] = []
    for row in images:
        observation = _observation(row, image_columns, issues)
        if observation is not None:
            groups[observation["group"]].append(observation)
            observed.append((row, observation))
    for key, observations in groups.items():
        # Typed fields come from the raw values after routing (views.VIEWS["image"]).
        first = observations[0]
        derivative = first["derived_from"] is not None
        image = graph.image(first["image_id"]) if derivative else (
            graph.source_image(first["source_sop_instance_uid"]) if first["source_sop_instance_uid"] else graph.image(first["image_id"]))
        # Parent identity is an association; absent/null rows do not erase it.
        accession_values = _distinct(item["accession"] for item in observations)
        patient_values = _distinct(item["patient"] for item in observations)
        accession = accession_values[0] if len(accession_values) == 1 else None
        patient = patient_values[0] if len(patient_values) == 1 else None
        aliases = set().union(*(item["source_paths"] for item in observations))
        if image is None:
            try:
                image = graph.register(MammogramImage(first["image_id"], source_sop_instance_uid=first["source_sop_instance_uid"],
                    source_paths=aliases, derived_from=first["derived_from"], accession_number=accession, patient_id=patient))
            except (ValueError, TypeError) as exc:
                _issue(issues, "image_registration_failed", str(exc), subject=("image", first["image_id"]),
                       image_id=first["image_id"])
                continue
        else:
            graph.update(image, source_paths=set(image.source_paths) | aliases)
            if accession is not None and image.accession_number != accession:
                graph.update(image, accession_number=accession)
            if patient is not None:
                graph.update(image, patient_id=patient)
        if accession:
            if graph.exam(accession) is None:
                graph.register(Exam(accession))
            for claim in patient_values:
                if graph.patient(claim) is None:
                    graph.register(Patient(claim))
            record_claims(claims, accession, "images", patient_values)

    # Each ROI row keeps the column map it was read with. An image row's ROIs
    # belong to that row's own image: there is nothing to match. Explicit ROI
    # rows name their image by ID or SOP (see _roi_image).
    RoiRow = tuple[Mapping[str, Any], MammogramImage, Mapping[str, Optional[str]]]
    automatic: dict[str, list[RoiRow]] = defaultdict(list)
    explicit: dict[str, list[RoiRow]] = defaultdict(list)
    metadata_roi_columns = dict(roi_columns)
    for field in ("image_id", "source_sop_instance_uid", "source_path"):
        metadata_roi_columns[field] = image_columns.get(field)
    for row, observation in observed:
        image = _row_image(observation, graph)
        if image is not None:
            automatic[image.image_id].append((row, image, metadata_roi_columns))
    outside: dict[str, list[Mapping[str, Any]]] = {"rois": []}
    for row in rois or []:
        image = _roi_image(row, roi_columns, graph, issues, None if create_images else outside["rois"])
        if image is not None:
            explicit[image.image_id].append((row, image, roi_columns))
    if outside["rois"]:
        # Image rows were scoped by the loader; only explicit ROI rows are new here.
        issues.append(outside_graph_issue("rois", len(outside["rois"])))
    automatic.update(explicit)
    for image_id, roi_rows in automatic.items():
        image = roi_rows[0][1]
        collections: list[tuple[RegionOfInterest, ...]] = []
        invalid = False
        for row, _, cmap in roi_rows:
            raw = _mapped(row, cmap, "coordinates")
            if is_missing(raw):
                continue
            try:
                collection = _collection(row, cmap, image)
            except (ValueError, TypeError, SyntaxError) as exc:
                _issue(issues, "invalid_roi_collection", str(exc), subject=("image", image_id), image_id=image_id)
                invalid = True
                continue
            signature = _signature(collection)
            if not any(_signature(existing) == signature for existing in collections):
                collections.append(collection)
        if len(collections) > 1:
            _issue(issues, "conflicting_roi_collections", "Different complete collections require an explicit resolution",
                   subject=("image", image_id), image_id=image_id)
            invalid = True
        if collections and not invalid:
            graph.replace_rois(image, collections[0])


def _observation(row: Mapping[str, Any], columns: Mapping[str, Optional[str]], issues: list[Issue]) -> Optional[dict[str, Any]]:
    """An image row's identity, read from its columns only.

    The image is keyed by an explicit image ID or its SOP Instance UID
    column. Its file path is recorded as an alias, never parsed: a filename
    or directory is not evidence of a SOP, study, series or patient.
    """

    path = identifier(_mapped(row, columns, "source_path"))
    uid = identifier(_mapped(row, columns, "source_sop_instance_uid"))
    explicit_id = identifier(_mapped(row, columns, "image_id"))
    derived = _mapped(row, columns, "derived_from")
    if is_missing(derived):
        derived = None
    if derived is not None and explicit_id is None:
        _issue(issues, "derivative_requires_image_id", "A derivative requires an explicit toolkit ID")
        return None
    image_id = explicit_id or uid
    if not image_id:
        _issue(issues, "unresolved_image_identity",
               "Image needs an explicit image ID or a SOP Instance UID column value "
               f"({columns.get('source_sop_instance_uid') or 'unbound'}); its path is never parsed",
               path=path, column=columns.get("source_sop_instance_uid"))
        return None
    return {"group": image_id if derived is not None else uid or image_id, "image_id": image_id,
            "source_sop_instance_uid": uid, "source_paths": {path} if path else set(), "derived_from": derived,
            "patient": identifier(_mapped(row, columns, "patient_id")),
            "accession": identifier(_mapped(row, columns, "accession"))}


def _row_image(observation: Mapping[str, Any], graph: Any) -> Any:
    """The image registered for an observed image row: by ID for a derivative, else by SOP."""

    if observation["derived_from"] is None and observation["source_sop_instance_uid"]:
        return graph.source_image(observation["source_sop_instance_uid"])
    return graph.image(observation["image_id"])


def _roi_image(row: Mapping[str, Any], columns: Mapping[str, Optional[str]], graph: Any,
               issues: list[Issue], outside: Optional[list[Mapping[str, Any]]] = None) -> Any:
    """Return the image an explicit ROI row names, registering it when absent.

    The row names its image by an explicit image ID or SOP Instance UID
    column, or by a source path already recorded on a registered image. A
    path is matched as a whole recorded value and never parsed, so it never
    creates an image. When ``outside`` is a list, a row that would register a
    new image is appended to it and None is returned instead.
    """
    path = identifier(_mapped(row, columns, "source_path"))
    explicit_id = identifier(_mapped(row, columns, "image_id"))
    uid = identifier(_mapped(row, columns, "source_sop_instance_uid"))
    if explicit_id and (image := graph.image(explicit_id)) is not None:
        return image
    if uid and (image := graph.source_image(uid)) is not None:
        return image
    if path and (image := graph.image_at_path(path)) is not None:
        return image
    if is_missing(_mapped(row, columns, "coordinates")):
        return None
    if outside is not None:
        outside.append(row)
        return None
    image_id = explicit_id or uid
    if not image_id:
        _issue(issues, "unresolved_roi_identity", "ROI row names no registered image and has no image ID or SOP "
               "Instance UID to register one; its path is never parsed", path=path)
        return None
    try:
        return graph.register(MammogramImage(image_id, source_sop_instance_uid=uid, source_paths={path} if path else ()))
    except ValueError as exc:
        _issue(issues, "roi_image_collision", str(exc))
        return None


def _collection(row: Mapping[str, Any], columns: Mapping[str, Optional[str]], image: MammogramImage) -> tuple[RegionOfInterest, ...]:
    value = _literal(_mapped(row, columns, "coordinates"))
    if not isinstance(value, (list, tuple)):
        raise ValueError("ROI collection must be a sequence")
    if len(value) == 4 and all(isinstance(item, Real) and not isinstance(item, bool) for item in value):
        value = [value]
    frames = _literal(_mapped(row, columns, "frame_indices"))
    depth_derived = _mapped(row, columns, "depth_derived")
    if isinstance(depth_derived, str) and depth_derived.strip().startswith(("[", "(")):
        depth_derived = _literal(depth_derived)
    flags = depth_derived if isinstance(depth_derived, (list, tuple)) else [depth_derived] * len(value)
    if len(flags) != len(value):
        raise ValueError("Depth flags must align with ROI collection slots")
    confidence = _mapped(row, columns, "confidence")
    if not is_missing(confidence):
        confidence = float(confidence)
    else:
        confidence = None
    source_path = identifier(_mapped(row, columns, "source_path"))
    result = []
    for position, box in enumerate(value):
        flag = flags[position]
        if is_missing(flag):
            derived = False
        elif str(flag).strip().lower() in {"1", "1.0", "true", "yes"}:
            derived = True
        elif str(flag).strip().lower() in {"0", "0.0", "false", "no"}:
            derived = False
        else:
            raise ValueError("Depth flags must be boolean values")
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            raise ValueError("Each ROI needs exactly four numeric coordinates")
        coords = (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
        indices: tuple[int, ...] = ()
        if frames is not None:
            if not isinstance(frames, (list, tuple)):
                raise ValueError("ROI frame facts must be a sequence")
            supplied = frames if len(value) == 1 and all(isinstance(item, Real) for item in frames) else frames[position] if len(frames) == len(value) else None
            if supplied is None or not isinstance(supplied, (list, tuple)):
                raise ValueError("Frame facts must align with ROI collection slots")
            if any(isinstance(frame, bool) or float(frame) != int(frame) for frame in supplied):
                raise ValueError("Frame indices must be integral")
            indices = tuple(int(frame) for frame in supplied)
        result.append(RegionOfInterest((coords[0], coords[1], coords[2] + 1, coords[3] + 1), image.image_id, str(position),
            source_path=source_path, collection_position=position, source_coordinates=coords,
            source_coordinate_convention="inclusive_maxima", source_frame_indices=indices,
            frame_provenance="source_derived" if derived else "source_supplied" if indices else None,
            frame_derivation_method="ROI_depth_derived" if derived else None,
            annotation_source=identifier(_mapped(row, columns, "annotation_source")), confidence=confidence,
            coordinate_frame_id=identifier(_mapped(row, columns, "coordinate_frame_id"))))
    return tuple(result)


def _signature(collection: tuple[RegionOfInterest, ...]) -> Any:
    return tuple((roi.coordinates, roi.source_frame_indices, roi.frame_provenance, roi.frame_derivation_method, roi.confidence, roi.annotation_source, roi.coordinate_frame_id) for roi in collection)


def _mapped(row: Mapping[str, Any], columns: Mapping[str, Optional[str]], semantic: str) -> Any:
    """Return the row's value for a semantic field, or None when unbound or missing."""

    return cell(row, columns.get(semantic))


def _distinct(values: Iterable[Any]) -> list[Any]:
    result: list[Any] = []
    for value in values:
        if not is_missing(value) and value not in result:
            result.append(value)
    return result


def _literal(value: Any) -> Any:
    return ast.literal_eval(value) if isinstance(value, str) else None if is_missing(value) else value


def _issue(issues: list[Issue], code: IssueCode, message: str, *, subject: Optional[Tuple[str, Any]] = None,
           **context: Any) -> None:
    issues.append(issue(code, message, subject=subject, context=context))
