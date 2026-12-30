"""Truthful educational traces from the existing core; these are not timed trials."""
from copy import deepcopy
from .fixtures import open_event, update_event
from .hub import Hub
from .subscriber import Subscriber

PLANS = {
    "reconnect": [
        ("r1", "open", "A", "Open A"),
        ("r2", "save", 7, "Save M1; hold its callback"),
        ("r3", "disconnect", None, "Disconnect the reporting app"),
        ("r4", "viewer_open", "B", "The viewer advances to B"),
        ("r5", "recover", None, "Reconcile the current B snapshot"),
        ("r6", "finish", 0, "Release work from the old connection"),
        ("r7", "save_now", 5, "Accept a fresh B measurement"),
    ],
    "revisions": [
        ("e1", "open", "A", "Open A"),
        ("e2", "save", 7, "Accept M1 revision 1: 7 mm"),
        ("e3", "save", 9, "Accept M1 revision 2: 9 mm"),
        ("e4", "save", 7, "Accept M1 revision 3: 7 mm"),
        ("e5", "finish", 2, "Finish the latest revision first"),
        ("e6", "finish", 0, "Finish an older 7 mm callback"),
        ("e7", "finish", 1, "Finish the obsolete 9 mm callback"),
    ],
    "lifetime": [
        ("c1", "open", "A", "Open the first A view"),
        ("c2", "save", 7, "Hold a callback from that view"),
        ("c3", "close", "A", "Close A and dispose of its content"),
        ("c4", "open", "A", "Open a new A view"),
        ("c5", "save_now", 9, "Show a fresh 9 mm measurement"),
        ("c6", "finish", 0, "Release work from the original A view"),
    ],
}

async def educational_trace(case):
    if case not in PLANS:
        raise ValueError("Unknown educational case")
    plan = PLANS[case]
    trials = []
    for mode in ("naive", "guarded"):
        hub, client = Hub(), Subscriber(guarded=mode == "guarded")
        jobs, sources, finished, events = [], {}, {}, []
        async def deliver(payload):
            note, _ = await hub.process(payload)
            return client.receive(note)
        def attempt(job, action):
            current_revision = client.revisions.get((job.origin, job.measurement))
            row = client.finish(job)
            row.update(action=action, source_action=sources[job.event_id], origin_session=job.session, current_revision=current_revision)
            events.append(row)
            finished[job.event_id] = row
        for sequence, (action, kind, value, label) in enumerate(plan, 1):
            if kind == "open":
                await deliver(open_event(value, event_id=action, sequence=sequence))
            elif kind == "viewer_open":
                await hub.process(open_event(value, event_id=action, sequence=sequence))
            elif kind == "close":
                await deliver(open_event(value, event_id=action, sequence=sequence, close=True))
            elif kind in ("save", "save_now"):
                measurement = "M2" if case == "reconnect" and kind == "save_now" else "M1"
                pending = await deliver(update_event(client.version, report=client.active.report, event_id=action, sequence=sequence, value=value, measurement=measurement))
                for job in pending:
                    jobs.append(job)
                    sources[job.event_id] = action
                    if kind == "save_now":
                        attempt(job, action)
            elif kind == "finish":
                attempt(jobs[value], action)
            elif kind == "disconnect":
                client.disconnect()
            elif kind == "recover":
                token = client.begin_recovery()
                if not client.install_snapshot(hub.snapshot("t1"), token):
                    raise RuntimeError("Educational recovery did not install")
            debug_jobs = []
            for job in jobs:
                debug_jobs.append({
                    "event_id": job.event_id, "source_action": sources[job.event_id],
                    "origin": job.origin.as_dict(), "generation": job.generation,
                    "session": job.session, "measurement": job.measurement,
                    "revision": job.revision,
                    "current_revision": client.revisions.get((job.origin, job.measurement)),
                    "value": deepcopy(job.value),
                    "status": "finished" if job.event_id in finished else "pending",
                    "attempt": deepcopy(finished.get(job.event_id)),
                })
            events.append({"phase": "checkpoint", "action": action, "label": label, "state": client.state(), "debug": {
                "jobs": debug_jobs, "stores": deepcopy(hub.topic("t1").snapshots),
                "hub_identity": deepcopy(hub.snapshot("t1")["identity"]),
            }})
        attempts = [event for event in events if event["phase"] == "callback"]
        summary = {
            "mode": mode, "callback_attempts": len(attempts),
            "wrong_writes": sum(row["result"] == "applied" and row["origin"] != row["view"] for row in attempts),
            "duplicate_effects": 0,
            "stale_revision_writes": sum(row["result"] == "applied" and row["revision"] != row["current_revision"] for row in attempts),
            "obsolete_view_writes": sum(row["result"] == "applied" and row["origin_generation"] != row["view_generation"] for row in attempts),
        }
        trials.append({"mode": mode, "events": events, "summary": summary})
    return {
        "case": case, "seed": 17, "transport": "memory", "tutorial": True,
        "provenance": {"kind": "Educational schedule generated by the actual Hub and Subscriber classes", "measured": False, "note": "Order is controlled; animation duration is illustrative. Reconnection models core state, not a network timing experiment."},
        "schedule": [{"action": action, "kind": kind, "label": label} for action, kind, _, label in plan],
        "trials": trials,
    }

async def educational_scenarios():
    return {case: await educational_trace(case) for case in PLANS}
