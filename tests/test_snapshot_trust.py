"""Adversarial trust-boundary regressions reproduced from the independent audit."""
import asyncio
from copy import deepcopy
import math
import pytest
from sync_lab.hub import Hub
from sync_lab.fixtures import open_event, update_event
from sync_lab.subscriber import Subscriber
from sync_lab.protocol import ProtocolError, parse_updates, validate_snapshot

async def saved(report="A", study=None):
    hub = Hub()
    note, _ = await hub.process(open_event(report))
    await hub.process(update_event(note["event"]["context.versionId"], report=report, study=study))
    return hub, hub.snapshot("t1")


def resources(snapshot):
    return [snapshot["content"]["entry"][0]["resource"],
            next(item["resource"] for item in snapshot["context"] if item["key"] == "content")["entry"][0]["resource"],
            snapshot["rows"]["M1"]["resource"]]


def mutate(snapshot, case):
    if case == "foreign-study":
        for resource in resources(snapshot): resource["partOf"][0]["reference"] = "ImagingStudy/S2"
    elif case == "foreign-patient":
        for resource in resources(snapshot): resource["subject"]["reference"] = "Patient/P2"
    elif case == "duplicate-source":
        for resource in resources(snapshot): resource["partOf"].append(deepcopy(resource["partOf"][0]))
    elif case == "missing-source":
        for resource in resources(snapshot): resource.pop("partOf")
    elif case == "nonfinite":
        for resource in resources(snapshot): resource["valueQuantity"]["value"] = math.nan
        snapshot["rows"]["M1"]["value"] = math.nan
    elif case == "bool-value":
        for resource in resources(snapshot): resource["valueQuantity"]["value"] = True
        snapshot["rows"]["M1"]["value"] = True
    elif case == "projection-only": snapshot["rows"]["M1"]["value"] = 8
    elif case == "projection-resource": snapshot["rows"]["M1"]["resource"]["partOf"][0]["reference"] = "ImagingStudy/S2"
    elif case == "projection-owner": snapshot["rows"]["M1"]["origin"]["studies"] = ["S2"]
    elif case == "duplicate-observation":
        for content in [snapshot["content"], next(item["resource"] for item in snapshot["context"] if item["key"] == "content")]: content["entry"].append(deepcopy(content["entry"][0]))
    elif case == "transaction-entry":
        for content in [snapshot["content"], next(item["resource"] for item in snapshot["context"] if item["key"] == "content")]: content["entry"][0]["request"] = {"method":"PUT"}
    elif case == "content-copies": snapshot["content"]["entry"].clear()
    elif case == "duplicate-content": snapshot["context"].append(deepcopy(next(item for item in snapshot["context"] if item["key"] == "content")))
    elif case == "topic": snapshot["topic"] = "other"
    elif case == "identity-topic": snapshot["identity"]["topic"] = "other"
    elif case == "identity-duplicates": snapshot["identity"]["studies"].append("S1")
    elif case == "empty-version": snapshot["context.versionId"] = ""
    elif case == "timestamp": snapshot["timestamp"] = "2026-01-01T00:00:00"
    elif case == "rows-shape": snapshot["rows"] = []
    elif case == "content-shape": snapshot["content"] = None
    elif case == "resource-shape":
        for content in [snapshot["content"], next(item["resource"] for item in snapshot["context"] if item["key"] == "content")]: content["entry"][0]["resource"] = []
    else: raise AssertionError(case)
    return snapshot


CASES = ["foreign-study","foreign-patient","duplicate-source","missing-source","nonfinite","bool-value","projection-only","projection-resource","projection-owner","duplicate-observation","transaction-entry","content-copies","duplicate-content","topic","identity-topic","identity-duplicates","empty-version","timestamp","rows-shape","content-shape","resource-shape"]

@pytest.mark.parametrize("case", CASES)
def test_recovery_rejects_entire_corrupt_candidate_and_stays_blocked(case):
    _, snapshot = asyncio.run(saved())
    mutate(snapshot, case)
    client = Subscriber()
    assert not client.install_snapshot(snapshot, client.begin_recovery())
    assert client.active is None and client.visible == {} and not client.ready
    assert client.validation_error["kind"] == "snapshot_rejected"


