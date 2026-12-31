import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {prepareReplay, validateReplay, frameFor, guardChecks, sameIdentity, escapeHTML, evidenceForLoad} from '../src/sync_lab/static/trace-model.js';

const read = name => JSON.parse(readFileSync(new URL(`../src/sync_lab/static/data/${name}`, import.meta.url), 'utf8'));
const recorded = read('switch-replay.json');
const scenarios = read('scenarios.json');
const clone = value => JSON.parse(JSON.stringify(value));

test('both final screens agree while the actual late frame differs', () => {
  const trace = prepareReplay(recorded);
  const late = frameFor(trace, 3), final = frameFor(trace, 5);
  assert.equal(late.modes.naive.wrongOrigin, true);
  assert.equal(late.modes.guarded.wrongOrigin, false);
  assert.equal(late.modes.naive.attempts.length, 1);
  assert.equal(late.modes.guarded.attempts.length, 1);
  assert.deepEqual(final.modes.naive.state.visible, final.modes.guarded.state.visible);
  assert.equal(final.modes.guarded.debug.stores.A.M1.value, 7);
  assert.equal(final.modes.naive.wrongWrites, 1);
});

test('the late callback fails identity and generation, not patient or session equality', () => {
  const frame = frameFor(prepareReplay(recorded), 3);
  const checks = Object.fromEntries(frame.modes.guarded.checks.map(check => [check.id, check.pass]));
  assert.deepEqual(checks, {ready: true, identity: false, generation: false, revision: true});
  assert.equal(frame.modes.guarded.job.origin.patient, frame.modes.guarded.state.view.patient);
});

test('checkpoint lookup aligns modes by action ID, independent of array grouping', () => {
  const altered = clone(recorded);
  altered.trials.reverse();
  for (const trial of altered.trials) {
    const points = trial.events.filter(event => event.phase === 'checkpoint').reverse();
    trial.events = [...trial.events.filter(event => event.phase !== 'checkpoint'), ...points];
  }
  const frame = frameFor(prepareReplay(altered), 2);
  assert.equal(frame.modes.naive.state.view.report, 'B');
  assert.equal(frame.modes.naive.attempts.length, 0);
  assert.equal(frame.modes.guarded.attempts.length, 0);
});

test('validation is transactional and rejects missing state, duplicate IDs and nonfinite values', () => {
  const good = prepareReplay(recorded);
  for (const mutate of [
    value => { delete value.trials[0].events.find(event => event.phase === 'checkpoint').state; },
    value => { value.schedule[1].action = 'a1'; },
    value => { value.trials[1].mode = 'naive'; },
    value => { value.trials[0].events.find(event => event.phase === 'checkpoint' && event.action === 'a6').state.visible.M1.value = Infinity; },
  ]) {
    const candidate = clone(recorded); mutate(candidate);
    assert.throws(() => prepareReplay(candidate), /Invalid replay/);
    assert.equal(frameFor(good, 5).modes.guarded.state.visible.M1.value, 7);
  }
  assert.deepEqual(recorded, clone(recorded));
});

test('a trace without a recorded queued value never invents a 7 mm value', () => {
  const candidate = clone(recorded);
  for (const trial of candidate.trials) for (const event of trial.events) delete event.saved;
  const frame = frameFor(prepareReplay(candidate), 1);
  assert.equal(frame.modes.guarded.job.value, null);
});

test('identity equality ignores object and study order but preserves full membership', () => {
  const one = {topic: 't1', report: 'D', patient: 'P1', studies: ['S2', 'S1']};
  assert.equal(sameIdentity(one, {studies: ['S1', 'S2'], patient: 'P1', report: 'D', topic: 't1'}), true);
  assert.equal(sameIdentity(one, {...one, studies: ['S1']}), false);
  assert.equal(sameIdentity(one, {...one, topic: 'other'}), false);
  assert.equal(escapeHTML('<img src=x onerror="bad()">'), '&lt;img src=x onerror=&quot;bad()&quot;&gt;');
});

test('recovery visibly blocks the stale header then accepts fresh B work', () => {
  const trace = prepareReplay(scenarios.reconnect);
  const disconnected = frameFor(trace, 2).modes.guarded;
  const viewerAdvanced = frameFor(trace, 3).modes.guarded;
  const recovered = frameFor(trace, 4).modes.guarded;
  const old = frameFor(trace, 5).modes.guarded;
  const fresh = frameFor(trace, 6);
  assert.equal(disconnected.state.ready, false);
  assert.equal(disconnected.state.session, 1);
  assert.equal(viewerAdvanced.state.view.report, 'A');
  assert.equal(viewerAdvanced.debug.hub_identity.report, 'B');
  assert.equal(recovered.state.view.report, 'B');
  assert.equal(recovered.state.ready, true);
  assert.equal(old.currentAttempt.result, 'blocked');
  assert.equal(fresh.modes.guarded.state.visible.M2.value, 5);
  assert.equal(fresh.modes.guarded.state.visible.M1, undefined);
  assert.equal(fresh.modes.naive.wrongOrigin, true);
});

