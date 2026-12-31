import asyncio
from copy import deepcopy
import json
from pathlib import Path
import pytest
from sync_lab.oracle import judge
from sync_lab.case_branches import case_branches

ROOT=Path(__file__).resolve().parents[1]
ORIGINAL=next(t for t in json.loads((ROOT/'docs/evidence/switch-replay.json').read_text())['trials'] if t['mode']=='guarded')['events']


def checkpoint(rows, action): return next(row for row in rows if row.get('phase')=='checkpoint' and row['action']==action)


def test_original_measured_record_still_passes_stronger_fixture_checks():
    result=judge(deepcopy(ORIGINAL))
    assert result['measurable'] and result['safe'] and result['progress'] and result['correct']


@pytest.mark.parametrize('case',['topic','extra','reverse','origin','subject','resource-source','resource-id','callback-id','callback-revision','callback-measurement','missing-state','missing-receipt','duplicate-sequence'])
def test_adversarial_trace_cannot_be_overwritten_or_lose_provenance(case):
    rows=deepcopy(ORIGINAL)
    if case=='topic': checkpoint(rows,'a3')['state']['view']['topic']='other'
    elif case=='extra':
        good=checkpoint(rows,'a4'); bad=deepcopy(good);bad['state']['visible']=deepcopy(checkpoint(rows,'a6')['state']['visible']);rows.insert(rows.index(good),bad)
    elif case=='reverse':rows.reverse()
    elif case=='origin':checkpoint(rows,'a6')['state']['visible']['M1']['origin']['studies']=['S2']
    elif case=='subject':checkpoint(rows,'a6')['state']['visible']['M1']['resource']['subject']['reference']='Patient/P2'
    elif case=='resource-source':checkpoint(rows,'a6')['state']['visible']['M1']['resource']['partOf'][0]['reference']='ImagingStudy/S2'
    elif case=='resource-id':checkpoint(rows,'a6')['state']['visible']['M1']['resource']['id']='M2'
    elif case.startswith('callback-'):
        callback=next(row for row in rows if row['phase']=='callback');field={'callback-id':'event_id','callback-revision':'revision','callback-measurement':'measurement'}[case];callback[field]=9 if field=='revision' else 'forged'
    elif case=='missing-state':checkpoint(rows,'a1').pop('state')
    elif case=='missing-receipt':rows=[row for row in rows if not(row['phase']=='receipt' and row['action']=='a2')]
    elif case=='duplicate-sequence':
        for row in rows:row['sequence']=1
    verdict=judge(rows)
    assert not verdict['correct'], case
    assert verdict['first_divergence'] is not None
    if case=='extra':assert not verdict['safe'] and verdict['display_mismatches']>0


def test_stay_is_required_progress_not_a_block_everything_success():
    data=asyncio.run(case_branches())
    for mode in ('naive','guarded'):assert data['branches']['stay']['modes'][mode]['verdict']['correct']
    rows=deepcopy(data['branches']['stay']['modes']['guarded']['events'])
    callback=next(row for row in rows if row['phase']=='callback');callback['result']='blocked';callback['reason']='block everything'
    for row in rows:
        if row.get('phase')=='checkpoint' and row['action'] in ('a4','a5'):row['state']['visible']={}
    result=judge(rows,'stay')
    assert result['measurable'] and not result['progress'] and not result['correct']


def test_branch_export_is_byte_deterministic_and_saved_owner_is_independent():
    one=asyncio.run(case_branches());two=asyncio.run(case_branches())
    assert one==two
    for branch in ('switch','stay'):
        guarded=one['branches'][branch]['modes']['guarded']
        assert guarded['verdict']['correct']
        point=checkpoint(guarded['events'],'a4')
        assert point['saved_reports']['A']['M1']['origin']['studies']==['S1']
    assert one['branches']['switch']['modes']['naive']['verdict']['wrong_writes']==1


@pytest.mark.parametrize('change', [
    lambda rows: checkpoint(rows,'a6')['state'].__setitem__('ready',False),
    lambda rows: checkpoint(rows,'a2')['state'].__setitem__('generation',99),
    lambda rows: rows.append({'phase':[],'action':{}}),
    lambda rows: next(row for row in rows if row['phase']=='callback').__setitem__('result',[]),
    lambda rows: next(row for row in rows if row['phase']=='callback').__setitem__('view_generation',{}),
    lambda rows: checkpoint(rows,'a6')['state']['visible']['M1'].__setitem__('value',10**1000),
])
def test_checker_rejects_malformed_types_without_throwing(change):
    rows=deepcopy(ORIGINAL);change(rows)
    result=judge(rows)
    assert not result['correct'] and result['first_divergence'] is not None
    json.dumps(result,allow_nan=False)
