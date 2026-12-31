import {escapeHTML as esc} from './trace-model.js';
import {COMPONENTS} from './story.js';

const desktopNodes = [
  ['viewer', 28, 210, '01', 'VIEWER', 'Requests intent'],
  ['hub', 295, 210, '02', 'HUB', 'Commits saved content'],
  ['reporter', 562, 230, '03', 'REPORTING APP', 'Owns the visible view'],
  ['observer', 849, 225, '04', 'OBSERVER', 'Checks attempted writes'],
];
const icons = {
  viewer: '<rect x="0" y="1" width="22" height="17" rx="3"/><path d="M0 6h22M7 22h8m-4-4v4"/>',
  hub: '<path d="m11 0 10 6v12l-10 6L1 18V6Z M1 6l10 6 10-6M11 12v12"/>',
  reporter: '<path d="M4 0h12l5 5v19H4Z M16 0v6h5M8 11h9M8 16h9M8 20h6"/>',
  observer: '<circle cx="10" cy="10" r="9"/><path d="m17 17 7 7M5 10l3 3 6-7"/>',
};
export function renderFlow(container, frame, lesson, selected, {motion = true, speed = 1} = {}) {
  const compact = window.matchMedia('(max-width: 700px)').matches;
  const nodes = compact ? [
    ['viewer', 20, 180, '01', 'VIEWER', 'Requests intent', 45],
    ['hub', 230, 180, '02', 'HUB', 'Commits saved content', 45],
    ['reporter', 230, 180, '03', 'REPORTING APP', 'Owns the visible view', 245],
    ['observer', 20, 180, '04', 'OBSERVER', 'Checks attempted writes', 245],
  ] : desktopNodes.map(node => [...node, 65]);
  const paths = compact ? {
    request: 'M200 90H230', notification: 'M320 136V245', receipt: 'M230 290H200',
    return: 'M110 336V397H7V90H20', callback: 'M275 336V370H365V336',
  } : {
    request: 'M238 111H295', notification: 'M505 111H562', receipt: 'M792 111H849',
    return: 'M962 156V193H133V156', callback: 'M632 65V29H721V65',
  };
  const ready = frame.modes.guarded.state.ready;
  const active = lesson.focus;
  const sourceSelection=frame.modes.guarded.debug.selection;
  const pending = sourceSelection ? sourceSelection.jobs.filter(job=>!sourceSelection.attempts.some(attempt=>attempt.request_id===job.request_id)).length : frame.modes.guarded.debug.jobs.filter(job => job.status === 'pending').length;
  const sourceLabels={viewer:['REPORT D','Selects a resource'],hub:['LOCAL FIXTURE','Resolves one owned source'],reporter:['IMAGE VIEWER','Commits current selection'],observer:['SOURCE CHECK','Verifies study and frame']};
  const routes = lesson.flow === 'callback' ? ['callback', 'receipt', 'return']
    : lesson.flow === 'disconnect' ? []
    : lesson.flow === 'recovery' ? ['request', 'notification', 'receipt', 'return']
    : !ready ? ['request'] : ['request', 'notification', 'receipt', 'return'];
  container.innerHTML = `<div class="flow-viewport ${compact ? 'compact' : ''}" ${compact ? '' : 'tabindex="0"'} aria-label="Architecture diagram with four selectable components.">
    <svg viewBox="${compact ? '0 0 430 440' : '0 0 1100 216'}" role="group" aria-labelledby="flow-title flow-desc">
      <title id="flow-title">${sourceSelection ? 'Report D to local fixture to image controller to independent source check' : 'Viewer to hub to reporting application to independent observer'}</title>
      <desc id="flow-desc">${esc(lesson.title)}. ${esc(lesson.body)}. Packet animation explains logical ordering, not measured time.</desc>
      <defs><marker id="flow-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0 0 6 3 0 6" fill="none" stroke="currentColor" stroke-width="1.4"/></marker></defs>
      <path class="wire ${routes.includes('request') ? 'wire-active' : ''}" id="wire-request" d="${paths.request}"/>
      <path class="wire ${routes.includes('notification') ? 'wire-active' : ''} ${!ready ? 'wire-disconnected' : ''}" id="wire-notification" d="${paths.notification}"/>
      <path class="wire ${routes.includes('receipt') ? 'wire-active' : ''}" id="wire-receipt" d="${paths.receipt}"/>
      <path class="wire return-wire ${routes.includes('return') ? 'wire-active' : ''}" id="wire-return" d="${paths.return}"/>
      <path class="wire callback-wire ${lesson.flow === 'callback' || pending ? 'wire-queued' : ''}" id="wire-callback" d="${paths.callback}"/>
      <text class="wire-label" x="${compact ? 215 : 266}" y="${compact ? 78 : 96}" text-anchor="middle">${sourceSelection ? 'SELECT' : 'HTTP'}</text>
      <text class="wire-label" x="${compact ? 338 : 534}" y="${compact ? 190 : 96}" text-anchor="middle">${sourceSelection ? 'LOOKUP' : 'WS'}</text>
      <text class="wire-label" x="${compact ? 215 : 820}" y="${compact ? 278 : 96}" text-anchor="middle">${sourceSelection ? 'COMMIT' : 'STATE'}</text>
      <text class="wire-label return-label" x="${compact ? 215 : 532}" y="${compact ? 425 : 210}" text-anchor="middle">${sourceSelection ? 'source provenance checked against current selection' : 'verified receipt returns to the driver'}</text>
      <text class="queue-wire-label" x="${compact ? 320 : 677}" y="${compact ? 389 : 18}" text-anchor="middle">${pending ? `${pending} ${sourceSelection ? 'image lookup' : 'callback'}${pending > 1 ? 's' : ''} held` : lesson.flow === 'callback' ? `${sourceSelection ? 'image lookup' : 'callback'} reaches commit check` : 'asynchronous display work'}</text>
      ${nodes.map(([id, x, width, number, title, subtitle, y]) => `<g class="flow-node ${id === active ? 'flow-node-active' : ''} ${id === selected ? 'flow-node-selected' : ''} ${id === 'reporter' && !ready ? 'flow-node-blocked' : ''}" data-component="${id}" role="button" tabindex="0" aria-label="Explain ${esc(sourceSelection ? sourceLabels[id][0] : COMPONENTS[id].title)}" transform="translate(${x} ${y})">
        <rect class="node-background" width="${width}" height="91" rx="13"/>
        <g class="node-icon" transform="translate(17 19)">${icons[id]}</g>
        <text class="node-number" x="${width - 17}" y="25" text-anchor="end">${number}</text>
        <text class="node-name" x="17" y="57">${sourceSelection?sourceLabels[id][0]:title}</text>
        <text class="node-description" x="17" y="75">${sourceSelection?sourceLabels[id][1]:subtitle}</text>
      </g>`).join('')}
      <g class="packets" aria-hidden="true"></g>
    </svg></div>`;
  const svg = container.querySelector('svg');
  const packetLayer = svg.querySelector('.packets');
  const frames = new Set();
  const timeouts = new Set();
  const color = lesson.flow === 'callback' ? '#efbd75' : '#8bd2db';
  const packet = (id, delay) => {
    const path = svg.querySelector(`#wire-${id}`);
    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    circle.setAttribute('r', id === 'callback' ? '5.5' : '4');
    circle.setAttribute('fill', color);
    circle.setAttribute('stroke', '#102d3b');
    circle.setAttribute('stroke-width', '2');
    packetLayer.append(circle);
    const length = path.getTotalLength();
    if (!motion) {
      const point = path.getPointAtLength(length * .5);
      circle.setAttribute('cx', point.x); circle.setAttribute('cy', point.y);
      return;
    }
    circle.style.opacity = '0';
    const timeout = window.setTimeout(() => {
      timeouts.delete(timeout);
      let start;
      const duration = (id === 'return' ? 900 : 650) / speed;
      const tick = now => {
        if (start === undefined) start = now;
        const progress = Math.min(1, (now - start) / duration);
        const point = path.getPointAtLength(length * progress);
        circle.setAttribute('cx', point.x); circle.setAttribute('cy', point.y);
        circle.style.opacity = progress >= 1 ? '0' : '1';
        if (progress < 1) {
          const frameId = requestAnimationFrame(next => { frames.delete(frameId); tick(next); });
          frames.add(frameId);
        }
      };
      const frameId = requestAnimationFrame(now => { frames.delete(frameId); tick(now); });
      frames.add(frameId);
    }, delay / speed);
    timeouts.add(timeout);
  };
  routes.forEach((route, index) => packet(route, index * 240));
  return () => { frames.forEach(cancelAnimationFrame); timeouts.forEach(clearTimeout); };
}
