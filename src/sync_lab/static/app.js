import {prepareReplay, frameFor, guardChecks, sameIdentity, escapeHTML as esc, evidenceForLoad} from './trace-model.js';
import {STORIES, COMPONENTS, SOURCE_COMPONENTS, OUTCOMES} from './story.js';
import {renderFlow} from './flow.js';
import {renderSourceRace} from './source-view.js';
import {momentHash, parseMoment} from './routes.js';

const $ = id => document.getElementById(id);
const config = JSON.parse($('lab-config').textContent);
const app = {
  traces: new Map(), sources: new Map(), scenario: 'switch', index: 0, mode: 'guided',
  playing: false, timer: null, speed: 1, component: 'viewer', inspectedJob: null,
  answers: new Map(), imported: new Set(), restoringRoute: false, evidence: null, load: 1, outcome: 'completed', stopFlow: () => {},
  reduced: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
};
const reasonText = {
  view_changed: 'Blocked: the original report or view lifetime is no longer current.',
  session_changed_or_blocked: 'Blocked: the connection changed, or the view is not ready.',
  revision_superseded: 'Blocked: a newer measurement revision was already accepted.',
  no_active_report: 'Blocked: there is no current report.',
  duplicate_effect: 'Blocked: this event already produced a display effect.',
};
const trace = () => app.traces.get(app.scenario);
const story = () => STORIES[app.scenario];
const number = value => Number(value).toLocaleString('en-US');
const median = values => { const ordered = [...values].sort((a, b) => a - b); const mid = Math.floor(ordered.length / 2); return ordered.length % 2 ? ordered[mid] : (ordered[mid - 1] + ordered[mid]) / 2; };
const signed = value => `${value > 0 ? '+' : ''}${value.toFixed(3)}`;
const pad = value => String(value).padStart(2, '0');
function error(message) { $('error').textContent = message; $('error').hidden = !message; }
function announce(message) { $('announcement').textContent = message; }
function pause() { app.playing = false; clearTimeout(app.timer); app.timer = null; renderPlay(); }
function renderPlay() {
  $('play-icon').textContent = app.playing ? 'Ⅱ' : '▶';
  $('play-label').textContent = app.playing ? 'Pause' : 'Play';
  $('play').setAttribute('aria-label', app.playing ? 'Pause replay' : 'Play replay');
}
function schedulePlayback() {
  clearTimeout(app.timer);
  if (!app.playing) return;
  const question = story().steps[app.index].question;
  if (app.mode === 'guided' && question && !app.answers.has(`${app.scenario}-${app.index}`)) { pause(); return; }
  app.timer = setTimeout(() => {
    if (app.index >= trace().schedule.length - 1) { pause(); return; }
    go(app.index + 1, false);
    schedulePlayback();
  }, (app.mode === 'guided' ? 4200 : 2600) / app.speed);
}
function togglePlayback() {
  if (!trace()) return;
  if (app.playing) { pause(); return; }
  if (app.index === trace().schedule.length - 1) go(0, false);
  app.playing = true; renderPlay(); schedulePlayback();
}
function go(index, stop = true, historyMode = 'replace') {
  if (!trace()) return;
  if (stop) pause();
  $('moment-result').hidden = true; $('moment-status').textContent = '';
  app.index = Math.max(0, Math.min(trace().schedule.length - 1, index));
  app.component = story().steps[app.index].focus;
  app.inspectedJob = null;
  render();
  if (historyMode !== 'none') writeMoment(historyMode);
  announce(`Step ${app.index + 1} of ${trace().schedule.length}. ${story().steps[app.index].title}`);
}
function chooseScenario(id, recordHistory = true) {
  if (!app.traces.has(id)) return;
  pause(); $('moment-result').hidden = true; $('moment-status').textContent = ''; app.scenario = id; app.index = 0; app.inspectedJob = null;
  app.component = STORIES[id].steps[0].focus;
  render(); error('');
  if (recordHistory) writeMoment('push');
}
function writeMoment(mode = 'replace') {
  if (app.restoringRoute || !trace() || !window.history || app.imported.has(app.scenario)) return;
  const hash = momentHash({case: app.scenario, action: trace().schedule[app.index].action});
  if (location.hash === hash) return;
  const method = mode === 'push' ? 'pushState' : 'replaceState';
  window.history[method]({case: app.scenario, action: trace().schedule[app.index].action}, '', `${location.pathname || ''}${location.search || ''}${hash}`);
}
function restoreMoment() {
  if (!app.traces.size) return;
  const cases = Object.fromEntries([...app.traces].map(([id, item]) => [id, item.schedule.map(step => step.action)]));
  const route = parseMoment(location.hash, cases);
  if (!route.isRoute) return;
  app.restoringRoute = true; pause();
  chooseScenario(route.state.case, false);
  go(trace().schedule.findIndex(step => step.action === route.state.action), true, 'none');
  app.restoringRoute = false;
  if (route.notices.length) error(route.notices.join(' '));
  announce(`Restored paused moment: ${route.state.case}, ${route.state.action}. ${route.notices.join(' ')}`);
  $('scrubber').focus({preventScroll:true});
  (app.scenario === 'provenance' ? $('source-race') : $('screens')).scrollIntoView({block:'start',behavior:'auto'});
}
function setMode(mode) {
  app.mode = mode;
  $('guided-mode').setAttribute('aria-pressed', String(mode === 'guided'));
  $('explore-mode').setAttribute('aria-pressed', String(mode === 'explore'));
  document.body.classList.toggle('mode-explore', mode === 'explore');
  if (trace()) renderLesson();
  if (app.playing) schedulePlayback();
}
function renderLesson() {
  const lesson = story().steps[app.index];
  $('story-legend').innerHTML = app.scenario === 'provenance'
    ? '<p>READ THE SOURCES</p><span><i class="legend-dot report-a-dot"></i>M1 / S1 / frame17</span><span><i class="legend-dot report-b-dot"></i>M2 / S2 / frame42</span><span><i class="legend-dot pending-dot"></i>Held source lookup</span><span><i class="legend-dot wrong-dot"></i>Wrong source image</span>'
    : '<p>READ THE COLORS</p><span><i class="legend-dot report-a-dot"></i>Report A / study S1</span><span><i class="legend-dot report-b-dot"></i>Report B / study S2</span><span><i class="legend-dot pending-dot"></i>Queued display work</span><span><i class="legend-dot wrong-dot"></i>Incorrect or obsolete effect</span>';
  $('lesson-number').textContent = `${app.mode === 'guided' ? 'STEP' : 'FRAME'} ${pad(app.index + 1)} / ${pad(trace().schedule.length)}`;
  $('lesson-progress-dots').className = 'lesson-progress-dots';
  $('lesson-progress-dots').innerHTML = trace().schedule.map((_, index) => `<i class="lesson-dot ${index <= app.index ? 'done' : ''}"></i>`).join('');
  $('lesson-title').textContent = lesson.title;
  $('lesson-body').textContent = lesson.body;
  const key = `${app.scenario}-${app.index}`;
  const answer = app.answers.get(key);
  $('lesson-question').hidden = !lesson.question;
  $('lesson-feedback').hidden = !lesson.question || answer === undefined;
  if (lesson.question) {
    $('lesson-question').innerHTML = `<p>${esc(lesson.question.prompt)}</p>${lesson.question.options.map((option, index) => `<button class="lesson-answer" data-answer="${index}" aria-pressed="${answer === index}">${esc(option)}</button>`).join('')}`;
    if (answer !== undefined) {
      $('lesson-feedback').textContent = `${answer === lesson.question.correct ? 'Exactly. ' : 'Look more closely. '}${lesson.question.explanation}`;
      $('lesson-feedback').classList.toggle('incorrect', answer !== lesson.question.correct);
    }
  }
  const last = app.index === trace().schedule.length - 1;
  $('lesson-takeaway').hidden = !last;
  if (last) $('lesson-takeaway').innerHTML = `<b>THE TAKEAWAY</b>${esc(story().takeaway)}`;
}
function screenMessage(mode) {
  const state = mode.state;
  if (!state.ready) return {text: state.warning || 'Stale view. Editing is disabled until reconciliation.', tone: 'warning'};
  if (mode.wrongOrigin) return {text: 'WRONG CONTEXT: a measurement from another report is visible under this header.', tone: 'error'};
  if (mode.wrongValue) return {text: 'OBSOLETE VALUE: the screen disagrees with the latest content saved at the hub.', tone: 'error'};
  if (mode.staleEffect) return {text: 'An obsolete revision was applied. The equal value hides the stale effect.', tone: 'warning'};
  if (!state.view) return {text: 'No current report. Closing does not silently reopen a suspended one.', tone: ''};
  if (mode.currentAttempt?.result === 'blocked') return {text: reasonText[mode.currentAttempt.reason] || `Blocked: ${mode.currentAttempt.reason}`, tone: 'safe'};
  if (mode.currentAttempt?.result === 'applied') return {text: 'The recorded callback applied its measurement to the visible view.', tone: 'safe'};
  const pending = mode.debug.jobs.filter(job => job.status === 'pending').length;
  if (pending) return {text: `${pending} callback${pending > 1 ? 's are' : ' is'} queued. Saved content is separate from the visible screen.`, tone: 'warning'};
  if (Object.keys(state.visible).length) return {text: story().steps[app.index].flow === 'restore'
    ? 'Saved values were restored from the confirmed hub snapshot.'
    : 'The visible values belong to this confirmed report context.', tone: 'safe'};
  return {text: 'This is the confirmed context. No measurement is visible here yet.', tone: ''};
}
function renderScreens(frame) {
  $('screens').innerHTML = ['naive', 'guarded'].map(name => {
    const mode = frame.modes[name], state = mode.state, view = state.view;
    const rows = Object.values(state.visible), message = screenMessage(mode);
    const reportClass = view?.report === 'B' ? 'report-b' : 'report-a';
    return `<section class="screen ${mode.wrongOrigin || mode.wrongValue ? 'has-error' : ''}" aria-label="${name === 'naive' ? 'Unsafe control' : 'Guarded application'}">
      <div class="screen-header"><div class="screen-title"><span class="mode-marker ${name === 'naive' ? 'unsafe-marker' : 'safe-marker'}" aria-hidden="true">${name === 'naive' ? '×' : '✓'}</span>${name === 'naive' ? 'Unsafe control' : 'Guarded application'}</div><span class="screen-status ${!state.ready ? 'blocked' : ''}">${state.ready ? 'Confirmed view' : 'Stale · editing blocked'}</span></div>
      <div class="screen-body"><div class="screen-report-line"><span class="screen-report-icon ${view ? reportClass : 'no-report'}" aria-hidden="true">${view ? esc(view.report) : '—'}</span><div><div class="screen-report-name ${view ? '' : 'empty-name'}">${view ? `Report ${esc(view.report)}` : 'No current report'}</div><div class="screen-identity">${view ? `<span class="identity-pill">${esc(view.patient)}</span><span class="identity-pill">${esc(view.studies.join(' + '))}</span><span class="identity-pill">${esc(view.topic)}</span>` : 'Context cleared'}</div></div></div>
      <div class="view-counters"><span>View <b>g${state.generation}</b></span><span>Connection <b>s${state.session}</b></span>${mode.job ? `<span>Latest edit <b>r${mode.job.current_revision}</b></span>` : ''}</div>
      ${rows.length ? rows.map(row => {
        const wrong = !sameIdentity(row.origin, view) || Boolean(mode.debug.stores[view?.report]?.[row.measurement]
          && mode.debug.stores[view.report][row.measurement].value !== row.value);
        return `<div class="measure-row ${wrong ? 'wrong' : ''}"><div><span>${esc(row.measurement)}</span><p class="measure-origin"><span class="origin-badge ${row.report === 'B' ? 'report-b' : 'report-a'}">${esc(row.report)}</span>belongs to report ${esc(row.report)} / ${esc(row.origin.studies.join(' + '))}</p></div><strong>${esc(row.value)} <small>${esc(row.unit)}</small></strong></div>`;
      }).join('') : '<div class="empty-measure">No visible measurements<br><span>The screen contains no measurement rows.</span></div>'}
      <p class="screen-message ${message.tone}">${esc(message.text)}</p></div>
      <div class="screen-footer"><span>${app.scenario === 'revisions' ? 'Stale-revision writes' : app.scenario === 'lifetime' ? 'Obsolete-view writes' : 'Wrong-origin writes'} <b>${app.scenario === 'revisions' ? mode.attempts.filter(attempt => attempt.result === 'applied' && attempt.current_revision !== undefined && attempt.revision !== attempt.current_revision).length : app.scenario === 'lifetime' ? mode.attempts.filter(attempt => attempt.result === 'applied' && attempt.origin_generation !== attempt.view_generation).length : mode.wrongWrites}</b></span><span>Actual attempts <b>${mode.attempts.length}</b></span></div>
    </section>`;
  }).join('');
}
function renderOwnership(frame) {
  const debug = frame.modes.guarded.debug;
  const reports = new Set([...Object.keys(debug.stores), ...debug.jobs.map(job => job.origin.report)]);
  if (frame.modes.guarded.state.view) reports.add(frame.modes.guarded.state.view.report);
  if (app.scenario === 'switch' || app.scenario === 'reconnect') { reports.add('A'); reports.add('B'); }
  $('ownership').innerHTML = [...reports].sort().map(report => {
    const rows = debug.stores[report];
    const studies = report === 'A' ? ['S1'] : report === 'B' ? ['S2']
      : debug.jobs.find(job => job.origin.report === report)?.origin.studies || [];
    const contents = rows ? Object.values(rows) : [];
    return `<div class="ownership-row"><span class="ownership-token ${report === 'B' ? 'report-b' : 'report-a'}">${esc(report)}${studies.length ? ` / ${esc(studies.join('+'))}` : ''}</span><span>${contents.length ? contents.map(row => `<b>${esc(row.measurement)} · ${esc(row.value)} ${esc(row.unit)}</b>`).join('<br>') : `<span class="store-empty">${rows ? 'No saved measurements' : 'No stored session'}</span>`}</span></div>`;
  }).join('') || '<p class="queue-empty">No report content has been saved.</p>';
}
function inspectedJob(frame) {
  return frame.modes.guarded.debug.jobs.find(job => job.event_id === app.inspectedJob)
    || frame.modes.guarded.job;
}
function renderQueueAndChecks(frame) {
  const mode = frame.modes.guarded, jobs = mode.debug.jobs, job = inspectedJob(frame);
  const pending = jobs.filter(item => item.status === 'pending').length;
  $('queue-count').textContent = `${pending} pending`;
  $('callback-queue').innerHTML = jobs.length ? `${jobs.slice(-4).map(item => `<button class="queued-job ${item.status === 'finished' ? 'finished' : ''} ${job?.event_id === item.event_id ? 'job-selected' : ''}" data-inspect-job="${esc(item.event_id)}" aria-pressed="${job?.event_id === item.event_id}" aria-label="Inspect ${esc(item.measurement)} revision ${item.revision} from ${esc(item.source_action)}">
    <span class="queued-job-top"><b>${esc(item.measurement)}</b><span class="job-status">${esc(item.status === 'pending' ? 'held' : item.attempt?.result || 'attempted')}</span></span>
    <span class="job-value">${item.value ? `${esc(item.value.value)} ${esc(item.value.unit)}` : 'Value not recorded'}</span>
    <span class="job-origin">FROM ${esc(item.origin.report)} / ${esc(item.origin.studies.join('+'))} · ${esc(item.source_action)}</span>
    <span class="job-counters"><span>view <strong>g${item.generation}</strong></span><span>session <strong>s${item.session}</strong></span><span>revision <strong>r${item.revision}</strong></span></span>
  </button>`).join('')}<p class="queue-hint">Select a job to inspect its checks. This does not alter the recording.</p>` : '<p class="queue-empty">No callback has been accepted yet.<br>A job will keep the identity and counters of the view that created it.</p>';
  const checks = guardChecks(job, mode.state);
  $('guard-scope').textContent = !job ? 'A callback will carry the identity of the view that created it.'
    : job.status === 'finished' ? `These checks compare the selected work with the current frame. Its recorded completion was ${job.attempt?.result || 'attempted'} at ${job.attempt?.action || 'an earlier action'}. Completed effects are also protected against a duplicate write.`
    : 'These checks compare the queued work with this frame. They can change before the callback finishes.';
  $('guard-title').textContent = job ? `Compare ${job.measurement} / r${job.revision} with this view` : 'May this callback write now?';
  const verdict = $('guard-verdict');
  verdict.className = 'guard-verdict';
  if (!job) verdict.textContent = 'No callback queued';
  else if (job.status === 'finished') {
    verdict.textContent = `Recorded: ${job.attempt?.result || 'attempted'}`;
    verdict.classList.add(job.attempt?.result === 'applied' ? 'allow' : 'block');
  } else {
    const failed = checks.filter(check => !check.pass).length;
    verdict.textContent = failed ? `${failed} check${failed > 1 ? 's' : ''} would block this work` : 'Eligible while this view stays current';
    verdict.classList.add(failed ? 'block' : 'allow');
  }
  $('guard-checks').innerHTML = (checks.length ? checks : [
    {title: 'Connection ready'}, {title: 'Same report + study'}, {title: 'Same view lifetime'}, {title: 'Latest measurement revision'},
  ]).map(check => `<div class="guard-check ${checks.length ? check.pass ? 'pass' : 'fail' : 'neutral'}"><div class="check-state">${checks.length ? check.pass ? 'MATCH' : 'MISMATCH' : 'WAITING'}</div><h4>${esc(check.title)}</h4><div class="check-comparison">${checks.length ? `job: ${esc(check.expected)}<span>view: ${esc(check.actual)}</span>` : 'A callback carries its own identity.<span>Compare it when work arrives.</span>'}</div>${check.why ? `<p class="check-why">${esc(check.why)}</p>` : ''}</div>`).join('');
}
function renderComponent() {
  const components = app.scenario === 'provenance' ? SOURCE_COMPONENTS : COMPONENTS;
  $('component-title').textContent = components[app.component].title;
  $('component-body').textContent = components[app.component].body;
  $('component-tabs').innerHTML = Object.entries(components).map(([id, component]) => `<button data-component="${id}" aria-pressed="${app.component === id}">${esc(component.title)}</button>`).join('');
}
function render() {
  if (!trace()) return;
  const frame = frameFor(trace(), app.index), lesson = story().steps[app.index];
  document.body.classList.remove('is-loading');
  $('scenario-tabs').innerHTML = Object.entries(STORIES).filter(([id]) => app.traces.has(id)).map(([id, item]) => `<button data-scenario="${id}" aria-pressed="${id === app.scenario}"><span>${item.number}</span>${esc(item.label)}</button>`).join('');
  $('source-status').textContent = app.sources.get(app.scenario) || 'Saved synthetic trace';
  $('scenario-provenance').textContent = trace().tutorial ? 'Core-generated teaching schedule · not a timed run' : 'Synthetic replay · browser paint is not measured';
  renderLesson(); renderScreens(frame); renderOwnership(frame); renderQueueAndChecks(frame); renderComponent();
  const sourceRace = app.scenario === 'provenance';
  $('source-race').hidden = !sourceRace; $('screens').hidden = sourceRace;
  $('work-grid').hidden = sourceRace; $('guard-card').hidden = sourceRace;
  $('architecture-title').textContent = sourceRace ? 'Report selection → source lookup → image commit' : 'One request. Four responsibilities.';
  if (sourceRace) renderSourceRace($('source-race'), frame);
  $('active-action').textContent = `${frame.step.action} · ${frame.step.kind}`;
  app.stopFlow();
  app.stopFlow = renderFlow($('architecture'), frame, lesson, app.component, {motion: !app.reduced, speed: app.speed});
  $('previous').disabled = app.index === 0;
  $('next').disabled = app.index === frame.count - 1;
  $('scrubber').max = String(frame.count - 1); $('scrubber').value = String(app.index);
  $('scrubber').setAttribute('aria-valuetext', `${app.index + 1} of ${frame.count}: ${frame.step.label}`);
  $('player-position').textContent = `${pad(app.index + 1)} / ${pad(frame.count)}`;
  $('player-action').textContent = frame.step.label;
  $('step-timeline').innerHTML = trace().schedule.map((step, index) => `<button data-step="${index}" ${index === app.index ? 'aria-current="step"' : ''} aria-label="Step ${index + 1}: ${esc(step.label)}"><b>${pad(index + 1)}</b>${esc(shortLabel(step, index))}</button>`).join('');
  $('raw-state').textContent = JSON.stringify({action: frame.step, naive: frame.modes.naive.point, guarded: frame.modes.guarded.point, callback_attempts_at_this_step: ['naive', 'guarded'].map(mode => ({mode, attempt: frame.modes[mode].currentAttempt || null}))}, null, 2);
  $('copy-moment').disabled = app.imported.has(app.scenario);
  $('copy-moment').title = app.imported.has(app.scenario) ? 'Imported traces are not hosted. Export the JSON to share its exact contents.' : 'Copy a versioned link to this paused moment';
  renderPlay();
}
function shortLabel(step, index) {
  const names = {
    switch: ['Open A', 'Save & hold', 'Open B', 'Late callback', 'Close B', 'Restore A'],
    reconnect: ['Open A', 'Hold work', 'Disconnect', 'Viewer → B', 'Reconcile', 'Old callback', 'Fresh work'],
    revisions: ['Open A', '7 mm / r1', '9 mm / r2', '7 mm / r3', 'Finish r3', 'Finish r1', 'Finish r2'],
    lifetime: ['Open A', 'Hold work', 'Close A', 'New A view', 'Fresh 9 mm', 'Old callback'],
    provenance: ['Report D', 'Two 7 mm sources', 'Hold M1', 'Select M2', 'M2 loads', 'Late M1', 'Clear'],
  };
  return names[app.scenario]?.[index] || step.action;
}
function renderEvidence() {
  if (!app.evidence) return;
  const evidence = app.evidence, confirmed = evidence.confirmation;
  const totals = mode => confirmed.rows.filter(row => row.mode === mode).reduce((sum, row) => ({wrong: sum.wrong + row.wrong_writes, callbacks: sum.callbacks + row.callback_attempts}), {wrong: 0, callbacks: 0});
  const safe = totals('guarded'), unsafe = totals('naive');
  $('evidence-overview').innerHTML = `<div class="evidence-stat"><p class="eyebrow">GUARDED WRONG-ORIGIN WRITES</p><strong>${number(safe.wrong)} <small>/ ${number(safe.callbacks)} callbacks</small></strong><p>Every recorded callback remains in the denominator, including clean work.</p></div><div class="evidence-stat"><p class="eyebrow">UNSAFE CONTROL WRONG WRITES</p><strong>${number(unsafe.wrong)} <small>/ ${number(unsafe.callbacks)} callbacks</small></strong><p>The actual control fault was observed. It was not inferred from a final frame.</p></div><div class="evidence-stat"><p class="eyebrow">RECOVERY REACHED READY</p><strong>${number(confirmed.recoveries.ready)} <small>/ ${number(confirmed.recoveries.total)} recoveries</small></strong><p>Readiness is separate from request timeouts and missed fault opportunities.</p></div>`;
  $('study-description').textContent = `${confirmed.trials} trials · ${confirmed.seeds.length} seeds · ${confirmed.duration_s}s scheduling windows · ${confirmed.spacing_s}s spacing · no warm-up. These original measurements are independent of imported traces.`;
  const selected = evidenceForLoad(evidence, app.load);
  $('outcome-chart').innerHTML = ['naive', 'guarded'].map(mode => {
    const row = selected.modes[mode];
    return `<div class="outcome-row"><div class="outcome-mode">${mode === 'naive' ? 'Unsafe control' : 'Guarded app'}<small>${number(row.wrong)} wrong / ${number(row.callbacks)} callbacks</small></div><div class="outcome-bar" role="img" aria-label="${Object.entries(row.counts).map(([key, count]) => `${OUTCOMES[key].label}: ${count}`).join('; ')}">${Object.entries(row.counts).filter(([, count]) => count > 0).map(([key, count]) => `<span class="outcome-segment" style="width:${count / row.total * 100}%;background:${OUTCOMES[key].color}" title="${esc(OUTCOMES[key].label)}: ${count}"></span>`).join('')}</div><div class="outcome-total">${number(row.total)}<small>requests</small></div></div><p class="outcome-details">${number(row.opportunities)} scheduled held-callback opportunities · ${number(row.missed)} missed preconditions. Callback releases have a separate denominator from viewer requests.</p>`;
  }).join('');
  document.querySelectorAll('[data-load]').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.load) === app.load)));
  $('outcome-legend').innerHTML = Object.entries(OUTCOMES).map(([key, item]) => `<button data-outcome="${key}" aria-pressed="${key === app.outcome}"><i style="background:${item.color}"></i>${item.label}</button>`).join('');
  const chosen = OUTCOMES[app.outcome];
  $('outcome-explanation').innerHTML = `<b>${chosen.label}.</b>${esc(chosen.explanation)}${app.outcome === 'timed_out' ? ` Timeout fraction uses completed + timed-out requests only: ${['naive', 'guarded'].map(mode => `${mode === 'naive' ? 'unsafe' : 'guarded'} ${selected.modes[mode].counts.timed_out} / ${selected.modes[mode].counts.completed + selected.modes[mode].counts.timed_out}`).join('; ')}.` : ''}`;
  renderPaired(selected.paired);
  $('dense-note').innerHTML = `<span class="dense-icon" aria-hidden="true">!</span><div><h3>The earlier dense study failed experiment validity.</h3><p>${evidence.dense.invalid_trials} of ${evidence.dense.trials} trials were invalid at the denser ${evidence.dense.spacing_s}s spacing. Missed injections, saturation and planned-close accounting prevented an overall latency claim. Both the harness and spacing changed before confirmation, so these runs do not isolate a spacing effect. <a href="./assets/data/dense-summary.json" target="_blank" rel="noopener">Inspect the preserved invalid result ↗</a></p></div>`;
}
function renderPaired(rows) {
  if (!rows.length) { $('paired-chart').textContent = 'No matched comparisons are available.'; return; }
  const values = rows.flatMap(row => row.paired_p95_deltas_ms);
  const limit = Math.max(5, ...values.map(Math.abs)) * 1.15;
  const x = value => 150 + (value + limit) / (limit * 2) * 580;
  const labels = {clean: 'Clean', delayed: 'Late callback', disconnect: 'Disconnect'};
  $('paired-chart').innerHTML = `<svg class="paired-visual" viewBox="0 0 800 185" aria-hidden="true"><line class="zero-axis" x1="${x(0)}" x2="${x(0)}" y1="15" y2="154"/><text class="axis-label" x="150" y="178">guarded faster ←</text><text class="axis-label" x="730" y="178" text-anchor="end">→ guarded slower</text><text class="axis-label" x="${x(0)}" y="178" text-anchor="middle">0 ms</text>${rows.map((row, index) => {
    const y = 37 + index * 48, range = row.paired_p95_deltas_ms, mid = median(range);
    return `<text x="0" y="${y + 4}">${labels[row.scenario]}</text><line class="paired-line" x1="${x(Math.min(...range))}" x2="${x(Math.max(...range))}" y1="${y}" y2="${y}"/><circle class="paired-median" cx="${x(mid)}" cy="${y}" r="5"/>`;
  }).join('')}</svg><table class="paired-table"><caption class="visually-hidden">Paired p95 differences for ${app.load} concurrent sessions. Range across matched seeds; median marked by a dot in the chart.</caption><thead><tr><th>Scenario</th><th>Median p95 change</th><th>Range across seeds</th><th>Common actions / seed</th></tr></thead><tbody>${rows.map(row => `<tr><td>${labels[row.scenario]}</td><td>${signed(median(row.paired_p95_deltas_ms))} ms</td><td>${signed(Math.min(...row.paired_p95_deltas_ms))} to ${signed(Math.max(...row.paired_p95_deltas_ms))}</td><td>${row.common_actions_per_seed.join(' / ')}</td></tr>`).join('')}</tbody></table>`;
}

