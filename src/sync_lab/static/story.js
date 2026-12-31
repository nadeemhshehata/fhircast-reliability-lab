/** Human explanation of the actual ordered traces. No simulated application state. */
export const COMPONENTS = {
  viewer: {title: 'Viewer / driver', short: 'Requests the next context', body: 'The viewer chooses a report and submits changes. A successful request proves the hub accepted it. It does not prove what the reporting screen displayed.'},
  hub: {title: 'Authoritative hub', short: 'Owns saved content', body: 'The hub validates the whole request, commits it atomically and broadcasts a versioned notification. Saved content and delayed screen work are separate.'},
  reporter: {title: 'Reporting application', short: 'Owns the visible screen', body: 'The application receives notifications and runs display callbacks. A callback carries the identity and lifetime of the view that created it. Those checks must happen immediately before writing.'},
  observer: {title: 'Independent observer', short: 'Checks every attempted write', body: 'The observer compares the write’s origin with the displayed identity. It also requires the callback to actually run: silently dropping the attempt cannot count as successful prevention.'},
};
const step = (title, body, flow, focus, extra = {}) => ({title, body, flow, focus, ...extra});
export const STORIES = {
  switch: {
    title: 'A late callback crosses reports', label: 'Report switch', number: '01', duration: '6 steps',
    promise: 'Catch the wrong frame, even when both final screens agree.',
    takeaway: 'Saving was correct. Display ownership was wrong. The guard checks ownership again at the exact moment the callback writes.',
    steps: [
      step('Two reports. One synthetic patient.', 'A covers study S1. B covers study S2. Both belong to P1, so patient identity alone cannot tell these contexts apart.', 'request', 'viewer'),
      step('Saved does not mean displayed.', 'The hub has stored M1 at 7 mm in A. Its display callback is held in the queue. The screen is still empty.', 'save', 'hub'),
      step('The screen moves on. The work does not.', 'B is now confirmed. The queued callback still carries A / S1 and generation 1. Compare the ownership badges before releasing it.', 'switch', 'reporter', {question: {prompt: 'Would checking only the patient prevent the error?', options: ['Yes — both reports belong to P1.', 'No — the report and study must match too.'], correct: 1, explanation: 'P1 is the same on both sides. A/S1 and B/S2 are different display owners.'}}),
      step('The callback really runs in both modes.', 'The unsafe control writes A’s value under B. The guarded application rejects that write because its identity and view lifetime no longer match. Nothing was lost from A’s saved content.', 'callback', 'observer', {fault: true}),
      step('Close means no current report.', 'Closing B clears the screen. It does not silently reactivate suspended A. A’s saved measurement remains separate.', 'close', 'reporter'),
      step('The same final frame can hide an earlier fault.', 'Explicitly reopening A restores M1 once. Both screens now agree — but only one avoided the wrong write at step 4. Scrub backward to see what a final screenshot would miss.', 'restore', 'hub', {question: {prompt: 'What evidence would miss this failure?', options: ['Checking only the final A screen.', 'Inspecting every attempted display write.'], correct: 0, explanation: 'Both final screens are correct. The independent observer must inspect the intermediate write.'}}),
    ],
  },
  reconnect: {
    title: 'Old work survives a new connection', label: 'Reconnect', number: '02', duration: '7 steps',
    promise: 'A connection boundary is also an ownership boundary.',
    takeaway: 'Recovery must invalidate old work, establish current context, then allow fresh valid changes. A stale header stays visibly read-only until reconciliation.',
    steps: [
      step('Begin in A on session 0.', 'The current report is A / S1. The reporting application and viewer agree.', 'request', 'viewer'),
      step('Queue work with its original session.', 'M1 is saved to A. The pending callback records session 0, generation 1 and revision 1.', 'save', 'hub'),
      step('Disconnect without pretending the screen is current.', 'The last confirmed A header remains visible but stale. Editing is disabled, and the connection session advances to 1.', 'disconnect', 'reporter'),
      step('The viewer continues while the reporter is away.', 'The hub’s current report becomes B. The disconnected reporting application still shows a stale A header. That disagreement is visible, rather than silently hidden.', 'switch', 'viewer'),
      step('Install a verified current snapshot.', 'Recovery reconciles B before editing resumes. The local view lifetime changes; the old A callback still belongs to session 0.', 'recovery', 'hub'),
      step('Release the old session’s callback.', 'The unsafe control puts M1 from A into B. The guard rejects work from the previous session, even though that work was valid when it started.', 'callback', 'observer', {fault: true}),
      step('Fresh work is still allowed.', 'A new B measurement M2 at 5 mm is accepted and displayed. Blocking obsolete work did not prevent the next valid change. The unsafe panel still exposes its earlier wrong-origin row.', 'save', 'reporter'),
    ],
  },
  revisions: {
    title: 'Equal values can have different histories', label: 'Out-of-order edits', number: '03', duration: '7 steps',
    promise: 'Watch 7 → 9 → 7 complete in the wrong order.',
    takeaway: 'Values can repeat. Freshness comes from a per-measurement revision, not from comparing numbers or checking the report alone.',
    steps: [
      step('Keep the same report open.', 'This time the context and connection never change. The race is between revisions of the same measurement.', 'request', 'viewer'),
      step('Accept 7 mm as revision 1.', 'The hub saves 7 mm. Its callback waits. Revision 1 is current for now.', 'save', 'hub'),
      step('Accept 9 mm as revision 2.', 'A newer accepted edit supersedes revision 1 before either callback completes.', 'save', 'hub'),
      step('Return to 7 mm — now revision 3.', 'The value is 7 again, but its history is different. Three distinct callbacks are queued.', 'save', 'hub', {question: {prompt: 'Does the first 7 mm callback become current again?', options: ['Yes — its number matches the latest value.', 'No — revision 1 is still obsolete.'], correct: 1, explanation: 'Equal values do not erase intervening edits. Revision 3 is current; revision 1 remains stale.'}}),
      step('Finish revision 3 first.', 'Both modes correctly display the latest accepted 7 mm value.', 'callback', 'reporter'),
      step('An old value looks harmless.', 'The unsafe control applies obsolete revision 1. The number still reads 7, masking the stale effect. The guard rejects it using the revision counter.', 'callback', 'observer', {fault: true}),
      step('Now the stale edit becomes visible.', 'Revision 2 finishes last. The unsafe screen rolls back to 9 mm while authoritative content is 7. The guarded screen keeps revision 3.', 'callback', 'observer'),
    ],
  },
  lifetime: {
    title: 'Same report. A different view lifetime.', label: 'Close & reopen', number: '04', duration: '6 steps',
    promise: 'A report ID can repeat while its old callbacks become invalid.',
    takeaway: 'The report ID alone is insufficient. A new view lifetime must invalidate work from the old view, even when patient, report and study all match.',
    steps: [
      step('Open the first lifetime of A.', 'A / S1 is current in generation 1. A generation identifies one local view lifetime, not a protocol version.', 'request', 'viewer'),
      step('Hold work from generation 1.', 'The callback carries a 7 mm value and the original generation. It can outlive the view that created it.', 'save', 'hub'),
      step('Close A completely.', 'The hub disposes of A’s session content and the reporting view clears. No report is active.', 'close', 'reporter'),
      step('A new A is not the original A view.', 'The report and study match the old identity, but this is generation 3. The new view starts empty.', 'restore', 'hub', {question: {prompt: 'Is checking report A enough now?', options: ['Yes — A is open again.', 'No — the view lifetime changed.'], correct: 1, explanation: 'Identity matches, but a callback from the closed generation must not mutate the new one.'}}),
      step('Display a fresh 9 mm measurement.', 'A valid change in the new lifetime saves and displays 9 mm. It supersedes the old measurement revision too.', 'save', 'reporter'),
      step('Old work reaches the new A view.', 'The unsafe control overwrites 9 with the old 7 mm callback. The guarded application rejects its obsolete generation and revision.', 'callback', 'observer', {fault: true}),
    ],
  },
};
export const OUTCOMES = {
  completed: {label: 'Completed', color: '#147d77', explanation: 'A correct identity and measurement receipt returned before the deadline and before authoritative supersession.'},
  superseded: {label: 'Superseded', color: '#708aab', explanation: 'A newer accepted action replaced the pending intent before a verified ready result returned.'},
  timed_out: {label: 'Timed out', color: '#bf6533', explanation: 'The two-second deadline passed without a correct ready receipt or an earlier supersession.'},
  rejected: {label: 'Rejected', color: '#bd5360', explanation: 'The hub rejected the request or independent display verification refused the result.'},
  skipped: {label: 'Skipped', color: '#a7a59b', explanation: 'The scheduled request lacked its declared precondition. It stayed in the denominator.'},
  overflow: {label: 'Overflow', color: '#705783', explanation: 'The outstanding-request limit was reached. Work was recorded as overflow rather than silently dropped.'},
};


