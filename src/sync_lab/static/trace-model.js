/** Pure trace validation and projection. No DOM, timers or invented state. */
export const ACTIONS = Object.freeze({
  switch: ['a1', 'a2', 'a3', 'a4', 'a5', 'a6'],
  reconnect: ['r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7'],
  revisions: ['e1', 'e2', 'e3', 'e4', 'e5', 'e6', 'e7'],
  lifetime: ['c1', 'c2', 'c3', 'c4', 'c5', 'c6'],
  provenance: ['p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7'],
});
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const text = x => typeof x === 'string' && x.length > 0 && x.length < 1000;
const count = x => Number.isSafeInteger(x) && x >= 0;
export const identity = x => object(x) && text(x.topic) && text(x.report) && text(x.patient)
  && Array.isArray(x.studies) && x.studies.length > 0 && x.studies.every(text)
  && new Set(x.studies).size === x.studies.length;
export const sameIdentity = (a, b) => a === null && b === null || Boolean(a && b
  && a.topic === b.topic && a.report === b.report && a.patient === b.patient
  && a.studies.length === b.studies.length
  && [...a.studies].sort().every((study, index) => study === [...b.studies].sort()[index]));
export const escapeHTML = value => String(value).replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));

/** Preserve the original strict six-action switch contract; explicitly allow known extra lessons. */
export function validateReplay(value) {
  const bad = message => { throw new Error(`Invalid replay: ${message}`); };
  if (!object(value) || !Object.hasOwn(ACTIONS, value.case)) bad('choose a trace exported by this lab.');
  const actions = ACTIONS[value.case];
  if (!Array.isArray(value.trials) || value.trials.length !== 2 || !Array.isArray(value.schedule)
      || value.schedule.length !== actions.length) bad('the paired schedule is incomplete.');
  if (value.schedule.some((step, index) => !object(step) || step.action !== actions[index] || !text(step.label))) {
    bad('the known action IDs must appear once, in schedule order.');
  }
  if (!value.trials.every(trial => object(trial) && ['naive', 'guarded'].includes(trial.mode))
      || new Set(value.trials.map(trial => trial.mode)).size !== 2) bad('one unsafe and one guarded trial are required.');
  for (const trial of value.trials) {
    if (!object(trial.summary) || !Array.isArray(trial.events) || trial.events.length > 5000
        || !['wrong_writes', 'callback_attempts', 'duplicate_effects'].every(key => count(trial.summary[key]))) {
      bad('summary counts or events are invalid.');
    }
    for (const key of ['stale_revision_writes', 'obsolete_view_writes']) {
      if (trial.summary[key] !== undefined && !count(trial.summary[key])) bad('effect count is invalid.');
    }
    const points = trial.events.filter(event => object(event) && event.phase === 'checkpoint');
    if (points.length !== actions.length || new Set(points.map(point => point.action)).size !== actions.length
        || !points.every(point => actions.includes(point.action))) bad('unique checkpoints are missing.');
    let lastSequence = -1;
    for (const event of trial.events) {
      if (!object(event)) bad('an event is not an object.');
      if (event.sequence !== undefined) {
        if (!count(event.sequence) || event.sequence <= lastSequence) bad('event sequence must increase.');
        lastSequence = event.sequence;
      }
      if (event.phase === 'callback' && (!text(event.reason) || !actions.includes(event.action)
          || !actions.includes(event.source_action) || !identity(event.origin)
          || !(event.view === null || identity(event.view)) || !text(event.measurement)
          || !text(event.event_id) || !count(event.revision) || !count(event.origin_generation)
          || !count(event.view_generation) || !['applied', 'blocked'].includes(event.result))) bad('callback shape is invalid.');
    }
    for (const point of points) {
      const state = point.state;
      if (!object(state) || !count(state.generation) || !count(state.session) || typeof state.ready !== 'boolean'
          || typeof state.warning !== 'string' || !(state.version === null || text(state.version))
          || !(state.view === null || identity(state.view)) || !object(state.visible)) bad('checkpoint state is invalid.');
      for (const [mid, row] of Object.entries(state.visible)) validateRow(mid, row, bad);
      if (point.debug !== undefined) {
        if (!object(point.debug) || !object(point.debug.stores) || !Array.isArray(point.debug.jobs)) bad('debug state is invalid.');
        for (const rows of Object.values(point.debug.stores)) {
          if (!object(rows)) bad('saved content must be an object.');
          for (const [mid, row] of Object.entries(rows)) validateRow(mid, row, bad);
        }
        if (point.debug.selection !== undefined) {
          const selection = point.debug.selection;
          if (!object(selection) || !count(selection.epoch) || !(selection.selected === null || text(selection.selected))
              || !['empty','loading','ready','cleared','blocked','invalidated','unresolved'].includes(selection.status)
              || !Array.isArray(selection.bindings) || !Array.isArray(selection.jobs) || !Array.isArray(selection.attempts)) bad('source-selection state is invalid.');
          const frame = binding => object(binding) && ['topic','report','study','observation'].every(key => text(binding[key]))
            && count(binding.revision) && count(binding.frame_number) && binding.frame_number > 0
            && ['x','y'].every(key => typeof binding[key] === 'number' && Number.isFinite(binding[key]) && binding[key] >= 0 && binding[key] <= 100);
          if (!(selection.highlight === null || frame(selection.highlight)) || !selection.bindings.every(frame)) bad('source-frame binding is invalid.');
          for (const attempt of selection.attempts) if (!object(attempt) || !['applied','blocked'].includes(attempt.result) || !text(attempt.reason)) bad('source-selection attempt is invalid.');
          for (const request of selection.jobs) if (!object(request) || !text(request.request_id) || !identity(request.origin)
              || !text(request.observation) || !text(request.study) || !count(request.epoch) || !count(request.revision)
              || !count(request.generation) || !count(request.session)) bad('source-selection request is invalid.');
        }
        for (const job of point.debug.jobs) {
          if (!object(job) || !text(job.event_id) || !actions.includes(job.source_action) || !identity(job.origin)
              || !count(job.generation) || !count(job.session) || !count(job.revision)
              || !count(job.current_revision) || !['pending', 'finished'].includes(job.status)) bad('queued work is invalid.');
          validateRow(job.measurement, job.value, bad);
          if (job.status === 'finished') {
            const attempt = job.attempt;
            if (!object(attempt) || !['applied', 'blocked'].includes(attempt.result) || !text(attempt.reason)
                || attempt.event_id !== job.event_id || attempt.measurement !== job.measurement
                || attempt.revision !== job.revision || attempt.source_action !== job.source_action
                || !actions.includes(attempt.action) || !identity(attempt.origin)
                || !(attempt.view === null || identity(attempt.view))
                || !count(attempt.origin_generation) || !count(attempt.view_generation)) bad('finished callback evidence is invalid.');
          } else if (job.attempt !== null && job.attempt !== undefined) bad('pending callback cannot have a completed attempt.');
        }
      }
    }
  }
  return value;
}
function validateRow(mid, row, bad) {
  if (!text(mid) || !object(row) || row.measurement !== mid || !text(row.report) || !text(row.unit)
      || typeof row.value !== 'number' || !Number.isFinite(row.value) || !identity(row.origin)) bad('measurement row is invalid.');
}
export function prepareReplay(value) {
  validateReplay(value);
  const copy = JSON.parse(JSON.stringify(value));
  copy.trials.sort((a, b) => a.mode === 'naive' ? -1 : 1);
  return copy;
}
export function checkpoint(trace, trial, index) {
  return trial.events.find(event => event.phase === 'checkpoint' && event.action === trace.schedule[index].action);
}
function debugFallback(trace, trial, index) {
  const stores = {};
  for (let i = 0; i <= index; i += 1) {
    const point = checkpoint(trace, trial, i);
    const step = trace.schedule[i];
    if (step.kind === 'close') delete stores[step.report];
    else if (point.saved && point.state.view) stores[point.state.view.report] = point.saved;
  }
  const jobs = trial.events.filter(event => event.phase === 'callback').map(attempt => {
    const created = trace.schedule.findIndex(step => step.action === attempt.source_action);
    const finished = trace.schedule.findIndex(step => step.action === attempt.action);
    if (index < created) return null;
    const source = checkpoint(trace, trial, created);
    const row = source.saved?.[attempt.measurement]
      || Object.values(stores).map(rows => rows[attempt.measurement]).find(Boolean)
      || null;
    return {
      event_id: attempt.event_id, source_action: attempt.source_action, origin: attempt.origin,
      generation: attempt.origin_generation, session: source.state.session,
      measurement: attempt.measurement, revision: attempt.revision, current_revision: attempt.revision,
      value: row, status: index < finished ? 'pending' : 'finished', attempt: index < finished ? null : attempt,
    };
  }).filter(Boolean);
  return {stores, jobs};
}
export function guardChecks(job, state) {
  if (!job) return [];
  return [
    {id: 'ready', title: 'Connection ready', pass: state.ready && job.session === state.session,
      expected: `session ${job.session}`, actual: `session ${state.session}${state.ready ? ' · ready' : ' · blocked'}`,
      why: 'A new connection invalidates work accepted by the old one.'},
    {id: 'identity', title: 'Same report + study', pass: sameIdentity(job.origin, state.view),
      expected: `${job.origin.report} / ${job.origin.studies.join(' + ')}`,
      actual: state.view ? `${state.view.report} / ${state.view.studies.join(' + ')}` : 'No current report',
      why: 'The patient can be the same while the report and study differ.'},
    {id: 'generation', title: 'Same view lifetime', pass: job.generation === state.generation,
      expected: `generation ${job.generation}`, actual: `generation ${state.generation}`,
      why: 'Closing or replacing a view creates a new lifetime, even when its report ID repeats.'},
    {id: 'revision', title: 'Latest measurement revision', pass: job.revision === job.current_revision,
      expected: `revision ${job.revision}`, actual: `latest ${job.current_revision}`,
      why: '7 → 9 → 7 has three revisions. Equal values do not prove freshness.'},
  ];
}
export function frameFor(trace, index) {
  const safeIndex = Math.max(0, Math.min(trace.schedule.length - 1, index));
  const modes = {};
  for (const trial of trace.trials) {
    const point = checkpoint(trace, trial, safeIndex);
    const attempts = trial.events.filter(event => event.phase === 'callback'
      && trace.schedule.findIndex(step => step.action === event.action) <= safeIndex);
    const debug = point.debug || debugFallback(trace, trial, safeIndex);
    const currentAttempt = attempts.filter(event => event.action === point.action).at(-1);
    const job = debug.jobs.find(item => item.event_id === currentAttempt?.event_id)
      || debug.jobs.filter(item => item.status === 'pending').at(-1) || debug.jobs.at(-1) || null;
    const rows = Object.values(point.state.visible);
    const wrongOrigin = rows.some(row => !sameIdentity(row.origin, point.state.view));
    const authoritative = point.state.view ? debug.stores[point.state.view.report] || {} : {};
    const wrongValue = rows.some(row => authoritative[row.measurement]
      && (authoritative[row.measurement].value !== row.value || authoritative[row.measurement].unit !== row.unit));
    modes[trial.mode] = {
      state: point.state, point, debug, job, currentAttempt, attempts,
      checks: guardChecks(job, point.state), wrongOrigin, wrongValue,
      staleEffect: currentAttempt?.result === 'applied' && currentAttempt.current_revision !== undefined
        && currentAttempt.revision !== currentAttempt.current_revision,
      wrongWrites: attempts.filter(event => event.result === 'applied' && !sameIdentity(event.origin, event.view)).length,
    };
  }
  return {index: safeIndex, step: trace.schedule[safeIndex], modes, count: trace.schedule.length};
}

export function evidenceForLoad(evidence, load) {
  const rows = evidence.confirmation.rows.filter(row => row.sessions === Number(load));
  const modes = {};
  for (const mode of ['naive', 'guarded']) {
    const selected = rows.filter(row => row.mode === mode);
    const counts = Object.fromEntries(['completed', 'superseded', 'timed_out', 'rejected', 'skipped', 'overflow']
      .map(key => [key, selected.reduce((sum, row) => sum + (row.counts[key] || 0), 0)]));
    modes[mode] = {counts, total: Object.values(counts).reduce((a, b) => a + b, 0),
      wrong: selected.reduce((sum, row) => sum + row.wrong_writes, 0),
      callbacks: selected.reduce((sum, row) => sum + row.callback_attempts, 0),
      missed: selected.reduce((sum, row) => sum + row.missed_callbacks, 0),
      opportunities: selected.reduce((sum, row) => sum + row.fault_opportunities, 0)};
  }
  return {modes, paired: evidence.paired.filter(row => row.sessions === Number(load))};
}
