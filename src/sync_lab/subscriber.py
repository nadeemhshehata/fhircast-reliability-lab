"""Display ownership checked atomically immediately before every mutation."""
from copy import deepcopy
from dataclasses import dataclass
from .protocol import Identity, ProtocolError, envelope, parse_identity, parse_updates, validate_snapshot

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
        self.validation_error = None
        self.validation_failures = []
    def state(self):
        return {"view": self.active.as_dict() if self.active else None, "visible": deepcopy(self.visible), "generation": self.generation, "session": self.session, "ready": self.ready, "warning": self.warning, "version": self.version, "validation_error": deepcopy(self.validation_error)}
    def disconnect(self):
        self.session += 1
        self.recovery += 1
        self.generation += 1
        self.ready = False
        self.warning = "Disconnected: last confirmed context is stale; editing disabled"
    def block(self, message):
        self.ready = False
        self.warning = message
    def reject_snapshot(self, detail, event_id=None):
        failure = {"kind": "snapshot_rejected", "detail": str(detail), "event_id": event_id}
        self.validation_error = failure
        self.validation_failures.append(deepcopy(failure))
        self.generation += 1
        self.recovery += 1
        self.ready = False
        self.visible = {}
        self.warning = "Snapshot rejected: " + str(detail) + ". Reconciliation required; editing disabled"

    def receive(self, notification):
        try:
            topic, kind, stamp, context = envelope(notification)
            if topic != self.topic:
                return []
            if notification["id"] in self.seen or notification["event"].get("context.versionId") == self.version:
                return []
            if self.boundary is not None and stamp < self.boundary:
                return []
            self.notification_epoch += 1
            version = notification["event"].get("context.versionId")
            if not isinstance(version, str) or not version:
                raise ProtocolError("notification version required")
            if kind.endswith("update"):
                if not self.ready or self.active is None or notification["event"].get("context.priorVersionId") != self.version:
                    self.block("Version gap: reconciliation required")
                    return []
                updates = parse_updates(notification, self.active)
                if "lab.snapshot" in notification:
                    validate_snapshot(notification["lab.snapshot"], self.topic, expected_identity=self.active,
                                      expected_version=version, expected_stamp=stamp)
                jobs, revisions = [], self.revisions.copy()
                for mid, row in updates.items():
                    key = (self.active, mid)
                    revision = revisions.get(key, 0) + 1
                    revisions[key] = revision
                    jobs.append(Callback(self.active, self.generation, self.session, mid, revision, notification["id"], deepcopy(row)))
                self.revisions = revisions
            else:
                anchor = parse_identity(notification)
                if kind.endswith("close") and anchor != self.active:
                    raise ProtocolError("close notification is not for the active report")
                expected = None if kind.endswith("close") else anchor
                candidate = validate_snapshot(notification.get("lab.snapshot"), self.topic,
                    expected_identity=expected, expected_version=version, expected_stamp=stamp)
                self.generation += 1
                self.active = candidate.identity
                self.visible = deepcopy(candidate.rows)
                self.ready, self.warning, self.validation_error = True, "", None
                self.boundary = stamp
                jobs = []
            self.version = version
            self.seen.add(notification["id"])
            return jobs
        except (ProtocolError, TypeError, ValueError, KeyError, AttributeError) as exc:
            event_id = notification.get("id") if isinstance(notification, dict) else None
            self.reject_snapshot(str(exc), event_id)
            return []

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
        if token != (self.recovery, self.notification_epoch):
            return False
        try:
            candidate = validate_snapshot(snapshot, self.topic)
            if self.boundary is not None and candidate.boundary is None:
                raise ProtocolError("unversioned empty snapshot cannot replace confirmed context")
            if self.boundary is not None and candidate.boundary is not None and candidate.boundary < self.boundary:
                raise ProtocolError("snapshot predates last confirmed context")
        except ProtocolError as exc:
            self.reject_snapshot(str(exc))
            return False
        # No await between the final epoch check and atomic state replacement.
        if token != (self.recovery, self.notification_epoch):
            return False
        self.generation += 1
        self.active = candidate.identity
        self.visible = deepcopy(candidate.rows)
        self.version = candidate.version
        self.boundary = candidate.boundary
        self.ready, self.warning, self.validation_error = True, "", None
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
