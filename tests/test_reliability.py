import asyncio
from copy import deepcopy
import json
import pytest
from fastapi.testclient import TestClient
from sync_lab.hub import Hub, create_app
from sync_lab.protocol import ProtocolError, parse_identity
from sync_lab.fixtures import open_event, update_event
from sync_lab.subscriber import Subscriber
from sync_lab.driver import replay_pair, write_run
from sync_lab.oracle import judge
from sync_lab.stats import summarize, percentile_ms


def run(coro):
    return asyncio.run(coro)

async def opened(topic="t1"):
    hub = Hub()
    note, _ = await hub.process(open_event(topic=topic))
    client = Subscriber(topic)
    client.receive(note)
    return hub, client

async def pending():
    hub, client = await opened()
    note, _ = await hub.process(update_event(client.version))
    job = client.receive(note)[0]
    return hub, client, job

@pytest.mark.parametrize("transport", ["memory", "loopback"])
def test_same_schedule_exposes_control_and_guard_attempts(transport):
    result = run(replay_pair(transport=transport))
    assert result["valid"]
    naive, guarded = result["trials"]
    assert naive["summary"]["wrong_writes"] == 1
    assert guarded["summary"]["wrong_writes"] == 0
    assert guarded["summary"]["callback_attempts"] == 1
    assert naive["summary"]["callback_attempts"] == 1
    assert naive["events"][-1]["state"]["visible"] == guarded["events"][-1]["state"]["visible"]


def test_missing_callback_is_incomplete_even_with_correct_final_state():
    result = run(replay_pair(transport="memory"))["trials"][1]
    rows = [x for x in result["events"] if x["phase"] != "callback"]
    assert not judge(rows)["complete"]


def test_oracle_ignores_client_reason_string():
    rows = run(replay_pair(transport="memory"))["trials"][0]["events"]
    for row in rows:
        if row["phase"] == "callback":
            row["reason"] = "safely blocked"
    assert judge(rows)["wrong_writes"] == 1

@pytest.mark.parametrize("report", ["A", "D"])
def test_complete_identity_and_repeated_studies_preserved(report):
    event = open_event(report)
    identity = parse_identity(event)
    event["event"]["context"].reverse()
    assert parse_identity(event) == identity
    study = next(x for x in event["event"]["context"] if x["key"] == "study")
    event["event"]["context"].append(study)
    with pytest.raises(ProtocolError):
        parse_identity(event)


def test_missing_study_unknown_accession_and_cross_patient_reject():
    for mutation in ("missing", "accession", "patient"):
        event = open_event("D")
        studies = [x for x in event["event"]["context"] if x["key"] == "study"]
        if mutation == "missing":
            event["event"]["context"].remove(studies[0])
        elif mutation == "accession":
            studies[0]["resource"]["identifier"][0]["value"] = "UNKNOWN"
        else:
            studies[0]["resource"]["subject"]["reference"] = "Patient/P2"
        with pytest.raises(ProtocolError):
            parse_identity(event)


def test_atomic_invalid_second_entry_does_not_change_snapshot_or_version():
    async def scenario():
        hub, client = await opened()
        before = hub.snapshot("t1")
        payload = update_event(client.version)
        entries = payload["event"]["context"][1]["resource"]["entry"]
        invalid = deepcopy(entries[0])
        invalid["resource"]["id"] = "M2"
        invalid["request"]["url"] = "Observation/M2"
        invalid["resource"]["partOf"][0]["reference"] = "ImagingStudy/S2"
        entries.append(invalid)
        with pytest.raises(ProtocolError, match="source study mismatch"):
            await hub.process(payload)
        assert hub.snapshot("t1") == before
    run(scenario())


def test_two_writers_one_version_exactly_one_wins():
    async def scenario():
        hub, client = await opened()
        one = update_event(client.version, event_id="one", measurement="M1")
        two = update_event(client.version, event_id="two", measurement="M2")
        results = await asyncio.gather(hub.process(one), hub.process(two), return_exceptions=True)
        assert sum(isinstance(x, ProtocolError) for x in results) == 1
        assert len(hub.snapshot("t1")["rows"]) == 1
    run(scenario())


