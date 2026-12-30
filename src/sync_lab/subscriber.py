"""Display ownership checked atomically immediately before every mutation."""
from copy import deepcopy
from dataclasses import dataclass
from .protocol import Identity, envelope, parse_identity, parse_updates
import math

@dataclass(frozen=True)
class Callback:
    origin: Identity
    generation: int
    session: int
    measurement: str
    revision: int
    event_id: str
    value: dict

class Subscriber:
    def __init__(self, topic="t1", guarded=True):
        self.topic, self.guarded = topic, guarded
        self.active = None
        self.visible = {}
        self.ready = True
        self.warning = ""
        self.generation = 0
        self.session = 0
        self.version = None
        self.boundary = None
        self.revisions = {}
        self.seen = set()
        self.effects = []
        self.attempts = []
        self.finished = set()
        self.notification_epoch = 0
        self.recovery = 0
    def state(self):
        return {"view": self.active.as_dict() if self.active else None, "visible": deepcopy(self.visible), "generation": self.generation, "session": self.session, "ready": self.ready, "warning": self.warning, "version": self.version}
    def disconnect(self):
        self.session += 1
        self.recovery += 1
        self.generation += 1
        self.ready = False
        self.warning = "Disconnected: last confirmed context is stale; editing disabled"
    def block(self, message):
        self.ready = False
        self.warning = message
    def receive(self, notification):
        topic, kind, stamp, context = envelope(notification)
        if topic != self.topic:
            return []
        if notification["id"] in self.seen or notification["event"].get("context.versionId") == self.version:
            return []
        if self.boundary is not None and stamp < self.boundary:
            return []
        self.notification_epoch += 1
        if kind.endswith("update"):
            if not self.ready or self.active is None or notification["event"].get("context.priorVersionId") != self.version:
                self.block("Version gap: reconciliation required")
                return []
            updates = parse_updates(notification, self.active)
            jobs = []
            for mid, row in updates.items():
                key = (self.active, mid)
                revision = self.revisions.get(key, 0) + 1
                self.revisions[key] = revision
                jobs.append(Callback(self.active, self.generation, self.session, mid, revision, notification["id"], deepcopy(row)))
        else:
            identity = parse_identity(notification)
            self.generation += 1
            self.active = None if kind.endswith("close") else identity
            snapshot = notification.get("lab.snapshot", {})
            self.visible = deepcopy(snapshot.get("rows", {})) if self.active else {}
            self.ready, self.warning = True, ""
            self.boundary = stamp
            jobs = []
        self.version = notification["event"]["context.versionId"]
        self.seen.add(notification["id"])
        return jobs
    def finish(self, job):
        effect_key = (job.event_id, job.measurement, job.generation, job.session)
        reason = "applied"
        if self.active is None:
            reason = "no_active_report"
        elif self.guarded:
            if not self.ready or self.session != job.session:
                reason = "session_changed_or_blocked"
            elif self.active != job.origin or self.generation != job.generation:
                reason = "view_changed"
            elif self.revisions.get((job.origin, job.measurement)) != job.revision:
                reason = "revision_superseded"
            elif effect_key in self.finished:
                reason = "duplicate_effect"
        applied = reason == "applied"
        attempt = {"phase": "callback", "origin": job.origin.as_dict(), "view": self.active.as_dict() if self.active else None, "measurement": job.measurement, "revision": job.revision, "event_id": job.event_id, "origin_generation": job.generation, "view_generation": self.generation, "result": "applied" if applied else "blocked", "reason": reason}
        if applied:
            # No await between guard and replacement.
            self.visible = {**self.visible, job.measurement: deepcopy(job.value)}
            self.effects.append(deepcopy(attempt))
            self.finished.add(effect_key)
        self.attempts.append(attempt)
        return deepcopy(attempt)
    def begin_recovery(self):
        self.recovery += 1
        self.ready = False
        self.warning = "Reconciling current context; editing disabled"
        return self.recovery, self.notification_epoch
    def install_snapshot(self, snapshot, token):
        if token != (self.recovery, self.notification_epoch) or snapshot.get("topic") != self.topic:
            return False
        raw = snapshot.get("identity")
        if raw:
            identity = Identity(raw["topic"], raw["report"], raw["patient"], tuple(sorted(raw["studies"])))
            # Revalidate the resources, independent of the convenience identity extension.
            from .fixtures import stamp
            parsed = parse_identity({"id": "recovery", "timestamp": snapshot.get("timestamp") or stamp(0), "event": {"hub.topic": self.topic, "hub.event": "DiagnosticReport-open", "context": snapshot["context"]}})
            if identity != parsed:
                return False
        else:
            identity = None
        rows = snapshot.get("rows", {})
        content = snapshot.get("content", {})
        if not isinstance(rows, dict) or content.get("resourceType") != "Bundle" or content.get("type") != "collection":
            return False
        entries = content.get("entry", [])
        if not isinstance(entries, list) or any(not isinstance(e, dict) or "request" in e for e in entries):
            return False
        if identity:
            content_context = [entry.get("resource") for entry in snapshot.get("context", []) if entry.get("key") == "content"]
            if snapshot.get("context.type") != "DiagnosticReport" or content_context != [content]:
                return False
            if any(e.get("resource", {}).get("resourceType") != "Observation" for e in entries):
                return False
            for mid, row in rows.items():
                if (not isinstance(row, dict) or row.get("measurement") != mid or row.get("report") != identity.report or row.get("origin") != identity.as_dict()
                    or not isinstance(row.get("value"), (int, float)) or isinstance(row["value"], bool) or not math.isfinite(row["value"]) or not isinstance(row.get("unit"), str)):
                    return False
            expected = {mid: {"value": row["value"], "unit": row["unit"]} for mid, row in rows.items()}
            actual = {e.get("resource", {}).get("id"): e.get("resource", {}).get("valueQuantity") for e in entries}
            if len(entries) != len(actual) or actual != expected:
                return False
        elif rows or entries:
            return False
        self.generation += 1
        self.active = identity
        self.visible = deepcopy(rows) if identity else {}
        self.version = snapshot.get("context.versionId")
        self.ready, self.warning = True, ""
        if snapshot.get("timestamp"):
            from datetime import datetime
            self.boundary = datetime.fromisoformat(snapshot["timestamp"])
        return True

async def reconcile(client, http, base, attempts=3):
    """A quiet-interval snapshot policy; churn leaves the display blocked."""
    for _ in range(attempts):
        token = client.begin_recovery()
        response = await http.get(f"{base}/hub/{client.topic}")
        if response.status_code == 200 and client.install_snapshot(response.json(), token):
            return True
    client.block("Recovery timeout: explicit verified reload required")
    return False