$('previous').addEventListener('click', () => go(app.index - 1));
$('next').addEventListener('click', () => go(app.index + 1));
$('play').addEventListener('click', togglePlayback);
$('scrubber').addEventListener('input', event => go(Number(event.target.value)));
$('speed').addEventListener('change', event => { app.speed = Number(event.target.value); if (app.playing) schedulePlayback(); });
$('guided-mode').addEventListener('click', () => setMode('guided'));
$('explore-mode').addEventListener('click', () => setMode('explore'));
$('jump-to-fault').addEventListener('click', () => go(story().steps.findIndex(step => step.fault)));
$('scenario-tabs').addEventListener('click', event => { const target = event.target.closest('[data-scenario]'); if (target) { const id = target.dataset.scenario; chooseScenario(id); [...$('scenario-tabs').querySelectorAll('[data-scenario]')].find(button => button.dataset.scenario === id)?.focus({preventScroll: true}); } });
$('step-timeline').addEventListener('click', event => { const target = event.target.closest('[data-step]'); if (target) { const index = Number(target.dataset.step); go(index); [...$('step-timeline').querySelectorAll('[data-step]')].find(button => Number(button.dataset.step) === index)?.focus({preventScroll: true}); } });
$('lesson-question').addEventListener('click', event => {
  const target = event.target.closest('[data-answer]'); if (!target) return;
  const answer = Number(target.dataset.answer);
  app.answers.set(`${app.scenario}-${app.index}`, answer); renderLesson();
  $('lesson-question').querySelector(`[data-answer="${answer}"]`)?.focus({preventScroll: true});
});
function chooseComponent(target) {
  if (!target || !Object.hasOwn(COMPONENTS, target.dataset.component)) return;
  const restoreFocus = target.tagName === 'BUTTON';
  app.component = target.dataset.component; renderComponent();
  if (restoreFocus) [...$('component-tabs').querySelectorAll('[data-component]')].find(button => button.dataset.component === app.component)?.focus({preventScroll: true});
  $('architecture').querySelectorAll('[data-component]').forEach(node => node.classList.toggle('flow-node-selected', node.dataset.component === app.component));
}
$('architecture').addEventListener('click', event => chooseComponent(event.target.closest('[data-component]')));
$('architecture').addEventListener('keydown', event => { if (['Enter', ' '].includes(event.key)) { const target = event.target.closest('[data-component]'); if (target) { event.preventDefault(); chooseComponent(target); } } });
$('component-tabs').addEventListener('click', event => chooseComponent(event.target.closest('[data-component]')));
$('callback-queue').addEventListener('click', event => { const target = event.target.closest('[data-inspect-job]'); if (!target) return; app.inspectedJob = target.dataset.inspectJob; renderQueueAndChecks(frameFor(trace(), app.index)); [...$('callback-queue').querySelectorAll('[data-inspect-job]')].find(button => button.dataset.inspectJob === app.inspectedJob)?.focus({preventScroll: true}); });
function toggleMotion() { app.reduced = !app.reduced; updateMotion(); if (trace()) render(); }
$('motion-toggle').addEventListener('click', toggleMotion);
$('dialog-motion-toggle').addEventListener('click', toggleMotion);
function updateMotion() {
  document.body.dataset.reducedMotion = String(app.reduced);
  $('motion-toggle').setAttribute('aria-pressed', String(app.reduced));
  $('motion-toggle').textContent = app.reduced ? 'Motion reduced' : 'Reduce motion';
  $('dialog-motion-toggle').setAttribute('aria-pressed', String(app.reduced));
  $('dialog-motion-toggle').textContent = app.reduced ? 'Traveling packet motion is reduced' : 'Reduce traveling packet motion';
}
$('export-trace').addEventListener('click', () => {
  if (!trace()) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(trace(), null, 2)], {type: 'application/json'}));
  const link = document.createElement('a'); link.href = url; link.download = `${app.scenario}-replay.json`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$('trace-file').addEventListener('change', async event => {
  try {
    const file = event.target.files?.[0]; if (!file) return;
    if (file.size > 5_000_000) throw new Error('Choose a trace smaller than 5 MB.');
    // Validate and clone the whole candidate before replacing the last good replay.
    const candidate = prepareReplay(JSON.parse(await file.text()));
    app.traces.set(candidate.case, candidate); app.imported.add(candidate.case); app.sources.set(candidate.case, 'Imported local trace · original fields preserved');
    chooseScenario(candidate.case); announce('Trace imported. The previous recording was replaced only after validation.');
  } catch (cause) { error(cause.message); }
  event.target.value = '';
});
$('shortcuts-button').addEventListener('click', () => $('shortcuts-dialog').showModal());
$('close-shortcuts').addEventListener('click', () => $('shortcuts-dialog').close());
$('shortcuts-dialog').addEventListener('click', event => { if (event.target === $('shortcuts-dialog')) { const rect = event.target.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) event.target.close(); } });
document.addEventListener('keydown', event => {
  if (event.ctrlKey || event.metaKey || event.altKey || $('shortcuts-dialog').open) return;
  if (['INPUT', 'SELECT', 'TEXTAREA'].includes(event.target.tagName) || event.target.isContentEditable || event.target.closest('.flow-viewport')) return;
  if (!trace()) return;
  if (event.key === 'ArrowRight') { event.preventDefault(); go(app.index + 1); }
  else if (event.key === 'ArrowLeft') { event.preventDefault(); go(app.index - 1); }
  else if (event.key === 'Home') { event.preventDefault(); go(0); }
  else if (event.key === 'End') { event.preventDefault(); go(trace().schedule.length - 1); }
  else if (event.key === ' ' && !event.target.closest('button,a,summary,[role=button]')) { event.preventDefault(); togglePlayback(); }
  else if (event.key.toLowerCase() === 'g') setMode('guided');
  else if (event.key.toLowerCase() === 'e') setMode('explore');
  else if (event.key === '?') { event.preventDefault(); $('shortcuts-dialog').showModal(); }
});
$('source-race').addEventListener('click', event => { const button=event.target.closest('[data-source-action]'); if (!button) return; const action=button.dataset.sourceAction; go(trace().schedule.findIndex(step=>step.action===action)); [...$('source-race').querySelectorAll('[data-source-action]')].find(node=>node.dataset.sourceAction===action)?.focus({preventScroll:true}); });
$('start-source-race').addEventListener('click', event => { event.preventDefault(); chooseScenario('provenance'); go(2); $('experiment').scrollIntoView({behavior:app.reduced?'auto':'smooth'}); });
$('evidence').addEventListener('click', event => {
  const load = event.target.closest('[data-load]'), outcome = event.target.closest('[data-outcome]');
  if (load) { app.load = Number(load.dataset.load); renderEvidence(); }
  if (outcome) { app.outcome = outcome.dataset.outcome; renderEvidence(); [...$('outcome-legend').querySelectorAll('[data-outcome]')].find(button => button.dataset.outcome === app.outcome)?.focus({preventScroll: true}); }
});
$('start-story').addEventListener('click', event => { event.preventDefault(); if (trace()) { setMode('guided'); go(0); $('experiment').scrollIntoView({behavior: app.reduced ? 'auto' : 'smooth'}); app.playing = true; renderPlay(); schedulePlayback(); } });
window.addEventListener('popstate', restoreMoment);
window.addEventListener('hashchange', restoreMoment);
$('copy-moment').addEventListener('click', async () => {
  if (!trace() || app.imported.has(app.scenario)) return;
  pause();
  const url = new URL(location.href);
  url.hash = momentHash({case: app.scenario, action: trace().schedule[app.index].action}).slice(1);
  $('moment-result').hidden = false;
  $('moment-url').value = url.href;
  try {
    if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
    await navigator.clipboard.writeText(url.href);
    $('moment-status').textContent = 'Copied. The link restores this recorded action, paused, without autoplay.';
  } catch {
    $('moment-status').textContent = 'Clipboard access is unavailable. Select and copy the URL above.';
    $('moment-url').focus(); $('moment-url').select();
  }
});
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
window.addEventListener('pagehide', () => { pause(); app.stopFlow(); });
let resizeTimer;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (!trace()) return;
    app.stopFlow();
    app.stopFlow = renderFlow($('architecture'), frameFor(trace(), app.index), story().steps[app.index], app.component, {motion: !app.reduced, speed: app.speed});
  }, 150);
});

