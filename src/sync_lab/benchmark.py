"""Open-loop loopback load: absolute arrivals, explicit exclusions, matched schedules."""
import asyncio
import json
from copy import deepcopy
from websockets.exceptions import ConnectionClosedOK
import random
import time
import httpx
from .driver import local_server, subscribe
from .fixtures import open_event, update_event
from .stats import summarize, paired
from .subscriber import Subscriber, reconcile

class ViewerState:
    """Viewer owns acknowledged versions independently of the reporting socket."""
    def __init__(self):
        self.version = None
        self.identity = None
        self.sequence = -1
    def accepted(self, notification, sequence):
        if sequence > self.sequence:
            self.version = notification["event"]["context.versionId"]
            self.identity = deepcopy(notification["lab.snapshot"]["identity"])
            self.sequence = sequence
    def can_update(self, report="A"):
        return self.version is not None and self.identity is not None and self.identity["report"] == report

def assess_trial(mode, scenario, sessions, schedule, outcomes, attempts, events, stats):
    opportunities = sum(r["kind"] == "callback" for r in schedule)
    missed_callbacks = sum(x["phase"] == "callback_missed" for x in events)
    recoveries = [x for x in events if x["phase"] == "recovery"]
    expected_requests = sum(r["kind"] != "callback" for r in schedule)
    expected_ids = {(r.get("topic"), r.get("event_id")) for r in schedule if r["kind"] != "callback"}
    observed_ids = {(r.get("topic"), r.get("event_id")) for r in outcomes}
    terminal_complete = len(outcomes) == expected_requests and len(observed_ids) == len(outcomes) and observed_ids == expected_ids
    if scenario != "clean":
        terminal_complete = terminal_complete and len(attempts) + missed_callbacks == opportunities
    wrong = sum(a["result"] == "applied" and a["origin"] != a["view"] for a in attempts)
    fault_observed = True if scenario == "clean" else bool(attempts)
    if scenario == "delayed":
        fault_observed = wrong > 0 if mode == "naive" else any(a["result"] == "blocked" and a["reason"] == "view_changed" for a in attempts)
    recovery_ok = scenario != "disconnect" or (len(recoveries) == sessions and all(r["ready"] for r in recoveries))
    receiver_errors = [event for event in events if event["phase"] == "receiver_stopped"]
    return {"receiver_errors": receiver_errors, "fault_opportunities": opportunities, "missed_callbacks": missed_callbacks, "expected_requests": expected_requests, "terminal_records_complete": terminal_complete, "fault_observed": fault_observed, "measurement_valid": terminal_complete and stats["sample_size"] > 0 and fault_observed and not receiver_errors, "recovery_ok": recovery_ok}

