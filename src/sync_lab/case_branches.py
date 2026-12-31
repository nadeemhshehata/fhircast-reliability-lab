"""Deterministic Case07 branch evidence from the real local Hub + Subscriber.

The shared story binding is simulated. These are correctness replays in logical
steps, not a new network benchmark and not a transcription-to-measurement path.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
from .fixtures import open_event, update_event
from .hub import Hub
from .subscriber import Subscriber
from .oracle import judge, FIXTURES


def expected_row():
    """Independent hand-authored owner/resource expectation, never read from client."""
    owner = {"topic": "t1", "report": "A", "patient": "P1", "studies": ["S1"]}
    resource = {"resourceType": "Observation", "id": "M1", "status": "preliminary",
        "code": {"text": "Synthetic length"}, "subject": {"reference": "Patient/P1"},
        "partOf": [{"reference": "ImagingStudy/S1"}], "valueQuantity": {"value": 7, "unit": "mm"}}
    return {"measurement": "M1", "value": 7, "unit": "mm", "report": "A", "origin": owner, "resource": resource}


def independent_checkpoints(branch):
    result = []
    for point in FIXTURES[branch]["checkpoints"]:
        view = None if point["view"] is None else {"topic": "t1", **deepcopy(point["view"])}
        visible = {"M1": expected_row()} if point["visible"] else {}
        result.append({"action": point["action"], "view": view, "visible": visible,
                       "saved_A_count": 0 if point["action"] == "a1" else 1})
    return result


def normalize_versions(value):
    tokens = {}
    def walk(item):
        if isinstance(item, dict):
            return {key: walk(value) for key, value in item.items()}
        if isinstance(item, list):
            return [walk(value) for value in item]
        if isinstance(item, str) and item.startswith("v-") and len(item) == 34:
            return tokens.setdefault(item, f"context-version-{len(tokens)+1:02d}")
        return item
    return walk(value)


async def branch_trial(branch, mode):
    hub, client = Hub(), Subscriber(guarded=mode == "guarded")
    events, job = [], None
    def record(row):
        events.append({"sequence": len(events)+1, **row})
    async def deliver(payload, action):
        notification, _ = await hub.process(payload)
        pending = client.receive(notification)
        record({"phase": "receipt", "action": action, "event_id": payload["id"], "state": client.state()})
        return pending
    labels = {
        "a1": "Open A", "a2": "Save A/M1 and hold display", "a3": "Switch to B" if branch == "switch" else "Stay on A",
        "a4": "Release the original A callback", "a5": "Close B" if branch == "switch" else "Keep A open",
        "a6": "Explicitly reopen A from saved content",
    }
    for ordinal, action in enumerate(labels, 1):
        if action == "a1":
            await deliver(open_event("A", event_id="evt-a1", sequence=ordinal), action)
        elif action == "a2":
            job = (await deliver(update_event(client.version, event_id="evt-a2", sequence=ordinal), action))[0]
        elif action == "a3" and branch == "switch":
            await deliver(open_event("B", event_id="evt-a3", sequence=ordinal), action)
        elif action == "a4":
            attempt = client.finish(job)
            record({**attempt, "action": action, "source_action": "a2", "origin_session": job.session, "view_session": client.session})
        elif action == "a5" and branch == "switch":
            await deliver(open_event("B", event_id="evt-a5", sequence=ordinal, close=True), action)
        elif action == "a6":
            await deliver(open_event("A", event_id="evt-a6", sequence=ordinal), action)
        record({"phase": "checkpoint", "action": action, "label": labels[action], "state": client.state(),
                "saved": deepcopy(hub.snapshot("t1")["rows"]), "saved_reports": deepcopy(hub.topic("t1").snapshots)})
    verdict = judge(events, case=branch)
    return normalize_versions({"events": events, "verdict": verdict})


async def case_branches():
    branches = {}
    for branch in ("switch", "stay"):
        modes = {mode: await branch_trial(branch, mode) for mode in ("naive", "guarded")}
        branches[branch] = {"expected_checkpoints": independent_checkpoints(branch), "modes": modes}
        guarded = modes["guarded"]["verdict"]
        naive = modes["naive"]["verdict"]
        if not guarded["correct"] or not naive["measurable"]:
            raise ValueError(f"Case07 {branch} failed independent validation")
        if branch == "switch" and (naive["wrong_writes"] != 1 or naive["safe"]):
            raise ValueError("Switch control failed to expose the actual wrong write")
        if branch == "stay" and not naive["correct"]:
            raise ValueError("Stay control did not allow legitimate work")
    source = Path(__file__).resolve().parent
    files = ["case_branches.py", "protocol.py", "hub.py", "subscriber.py", "fixtures.py", "oracle.py", "switch.expected.json", "stay.expected.json"]
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode()); digest.update((source/name).read_bytes())
    return {"schema_version": 1, "case": "07", "clock": {"kind": "logical steps", "unit": "action ID"},
            "provenance": {"kind": "actual local Hub and Subscriber correctness replay", "timed": False,
                "cross_lab_binding": "explicit simulated mapping; speech never creates this measurement",
                "version_tokens": "Opaque random tokens normalized only after real replay and independent verdict",
                "source_sha256": digest.hexdigest(), "source_files": files}, "branches": branches}
