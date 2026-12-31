"""Validated FHIRcast STU3/R4 subset, with stricter local identity rules."""
from dataclasses import dataclass
from datetime import datetime
from importlib.resources import files
import json
import math
from copy import deepcopy

CATALOG = json.loads(files("sync_lab").joinpath("catalog.json").read_text())
ISSUER = "urn:example:lab:accession"
EVENTS = ("DiagnosticReport-open", "DiagnosticReport-close", "DiagnosticReport-update", "SyncError")

class ProtocolError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status

@dataclass(frozen=True)
class Identity:
    topic: str
    report: str
    patient: str
    studies: tuple[str, ...]
    def as_dict(self):
        return {"topic": self.topic, "report": self.report, "patient": self.patient, "studies": list(self.studies)}


def require(condition, message, status=422):
    if not condition:
        raise ProtocolError(message, status)


def envelope(payload):
    require(isinstance(payload, dict), "JSON object required")
    require(isinstance(payload.get("id"), str) and 0 < len(payload["id"]) < 200, "event id required")
    try:
        stamp = datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))
        require(stamp.tzinfo is not None, "UTC offset required")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ProtocolError("valid timezone-aware timestamp required") from exc
    event = payload.get("event")
    require(isinstance(event, dict), "event object required")
    topic = event.get("hub.topic")
    require(isinstance(topic, str) and 0 < len(topic) < 150 and "/" not in topic, "valid topic required")
    kind = event.get("hub.event")
    require(kind in EVENTS[:3], "unsupported event")
    context = event.get("context")
    require(isinstance(context, list), "context list required")
    require(all(isinstance(x, dict) and isinstance(x.get("key"), str) for x in context), "invalid context entry")
    return topic, kind, stamp, context


def one(context, key):
    matches = [x for x in context if x["key"] == key]
    require(len(matches) == 1, f"exactly one {key} context required")
    return matches[0]


def parse_identity(payload):
    topic, kind, stamp, context = envelope(payload)
    report = one(context, "report").get("resource", {})
    patient = one(context, "patient").get("resource", {})
    studies = [x.get("resource", {}) for x in context if x["key"] == "study"]
    require(report.get("resourceType") == "DiagnosticReport", "DiagnosticReport required")
    rid, pid = report.get("id"), patient.get("id")
    require(patient.get("resourceType") == "Patient" and pid in CATALOG["patients"], "unknown patient")
    require(rid in CATALOG["reports"], "unknown report")
    require(report.get("subject", {}).get("reference") == f"Patient/{pid}", "report patient mismatch")
    ids = [s.get("id") for s in studies]
    require(len(ids) > 0 and len(ids) == len(set(ids)), "nonempty unique studies required")
    require(set(ids) == set(CATALOG["reports"][rid]), "complete study set required")
    references = report.get("imagingStudy", [])
    require(isinstance(references, list), "imagingStudy list required")
    require(sorted(x.get("reference", "") for x in references) == sorted(f"ImagingStudy/{x}" for x in ids), "report study references mismatch")
    accessions = []
    for study in studies:
        sid = study.get("id")
        expected = CATALOG["studies"].get(sid)
        require(study.get("resourceType") == "ImagingStudy" and expected is not None, "unknown study")
        require(expected["patient"] == pid and study.get("subject", {}).get("reference") == f"Patient/{pid}", "study patient mismatch")
        identifiers = [x for x in study.get("identifier", []) if x.get("system") == ISSUER and any(c.get("code") == "ACSN" for c in x.get("type", {}).get("coding", []))]
        require(len(identifiers) == 1 and identifiers[0].get("value") == expected["accession"], "unknown or ambiguous accession")
        accessions.append(expected["accession"])
    based = report.get("basedOn", [])
    require(sorted(x.get("identifier", {}).get("value", "") for x in based if x.get("identifier", {}).get("system") == ISSUER) == sorted(accessions), "report order accessions mismatch")
    return Identity(topic, rid, pid, tuple(sorted(ids)))


def finite_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def validate_observation(resource, identity):
    """One ownership rule for PUT, open snapshots and recovery collections."""
    require(isinstance(resource, dict), "Observation object required")
    mid = resource.get("id")
    require(resource.get("resourceType") == "Observation" and isinstance(mid, str) and bool(mid), "Observation with id required")
    subject = resource.get("subject")
    require(isinstance(subject, dict) and subject.get("reference") == f"Patient/{identity.patient}", "Observation patient mismatch")
    sources = resource.get("partOf")
    require(isinstance(sources, list) and bool(sources), "Observation source study required")
    require(all(isinstance(source, dict) and isinstance(source.get("reference"), str) for source in sources), "Observation source study reference required")
    references = [source["reference"] for source in sources]
    require(len(references) == len(set(references)), "duplicate Observation source study")
    require(all(reference in {f"ImagingStudy/{study}" for study in identity.studies} for reference in references), "Observation source study mismatch")
    quantity = resource.get("valueQuantity")
    require(isinstance(quantity, dict), "Observation valueQuantity required")
    value, unit = quantity.get("value"), quantity.get("unit")
    require(finite_number(value), "finite numeric value required")
    require(isinstance(unit, str) and bool(unit), "unit required")
    return {"measurement": mid, "value": value, "unit": unit, "report": identity.report,
            "origin": identity.as_dict(), "resource": deepcopy(resource)}


