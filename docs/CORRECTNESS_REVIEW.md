# Snapshot trust and independent proof

This review used the supplied Fieldnotes diagnostic as offline reference material. It reproduced six weaknesses before changing the implementation: topic mutation, duplicate checkpoints, reversed checkpoint order and altered row origin were accepted by the old judge; a foreign-study row could enter through a recovery snapshot; and inconsistent open content could install a header without a coherent display. These were real local defects, not vendor observations.

The independent follow-up [receipt](evidence/review-v2-core-check.json) retains the original guarded trace as correct while rejecting all four trace mutations. The foreign snapshot is rejected. The inconsistent open leaves an empty view and display, `ready=false`, and a typed `snapshot_rejected` warning. The receipt is a small correctness check, not a benchmark, a complete conformance certificate or a source archive.

## One resource boundary

Open notifications, update snapshots and GET recovery now use the same validator in `protocol.py`. It checks topic, report/patient/study context, collection shape, unique Observation IDs, subject and `partOf` ownership, finite quantities and consistent convenience projections. Rows are derived from validated resources instead of trusting a second supplied map. Transaction updates retain atomic rejection.

The subscriber stages the entire candidate before committing. Rejection clears display content, disables editing and records a typed explanation; recovery tokens cannot install an older notification/session. A fresh unversioned empty hub is accepted at startup. Once a version has been confirmed, an unversioned empty candidate is rejected: the client must establish a new session explicitly rather than silently treating lost hub state as an ordinary recovery.

`tests/test_snapshot_trust.py` covers corrupted quantities/types, duplicate IDs, foreign ownership, missing/inconsistent aliases, malformed opens, recovery races and the valid D context spanning S1 and S2.

## An oracle must require work

`oracle.py` uses separately authored expectations for both switch and stay branches. It requires six unique checkpoints in order, examines intermediate display effects, verifies full topic/report/patient/study and Observation provenance, and binds the a4 callback to its a2 source action/event. A final correct frame does not erase a wrong intermediate write.

Verdicts separate **measurable** evidence, **safe** effects and successful **progress**. Omitting callbacks, repeating a checkpoint, changing provenance or blocking a valid stay callback cannot produce a passing result. Mutation tests include malformed JSON types so rejected evidence returns a verdict rather than crashing the checker.

`tools/export_case_branches.py` executes both real Python branches and emits their events, per-action states, saved rows, independent expected states and verdicts. Random version tokens are normalized after verification, making the artifact deterministic. It is used by the gallery's Case07; it is not a fabricated UI branch.

## Same value does not identify a source

The fifth lesson is an explicitly local synthetic model. Report D owns M1 in S1/frame17 and M2 in S2/frame42, both 7 mm. `FrameSelection` clears a previous highlight while lookup is pending and carries full owner/source identity, exact resource fingerprint, view generation, session and selection epoch to completion. The unsafe control intentionally omits freshness checks so delayed M1 moves the frame while M2 remains selected. The guarded controller keeps M2's frame. Clear, close, disconnect, revision and deletion invalidate pending work.

A freshly recovered snapshot does not contain local edit counters. Source resolution therefore requires one unique exact-resource binding, which supplies the mapped source edition without pretending the missing counter exists. Missing or ambiguous associations remain unresolved. This is not a DiagnosticReport-select wire handler, a real imaging integration or a clinical image interpreter.

The separate `selection_oracle.py` requires actual valid M2 completion, exact request/frame provenance, agreement between completion and visible highlight, then a clear selection. A peer-review regression changes the completion to blocked while leaving a fabricated highlight: progress fails. Further adversarial cases reject malformed completion fields, an altered resource type and boolean selection counters.

## Validation and provenance

The revised suite passed **100 pytest cases**, including real loopback HTTP/WebSocket and observer returns, and **18 Node contracts** for validated replay data, strict standalone startup, focus, source-frame rendering, stable moment URLs and browser history. The preserved starter checks remain separate. Browser review also exercised the source race and clear action at a 320-pixel viewport.

These are correctness changes after the original performance study. Historical raw summaries, manifests and `measured-source.zip` remain unchanged. No new latency, throughput, clinical effectiveness or interoperability claim follows from this review.