async def trial(base, mode, sessions, seed, scenario, duration=2, spacing=.1, deadline=2):
    rng = random.Random(seed)
    states = []
    events, outcomes = [], []
    start = time.perf_counter() + .1
    schedule = []
    async with httpx.AsyncClient(timeout=deadline, limits=httpx.Limits(max_connections=max(100, sessions * 3))) as http:
        for n in range(sessions):
            topic = f"load-{mode}-{scenario}-{seed}-{n}"
            client = Subscriber(topic=topic, guarded=mode == "guarded")
            state = {"topic": topic, "client": client, "ws": await subscribe(http, base, topic), "pending": {}, "jobs": {}, "dropped": False, "saved_m1": False, "viewer": ViewerState()}
            states.append(state)
        async def receiver(state):
            socket = state["ws"]
            try:
                async for wire in socket:
                    note = json.loads(wire)
                    if "lab.current" in note:
                        continue
                    jobs = state["client"].receive(note)
                    events.append({"phase": "notification_received", "topic": state["topic"], "event_id": note["id"], "state": state["client"].state(), "driver_received_ns": time.perf_counter_ns()})
                    state["jobs"][note["id"]] = jobs
                    if scenario == "clean":
                        for job in jobs:
                            state["client"].finish(job)
                    future = state["pending"].get(note["id"])
                    if future is not None and not future.done():
                        if not note["event"]["hub.event"].endswith("update") or scenario == "clean":
                            observed = {"topic": state["topic"], "action": note["id"], "state": state["client"].state()}
                            returned = await http.post(f"{base}/observer/{state['topic']}/{note['id']}", json=observed)
                            returned.raise_for_status()
                            if not future.done():
                                future.set_result(observed["state"])
                    await socket.send(json.dumps({"id": note["id"], "status": 202}))
            except ConnectionClosedOK as exc:
                if state["dropped"] or socket is not state["ws"]:
                    events.append({"phase": "planned_connection_close", "topic": state["topic"]})
                else:
                    events.append({"phase": "receiver_stopped", "topic": state["topic"], "type": type(exc).__name__})
            except Exception as exc:
                events.append({"phase": "receiver_stopped", "topic": state["topic"], "type": type(exc).__name__})
        readers = [asyncio.create_task(receiver(s)) for s in states]
        start = time.perf_counter() + .1
        async def dispatch_request(state, row):
            dispatch = time.perf_counter_ns()
            event_id = row["event_id"]
            entry = {**row, "mode": mode, "dispatch_lag_ms": max(0, (time.perf_counter() - start - row["due_s"]) * 1000)}
            if row["kind"] == "callback":
                jobs = state["jobs"].get(row["source_event"], [])
                if not jobs:
                    events.append({**entry, "phase": "callback_missed", "result": "missed", "reason": "missed_callback_precondition"})
                    return
                for job in jobs:
                    attempt = state["client"].finish(job)
                    events.append({**attempt, **entry, "phase": "callback", "attempt_latency_ns": time.perf_counter_ns() - dispatch})
                    future = state["pending"].get(row["source_event"])
                    if future is not None and not future.done():
                        observed = {"topic": state["topic"], "action": row["source_event"], "state": state["client"].state()}
                        returned = await http.post(f"{base}/observer/{state['topic']}/{row['source_event']}", json=observed)
                        returned.raise_for_status()
                        if not future.done():
                            future.set_result(observed["state"])
                return
            if row["kind"] == "update":
                if not state["viewer"].can_update("A"):
                    outcomes.append({**entry, "outcome": "skipped", "reason": "no_valid_A_version"})
                    return
                payload = update_event(state["viewer"].version, topic=state["topic"], event_id=event_id, sequence=row["sequence"])
            else:
                payload = open_event(row["report"], topic=state["topic"], event_id=event_id, sequence=row["sequence"])
            expected_saved = state["saved_m1"] or row["kind"] == "update"
            future = asyncio.get_running_loop().create_future()
            state["pending"][event_id] = future
            try:
                response = await http.post(base + "/hub", json=payload, headers={"content-type": "application/fhir+json"})
                ack = time.perf_counter_ns()
                if response.status_code != 202:
                    outcomes.append({**entry, "outcome": "rejected", "status": response.status_code})
                    return
                state["viewer"].accepted(response.json()["notification"], row["sequence"])
                expected = payload["event"]["hub.event"]
                if expected.endswith("update"):
                    state["saved_m1"] = True
                await asyncio.wait_for(future, max(.000001, deadline - (time.perf_counter_ns() - dispatch) / 1e9))
                observed = await asyncio.wait_for(http.get(f"{base}/observer/{state['topic']}/{event_id}"), max(.000001, deadline - (time.perf_counter_ns() - dispatch) / 1e9))
                observed.raise_for_status()
                receipt_envelope = observed.json()
                if receipt_envelope["topic"] != state["topic"] or receipt_envelope["action"] != event_id:
                    raise ValueError("observer receipt identity mismatch")
                receipt = receipt_envelope["state"]
                target = row.get("report", "A")
                identity = {"topic": state["topic"], "report": target, "patient": "P1", "studies": ["S1" if target == "A" else "S2"]}
                # This expected state is derived from the declared synthetic schedule,
                # rather than trusting the client's disposition or the hub snapshot.
                wanted = {"M1": ("A", 7, "mm")} if target == "A" and expected_saved else {}
                actual = {mid: (v["report"], v["value"], v["unit"]) for mid, v in receipt["visible"].items()}
                if receipt["version"] != receipt_envelope.get("observer_context_version") or receipt["view"] != identity:
                    outcomes.append({**entry, "outcome": "superseded", "reason": "newer_context_before_verified_display"})
                elif not receipt["ready"]:
                    outcomes.append({**entry, "outcome": "rejected", "reason": "editing_blocked"})
                elif actual != wanted or any(v["origin"] != identity for v in receipt["visible"].values()):
                    outcomes.append({**entry, "outcome": "rejected", "reason": "independent_display_mismatch", "actual": actual, "expected": wanted})
                else:
                    outcomes.append({**entry, "outcome": "completed", "latency_ns": time.perf_counter_ns() - dispatch, "ack_latency_ns": ack - dispatch})
            except (TimeoutError, httpx.TimeoutException):
                outcomes.append({**entry, "outcome": "timed_out"})
            except httpx.HTTPError as exc:
                outcomes.append({**entry, "outcome": "rejected", "reason": type(exc).__name__})
            finally:
                state["pending"].pop(event_id, None)
        outstanding = 0
        outstanding_limit = max(100, sessions * 4)
        async def request(state, row):
            nonlocal outstanding
            await asyncio.sleep(max(0, start + row["due_s"] - time.perf_counter()))
            if row["kind"] == "callback":
                return await dispatch_request(state, row)
            if outstanding >= outstanding_limit:
                outcomes.append({**row, "mode": mode, "outcome": "overflow", "reason": "outstanding_limit", "dispatch_lag_ms": max(0, (time.perf_counter() - start - row["due_s"]) * 1000)})
                return
            outstanding += 1
            try:
                return await dispatch_request(state, row)
            finally:
                outstanding -= 1
        async def connection_fault(state, offset):
            await asyncio.sleep(max(0, start + offset - time.perf_counter()))
            state["client"].disconnect()
            state["dropped"] = True
            await state["ws"].close()
            events.append({"phase": "disconnect", "topic": state["topic"], "due_s": offset})
            await asyncio.sleep(min(.25, duration / 4))
            state["ws"] = await subscribe(http, base, state["topic"])
            state["dropped"] = False
            reader = asyncio.create_task(receiver(state))
            readers.append(reader)
            restored = time.perf_counter_ns()
            recovered = await reconcile(state["client"], http, base)
            events.append({"phase": "recovery", "topic": state["topic"], "ready": recovered, "latency_ns": time.perf_counter_ns() - restored})
        tasks = []
        for state in states:
            offset = rng.uniform(0, spacing / 4)
            cycles = max(1, int(duration / (spacing * 4)))
            for cycle in range(cycles):
                sequence = cycle * 4
                due = offset + cycle * spacing * 4
                rows = [{"kind": "open", "report": "A", "due_s": due}, {"kind": "update", "due_s": due + spacing}, {"kind": "open", "report": "B", "due_s": due + spacing * 2}, {"kind": "callback", "due_s": due + spacing * 3, "source_event": f"{state['topic']}-{sequence+2}"}]
                for i, row in enumerate(rows, start=1):
                    if row["kind"] == "callback" and scenario == "clean":
                        continue
                    row.update({"topic": state["topic"], "session_index": int(state["topic"].rsplit("-", 1)[1]), "event_id": f"{state['topic']}-{sequence+i}", "sequence": sequence+i})
                    schedule.append(row)
                    tasks.append(asyncio.create_task(request(state, row)))
            if scenario == "disconnect":
                tasks.append(asyncio.create_task(connection_fault(state, duration * .35)))
        await asyncio.gather(*tasks)
        await asyncio.sleep(.02)
        for state in states:
            state["dropped"] = True
            await state["ws"].close()
        for reader in readers:
            reader.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
    attempts = [a for state in states for a in state["client"].attempts]
    wrong = sum(a["result"] == "applied" and a["origin"] != a["view"] for a in attempts)
    effects = [a for state in states for a in state["client"].effects]
    unique = {(a["origin"]["topic"], a["event_id"], a["measurement"], a["view_generation"]) for a in effects}
    stats = summarize(outcomes)
    assessment = assess_trial(mode, scenario, sessions, schedule, outcomes, attempts, events, stats)
    return {**stats, "mode": mode, "sessions": sessions, "seed": seed, "scenario": scenario, "wrong_writes": wrong, "duplicate_effects": len(effects) - len(unique), "callback_attempts": len(attempts), **assessment, "max_dispatch_lag_ms": max((x["dispatch_lag_ms"] for x in outcomes), default=0), "display_mismatches": sum(x.get("reason") == "independent_display_mismatch" for x in outcomes), "recoveries": [x for x in events if x["phase"] == "recovery"], "duration_s": duration, "spacing_s": spacing, "outstanding_limit": outstanding_limit, "outcomes": outcomes, "events": events, "schedule": schedule}

async def benchmark(session_grid=(1, 10, 50), seeds=(17, 23, 31, 43, 59), scenarios=("clean", "delayed", "disconnect"), duration=2, spacing=.1):
    rows = []
    for sessions in session_grid:
        for seed_index, seed in enumerate(seeds):
            for scenario in scenarios:
                for mode in (("naive", "guarded") if seed_index % 2 == 0 else ("guarded", "naive")):
                    async with local_server() as base:
                        rows.append(await trial(base, mode, sessions, seed, scenario, duration, spacing))
    return {"kind": "loopback_open_loop_smoke", "duration_s": duration, "spacing_s": spacing, "warmup_s": 0, "deadline_s": 2, "rows": rows, "paired": paired(rows), "valid": all(r["measurement_valid"] and r["recovery_ok"] for r in rows) and all(r["wrong_writes"] == 0 and r["duplicate_effects"] == 0 for r in rows if r["mode"] == "guarded"), "limitations": ["Short local experiment; sparse tails are flagged.", "This is not the manual's proposed 60-second steady-state study.", "Latency measures Python subscriber receipt; browser rendering excluded.", "Missing callback preconditions remain skipped outcomes."]}