export const SOURCE_COMPONENTS = {
  viewer: {title:'Report D / selection', body:'Two accepted Observations share the value7mm. Selecting one names an Observation and a source study, not just a number.'},
  hub: {title:'Local source fixture', body:'The synthetic map resolves a tuple of topic, report, study, Observation ID and revision to one frame and coordinate. Missing or ambiguous bindings fail closed.'},
  reporter: {title:'Image selection controller', body:'The last selection epoch wins. A delayed lookup must still match the connection, view lifetime, selected Observation, revision and exact resource when it completes.'},
  observer: {title:'Independent source check', body:'The fixture independently expects M2/S2/frame42 after M2 resolves and after M1 arrives late. Clearing must remove both the selection and highlight.'},
};
STORIES.provenance = {
  title:'Two rulers. Same value. Wrong frame.', label:'Source image race', number:'05', duration:'7 steps',
  promise:'Equal measurements do not identify an image.',
  takeaway:'The source is an identity tuple, not a number. The local controller checks the current selection epoch and source ownership at completion. These are synthetic frames, not clinical images or a vendor integration.',
  steps:[
    step('One report legitimately covers two studies.', 'Report D owns both S1 and S2. This is the positive multi-study case: an S2 Observation is valid here, even though it is invalid under report A.', 'request','viewer'),
    step('Both measurements really are 7 mm.', 'M1 comes from S1/frame17. M2 comes from S2/frame42. The hub accepts and saves both; the distinct source references remain attached to the Observations.', 'save','hub'),
    step('Select M1, but hold its image response.', 'The real local Python selection controller queues M1 with selection epoch1. No frame is highlighted until the lookup completes.', 'save','reporter'),
    step('Select M2 before the first lookup finishes.', 'Selection epoch2 replaces epoch1. The old M1 request still exists, but it is no longer the current intent.', 'switch','viewer',{question:{prompt:'Both values are7mm. Can that make M1 a valid result for M2?',options:['Yes — either image explains the same value.','No — study, frame and selection identity differ.'],correct:1,explanation:'The number does not identify the source. The current request names M2/S2/frame42.'}}),
    step('M2 resolves to the correct source.', 'Both panes show the synthetic S2/frame42 and highlight M2. This positive control proves that the guard allows valid navigation.', 'callback','reporter'),
    step('Now release the delayed M1 response.', 'The unsafe pane jumps back to S1/frame17, despite M2 remaining selected. The guarded pane stays on S2/frame42 because the old selection epoch is obsolete.', 'callback','observer',{fault:true}),
    step('Clear means clear the frame and highlight.', 'Both panes remove the selected reference and its source highlight. A delayed job cannot re-establish a cleared selection in the guarded controller.', 'close','reporter'),
  ],
};