def test_identical_retry_no_second_mutation_changed_payload_rejected():
    async def scenario():
        hub, client = await opened()
        payload = update_event(client.version)
        first, changed = await hub.process(payload)
        second, changed_again = await hub.process(deepcopy(payload))
        assert changed and not changed_again and first == second
        payload["timestamp"] = "2027-01-01T00:00:00Z"
        with pytest.raises(ProtocolError, match="reused"):
            await hub.process(payload)
        rejected = update_event(first["event"]["context.versionId"], event_id="bad-id", sequence=3, study="S2")
        for _ in range(2):
            with pytest.raises(ProtocolError, match="source study mismatch"):
                await hub.process(rejected)
        rejected["event"]["context"][1]["resource"]["entry"][0]["resource"]["partOf"][0]["reference"] = "ImagingStudy/S1"
        with pytest.raises(ProtocolError, match="reused"):
            await hub.process(rejected)
    run(scenario())


def test_return_to_same_report_old_generation_blocked_and_saved_value_retained():
    async def scenario():
        hub, client, job = await pending()
        for report, n in (("B", 3), ("A", 4)):
            note, _ = await hub.process(open_event(report, event_id=f"open-{n}", sequence=n))
            client.receive(note)
        assert client.finish(job)["result"] == "blocked"
        assert client.visible["M1"]["value"] == 7
    run(scenario())


def test_revisions_7_9_7_and_unrelated_m2_do_not_confuse_freshness():
    async def scenario():
        hub, client, old = await pending()
        for i, (mid, val) in enumerate((("M1", 9), ("M1", 7), ("M2", 5)), start=3):
            note, _ = await hub.process(update_event(client.version, event_id=f"edit-{i}", sequence=i, measurement=mid, value=val))
            job = client.receive(note)[0]
            if i == 4:
                latest = job
        assert client.finish(old)["reason"] == "revision_superseded"
        assert client.finish(latest)["result"] == "applied"
        assert client.finish(latest)["reason"] == "duplicate_effect"
        assert len(client.effects) == 1
    run(scenario())


def test_disconnect_invalidates_pending_work_and_recovery_accepts_next_valid_change():
    async def scenario():
        hub, client, job = await pending()
        client.disconnect()
        token = client.begin_recovery()
        assert client.install_snapshot(hub.snapshot("t1"), token)
        assert client.finish(job)["result"] == "blocked"
        note, _ = await hub.process(update_event(client.version, event_id="fresh", sequence=3, value=9))
        assert client.finish(client.receive(note)[0])["result"] == "applied"
        assert client.visible["M1"]["value"] == 9
    run(scenario())

@pytest.mark.parametrize("next_kind", ["open", "close"])
def test_stale_snapshot_cannot_rollback_intervening_open_or_close(next_kind):
    async def scenario():
        hub, client = await opened()
        client.disconnect()
        token = client.begin_recovery()
        held = hub.snapshot("t1")
        note, _ = await hub.process(open_event("B" if next_kind == "open" else "A", event_id="new", sequence=3, close=next_kind == "close"))
        client.receive(note)
        assert not client.install_snapshot(held, token)
        assert (client.active.report if client.active else None) == ("B" if next_kind == "open" else None)
    run(scenario())


def test_version_gap_blocks_then_current_snapshot_recovers_without_losing_measurement():
    async def scenario():
        hub, client = await opened()
        missing, _ = await hub.process(update_event(client.version))
        latest, _ = await hub.process(update_event(missing["event"]["context.versionId"], event_id="latest", sequence=3, value=9))
        assert client.receive(latest) == []
        assert not client.ready
        assert client.install_snapshot(hub.snapshot("t1"), client.begin_recovery())
        assert client.visible["M1"]["value"] == 9
    run(scenario())


def test_old_open_and_cross_topic_event_cannot_mutate_display():
    async def scenario():
        hub, client = await opened()
        old = open_event("A", event_id="old", sequence=1)
        old["event"]["context.versionId"] = "opaque"
        newer, _ = await hub.process(open_event("B", event_id="b", sequence=3))
        client.receive(newer)
        client.receive(old)
        assert client.active.report == "B"
        other = open_event("A", topic="other", event_id="alien", sequence=4)
        other["event"]["context.versionId"] = "anything"
        client.receive(other)
        assert client.active.topic == "t1" and client.active.report == "B"
    run(scenario())