test('7→9→7 shows a stale equal-value effect before the wrong final value', () => {
  const trace = prepareReplay(scenarios.revisions);
  assert.equal(frameFor(trace, 3).modes.guarded.debug.jobs.length, 3);
  const equal = frameFor(trace, 5), final = frameFor(trace, 6);
  assert.equal(equal.modes.naive.staleEffect, true);
  assert.equal(equal.modes.naive.state.visible.M1.value, 7);
  assert.equal(equal.modes.guarded.currentAttempt.result, 'blocked');
  assert.equal(final.modes.naive.state.visible.M1.value, 9);
  assert.equal(final.modes.guarded.state.visible.M1.value, 7);
  assert.equal(final.modes.naive.wrongValue, true);
});

test('close/reopen matches report identity while rejecting the obsolete lifetime', () => {
  const trace = prepareReplay(scenarios.lifetime);
  assert.equal(frameFor(trace, 2).modes.guarded.state.view, null);
  assert.deepEqual(frameFor(trace, 3).modes.guarded.state.visible, {});
  const final = frameFor(trace, 5);
  const checks = guardChecks(final.modes.guarded.job, final.modes.guarded.state);
  assert.equal(checks.find(check => check.id === 'identity').pass, true);
  assert.equal(checks.find(check => check.id === 'generation').pass, false);
  assert.equal(final.modes.naive.state.visible.M1.value, 7);
  assert.equal(final.modes.guarded.state.visible.M1.value, 9);
});

test('evidence keeps timeout and missed-opportunity denominators visible', () => {
  const evidence = read('evidence.json');
  const low = evidenceForLoad(evidence, 1);
  assert.equal(low.modes.naive.total, 36);
  assert.equal(low.modes.naive.counts.completed, 28);
  assert.equal(low.modes.naive.counts.superseded, 8);
  assert.equal(low.modes.naive.wrong, 8);
  assert.equal(low.modes.guarded.wrong, 0);
  assert.equal(evidence.confirmation.scheduled_requests, 4392);
  assert.equal(evidence.confirmation.counts.timed_out, 303);
  assert.equal(evidence.dense.invalid_trials, 10);
  assert.equal(evidence.dense.valid, false);
  for (const item of Object.values(scenarios)) assert.equal(validateReplay(item), item);
});

test('debug attempt markup and inconsistent completion records are rejected before rendering', () => {
  const good = prepareReplay(scenarios.reconnect);
  const candidates = [
    value => { value.trials[0].events.find(event => event.phase === 'checkpoint' && event.debug.jobs.some(job => job.status === 'finished')).debug.jobs.find(job => job.status === 'finished').attempt.result = '<strong>untrusted</strong>'; },
    value => { value.trials[0].events.find(event => event.phase === 'checkpoint' && event.debug.jobs.some(job => job.status === 'finished')).debug.jobs.find(job => job.status === 'finished').attempt.source_action = 'unknown'; },
  ];
  for (const mutate of candidates) {
    const candidate = clone(scenarios.reconnect); mutate(candidate);
    assert.throws(() => prepareReplay(candidate), /Invalid replay/);
    assert.equal(frameFor(good, 6).modes.guarded.state.visible.M2.value, 5);
  }
});


test('source selection exposes the wrong frame despite equal7mm values, then clears both',()=>{
  const trace=prepareReplay(scenarios.provenance);
  const before=frameFor(trace,4),late=frameFor(trace,5),clear=frameFor(trace,6);
  assert.equal(before.modes.guarded.debug.selection.highlight.frame_number,42);
  assert.equal(late.modes.naive.debug.selection.selected,'M2');
  assert.equal(late.modes.naive.debug.selection.highlight.frame_number,17);
  assert.equal(late.modes.naive.debug.selection.wrong_source,true);
  assert.equal(late.modes.guarded.debug.selection.highlight.frame_number,42);
  assert.equal(late.modes.guarded.debug.selection.attempts.at(-1).result,'blocked');
  for(const mode of ['naive','guarded']){
    assert.equal(late.modes[mode].state.visible.M1.value,7);
    assert.equal(late.modes[mode].state.visible.M2.value,7);
    assert.equal(clear.modes[mode].debug.selection.highlight,null);
  }
});

test('untrusted selection counters cannot become markup in the source panel',()=>{
  const candidate=clone(scenarios.provenance);
  const point=candidate.trials[0].events.find(event=>event.phase==='checkpoint'&&event.action==='p3');
  point.debug.selection.jobs[0].generation='<strong>untrusted</strong>';
  assert.throws(()=>prepareReplay(candidate),/Invalid replay/);
});
