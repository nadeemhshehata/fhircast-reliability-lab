"""Synthetic resources and immutable replay schedule."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from .protocol import CATALOG, ISSUER


def stamp(n):
    return (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=n)).isoformat().replace("+00:00", "Z")


def open_event(report="A", topic="t1", event_id="evt-1", sequence=1, close=False):
    studies = CATALOG["reports"][report]
    patient = CATALOG["studies"][studies[0]]["patient"]
    def identifier(sid):
        return {"system": ISSUER, "value": CATALOG["studies"][sid]["accession"], "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "ACSN"}]}}
    rep = {"resourceType": "DiagnosticReport", "id": report, "status": "unknown", "code": {"text": "Synthetic report"}, "identifier": [{"system": "urn:example:lab:report", "value": report}], "subject": {"reference": f"Patient/{patient}"}, "imagingStudy": [{"reference": f"ImagingStudy/{s}"} for s in studies], "basedOn": [{"type": "ServiceRequest", "identifier": identifier(s)} for s in studies]}
    context = [{"key": "report", "resource": rep}, {"key": "patient", "resource": {"resourceType": "Patient", "id": patient, "identifier": [{"system": "urn:example:lab:patient", "value": patient}]}}]
    context.extend({"key": "study", "resource": {"resourceType": "ImagingStudy", "id": s, "status": "unknown", "subject": {"reference": f"Patient/{patient}"}, "identifier": [identifier(s)]}} for s in studies)
    return {"id": event_id, "timestamp": stamp(sequence), "event": {"hub.topic": topic, "hub.event": "DiagnosticReport-close" if close else "DiagnosticReport-open", "context": context}}


def update_event(version, report="A", topic="t1", event_id="evt-2", sequence=2, measurement="M1", value=7, study=None):
    source = study or CATALOG["reports"][report][0]
    patient = CATALOG["studies"][CATALOG["reports"][report][0]]["patient"]
    obs = {"resourceType": "Observation", "id": measurement, "status": "preliminary", "code": {"text": "Synthetic length"}, "subject": {"reference": f"Patient/{patient}"}, "partOf": [{"reference": f"ImagingStudy/{source}"}], "valueQuantity": {"value": value, "unit": "mm"}}
    return {"id": event_id, "timestamp": stamp(sequence), "event": {"hub.topic": topic, "hub.event": "DiagnosticReport-update", "context.versionId": version, "context": [{"key": "report", "reference": {"reference": f"DiagnosticReport/{report}"}}, {"key": "updates", "resource": {"resourceType": "Bundle", "id": f"tx-{event_id}", "type": "transaction", "entry": [{"request": {"method": "PUT", "url": f"Observation/{measurement}"}, "resource": obs}]}}]}}

SCHEDULE = [
    {"action": "a1", "kind": "open", "report": "A", "label": "Open A"},
    {"action": "a2", "kind": "update", "report": "A", "label": "Save M1 in A; hold display"},
    {"action": "a3", "kind": "open", "report": "B", "label": "Interrupt with B"},
    {"action": "a4", "kind": "callback", "source_action": "a2", "label": "Release A's delayed callback"},
    {"action": "a5", "kind": "close", "report": "B", "label": "Close B"},
    {"action": "a6", "kind": "open", "report": "A", "label": "Explicitly reopen A"},
]

def schedule(seed=17):
    return deepcopy(SCHEDULE)
