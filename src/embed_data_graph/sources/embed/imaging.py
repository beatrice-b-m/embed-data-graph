"""Image identity from the strongest available evidence, and image-local ROI snapshot replacement."""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from numbers import Real
import hashlib
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple

from embed_data_graph.clinical.exams import Exam
from embed_data_graph.clinical.patients import Patient
from embed_data_graph.core.source import Issue
from embed_data_graph.imaging.images import ImageIdentityBasis, MammogramImage
from embed_data_graph.imaging.rois import RegionOfInterest
from embed_data_graph.sources.embed._image_identity import PROVISIONAL_BASES, ImageResolution, resolve_image
from embed_data_graph.sources.embed._values import (
    Claims, cell, identifier, is_missing, outside_graph_issue, record_claims)
from embed_data_graph.sources.embed.issue_codes import IssueCode, issue


def _load_imaging(*, images: Sequence[Any], rois: Optional[Sequence[Any]],
                 graph: Any, columns: Mapping[str, Mapping[str, Optional[str]]],
                 mode: str, issues: list[Issue], claims: Claims, release: Optional[str] = None,
                 create_images: bool = True) -> dict[str, dict[int, Any]]:
    """Place every image row on one image, then replace image-local ROI collections.

    ``images`` and ``rois`` are the loader's input rows (``mapping``,
    ``ordinal``, ``source``). Every image row loads: it is keyed by the
    strongest evidence it carries (``_image_key``), and a missing or partly
    null identifier column is reported once per table, never per row.

    Each ROI-bearing row supplies a complete collection, never a row identity.
    Automatic metadata collections are overridden only for images addressed by
    explicit rois rows. Missing/null input preserves; [] clears; malformed or
    conflicting replacements preserve the previous collection, including in merge.
    Without ``create_images``, ROI rows whose image is absent are skipped and
    counted instead of registering a bare image.

    Returns
    -------
    dict
        ``{"images": {ordinal: image}, "rois": {ordinal: image}}``: the image
        each row was placed on, so the router and later checks read the same
        image instead of looking it up again.
    """
    image_columns, roi_columns = columns["images"], columns["rois"]
    placed: dict[str, dict[int, Any]] = {"images": {}, "rois": {}}
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    observed: list[tuple[Any, dict[str, Any]]] = []
    known: dict[tuple[str, str], Any] = {}
    upgraded: dict[str, tuple[str, str]] = {}
    for row in images:
        observation = _observation(row.mapping, image_columns)
        # Resolved before this load registers anything, in the one order every
        # consumer uses (_image_identity).
        resolution = _resolve(observation, graph)
        _report_ambiguous_path(issues, resolution)
        _report_conflicts(issues, observation, resolution)
        image = resolution.image
        if image is not None:
            image = _upgrade(graph, image, observation, row, issues, upgraded)
        if image is None:
            observation["image_id"], observation["basis"] = _image_key(
                observation, row, release, path_usable=resolution.ambiguous_path is None)
            # A locator or row key names the image an earlier load keyed the same way.
            image = graph.image(observation["image_id"])
        if image is not None:
            group: tuple[str, str] = ("image", image.image_id)
            known[group] = image
        elif observation["source_sop_instance_uid"] is not None:
            # New originals sharing a SOP are one image, keyed by the first row's ID.
            group = ("sop", observation["source_sop_instance_uid"])
        else:
            group = ("new", observation["image_id"])
        groups[group].append(observation)
        observed.append((row, observation))
    keyed_by: Counter[str] = Counter()
    for key, observations in groups.items():
        # Typed fields come from the raw values after routing (views.VIEWS["image"]).
        first = observations[0]
        image = known.get(key)
        # Parent identity is an association; absent/null rows do not erase it.
        accession_values = _distinct(item["accession"] for item in observations)
        patient_values = _distinct(item["patient"] for item in observations)
        accession = accession_values[0] if len(accession_values) == 1 else None
        patient = patient_values[0] if len(patient_values) == 1 else None
        aliases = set().union(*(item["source_paths"] for item in observations))
        if image is None:
            try:
                image = graph.register(MammogramImage(
                    first["image_id"], source_sop_instance_uid=first["source_sop_instance_uid"],
                    identity_basis=first["basis"], source_paths=aliases,
                    accession_number=accession, patient_id=patient))
            except (ValueError, TypeError) as exc:
                _issue(issues, "image_registration_failed", str(exc), subject=("image", first["image_id"]),
                       image_id=first["image_id"])
                continue
            keyed_by[image.identity_basis] += 1
        else:
            graph.update(image, source_paths=set(image.source_paths) | aliases)
            if accession is not None and image.accession_number != accession:
                graph.update(image, accession_number=accession)
            if patient is not None:
                graph.update(image, patient_id=patient)
        for item in observations:
            item["image"] = image
        if accession:
            if graph.exam(accession) is None:
                graph.register(Exam(accession))
            for claim in patient_values:
                if graph.patient(claim) is None:
                    graph.register(Patient(claim))
            record_claims(claims, accession, "images", patient_values)
    if images:
        _report_identity_columns(issues, images, image_columns, keyed_by)

    # Each ROI row keeps the column map it was read with. An image row's ROIs
    # belong to that row's own image: there is nothing to match. Explicit ROI
    # rows name their image through the shared resolver (see _roi_image).
    RoiRow = tuple[Mapping[str, Any], MammogramImage, Mapping[str, Optional[str]]]
    automatic: dict[str, list[RoiRow]] = defaultdict(list)
    explicit: dict[str, list[RoiRow]] = defaultdict(list)
    metadata_roi_columns = dict(roi_columns)
    for field in ("image_id", "source_sop_instance_uid", "source_path"):
        metadata_roi_columns[field] = image_columns.get(field)
    for row, observation in observed:
        image = observation.get("image")
        if image is not None:
            placed["images"][row.ordinal] = image
            automatic[image.image_id].append((row.mapping, image, metadata_roi_columns))
    outside: dict[str, list[Mapping[str, Any]]] = {"rois": []}
    for row in rois or []:
        image = _roi_image(row.mapping, roi_columns, graph, issues, None if create_images else outside["rois"],
                           upgraded)
        if image is not None:
            placed["rois"][row.ordinal] = image
            explicit[image.image_id].append((row.mapping, image, roi_columns))
    if upgraded:
        _issue(issues, "image_identity_upgraded", f"{len(upgraded)} provisionally keyed images were rekeyed "
               "to a stronger identifier this load", rekeyed={old: new for old, (new, _) in upgraded.items()},
               basis={old: basis for old, (_, basis) in upgraded.items()})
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
    return placed


