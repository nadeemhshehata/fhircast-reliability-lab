import asyncio
from dataclasses import replace
import pytest
from sync_lab.fixtures import open_event, update_event
from sync_lab.hub import Hub
from sync_lab.subscriber import Subscriber
from sync_lab.selection import FrameSelection, DEMO_BINDINGS

async def setup(guarded=True):
    hub=Hub();client=Subscriber();note,_=await hub.process(open_event('D'));client.receive(note)
    for sequence,(mid,study) in enumerate((('M1','S1'),('M2','S2')),2):
        note,_=await hub.process(update_event(client.version,report='D',measurement=mid,study=study,event_id=f'obs-{mid}',sequence=sequence))
        client.finish(client.receive(note)[0])
    return hub,client,FrameSelection(client,guarded=guarded)


def test_equal_values_have_distinct_sources_and_last_selection_wins():
    async def run():
        for guarded in (False,True):
            _,client,selection=await setup(guarded)
            assert client.visible['M1']['value']==client.visible['M2']['value']==7
            old=selection.select('M1');current=selection.select('M2')
            assert selection.finish(current)['frame']['frame_number']==42
            late=selection.finish(old)
            assert late['result']==('blocked' if guarded else 'applied')
            assert selection.state()['highlight']['frame_number']==(42 if guarded else 17)
            assert selection.state()['wrong_source'] is (not guarded)
            selection.select(None)
            assert selection.state()['highlight'] is None and selection.state()['selected'] is None
    asyncio.run(run())


def test_clear_close_reconnect_and_revision_invalidate_pending_lookup():
    async def run():
        for mutation in ('clear','close','disconnect','revision','delete'):
            hub,client,selection=await setup();request=selection.select('M1')
            if mutation=='clear':selection.select(None)
            elif mutation=='disconnect':client.disconnect()
            elif mutation=='delete':client.visible.pop('M1')
            elif mutation=='close':
                note,_=await hub.process(open_event('D',event_id='close',sequence=5,close=True));client.receive(note)
            else:
                note,_=await hub.process(update_event(client.version,report='D',measurement='M1',value=7,study='S1',event_id='new-revision',sequence=5));client.finish(client.receive(note)[0])
            assert selection.finish(request)['result']=='blocked'
            assert selection.state()['highlight'] is None
    asyncio.run(run())


def test_missing_ambiguous_foreign_and_multiselect_never_guess_an_image():
    async def run():
        _,client,selection=await setup()
        assert selection.select(['M1','M2']) is None
        assert selection.select('unknown') is None
        for bindings in ((),(DEMO_BINDINGS[0],DEMO_BINDINGS[0]),(replace(DEMO_BINDINGS[0],report='A'),)):
            candidate=FrameSelection(client,bindings=bindings)
            request=candidate.select('M1')
            assert request is None and candidate.state()['status']=='unresolved'
            assert candidate.state()['highlight'] is None
        valid=selection.select('M1');assert selection.finish(valid)['result']=='applied'
        assert selection.finish(valid)['reason']=='duplicate_effect'
    asyncio.run(run())


def test_fresh_snapshot_uses_unique_exact_resource_edition_not_an_invented_counter():
    async def run():
        hub,_,_=await setup()
        fresh=Subscriber();assert fresh.install_snapshot(hub.snapshot('t1'),fresh.begin_recovery())
        assert fresh.revisions=={}
        selector=FrameSelection(fresh)
        request=selector.select('M2')
        assert request is not None and request.local_revision is None and request.revision==1
        assert selector.finish(request)['frame']['frame_number']==42
        ambiguous=FrameSelection(fresh,bindings=DEMO_BINDINGS+(replace(DEMO_BINDINGS[1],revision=2),))
        assert ambiguous.select('M2') is None
        assert ambiguous.state()['highlight'] is None
    asyncio.run(run())


def test_same_observation_id_in_different_report_is_still_wrong_source():
    async def run():
        for guarded in (False,True):
            hub,client,_=await setup()
            a_binding=replace(DEMO_BINDINGS[0],report='A',frame_number=99)
            selector=FrameSelection(client,bindings=DEMO_BINDINGS+(a_binding,),guarded=guarded)
            old=selector.select('M1')
            note,_=await hub.process(open_event('A',event_id='new-a',sequence=4));client.receive(note)
            note,_=await hub.process(update_event(client.version,event_id='a-value',sequence=5));client.finish(client.receive(note)[0])
            new=selector.select('M1');assert new.origin.report=='A'
            assert selector.finish(new)['frame']['frame_number']==99
            late=selector.finish(old)
            assert selector.state()['highlight']['frame_number']==(99 if guarded else 17)
            assert late['wrong_source'] is (not guarded)
    asyncio.run(run())


def test_invalid_selection_after_valid_selection_keeps_its_explicit_reason():
    async def run():
        _,_,selector=await setup()
        request=selector.select('M1');selector.finish(request)
        assert selector.select(['M1','M2']) is None
        assert selector.state()['status']=='blocked'
        assert 'Only one explicit' in selector.state()['warning']
        assert selector.state()['highlight'] is None
        assert selector.select('absent') is None
        assert selector.state()['status']=='unresolved'
        assert 'not in current content' in selector.state()['warning']
    asyncio.run(run())


def test_selection_oracle_rejects_blocked_effect_with_fabricated_visible_progress():
    from copy import deepcopy
    from sync_lab.stories import provenance_trace
    from sync_lab.selection_oracle import judge_selection
    result=asyncio.run(provenance_trace())
    original=result['trials'][1]['events']
    assert judge_selection(original)['correct']
    bad=deepcopy(original)
    attempt=next(row for row in bad if row['phase']=='selection_attempt'and row['action']=='p5')
    attempt['result']='blocked'
    verdict=judge_selection(bad)
    assert not verdict['correct'] and not verdict['progress']
    assert any(row['kind']=='valid_selection_did_not_apply'for row in verdict['violations'])
    bad=deepcopy(original)
    point=next(row for row in bad if row['phase']=='checkpoint'and row['action']=='p5')
    point['debug']['selection']['highlight']['report']='A'
    verdict=judge_selection(bad)
    assert not verdict['correct'] and any(row['kind']=='effect_checkpoint_contradiction'for row in verdict['violations'])


@pytest.mark.parametrize('mutation', ['callback_result_shape','attempt_observation_shape','attempt_result_shape','resource_type','epoch_boolean'])
def test_selection_oracle_rejects_malformed_evidence_without_raising(mutation):
    from sync_lab.stories import provenance_trace
    from sync_lab.selection_oracle import judge_selection
    events=asyncio.run(provenance_trace())['trials'][1]['events']
    if mutation=='callback_result_shape':
        next(row for row in events if row['phase']=='callback')['result']=[]
    elif mutation.startswith('attempt_'):
        attempt=next(row for row in events if row['phase']=='selection_attempt')
        attempt['observation'if mutation=='attempt_observation_shape'else'result']=[]
    else:
        point=next(row for row in events if row['phase']=='checkpoint'and row['action']=='p3')
        if mutation=='resource_type':point['state']['visible']['M1']['resource']['resourceType']='Patient'
        else:point['debug']['selection']['epoch']=True
    verdict=judge_selection(events)
    assert not verdict['measurable'] and not verdict['correct']
