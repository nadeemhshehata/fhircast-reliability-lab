"""Atomic topic state and a loopback-only educational HTTP/WebSocket transport."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass, field
from importlib.resources import files
import json
import os
from html import escape
import time
from urllib.parse import parse_qs
from uuid import uuid4
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from .protocol import ProtocolError, EVENTS, envelope, parse_identity, parse_updates, require

@dataclass
class Topic:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    active: object = None
    version: str | None = None
    context: list = field(default_factory=list)
    snapshots: dict = field(default_factory=dict)
    cache: dict = field(default_factory=dict)
    last_stamp: object = None
    channels: set = field(default_factory=set)

class Hub:
    def __init__(self):
        self.topics = {}
    def topic(self, name):
        return self.topics.setdefault(name, Topic())
    def snapshot(self, name):
        state = self.topic(name)
        rows = deepcopy(state.snapshots.get(state.active.report, {})) if state.active else {}
        content = {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": deepcopy(row["resource"])} for row in rows.values()]}
        context = deepcopy(state.context)
        if state.active:
            context.append({"key": "content", "resource": deepcopy(content)})
        return {"topic": name, "identity": state.active.as_dict() if state.active else None, "context.type": "DiagnosticReport" if state.active else "", "context.versionId": state.version or "", "context": context, "timestamp": state.last_stamp.isoformat() if state.last_stamp else None, "content": content, "rows": rows}

    async def process(self, payload):
        topic, kind, stamp, context = envelope(payload)
        state = self.topic(topic)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        async with state.lock:
            prior = state.cache.get(payload["id"])
            if prior:
                require(prior[0] == canonical, "event id reused with different payload", 409)
                if "lab.rejection" in prior[1]:
                    raise ProtocolError(prior[1]["lab.rejection"], prior[1]["lab.status"])
                return deepcopy(prior[1]), False
            try:
                require(state.last_stamp is None or stamp >= state.last_stamp, "event predates current context", 409)
                previous = state.version
                if kind in ("DiagnosticReport-open", "DiagnosticReport-close"):
                    identity = parse_identity(payload)
                    if kind.endswith("close"):
                        require(state.active == identity, "only current report can close", 409)
                        state.snapshots.pop(identity.report, None)
                        state.active, state.context = None, []
                    else:
                        require("context.versionId" not in payload["event"], "open requests cannot assign hub version")
                        state.active, state.context = identity, deepcopy(context)
                        state.snapshots.setdefault(identity.report, {})
                else:
                    require(state.active is not None, "no current report", 409)
                    require(payload["event"].get("context.versionId") == state.version, "stale context version", 409)
                    updates = parse_updates(payload, state.active)
                    # Validate all entries before replacing the candidate; rejection leaves every field untouched.
                    candidate = deepcopy(state.snapshots[state.active.report])
                    candidate.update(updates)
                    state.snapshots[state.active.report] = candidate
                state.version = "v-" + uuid4().hex
                state.last_stamp = stamp
                notification = deepcopy(payload)
                notification["event"]["context.versionId"] = state.version
                if kind.endswith("update"):
                    notification["event"]["context.priorVersionId"] = previous
                # Explicit lab extension: no browser state is used by the oracle or benchmark.
                notification["lab.snapshot"] = self.snapshot(topic)
                state.cache[payload["id"]] = (canonical, deepcopy(notification))
                for queue in tuple(state.channels):
                    try:
                        queue.put_nowait(deepcopy(notification))
                    except asyncio.QueueFull:
                        # Never silently discard: mark channel terminal and force reconciliation.
                        while not queue.empty():
                            queue.get_nowait()
                        queue.put_nowait({"lab.error": "channel overflow; reconnect and reconcile"})
                return deepcopy(notification), True
            except ProtocolError as exc:
                state.cache[payload["id"]] = (canonical, {"lab.rejection": str(exc), "lab.status": exc.status})
                raise



def create_app(hub=None):
    service = hub or Hub()
    app = FastAPI(title="Synthetic FHIRcast reliability lab", version="0.1.0")
    app.state.hub = service
    app.state.subscriptions = {}
    app.state.observations = {}

    @app.get("/health")
    async def health():
        return {"status": "ok", "project": "fhircast-reliability-lab", "synthetic": True}

    @app.get("/", response_class=HTMLResponse)
    async def index():
        configuration = {
            "mode": "local", "traceUrl": "./api/replay",
            "scenariosUrl": "./assets/data/scenarios.json", "evidenceUrl": "./assets/data/evidence.json",
            "homeUrl": os.environ.get("LAB_DASHBOARD_URL", "http://127.0.0.1:8000"),
            "repositoryUrl": "https://github.com/nadeemhshehata/fhircast-reliability-lab",
        }
        encoded = json.dumps(configuration).replace("<", "\\u003c")
        return files("sync_lab").joinpath("static/index.html").read_text().replace("__LAB_CONFIG__", encoded)

    @app.get("/api/replay")
    async def demo():
        from .driver import replay_pair
        return await replay_pair(transport="memory")

    @app.post("/hub")
    async def post_hub(request: Request):
        media = request.headers.get("content-type", "").split(";")[0]
        try:
            body = await request.body()
            require(len(body) <= 1_000_000, "request too large", 413)
            if media == "application/x-www-form-urlencoded":
                parsed = parse_qs(body.decode(), keep_blank_values=True)
                require(all(len(v) == 1 for v in parsed.values()), "duplicate subscription parameter", 400)
                form = {k: v[0] for k, v in parsed.items()}
                require(form.get("hub.mode") == "subscribe" and form.get("hub.channel.type") == "websocket", "websocket subscribe required", 400)
                topic = form.get("hub.topic", "")
                require(topic and len(topic) < 150 and "/" not in topic, "valid topic required", 400)
                events = set(form.get("hub.events", "").split(","))
                canonical = {e.lower(): e for e in EVENTS}
                require(events and all(e.lower() in canonical for e in events), "unsupported subscription events", 400)
                lease = min(int(form.get("hub.lease_seconds", 3600)), 3600)
                require(lease > 0, "positive lease required", 400)
                token = uuid4().hex
                app.state.subscriptions[token] = {"topic": topic, "events": {canonical[e.lower()] for e in events}, "lease": lease, "expires": time.monotonic() + lease}
                endpoint = str(request.base_url).replace("http://", "ws://").replace("https://", "wss://").rstrip("/") + "/channel/" + token
                return JSONResponse({"hub.channel.endpoint": endpoint}, status_code=202)
            require(media in ("application/fhir+json", "application/json"), "application/fhir+json required", 415)
            payload = json.loads(body)
            notification, changed = await service.process(payload)
            return JSONResponse({"id": notification["id"], "status": "accepted", "duplicate": not changed, "notification": notification}, status_code=202)
        except ProtocolError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status)
        except (ValueError, TypeError, KeyError, AttributeError):
            return JSONResponse({"error": "malformed request"}, status_code=422)

    @app.post("/observer/{topic}/{action}")
    async def observe(topic: str, action: str, request: Request):
        try:
            body = await request.body()
            require(len(body) <= 1_000_000, "observation too large", 413)
            receipt = json.loads(body)
            require(isinstance(receipt, dict) and receipt.get("topic") == topic and receipt.get("action") == action and isinstance(receipt.get("state"), dict), "receipt identity mismatch", 422)
            app.state.observations[(topic, action)] = deepcopy(receipt)
            return {"received": action}
        except ProtocolError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status)
        except (ValueError, TypeError):
            return JSONResponse({"error": "malformed observation"}, status_code=422)

    @app.get("/observer/{topic}/{action}")
    async def observation(topic: str, action: str):
        receipt = app.state.observations.pop((topic, action), None)
        if receipt is not None:
            receipt["observer_context_version"] = service.topic(topic).version
        return JSONResponse(receipt if receipt else {"error": "receipt not available"}, status_code=200 if receipt else 404)

    @app.get("/hub/{topic}")
    async def current(topic: str):
        return service.snapshot(topic)

    @app.websocket("/channel/{token}")
    async def channel(ws: WebSocket, token: str):
        sub = app.state.subscriptions.pop(token, None)
        if sub is None or sub["expires"] <= time.monotonic():
            await ws.close(code=1008)
            return
        await ws.accept()
        queue = asyncio.Queue(maxsize=4096)
        state = service.topic(sub["topic"])
        state.channels.add(queue)
        await ws.send_json({"hub.mode": "subscribe", "hub.topic": sub["topic"], "hub.events": ",".join(sorted(sub["events"])), "hub.lease_seconds": sub["lease"]})
        if state.active:
            await ws.send_json({"lab.current": service.snapshot(sub["topic"])})
        async def send():
            while True:
                item = await queue.get()
                if "lab.error" in item:
                    await ws.send_json(item)
                    await ws.close(code=1013)
                    return
                if item["event"]["hub.event"] in sub["events"]:
                    await ws.send_json(item)
        async def receive():
            while True:
                receipt = await ws.receive_json()
                if not isinstance(receipt, dict) or not isinstance(receipt.get("id"), str) or receipt.get("status") not in (200, 202, 400, 409, 422):
                    await ws.close(code=1008)
                    return
        sender, receiver = asyncio.create_task(send()), asyncio.create_task(receive())
        try:
            done, pending = await asyncio.wait((sender, receiver), timeout=max(0, sub["expires"] - time.monotonic()), return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                task.result()
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            sender.cancel()
            receiver.cancel()
            try:
                await asyncio.gather(sender, receiver, return_exceptions=True)
            except asyncio.CancelledError:
                pass
            state.channels.discard(queue)
            try:
                await ws.close()
            except (RuntimeError, asyncio.CancelledError):
                pass
    app.mount("/assets", StaticFiles(directory=str(files("sync_lab").joinpath("static"))), name="educational-assets")
    return app

app = create_app()