def _observation(row: Mapping[str, Any], columns: Mapping[str, Optional[str]]) -> dict[str, Any]:
    """An image row's identifiers, read from its columns only.

    Its file path is recorded as an alias, never parsed: a filename or
    directory is not evidence of a SOP, study, series or patient.
    """

    path = identifier(_mapped(row, columns, "source_path"))
    return {"explicit_id": identifier(_mapped(row, columns, "image_id")),
            "source_sop_instance_uid": identifier(_mapped(row, columns, "source_sop_instance_uid")),
            "source_paths": {path} if path else set(),
            "patient": identifier(_mapped(row, columns, "patient_id")),
            "accession": identifier(_mapped(row, columns, "accession"))}


_KEY_SEPARATOR = "\x1f"


def _hashed(prefix: str, *parts: str) -> str:
    """An opaque, deterministic key: nobody can read an identifier back out of it."""

    return prefix + hashlib.sha256(_KEY_SEPARATOR.join(parts).encode()).hexdigest()[:32]


def _locator_key(path: str) -> str:
    """The provisional ``image_id`` of an image known only by one whole recorded path."""

    return _hashed("loc-", path)


def _image_key(observation: Mapping[str, Any], row: Any, release: Optional[str], *,
               path_usable: bool) -> tuple[str, ImageIdentityBasis]:
    """Key a row no registered image matched, from its strongest evidence.

    An explicit ID, then the SOP UID, then an opaque hash of the whole
    recorded path, then an opaque hash of the row's provenance: its table and
    caller source key when ``source_keys`` gave one, else its table, release
    and ordinal.
    """

    if observation["explicit_id"] is not None:
        return observation["explicit_id"], "explicit"
    if observation["source_sop_instance_uid"] is not None:
        return observation["source_sop_instance_uid"], "sop"
    if observation["source_paths"] and path_usable:
        return _locator_key(next(iter(observation["source_paths"]))), "locator"
    if row.source is not None:
        return _hashed("row-", row.table, "key", repr(row.source.source_key)), "row"
    return _hashed("row-", row.table, "release", release or "", "ordinal", str(row.ordinal)), "row"


