"""Deterministic barriers, loopback clients, and reproducible artifact writing."""
import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
import importlib.metadata
import hashlib
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import time
import zipfile
import httpx
import uvicorn
from websockets.asyncio.client import connect
from .fixtures import open_event, update_event, schedule
from .hub import Hub, create_app
from .oracle import judge
from .protocol import EVENTS
from .subscriber import Subscriber

@asynccontextmanager
async def local_server():
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error", lifespan="off")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(500):
            if server.started:
                break
            if task.done():
                task.result()
            await asyncio.sleep(.002)
        if not server.started:
            raise TimeoutError("loopback server did not start")
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 5)
        sock.close()

async def subscribe(http, base, topic):
    response = await http.post(f"{base}/hub", data={"hub.mode": "subscribe", "hub.channel.type": "websocket", "hub.topic": topic, "hub.events": ",".join(EVENTS)})
    response.raise_for_status()
    ws = await connect(response.json()["hub.channel.endpoint"])
    confirmation = json.loads(await asyncio.wait_for(ws.recv(), 3))
    if confirmation["hub.topic"] != topic or set(confirmation["hub.events"].split(",")) != set(EVENTS) or confirmation["hub.lease_seconds"] <= 0:
        raise ValueError("invalid subscription confirmation")
    return ws

async def submit(http, base, payload, subscriber=None):
    """Viewer adapter: unresolved requests preserve the header and disable edits."""
    response = await http.post(f"{base}/hub", json=payload, headers={"content-type": "application/fhir+json"})
    if response.status_code != 202 and subscriber is not None:
        subscriber.block("Request rejected: resolve identity/version and reconcile before editing")
    return response

async def replay_one(mode="guarded", seed=17, transport="loopback", base=None):
    if transport == "loopback" and base is None:
        async with local_server() as address:
            return await replay_one(mode, seed, transport, address)
    client = Subscriber(guarded=mode == "guarded")
    hub = Hub()
    events, latencies = [], []
    jobs = []
    sockets = []
    async with httpx.AsyncClient(timeout=3) as http:
        if transport == "loopback":
            sockets = [await subscribe(http, base, "t1") for _ in range(2)]
        async def deliver(payload, action):
            dispatched = time.perf_counter_ns()
            if transport == "loopback":
                response = await submit(http, base, payload, client)
                response.raise_for_status()
                ack = time.perf_counter_ns()
                notifications = [json.loads(await asyncio.wait_for(ws.recv(), 3)) for ws in sockets]
                if any(n["id"] != payload["id"] for n in notifications) or notifications[0] != notifications[1]:
                    raise ValueError("two subscribers received divergent events")
                for ws in sockets:
                    await ws.send(json.dumps({"id": payload["id"], "status": 202}))
                notification = notifications[1]
            else:
                notification, _ = await hub.process(json.loads(json.dumps(payload)))
                ack = time.perf_counter_ns()
            pending = client.receive(notification)
            if transport == "loopback":
                observed = {"topic": client.topic, "action": action, "state": client.state()}
                returned = await http.post(f"{base}/observer/{client.topic}/{action}", json=observed)
                returned.raise_for_status()
                verified = await http.get(f"{base}/observer/{client.topic}/{action}")
                verified.raise_for_status()
                returned_receipt = verified.json()
                current_version = returned_receipt.pop("observer_context_version")
                if returned_receipt != observed or current_version != observed["state"]["version"]:
                    raise ValueError("observer return receipt diverged or was superseded")
            receipt = time.perf_counter_ns()
            events.append({"phase": "receipt", "action": action, "event_id": payload["id"], "driver_dispatched_ns": dispatched, "hub_ack_ns": ack, "driver_received_ns": receipt, "completion_semantics": "update_staged_not_display_ready" if pending else "context_committed", "state": client.state()})
            latencies.append(receipt - dispatched)
            return notification, pending
        try:
            for index, action in enumerate(schedule(seed), start=1):
                aid = action["action"]
                if action["kind"] == "callback":
                    entered, release = asyncio.Event(), asyncio.Event()
                    async def complete():
                        entered.set()
                        await release.wait()
                        attempt = client.finish(jobs[0])
                        events.append({**attempt, "action": aid, "source_action": "a2", "driver_received_ns": time.perf_counter_ns()})
                    task = asyncio.create_task(complete())
                    await entered.wait()
                    # B's receipt above is the barrier, independent of wall-clock sleeps.
                    if client.active.report != "B":
                        raise ValueError("callback barrier: B is not committed")
                    release.set()
                    await asyncio.wait_for(task, 3)
                    saved = None
                else:
                    if action["kind"] == "update":
                        payload = update_event(client.version, event_id="evt-a2", sequence=index)
                    else:
                        payload = open_event(action["report"], event_id=f"evt-{aid}", sequence=index, close=action["kind"] == "close")
                    notification, pending = await deliver(payload, aid)
                    jobs.extend(pending)
                    saved = notification["lab.snapshot"]["rows"]
                events.append({"phase": "checkpoint", "action": aid, "label": action["label"], "state": client.state(), "saved": saved})
        finally:
            for ws in sockets:
                await ws.close()
    summary = judge(events)
    summary.update({"mode": mode, "transport": transport, "seed": seed, "state_receipt_latencies_ns": latencies})
    return {"mode": mode, "events": events, "summary": summary}

