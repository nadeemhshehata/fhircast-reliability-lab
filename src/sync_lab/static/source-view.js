/** Synthetic geometry only. Every displayed selection state comes from Python trace data. */
import {escapeHTML as esc} from './trace-model.js';
const buttons=[['p3','Select M1 · hold first image'],['p4','Select M2'],['p5','M2 loads'],['p6','Release delayed M1'],['p7','Clear selection']];
export function renderSourceRace(container,frame){
  container.innerHTML=`<div class="source-race-heading"><div><p class="eyebrow">REPORT D / TWO SYNTHETIC STUDIES</p><h3>Two rulers. Same value. Wrong frame.</h3><p>Core-generated replay of the local Python selection controller. These buttons seek its recorded states.</p></div><span class="small-tag">Local fixture · no clinical images</span></div>
    <div class="source-race-controls" role="group" aria-label="Source image race actions">${buttons.map(([action,label])=>`<button data-source-action="${action}" aria-pressed="${frame.step.action===action}">${label}</button>`).join('')}</div>
    <div class="source-panes">${['naive','guarded'].map(mode=>pane(mode,frame.modes[mode])).join('')}</div>
    <div class="source-rule"><strong>The value is not the key.</strong><code>(topic, report, study, Observation, revision) + selection epoch</code><p>Lookup requests also carry connection and view lifetimes. The map must resolve to one owned frame. The policy is a local synthetic model; no DiagnosticReport-select wire handler is claimed.</p></div>`;
}
function pane(mode,item){
  const selection=item.debug.selection;
  const highlight=selection.highlight;
  const attempt=selection.attempts.at(-1);
  const current=selection.jobs.find(job=>job.observation===selection.selected);
  const attempted=selection.jobs.find(job=>job.request_id===attempt?.request_id);
  const wrong=Boolean(selection.wrong_source);
  const status=wrong?'WRONG SOURCE FRAME':selection.status==='loading'?'LOOKUP PENDING':highlight?'OWNED SOURCE CONFIRMED':'NO SELECTION';
  const rows=Object.values(item.state.visible);
  const highlightedRow=highlight ? item.state.visible[highlight.observation] : null;
  return `<section class="source-pane ${wrong?'source-wrong':''}" aria-label="${mode==='naive'?'Unsafe source navigation':'Guarded source navigation'}"><header><strong>${mode==='naive'?'Unsafe image viewer':'Guarded image viewer'}</strong><span>${status}</span></header>
    <div class="source-measurements">${rows.map(row=>{const binding=selection.bindings.find(frame=>frame.observation===row.measurement);return `<div class="source-measure ${selection.selected===row.measurement?'selected':''}"><span>${esc(row.measurement)}<b>${esc(row.value)} ${esc(row.unit)}</b></span><small>${binding?`${esc(binding.study)} / frame ${binding.frame_number}`:'Source unresolved'}</small></div>`;}).join('')}</div>
    <div class="source-canvas">${image(highlight,highlightedRow,mode)}<div class="source-image-caption">${highlight?`${esc(highlight.study)} / FRAME ${highlight.frame_number} · ${esc(highlight.observation)}`:selection.status==='loading'?`Waiting for ${esc(selection.selected)}`:selection.epoch?'Selection and highlight cleared':'No source selected yet'}</div></div>
    <div class="source-selection-meta"><span>Current request <b>${esc(selection.selected||'none')}</b></span><span>Selection epoch <b>${selection.epoch}</b></span></div>
    <p class="source-status ${wrong?'wrong':''}">${wrong?`${esc(selection.selected||'No resource')} is selected, but late ${esc(highlight?.observation)} moved the image to ${esc(highlight?.study)}/frame${esc(highlight?.frame_number)}.`:highlight?`The visible image belongs to ${esc(highlight.observation)}: ${esc(highlight.study)}/frame${highlight.frame_number}.`:selection.status==='loading'?'The previous highlight is removed immediately while the source is unresolved.':'No image or ruler is selected.'}</p>
    ${attempt?`<div class="selection-verdict"><span>Last recorded completion: <b>${esc(attempt.observation)} ${esc(attempt.result)}</b></span><small>${esc(attempt.reason.replaceAll('_',' '))}</small><span>Job epoch ${attempted?.epoch??'—'} → current ${selection.epoch}</span>${attempt.result==='blocked'?'<b class="selection-blocked">Obsolete work did not move the current frame.</b>':''}</div>`:current?`<div class="selection-verdict"><span>Held request <b>${esc(current.observation)} / ${esc(current.study)}</b></span><small>view g${esc(current.generation)} · session s${esc(current.session)} · revision r${esc(current.revision)}</small></div>`:''}
    <p class="source-fixture-note">Synthetic shape grid. The ruler label is saved fixture content, not a clinical measurement from these pixels.</p></section>`;
}
function image(binding,row,mode){
  const marker=binding?`<g class="source-ruler"><circle cx="${binding.x*3.4}" cy="${binding.y*2.2}" r="17"/><path d="M${binding.x*3.4-30} ${binding.y*2.2+30}h60m-60-6v12m60-12v12"/><text x="${binding.x*3.4}" y="${binding.y*2.2+53}" text-anchor="middle">${esc(binding.observation)}${row?` · ${esc(row.value)} ${esc(row.unit)}`:' · value unavailable'}</text></g>`:'';
  return `<svg viewBox="0 0 340 220" role="img" aria-label="${binding?`Synthetic ${esc(binding.study)} frame${binding.frame_number}, ${esc(binding.observation)} ruler`:'Empty synthetic coordinate grid'}"><defs><pattern id="grid-${mode}-${binding?.frame_number||'empty'}" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" fill="none" stroke="#284451" stroke-width=".6"/></pattern></defs><rect width="340" height="220" fill="#102d3b"/><rect width="340" height="220" fill="url(#grid-${mode}-${binding?.frame_number||'empty'})"/>${binding?binding.study==='S1'?'<ellipse cx="104" cy="99" rx="55" ry="37" fill="#2d5362"/><path d="m202 57 68 92-110 9Z" fill="#244450"/><circle cx="267" cy="58" r="13" fill="#385c68"/>':'<rect x="162" y="81" width="92" height="67" rx="22" fill="#2a5660"/><path d="M37 143q25-91 78-71t22 88" fill="#254650"/><circle cx="281" cy="45" r="18" fill="#365d66"/>':'<text x="170" y="113" text-anchor="middle" fill="#79929a" font-size="11">NO SOURCE HIGHLIGHT</text>'}${marker}<text x="12" y="17" fill="#849da3" font-size="8" letter-spacing="1">LOCAL SYNTHETIC FRAME / NOT DICOM</text></svg>`;
}
