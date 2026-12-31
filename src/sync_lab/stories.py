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
    return {**{case: await educational_trace(case) for case in PLANS}, "provenance": await provenance_trace()}


async def provenance_trace():
    """Real local controller, fictional frames, independently fixed expected source."""
    from dataclasses import asdict
    from .selection import FrameSelection, DEMO_BINDINGS
    from .selection_oracle import judge_selection
    trials=[]
    labels=["Open multi-study report D", "Save two distinct 7 mm sources", "Select M1; delay its image", "Select M2 instead", "M2 resolves to S2 / frame42", "Release the late M1 lookup", "Clear selection and both highlights"]
    for mode in ("naive","guarded"):
        hub,client=Hub(),Subscriber(guarded=True)
        events,jobs,sources,finished,requests=[],[],{}, {},[]
        selector=None
        async def deliver(payload):
            note,_=await hub.process(payload)
            return client.receive(note)
        for index,label in enumerate(labels,1):
            action=f"p{index}"
            if index==1:
                await deliver(open_event("D",event_id=action,sequence=1))
                selector=FrameSelection(client,guarded=mode=="guarded")
            elif index==2:
                for number,(mid,study) in enumerate((("M1","S1"),("M2","S2")),2):
                    pending=await deliver(update_event(client.version,report="D",measurement=mid,study=study,event_id=f"p2-{mid}",sequence=number))
                    for job in pending:
                        jobs.append(job);sources[job.event_id]=action
                        attempt={**client.finish(job),"action":action,"source_action":action,"origin_session":job.session,"current_revision":job.revision}
                        finished[job.event_id]=attempt;events.append(attempt)
            elif index==3: requests.append(selector.select("M1"))
            elif index==4: requests.append(selector.select("M2"))
            elif index in (5,6):
                request=requests[1] if index==5 else requests[0]
                events.append({**selector.finish(request),"action":action,"source_action":"p4" if index==5 else "p3"})
            else: selector.select(None)
            debug_jobs=[{"event_id":job.event_id,"source_action":sources[job.event_id],"origin":job.origin.as_dict(),
                "generation":job.generation,"session":job.session,"measurement":job.measurement,"revision":job.revision,
                "current_revision":client.revisions[(job.origin,job.measurement)],"value":deepcopy(job.value),
                "status":"finished","attempt":deepcopy(finished[job.event_id])} for job in jobs]
            selection=selector.state()
            selection["bindings"]=[asdict(binding) for binding in DEMO_BINDINGS]
            selection["jobs"]=[{**asdict(request),"origin":request.origin.as_dict()} for request in requests]
            events.append({"phase":"checkpoint","action":action,"label":label,"state":client.state(),"debug":{
                "jobs":debug_jobs,"stores":deepcopy(hub.topic("t1").snapshots),"hub_identity":hub.snapshot("t1")["identity"],"selection":selection}})
        verdict=judge_selection(events)
        trials.append({"mode":mode,"events":events,"summary":{"mode":mode,"wrong_writes":0,"duplicate_effects":0,
            "callback_attempts":len(jobs),"selection_attempts":verdict["attempts"],"wrong_source_frames":verdict["wrong_source_frames"]},"selection_verdict":verdict})
    if not trials[1]["selection_verdict"]["correct"] or trials[0]["selection_verdict"]["wrong_source_frames"]!=1:
        raise ValueError("Source-frame teaching trace failed independent expected result")
    return {"case":"provenance","seed":17,"transport":"memory","tutorial":True,
        "provenance":{"kind":"Actual Python FrameSelection controller with Hub/Subscriber-owned Observations", "measured":False,
          "note":"Local synthetic frame lookup; no DiagnosticReport-select wire handler, clinical image or vendor integration is implemented."},
        "schedule":[{"action":f"p{i}","kind":"source-selection","label":label} for i,label in enumerate(labels,1)],"trials":trials}
