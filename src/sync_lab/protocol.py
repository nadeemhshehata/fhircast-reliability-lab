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


def parse_updates(payload, identity):
    topic, kind, stamp, context = envelope(payload)
    require(topic == identity.topic, "topic mismatch")
    ref = one(context, "report").get("reference", {}).get("reference")
    require(ref == f"DiagnosticReport/{identity.report}", "update is not for current report", 409)
    bundle = one(context, "updates").get("resource", {})
    require(bundle.get("resourceType") == "Bundle" and bundle.get("type") == "transaction" and isinstance(bundle.get("id"), str), "transaction Bundle with id required")
    entries = bundle.get("entry")
    require(isinstance(entries, list) and len(entries) > 0, "transaction cannot be empty")
    updates = {}
    for entry in entries:
        require(isinstance(entry, dict), "invalid transaction entry")
        req, obs = entry.get("request", {}), entry.get("resource", {})
        require(req.get("method") == "PUT", "only Observation PUT supported")
        mid = obs.get("id")
        require(obs.get("resourceType") == "Observation" and isinstance(mid, str) and mid, "Observation with id required")
        require(req.get("url") == f"Observation/{mid}", "PUT URL must match Observation id")
        require(mid not in updates, "duplicate Observation in transaction")
        require(obs.get("subject", {}).get("reference") == f"Patient/{identity.patient}", "Observation patient mismatch")
        sources = obs.get("partOf", [])
        require(isinstance(sources, list) and len(sources) > 0, "Observation source study required")
        require(all(x.get("reference") in {f"ImagingStudy/{s}" for s in identity.studies} for x in sources), "Observation source study mismatch")
        quantity = obs.get("valueQuantity", {})
        value = quantity.get("value")
        require(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value), "finite numeric value required")
        require(isinstance(quantity.get("unit"), str) and quantity["unit"], "unit required")
        updates[mid] = {"measurement": mid, "value": value, "unit": quantity["unit"], "report": identity.report, "origin": identity.as_dict(), "resource": deepcopy(obs)}
    return updates