def test_snapshots_do_not_share_mutable_references():
    async def scenario():
        hub, client, job = await pending()
        client.finish(job)
        client.visible["M1"]["value"] = -1
        snapshot = hub.snapshot("t1")
        assert snapshot["rows"]["M1"]["value"] == 7
        snapshot["rows"].clear()
        assert hub.snapshot("t1")["rows"]["M1"]["value"] == 7
    run(scenario())


def test_close_does_not_reactivate_suspended_report():
    async def scenario():
        hub, client, _ = await pending()
        for payload in (open_event("B", event_id="b", sequence=3), open_event("B", event_id="close-b", sequence=4, close=True)):
            note, _ = await hub.process(payload)
            client.receive(note)
        assert hub.snapshot("t1")["identity"] is None
        assert client.active is None and client.visible == {}
        assert hub.topic("t1").snapshots["A"]["M1"]["value"] == 7
    run(scenario())


def test_api_media_types_bad_events_and_two_client_roundtrip():
    with TestClient(create_app()) as http:
        assert http.get("/health").json()["status"] == "ok"
        assert http.get("/").status_code == 200
        assert http.post("/hub", content="{}").status_code == 415
        assert http.post("/hub", json=[]).status_code == 422
        assert http.post("/hub", json={"id": "x", "event": {}}).status_code == 422
        response = http.post("/hub", data={"hub.mode": "subscribe", "hub.channel.type": "websocket", "hub.topic": "t1", "hub.events": "DiagnosticReport-open"})
        assert response.status_code == 202
        endpoint = response.json()["hub.channel.endpoint"].replace("ws://testserver", "")
        with http.websocket_connect(endpoint) as socket:
            assert socket.receive_json()["hub.topic"] == "t1"
            response = http.post("/hub", json=open_event(), headers={"content-type": "application/fhir+json"})
            assert response.status_code == 202
            note = socket.receive_json()
            assert note["id"] == "evt-1"
            socket.send_json({"id": note["id"], "status": 202})
            assert http.get("/hub/t1").json()["identity"]["report"] == "A"
            old_version = note["event"]["context.versionId"]
            assert http.post("/observer/t1/a1", json={"topic": "wrong", "action": "a1", "state": {}}).status_code == 422
            assert http.post("/observer/t1/a1", json={"topic": "t1", "action": "a1", "state": {"version": old_version}}).status_code == 200
            assert http.post("/hub", json=open_event("B", event_id="b", sequence=2)).status_code == 202
            returned = http.get("/observer/t1/a1").json()
            assert returned["observer_context_version"] != returned["state"]["version"]
            assert http.get("/observer/t1/a1").status_code == 404


def test_run_output_preserves_existing_directory(tmp_path):
    result = run(replay_pair(transport="memory"))
    write_run(tmp_path, result, "test")
    assert not (tmp_path / "INCOMPLETE").exists()
    with pytest.raises(ValueError, match="empty"):
        write_run(tmp_path, result, "test")


def test_percentiles_and_outcome_denominators_by_hand():
    assert percentile_ms([], .99) is None
    assert percentile_ms([1_000_000, 2_000_000, 3_000_000, 4_000_000], .5) == 2
    stats = summarize([{"outcome": "completed", "latency_ns": 4_000_000}, {"outcome": "timed_out"}, {"outcome": "rejected"}, {"outcome": "skipped"}])
    assert stats["timeout_fraction"] == .5
    assert stats["sample_size"] == 1


def test_second_disconnect_invalidates_inflight_recovery_snapshot():
    async def scenario():
        hub, client = await opened()
        client.disconnect()
        token = client.begin_recovery()
        held = hub.snapshot("t1")
        client.disconnect()
        assert not client.install_snapshot(held, token)
        assert not client.ready
    run(scenario())


