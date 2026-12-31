"""Local synthetic report-to-frame lookup, deliberately outside FHIRcast wire scope.

A request carries context, connection, view lifetime, selection epoch, observation
revision and exact resource fingerprint. The unsafe control omits freshness checks;
both modes still require a unique fixture-owned frame. No clinical image is loaded.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from .protocol import ProtocolError, validate_observation


@dataclass(frozen=True)
class FrameBinding:
    topic: str
    report: str
    study: str
    observation: str
    revision: int
    frame_number: int
    x: float
    y: float
    resource_fingerprint: str = ""

    @property
    def key(self): return (self.topic, self.report, self.study, self.observation, self.revision)


@dataclass(frozen=True)
class SelectionRequest:
    request_id: str
    origin: object
    generation: int
    session: int
    epoch: int
    observation: str
    revision: int
    study: str
    fingerprint: str
    local_revision: int | None

    @property
    def key(self): return (self.origin.topic, self.origin.report, self.study, self.observation, self.revision)


def fixture_fingerprint(observation, study):
    resource={"resourceType":"Observation","id":observation,"status":"preliminary",
        "code":{"text":"Synthetic length"},"subject":{"reference":"Patient/P1"},
        "partOf":[{"reference":f"ImagingStudy/{study}"}],"valueQuantity":{"value":7,"unit":"mm"}}
    return hashlib.sha256(json.dumps(resource,sort_keys=True,separators=(",", ":")).encode()).hexdigest()


DEMO_BINDINGS = (
    FrameBinding("t1", "D", "S1", "M1", 1, 17, 28, 42, fixture_fingerprint("M1","S1")),
    FrameBinding("t1", "D", "S2", "M2", 1, 42, 61, 58, fixture_fingerprint("M2","S2")),
)


class FrameSelection:
    def __init__(self, subscriber, bindings=DEMO_BINDINGS, guarded=True):
        self.client = subscriber
        self.bindings = tuple(bindings)
        self.guarded = guarded
        self.epoch = 0
        self.selected = None
        self.frame = None
        self.status = "empty"
        self.warning = ""
        self.attempts = []
        self.effects = set()
        self._context = self._signature()

    def _fingerprint(self, observation):
        row = self.client.visible.get(observation)
        if row is None: return None
        try:
            value = json.dumps(row.get("resource"), sort_keys=True, allow_nan=False, separators=(",", ":"))
            return hashlib.sha256(value.encode()).hexdigest()
        except (TypeError, ValueError): return None

    def _source_key(self, observation):
        if not self.client.ready or self.client.active is None or observation is None: return None
        row=self.client.visible.get(observation)
        if not isinstance(row,dict): return None
        try:
            canonical=validate_observation(row.get("resource"),self.client.active)
            sources=canonical["resource"]["partOf"]
            if canonical!=row or len(sources)!=1: return None
        except ProtocolError: return None
        study=sources[0]["reference"].split("/",1)[1]
        local=self.client.revisions.get((self.client.active,observation))
        fingerprint=self._fingerprint(observation)
        candidates=[binding for binding in self.bindings if binding.topic==self.client.active.topic
            and binding.report==self.client.active.report and binding.study==study and binding.observation==observation
            and (local is None or binding.revision==local)
            and binding.resource_fingerprint==fingerprint]
        if len(candidates)!=1: return None
        return candidates[0].key

    def _wrong_source(self):
        if self.frame is None: return False
        actual=tuple(self.frame[key] for key in ("topic","report","study","observation","revision"))
        return actual!=self._source_key(self.selected)

    def _signature(self):
        revision = self.client.revisions.get((self.client.active, self.selected)) if self.selected else None
        return (self.client.active, self.client.generation, self.client.session, self.client.ready,
                revision, self._fingerprint(self.selected) if self.selected else None)

    def synchronize(self):
        current = self._signature()
        if current != self._context:
            self.epoch += 1
            self.selected, self.frame = None, None
            self.status = "invalidated"
            self.warning = "Context, connection or source revision changed; selection cleared"
            self._context = self._signature()

    def _failed_selection(self, status, warning):
        self.status, self.warning = status, warning
        self._context = self._signature()
        return None

    def select(self, observation):
        self.synchronize()
        self.epoch += 1
        self.selected, self.frame, self.warning = None, None, ""
        if observation is None:
            self.status = "cleared"; self._context = self._signature(); return None
        if not isinstance(observation, str) or not observation:
            return self._failed_selection("blocked", "Only one explicit Observation reference is supported")
        if not self.client.ready or self.client.active is None:
            return self._failed_selection("blocked", "A verified, ready report is required")
        row = self.client.visible.get(observation)
        if not isinstance(row, dict):
            return self._failed_selection("unresolved", "Selected Observation is not in current content")
        try:
            canonical = validate_observation(row.get("resource"), self.client.active)
            if canonical != row: raise ProtocolError("Observation projection disagrees with its source")
            studies = canonical["resource"]["partOf"]
            if len(studies) != 1: raise ProtocolError("Frame source must resolve to one study")
        except ProtocolError as exc:
            return self._failed_selection("unresolved", str(exc))
        self.selected=observation
        key=self._source_key(observation)
        if key is None:
            self.status="unresolved";self.warning="No unique exact-resource source edition is available";self._context=self._signature();return None
        revision=key[-1]
        self.status = "loading"
        request = SelectionRequest(f"selection-{self.epoch}", self.client.active, self.client.generation,
            self.client.session, self.epoch, observation, revision,
            studies[0]["reference"].split("/", 1)[1], self._fingerprint(observation), self.client.revisions.get((self.client.active,observation)))
        self._context = self._signature()
        return request

    def finish(self, request):
        self.synchronize()
        reason = "applied"
        if not isinstance(request, SelectionRequest):
            reason = "invalid_request"
        elif self.guarded:
            if not self.client.ready or self.client.active != request.origin:
                reason = "context_changed"
            elif self.client.generation != request.generation or self.client.session != request.session:
                reason = "view_or_session_changed"
            elif self.epoch != request.epoch or self.selected != request.observation:
                reason = "newer_selection"
            elif self.client.revisions.get((request.origin, request.observation)) != request.local_revision or self._fingerprint(request.observation) != request.fingerprint:
                reason = "source_revision_changed"
            elif request.request_id in self.effects:
                reason = "duplicate_effect"
        candidates = [binding for binding in self.bindings if isinstance(request, SelectionRequest) and binding.key == request.key and binding.resource_fingerprint == request.fingerprint]
        if reason == "applied" and len(candidates) != 1:
            reason = "source_not_unique_or_resolved"
        if reason == "applied":
            frame = candidates[0]
            if not isinstance(frame.frame_number, int) or isinstance(frame.frame_number, bool) or frame.frame_number < 1 or any(not isinstance(value,(int,float)) or isinstance(value,bool) or not 0 <= value <= 100 or not math.isfinite(value) for value in (frame.x,frame.y)):
                reason = "invalid_frame_binding"
        applied = reason == "applied"
        if applied:
            self.frame = asdict(candidates[0]); self.status, self.warning = "ready", ""
            self.effects.add(request.request_id)
        elif isinstance(request, SelectionRequest) and request.epoch == self.epoch:
            self.status, self.warning = "blocked", reason
        result = {"phase":"selection_attempt", "request_id":getattr(request,"request_id",None),
            "requested_current":self.selected, "observation":getattr(request,"observation",None),
            "origin":request.origin.as_dict() if isinstance(request,SelectionRequest) else None,
            "selection_epoch":getattr(request,"epoch",None), "current_epoch":self.epoch,
            "result":"applied" if applied else "blocked", "reason":reason,
            "frame":deepcopy(self.frame),
            "wrong_source":bool(applied and self._wrong_source())}
        self.attempts.append(deepcopy(result))
        return result

    def state(self):
        self.synchronize()
        return {"selected":self.selected,"epoch":self.epoch,"status":self.status,
                "warning":self.warning,"highlight":deepcopy(self.frame),
                "wrong_source":self._wrong_source(),
                "attempts":deepcopy(self.attempts)}