async function readJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Could not load ${url.split('/').at(-1)} (${response.status}).`);
  return response.json();
}
async function start() {
  document.body.classList.add('is-loading');
  $('home-link').href = config.homeUrl; $('footer-home').href = config.homeUrl;
  $('repository-link').href = config.repositoryUrl;
  if ($('api-link')) $('api-link').hidden = config.mode !== 'local';
  updateMotion();
  const [replay, scenarios, evidence] = await Promise.allSettled([
    readJSON(config.traceUrl), readJSON(config.scenariosUrl), readJSON(config.evidenceUrl),
  ]);
  if (replay.status === 'fulfilled') {
    const candidate = prepareReplay(replay.value);
    app.traces.set('switch', candidate);
    app.sources.set('switch', config.mode === 'static' ? 'Saved synthetic loopback trace · no backend required' : 'Local engine · freshly generated in-memory trace');
  } else {
    try {
      app.traces.set('switch', prepareReplay(await readJSON('./assets/data/switch-replay.json')));
      app.sources.set('switch', 'Saved trace fallback · local API unavailable');
      error('The local API did not respond. The app is explicitly using the saved synthetic trace.');
    } catch (cause) { error(cause.message); }
  }
  if (scenarios.status === 'fulfilled') {
    for (const [id, value] of Object.entries(scenarios.value)) {
      try { app.traces.set(id, prepareReplay(value)); app.sources.set(id, 'Saved core-generated teaching trace · controlled order'); }
      catch (cause) { error(`A teaching trace failed validation: ${cause.message}`); }
    }
  }
  if (evidence.status === 'fulfilled') { app.evidence = evidence.value; renderEvidence(); }
  else $('evidence-overview').innerHTML = '<p class="measurement-note">Evidence could not load. The per-trial JSON links below remain available.</p>';
  if (!app.traces.size) { document.body.classList.remove('is-loading'); return; }
  const params = new URLSearchParams(location.search);
  const scenario = params.get('scenario');
  chooseScenario(app.traces.has(scenario) ? scenario : 'switch', false);
  const requested = Number(params.get('step'));
  if (Number.isInteger(requested) && requested > 0) go(requested - 1, true, 'none');
  restoreMoment();
}
start().catch(cause => { error(cause.message); document.body.classList.remove('is-loading'); });