def test_same_observation_rule_applies_to_direct_update_and_both_snapshot_entrances():
    async def run():
        hub, snapshot = await saved()
        with pytest.raises(ProtocolError, match="source study mismatch"):
            parse_updates(update_event(hub.topic("t1").version, study="S2"), hub.topic("t1").active)
        mutate(snapshot, "foreign-study")
        with pytest.raises(ProtocolError, match="source study mismatch"):
            validate_snapshot(snapshot, "t1")
        note, _ = await hub.process(open_event("B", event_id="b", sequence=3))
        # A projection must not bypass a legitimate B notification's empty collection.
        note["lab.snapshot"]["rows"] = deepcopy(snapshot["rows"])
        client = Subscriber()
        assert client.receive(note) == []
        assert client.active is None and client.visible == {} and not client.ready
        assert "projection" in client.validation_error["detail"]
    asyncio.run(run())


def test_valid_multistudy_d_accepts_s2_and_derives_projection_from_resources():
    _, snapshot = asyncio.run(saved("D", "S2"))
    snapshot["identity"]["studies"].reverse()
    snapshot["rows"]["M1"]["origin"]["studies"].reverse()
    client = Subscriber()
    assert client.install_snapshot(snapshot, client.begin_recovery())
    assert client.active.studies == ("S1", "S2")
    assert client.visible["M1"]["resource"]["partOf"] == [{"reference":"ImagingStudy/S2"}]
    snapshot.pop("rows")
    snapshot.pop("content")
    assert client.install_snapshot(snapshot, client.begin_recovery())
    assert client.visible["M1"]["value"] == 7


def test_rejection_is_atomic_then_fresh_snapshot_and_new_edit_make_progress():
    async def run():
        hub, snapshot = await saved()
        client = Subscriber()
        assert client.install_snapshot(snapshot, client.begin_recovery())
        old_version, old_identity = client.version, client.active
        bad, _ = await hub.process(open_event("B", event_id="bad-b", sequence=3))
        bad["lab.snapshot"]["rows"] = deepcopy(snapshot["rows"])
        client.receive(bad)
        assert client.active == old_identity and client.version == old_version
        assert client.visible == {} and not client.ready
        fresh, _ = await hub.process(open_event("A", event_id="fresh-a", sequence=4))
        assert client.install_snapshot(fresh["lab.snapshot"], client.begin_recovery())
        assert client.visible["M1"]["value"] == 7 and client.ready
        edit, _ = await hub.process(update_event(client.version, event_id="fresh-edit", sequence=5, value=9))
        assert client.finish(client.receive(edit)[0])["result"] == "applied"
        assert client.visible["M1"]["value"] == 9
    asyncio.run(run())


@pytest.mark.parametrize("field", ["context.versionId", "timestamp", "identity"])
def test_open_snapshot_must_agree_with_outer_event(field):
    async def run():
        hub=Hub(); note,_=await hub.process(open_event())
        if field=="identity": note["lab.snapshot"][field]["report"]="B"
        elif field=="timestamp": note["lab.snapshot"][field]="2026-01-01T00:00:00Z"
        else: note["lab.snapshot"][field]="unrelated-version"
        client=Subscriber(); client.receive(note)
        assert client.active is None and not client.ready
    asyncio.run(run())


def test_late_recovery_rejection_does_not_block_a_new_verified_view():
    async def run():
        hub=Hub(); note,_=await hub.process(open_event()); client=Subscriber();client.receive(note)
        held=hub.snapshot("t1"); token=client.begin_recovery()
        newer,_=await hub.process(open_event("B",event_id="newer",sequence=3));client.receive(newer)
        assert client.ready and client.active.report=="B"
        assert not client.install_snapshot(held,token)
        assert client.ready and client.active.report=="B"
    asyncio.run(run())


def test_unversioned_empty_hub_reset_cannot_silently_replace_confirmed_context():
    async def run():
        hub,snapshot=await saved();client=Subscriber();assert client.install_snapshot(snapshot,client.begin_recovery())
        empty=Hub().snapshot('t1')
        assert not client.install_snapshot(empty,client.begin_recovery())
        assert not client.ready and client.active.report=='A' and client.visible=={}
        initial=Subscriber();assert initial.install_snapshot(empty,initial.begin_recovery())
        assert initial.active is None and initial.visible=={}
    asyncio.run(run())