async def replay_pair(seed=17, transport="loopback"):
    trials = [await replay_one(mode, seed, transport) for mode in ("naive", "guarded")]
    valid = trials[0]["summary"]["wrong_writes"] == 1 and trials[0]["summary"]["complete"] and trials[1]["summary"]["correct"]
    return {"case": "switch", "seed": seed, "transport": transport, "valid": valid, "schedule": schedule(seed), "trials": trials}


def metadata(command, settings):
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], stderr=subprocess.DEVNULL, text=True))
    except subprocess.CalledProcessError:
        revision, dirty = None, None
    packages = {}
    for name in ("fastapi", "uvicorn", "httpx", "websockets"):
        packages[name] = importlib.metadata.version(name)
    source_root = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for source in sorted(source_root.rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:
            digest.update(str(source.relative_to(source_root)).encode())
            digest.update(source.read_bytes())
    return {"source_sha256": digest.hexdigest(), "started_utc": datetime.now(timezone.utc).isoformat(), "command": command, "source_revision": revision, "dirty": dirty, "python": platform.python_version(), "os": platform.system(), "machine_class": platform.machine(), "logical_cpus": os.cpu_count(), "dependencies": packages, "settings": settings, "timing": "driver HTTP dispatch through WS state application and HTTP observer return/verification; single-process components; browser paint excluded"}


def archive_source(directory):
    """Keep the exact measured implementation, even before a Git history exists."""
    package = Path(__file__).resolve().parent
    root = package.parents[1]
    target = Path(directory) / "source.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for source in sorted(package.rglob("*")):
            if source.is_file() and "__pycache__" not in source.parts:
                archive.write(source, source.relative_to(root))
        for name in ("pyproject.toml", "requirements-snapshot.txt"):
            if (root / name).is_file():
                archive.write(root / name, name)
    return hashlib.sha256(target.read_bytes()).hexdigest()

def write_run(directory, result, command, prepared=False):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    marker = path / "INCOMPLETE"
    if prepared:
        if not marker.exists() or not (path / "source.zip").exists():
            raise ValueError("prepared run provenance missing")
    else:
        if any(path.iterdir()):
            raise ValueError("output directory must be empty")
        marker.write_text("Run artifacts are not complete.\n")
        provenance = metadata(command, {k: result[k] for k in ("case", "seed", "transport") if k in result})
        provenance["source_archive_sha256"] = archive_source(path)
        (path / "manifest.json").write_text(json.dumps(provenance, indent=2) + "\n")
    (path / "schedule.json").write_text(json.dumps(result.get("schedule", []), indent=2) + "\n")
    trials = result.get("trials", [result])
    with (path / "events.jsonl").open("w") as stream:
        for trial in trials:
            for row in trial.get("events", []):
                stream.write(json.dumps({"mode": trial["mode"], **row}) + "\n")
    (path / "summary.json").write_text(json.dumps({k: v for k, v in result.items() if k not in ("schedule", "trials")} | {"trials": [x["summary"] for x in trials]}, indent=2) + "\n")
    (path / "replay.json").write_text(json.dumps(result, indent=2) + "\n")
    (path / "notes.md").write_text("Local synthetic experiment. The naive fault is intentional. See summary.json for measured counts and limitations in README.md.\n")
    marker.unlink()