_IDENTITY_FIELDS = ("source_sop_instance_uid", "study_instance_uid", "series_instance_uid")
_SAMPLE = 10


def _report_identity_columns(issues: list[Issue], rows: Sequence[Any], columns: Mapping[str, Optional[str]],
                             keyed_by: Mapping[str, int]) -> None:
    """Report, once per table, identity columns that are missing or partly null.

    A column that is unbound, or that no row carries, is
    ``missing_image_identity_columns``; a column some rows leave null is
    ``incomplete_image_identity``. Neither stops an image from loading.
    """

    table = rows[0].table
    provisional = {basis: count for basis, count in keyed_by.items() if basis in ("locator", "row")}
    missing: dict[str, Optional[str]] = {}
    reasons: dict[str, str] = {}
    for field in _IDENTITY_FIELDS:
        column = columns.get(field)
        if column is None or not any(column in row.mapping for row in rows):
            missing[field], reasons[field] = column, "unbound" if column is None else "absent"
            continue
        nulls = [row.ordinal for row in rows if identifier(cell(row.mapping, column)) is None]
        if nulls:
            context: dict[str, Any] = {"table": table, "field": field, "column": column, "rows": len(nulls),
                                       "ordinals": tuple(nulls[:_SAMPLE])}
            if field == "source_sop_instance_uid":
                context["keyed_by"] = provisional
            _issue(issues, "incomplete_image_identity", f"{len(nulls)} {table} rows have no {column} value; "
                   "they load, keyed by their next strongest identifier", **context)
    if missing:
        context = {"table": table, "fields": missing, "reasons": reasons, "rows": len(rows)}
        if "source_sop_instance_uid" in missing:
            context["keyed_by"] = provisional
        _issue(issues, "missing_image_identity_columns", f"{table} has no column for "
               f"{', '.join(missing)}; its images load and these identifiers are unknown", **context)


def _upgrade(graph: Any, image: Any, observation: Mapping[str, Any], row: Any, issues: list[Issue],
             upgraded: dict[str, tuple[str, str]]) -> Any:
    """Rekey a provisionally keyed image to the row's stronger identifier.

    A ``locator`` or ``row`` image becomes an ``explicit`` or ``sop`` image,
    keeping its ROIs, references and aliases (``DatasetGraph.update`` moves
    every referrer). Never downgrades, and never rekeys an explicit or SOP
    image. A target key another image already holds is reported as
    ``conflicting_image_identity`` and the image keeps its provisional key.
    """

    if image.identity_basis not in PROVISIONAL_BASES:
        return image
    target: Optional[str] = observation["explicit_id"] or observation["source_sop_instance_uid"]
    if target is None or target == image.image_id:
        return image
    basis: ImageIdentityBasis = "explicit" if observation["explicit_id"] else "sop"
    old = image.image_id
    try:
        graph.update(image, image_id=target, identity_basis=basis,
                     source_sop_instance_uid=observation["source_sop_instance_uid"] or image.source_sop_instance_uid)
    except ValueError as exc:
        _issue(issues, "conflicting_image_identity", f"Provisional image cannot take its row's identifier: {exc}",
               subject=("image", old), chosen=old, candidates={basis: (target, target)})
        return image
    upgraded[old] = (target, basis)
    return image


def _resolve(observation: Mapping[str, Any], graph: Any) -> ImageResolution:
    paths = observation["source_paths"]
    return resolve_image(graph, image_id=observation["explicit_id"], sop=observation["source_sop_instance_uid"],
                         path=next(iter(paths)) if paths else None)