def parse_updates(payload, identity):
    topic, kind, stamp, context = envelope(payload)
    require(kind == "DiagnosticReport-update", "update event required")
    require(topic == identity.topic, "topic mismatch")
    report = one(context, "report").get("reference")
    require(isinstance(report, dict) and report.get("reference") == f"DiagnosticReport/{identity.report}", "update is not for current report", 409)
    bundle = one(context, "updates").get("resource")
    require(isinstance(bundle, dict) and bundle.get("resourceType") == "Bundle"
            and bundle.get("type") == "transaction" and isinstance(bundle.get("id"), str)
            and bool(bundle["id"]), "transaction Bundle with id required")
    entries = bundle.get("entry")
    require(isinstance(entries, list) and bool(entries), "transaction cannot be empty")
    updates = {}
    for entry in entries:
        require(isinstance(entry, dict), "invalid transaction entry")
        request = entry.get("request")
        require(isinstance(request, dict) and request.get("method") == "PUT", "only Observation PUT supported")
        row = validate_observation(entry.get("resource"), identity)
        mid = row["measurement"]
        require(request.get("url") == f"Observation/{mid}", "PUT URL must match Observation id")
        require(mid not in updates, "duplicate Observation in transaction")
        updates[mid] = row
    return updates


def identity_projection(raw):
    """Normalize a redundant identity without losing duplicate-study evidence."""
    require(isinstance(raw, dict) and set(raw) == {"topic", "report", "patient", "studies"}, "identity projection fields required")
    require(all(isinstance(raw[key], str) and bool(raw[key]) for key in ("topic", "report", "patient")), "identity projection strings required")
    studies = raw["studies"]
    require(isinstance(studies, list) and bool(studies) and all(isinstance(study, str) and bool(study) for study in studies), "identity projection studies required")
    require(len(studies) == len(set(studies)), "duplicate identity projection study")
    return Identity(raw["topic"], raw["report"], raw["patient"], tuple(sorted(studies)))


@dataclass(frozen=True)
class Snapshot:
    identity: Identity | None
    rows: dict
    version: str
    boundary: datetime | None


_UNSPECIFIED = object()


def validate_snapshot(snapshot, topic, *, expected_identity=_UNSPECIFIED,
                      expected_version=_UNSPECIFIED, expected_stamp=_UNSPECIFIED):
    """Validate the whole candidate before exposing any display state.

    Convenience rows never authorize a measurement: collection resources do.
    This checks consistency/ownership in the local protocol subset, not authenticity.
    """
    try:
        require(isinstance(snapshot, dict), "snapshot object required")
        require(snapshot.get("topic") == topic, "snapshot topic mismatch")
        version = snapshot.get("context.versionId")
        require(isinstance(version, str), "snapshot version string required")
        if expected_version is not _UNSPECIFIED:
            require(version == expected_version, "snapshot version disagrees with notification")
        timestamp = snapshot.get("timestamp")
        boundary = None
        if timestamp is not None:
            require(isinstance(timestamp, str), "snapshot timestamp required")
            boundary = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            require(boundary.tzinfo is not None, "snapshot timestamp timezone required")
        if expected_stamp is not _UNSPECIFIED:
            require(boundary == expected_stamp, "snapshot timestamp disagrees with notification")
        context = snapshot.get("context")
        require(isinstance(context, list) and all(isinstance(item, dict) for item in context), "snapshot context list required")
        kind = snapshot.get("context.type")
        if kind == "":
            require(context == [] and snapshot.get("identity") is None, "empty snapshot carries an identity or context")
            identity = None
            content = snapshot.get("content", {"resourceType": "Bundle", "type": "collection", "entry": []})
        else:
            require(kind == "DiagnosticReport" and bool(version) and boundary is not None, "active snapshot identity, version and timestamp required")
            identity = parse_identity({"id": "snapshot-validation", "timestamp": timestamp,
                "event": {"hub.topic": topic, "hub.event": "DiagnosticReport-open", "context": context}})
            require(identity_projection(snapshot.get("identity")) == identity, "snapshot identity projection mismatch")
            content = one(context, "content").get("resource")
            if "content" in snapshot:
                require(_same_json(snapshot["content"], content), "snapshot content copies disagree")
        if expected_identity is not _UNSPECIFIED:
            require(identity == expected_identity, "snapshot anchor disagrees with notification")
        require(isinstance(content, dict) and content.get("resourceType") == "Bundle"
                and content.get("type") == "collection", "snapshot collection Bundle required")
        entries = content.get("entry")
        require(isinstance(entries, list), "snapshot collection entries required")
        rows = {}
        for entry in entries:
            require(isinstance(entry, dict) and "request" not in entry, "collection entry cannot contain a transaction request")
            require(identity is not None, "empty context contains an Observation")
            row = validate_observation(entry.get("resource"), identity)
            mid = row["measurement"]
            require(mid not in rows, "duplicate Observation in snapshot")
            rows[mid] = row
        if "rows" in snapshot:
            projection = snapshot["rows"]
            require(isinstance(projection, dict) and set(projection) == set(rows), "snapshot row projection IDs disagree")
            for mid, raw_row in projection.items():
                require(isinstance(raw_row, dict) and set(raw_row) == set(rows[mid]), "snapshot row projection fields disagree")
                require(identity_projection(raw_row.get("origin")) == identity, "snapshot row owner mismatch")
                require(not isinstance(raw_row.get("value"), bool), "snapshot row numeric value required")
                candidate = {**raw_row, "origin": identity.as_dict()}
                require(_same_json(candidate, rows[mid]), "snapshot row projection disagrees with validated resource")
        require(identity is not None or not rows, "empty context contains saved rows")
        require(not version or boundary is not None, "versioned snapshot timestamp required")
        return Snapshot(identity, deepcopy(rows), version, boundary)
    except ProtocolError:
        raise
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as exc:
        raise ProtocolError("malformed snapshot") from exc


def _same_json(one, other):
    return json.dumps(one, sort_keys=True, allow_nan=False, separators=(",", ":")) == json.dumps(other, sort_keys=True, allow_nan=False, separators=(",", ":"))
