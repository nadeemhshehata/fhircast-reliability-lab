/** Strict exported-DOM startup contract, without a browser or permissive missing-ID stubs. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

class Classes {
  values = new Set();
  add(...values) { values.forEach(value => this.values.add(value)); }
  remove(...values) { values.forEach(value => this.values.delete(value)); }
  toggle(value, force) { const active = force === undefined ? !this.values.has(value) : force; active ? this.add(value) : this.remove(value); return active; }
  contains(value) { return this.values.has(value); }
}
class Element {
  constructor(tag = 'DIV') {
    this.tagName = tag; this.textContent = ''; this.markup = ''; this.hidden = false;
    this.value = ''; this.dataset = {}; this.style = {}; this.classList = new Classes();
    this.attributes = new Map(); this.children = []; this.handlers = new Map(); this.parentElement = null;
  }
  set innerHTML(value) {
    if (this.children.some(child => child === globalThis.document?.activeElement)) document.activeElement = document.body;
    this.markup = value; this.children = [];
    for (const match of value.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)) {
      const child = new Element('BUTTON'); child.parentElement = this;
      for (const attr of match[1].matchAll(/([\w-]+)="([^"]*)"/g)) child.setAttribute(attr[1], attr[2]);
      child.textContent = match[2]; this.children.push(child);
    }
  }
  get innerHTML() { return this.markup; }
  setAttribute(key, value) {
    this.attributes.set(key, String(value));
    if (key.startsWith('data-')) this.dataset[key.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
  }
  getAttribute(key) { return this.attributes.get(key) ?? null; }
  addEventListener(key, handler) { this.handlers.set(key, handler); }
  append(child) { child.parentElement = this; this.children.push(child); }
  focus() { document.activeElement = this; }
  select() { this.selected = true; }
  scrollIntoView() {}
  matches(selector) {
    const attr = selector.match(/^\[([^=\]]+)(?:="([^"]*)")?\]$/);
    if (attr) return this.attributes.has(attr[1]) && (attr[2] === undefined || this.getAttribute(attr[1]) === attr[2]);
    return selector.toUpperCase() === this.tagName;
  }
  closest(selector) {
    if (selector.split(',').some(item => this.matches(item.trim()))) return this;
    return this.parentElement?.closest(selector) || null;
  }
  querySelectorAll(selector) { return this.children.filter(child => child.matches(selector)); }
  querySelector(selector) {
    if (selector === 'svg' && this.innerHTML.includes('<svg')) return new SVGElement(this.innerHTML);
    return this.querySelectorAll(selector)[0] || null;
  }
}

class SVGElement extends Element {
  constructor(markup) { super(); this.markup = markup; }
  querySelector(selector) {
    if (selector === '.packets' && this.markup.includes('class="packets"')) return new Element();
    if (selector.startsWith('#wire-') && this.markup.includes(`id="${selector.slice(1)}"`)) {
      return {getTotalLength: () => 100, getPointAtLength: distance => ({x: distance, y: 100})};
    }
    return null;
  }
}

test('the exact static export boots with no optional API link and renders all five lessons', async () => {
  const output = mkdtempSync(join(tmpdir(), 'context-static-contract-'));
  try {
    const root = fileURLToPath(new URL('..', import.meta.url));
    execFileSync(process.env.PYTHON || 'python3', [join(root, 'tools/build_site.py'), '--output', output]);
    const html = readFileSync(join(output, 'index.html'), 'utf8');
    const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
    assert.equal(ids.includes('api-link'), false);
    const elements = new Map(ids.map(id => [id, new Element()]));
    const configuration = html.split('id="lab-config" type="application/json">')[1].split('</script>')[0];
    elements.get('lab-config').textContent = configuration;
    globalThis.document = {
      body: new Element('BODY'), activeElement: null, hidden: false,
      getElementById: id => elements.get(id) || null,
      querySelectorAll: () => [], addEventListener() {}, createElementNS: () => new Element(),
    };
    document.activeElement = document.body;
    const windowHandlers = new Map();
    globalThis.location = new URL('https://example.test/fhircast-reliability-lab/#v=1&case=switch&action=a4');
    const entries = [location.href]; let entry = 0;
    const history = {
      replaceState(state, title, url) { location = new URL(url, location.href); entries[entry] = location.href; },
      pushState(state, title, url) { location = new URL(url, location.href); entries.splice(++entry); entries.push(location.href); },
      back() { if (entry > 0) { location = new URL(entries[--entry]); windowHandlers.get('popstate')(); } },
      forward() { if (entry + 1 < entries.length) { location = new URL(entries[++entry]); windowHandlers.get('popstate')(); } },
    };
    globalThis.window = {matchMedia: () => ({matches: true}), addEventListener: (name, handler) => windowHandlers.set(name, handler), setTimeout, clearTimeout, history};
    let copied;
    Object.defineProperty(globalThis, 'navigator', {configurable:true, value:{clipboard:{writeText:async value => {copied=value;}}}});
    globalThis.requestAnimationFrame = () => { throw Error('Reduced motion must not schedule animation frames'); };
    globalThis.cancelAnimationFrame = () => {};
    const requests = [];
    globalThis.fetch = async url => {
      requests.push(url);
      assert.match(url, /^\.\/assets\//, 'static startup cannot depend on backend routes');
      const value = JSON.parse(readFileSync(join(output, url), 'utf8'));
      return {ok: true, json: async () => value};
    };
    await import(new URL('../src/sync_lab/static/app.js?static-startup-contract', import.meta.url));
    await new Promise(resolve => setTimeout(resolve, 20));
    assert.equal(elements.get('error').textContent, '');
    assert.equal(document.body.classList.contains('is-loading'), false);
    assert.match(elements.get('screens').innerHTML, /Unsafe control/);
    assert.match(elements.get('scenario-tabs').innerHTML, /Out-of-order edits/);
    assert.match(elements.get('scenario-tabs').innerHTML, /Close &amp; reopen/);
    assert.match(elements.get('evidence-overview').innerHTML, /587/);
    assert.equal(requests.length, 3);
    assert.equal(elements.get('player-position').textContent, '04 / 06');
    assert.equal(elements.get('play-label').textContent, 'Play', 'restored moments must never autoplay');
    const activate = (container, attribute, value, listener = container) => {
      const parent = elements.get(container);
      const button = parent.querySelectorAll(`[${attribute}]`).find(node => node.getAttribute(attribute) === String(value));
      assert.ok(button, `Expected real rendered control ${attribute}=${value}`);
      button.focus(); elements.get(listener).handlers.get('click')({target: button});
      assert.equal(document.activeElement.getAttribute(attribute), String(value), 'rerender must preserve focus on the corresponding new control');
      assert.notEqual(document.activeElement, document.body);
    };
    activate('step-timeline', 'data-step', 2);
    activate('lesson-question', 'data-answer', 1);
    assert.match(elements.get('lesson-feedback').textContent, /Exactly/);
    activate('step-timeline', 'data-step', 1);
    activate('callback-queue', 'data-inspect-job', 'evt-a2');
    activate('component-tabs', 'data-component', 'hub');
    activate('scenario-tabs', 'data-scenario', 'reconnect');
    activate('outcome-legend', 'data-outcome', 'timed_out', 'evidence');
    assert.match(elements.get('outcome-explanation').innerHTML, /Timeout fraction/);
    assert.equal(entries.length, 2, 'deliberate case change pushes history, scrubbing replaces');
    history.back();
    assert.equal(elements.get('player-position').textContent, '02 / 06');
    assert.equal(elements.get('play-label').textContent, 'Play');
    history.forward();
    assert.equal(elements.get('player-position').textContent, '01 / 07');
    assert.equal(entries.length, 2, 'history restore must not create another entry');
    await elements.get('copy-moment').handlers.get('click')();
    assert.equal(copied, 'https://example.test/fhircast-reliability-lab/#v=1&case=reconnect&action=r1');
    location.hash = '#v=9&case=switch&action=a4'; windowHandlers.get('hashchange')();
    assert.match(elements.get('error').textContent, /version is not available/);
    assert.equal(elements.get('player-position').textContent, '01 / 06');
    assert.equal(elements.get('play-label').textContent, 'Play');
    activate('scenario-tabs','data-scenario','provenance');
    activate('source-race','data-source-action','p6');
    assert.match(elements.get('source-race').innerHTML,/WRONG SOURCE FRAME/);
    assert.match(elements.get('source-race').innerHTML,/S2 \/ FRAME 42/);
    assert.match(elements.get('architecture').innerHTML,/Report D to local fixture to image controller/);
    assert.match(elements.get('architecture').innerHTML,/>SELECT<|>LOOKUP<|>COMMIT</);
    assert.doesNotMatch(elements.get('architecture').innerHTML,/>HTTP<|>WS<|>STATE</);
    await elements.get('copy-moment').handlers.get('click')();
    assert.equal(elements.get('moment-result').hidden,false);
    activate('source-race','data-source-action','p7');
    assert.equal(elements.get('moment-result').hidden,true,'a copied URL must not remain stale after changing moment');
    assert.doesNotMatch(elements.get('source-race').innerHTML,/WRONG SOURCE FRAME/);
  } finally { rmSync(output, {recursive: true, force: true}); }
});