def _report_ambiguous_path(issues: list[Issue], resolution: ImageResolution) -> None:
    """Report, once per path in this load, a path that several images record."""

    if resolution.ambiguous_path is None:
        return
    path, image_ids = resolution.ambiguous_path
    if any(item.code == "ambiguous_image_locator" and item.context.get("path") == path for item in issues):
        return
    _issue(issues, "ambiguous_image_locator", "Several images record this path, so it names none of them; "
           "rows naming their image only by this path are keyed by their source row instead",
           path=path, image_ids=image_ids)


def _report_conflicts(issues: list[Issue], observation: Mapping[str, Any], resolution: ImageResolution) -> None:
    """Report evidence on one row that names a different image than the one chosen."""

    if not resolution.conflicts:
        return
    chosen = (resolution.image.image_id if resolution.image is not None
              else observation["explicit_id"] or observation["source_sop_instance_uid"])
    _issue(issues, "conflicting_image_identity",
           "Image row's identifiers name different images; the row loads on the image its strongest "
           "identifier names and the others are not attached", subject=("image", chosen),
           chosen=chosen, candidates=dict(resolution.conflicts))


def _roi_image(row: Mapping[str, Any], columns: Mapping[str, Optional[str]], graph: Any,
               issues: list[Issue], outside: Optional[list[Mapping[str, Any]]] = None,
               upgraded: Optional[dict[str, tuple[str, str]]] = None) -> Any:
    """Return the image an explicit ROI row names, registering it when absent.

    The row names its image in the shared order of ``_image_identity``: an
    explicit image ID, its SOP Instance UID column, or (for a row with
    neither) a source path already recorded on a registered image. A path is
    matched as one whole value and never parsed. A row with only a path that
    no image records registers a ``locator`` image under an opaque hash of
    that path. When ``outside`` is a list, a row that would register a new
    image is appended to it and None is returned instead.
    """
    path = identifier(_mapped(row, columns, "source_path"))
    explicit_id = identifier(_mapped(row, columns, "image_id"))
    uid = identifier(_mapped(row, columns, "source_sop_instance_uid"))
    resolution = resolve_image(graph, image_id=explicit_id, sop=uid, path=path)
    _report_ambiguous_path(issues, resolution)
    if resolution.conflicts:
        chosen = resolution.image.image_id if resolution.image is not None else explicit_id or uid
        _issue(issues, "conflicting_image_identity",
               "ROI row's identifiers name different images; the row is placed on the image its strongest "
               "identifier names", subject=("image", chosen), chosen=chosen, candidates=dict(resolution.conflicts))
    if resolution.image is not None:
        if not resolution.upgrade:
            return resolution.image
        return _upgrade(graph, resolution.image, {"explicit_id": explicit_id, "source_sop_instance_uid": uid}, None,
                        issues,
                        upgraded if upgraded is not None else {})
    basis: ImageIdentityBasis
    if explicit_id or uid:
        image_id, basis = explicit_id or uid, "explicit" if explicit_id else "sop"  # type: ignore[assignment]
    elif path and resolution.ambiguous_path is None:
        image_id, basis = _locator_key(path), "locator"
        if (found := graph.image(image_id)) is not None:
            return found
    else:
        image_id = None
    if is_missing(_mapped(row, columns, "coordinates")):
        return None
    if outside is not None:
        outside.append(row)
        return None
    if not image_id:
        _issue(issues, "unresolved_roi_identity", "ROI row names no image by ID, SOP Instance UID or "
               "an unambiguous path; its path is never parsed", path=path)
        return None
    try:
        return graph.register(MammogramImage(image_id, source_sop_instance_uid=uid, identity_basis=basis,
                                             source_paths={path} if path else ()))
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
            annotation_source=identifier(_mapped(row, columns, "annotation_source"))))
    return tuple(result)


def _signature(collection: tuple[RegionOfInterest, ...]) -> Any:
    return tuple((roi.coordinates, roi.source_frame_indices, roi.frame_provenance, roi.frame_derivation_method, roi.annotation_source) for roi in collection)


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
