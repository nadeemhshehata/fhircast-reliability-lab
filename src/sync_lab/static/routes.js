/** Versioned, bounded moment addresses. Parsing never starts playback. */
export function momentHash(state) {
  const params = new URLSearchParams({v: '1', case: state.case, action: state.action});
  return `#${params.toString()}`;
}
export function parseMoment(hash, cases, fallback = {case: 'switch', action: 'a1'}) {
  const raw = String(hash || '').replace(/^#/, '');
  if (!raw || !raw.includes('=')) return {isRoute: false, state: {...fallback}, notices: []};
  const defaults = () => ({...fallback});
  const notices = [];
  if (raw.length > 2048) return {isRoute: true, state: defaults(), notices: ['This moment link is too long. Restored the default switch recording.']};
  const params = new URLSearchParams(raw);
  const allowed = ['v', 'case', 'action'];
  if (allowed.some(key => params.getAll(key).length !== 1)) {
    return {isRoute: true, state: defaults(), notices: ['The moment link has missing or duplicate fields. Restored the default switch recording.']};
  }
  if (params.get('v') !== '1') return {isRoute: true, state: defaults(), notices: ['This moment version is not available. Restored the default switch recording, paused.']};
  let chosenCase = params.get('case');
  if (!Object.hasOwn(cases, chosenCase)) return {isRoute: true, state: defaults(), notices: ['This case is not available. Restored the default switch recording, paused.']};
  let action = params.get('action');
  if (!cases[chosenCase].includes(action)) {
    action = cases[chosenCase][0]; notices.push('This action is not available. Restored the first recorded action in this case, paused.');
  }
  if ([...params.keys()].some(key => !allowed.includes(key))) notices.push('Unknown moment fields were ignored.');
  return {isRoute: true, state: {case: chosenCase, action}, notices};
}