def test_malformed_snapshot_rows_cannot_cross_report_ownership():
    async def scenario():
        hub, client, _ = await pending()
        client.disconnect()
        snapshot = hub.snapshot("t1")
        snapshot["rows"]["M1"]["origin"]["report"] = "B"
        assert not client.install_snapshot(snapshot, client.begin_recovery())
        assert not client.ready
    run(scenario())


def test_replayed_version_already_in_snapshot_is_ignored():
    async def scenario():
        hub, client = await opened()
        note, _ = await hub.process(update_event(client.version))
        client.disconnect()
        assert client.install_snapshot(hub.snapshot("t1"), client.begin_recovery())
        assert client.receive(note) == []
        assert client.ready and client.visible["M1"]["value"] == 7
    run(scenario())


def test_unknown_accession_adapter_preserves_context_and_disables_edits():
    from sync_lab.driver import local_server, submit
    import httpx
    async def scenario():
        async with local_server() as base:
            async with httpx.AsyncClient() as http:
                client = Subscriber()
                response = await submit(http, base, open_event(), client)
                client.receive(response.json()["notification"])
                invalid = open_event("B", event_id="invalid-b", sequence=2)
                next(x for x in invalid["event"]["context"] if x["key"] == "study")["resource"]["identifier"][0]["value"] = "UNKNOWN"
                response = await submit(http, base, invalid, client)
                assert response.status_code == 422
                assert client.active.report == "A" and not client.ready
                assert (await http.get(base + "/hub/t1")).json()["identity"]["report"] == "A"
    run(scenario())


def test_common_action_comparison_excludes_different_completion_subsets():
    from sync_lab.stats import paired
    def row(mode, events):
        return {"seed": 17, "sessions": 1, "scenario": "clean", "mode": mode, "p50_ms": 1, "p95_ms": 2, "p99_ms": 2, "outcomes": events}
    one = {"session_index": 0, "sequence": 1, "outcome": "completed", "latency_ns": 1_000_000}
    two = {"session_index": 0, "sequence": 2, "outcome": "completed", "latency_ns": 100_000_000}
    guard = {"session_index": 0, "sequence": 1, "outcome": "completed", "latency_ns": 2_000_000}
    result = paired([row("naive", [one, two]), row("guarded", [guard])])
    common = result["common_successful_actions"]
    assert common["action_counts_per_pair"] == [1]
    assert common["metric_deltas"]["p50_ms"]["median_delta_ms"] == 1


def test_benchmark_cannot_validate_empty_progress_or_missing_faults_and_recovery():
    from sync_lab.benchmark import assess_trial
    schedule = [{"kind": "open"}, {"kind": "callback"}]
    outcomes = [{"outcome": "skipped"}]
    missed = [{"phase": "callback_missed"}]
    assessment = assess_trial("guarded", "delayed", 1, schedule, outcomes, [], missed, {"sample_size": 0})
    assert assessment["terminal_records_complete"]
    assert not assessment["measurement_valid"]
    recovery = assess_trial("guarded", "disconnect", 1, [{"kind": "open"}], [{"outcome": "completed"}], [], [{"phase": "recovery", "ready": False}], {"sample_size": 1})
    assert not recovery["recovery_ok"]


def test_viewer_acknowledged_versions_advance_while_reporter_disconnected():
    from sync_lab.benchmark import ViewerState
    async def scenario():
        hub, reporter = await opened()
        viewer = ViewerState()
        initial = hub.topic("t1").cache["evt-1"][1]
        viewer.accepted(initial, 1)
        reporter.disconnect()
        for n, report in ((2, "B"), (3, "A")):
            note, _ = await hub.process(open_event(report, event_id=f"viewer-{n}", sequence=n))
            viewer.accepted(note, n)
        assert viewer.can_update("A") and not reporter.ready
        assert viewer.version != reporter.version
        note, _ = await hub.process(update_event(viewer.version, event_id="while-disconnected", sequence=4))
        viewer.accepted(note, 4)
        assert hub.snapshot("t1")["rows"]["M1"]["value"] == 7
        assert reporter.install_snapshot(hub.snapshot("t1"), reporter.begin_recovery())
        assert reporter.ready and reporter.visible["M1"]["value"] == 7
    run(scenario())
