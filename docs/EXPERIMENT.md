# Experiment record

**Question.** Can an A-origin measurement appear under B despite a correct final A view? Prediction: a callback without ownership checks produces a transient wrong write; a guard at the mutation boundary rejects it while preserving the saved measurement.

**Control and change.** The naive subscriber intentionally writes to the active view. The guarded subscriber checks full identity, view generation, connection session, per-measurement revision and duplicate-effect key. Both use the same six-action schedule, hub, fixtures, observer and JSON serialization.

**Independent expectation.** `fixtures/switch.expected.json` was supplied independently of the implementation. At a4 B must remain empty and an actual callback attempt must exist. At a6 A must contain M1=7 mm once. Tests remove the callback record and falsify the reason string to prove that the judge does not award prevention for omitted work or self-reported success.

**Protocol and local choices.** FHIRcast STU3 (3.0.0) / FHIR R4 event subset; fixed issuer/accession catalog; one active report per topic; Observation PUT only; opaque equality-only versions; HTTP 409 for stale versions; read-only on disconnect or unresolved identity; three quiet-interval snapshot attempts. The plain loopback transport and observer endpoints are local extensions. No full conformance claim.

**Reproduction.** From this project, run `.venv/bin/python -m pytest -q`, then `.venv/bin/python -m sync_lab replay --case switch --mode both --seed 17 --output runs/new-switch`. Run directories must be empty. Artifacts include environment and source provenance, exact source archive, schedule, raw events and summary. Source archives retain the implementation even before Git history exists. No nonexistent commit is cited.

**Observed deterministic result.** The core application suite had 29 passing tests at the time of the timed study. The two-subscriber loopback replay records one control wrong write out of one callback attempt and zero guarded wrong writes out of one callback attempt; both finish with A/M1=7 mm. The original seven replay and four fixture tests also pass. Counts describe this deliberately seeded case, not clinical effectiveness.

**Clock and denominator.** `perf_counter_ns` in the driver starts on actual HTTP dispatch; the ready stop follows WebSocket application, observer POST, observer GET and independent identity/measurement verification. The update acknowledgement/staging time cannot count as completed display readiness. Delayed updates become superseded when B replaces A before their blocked completion. Browser paint is unmeasured. Dispatch lag is separate. Viewer request outcomes are mutually exclusive; callback releases have their own attempted/missed counts.

**Load experiment.** The runner uses matched seeds 17,23,31,43,59, loads 1/10/50, clean/delayed/disconnect scenarios and alternating mode order. The short local experiment is explicitly separate from the manual's proposed long steady-state study. See evidence for actual duration, completed/excluded counts, fault opportunities, recovery outcomes and paired spread. Common-action comparisons intersect successful scheduled session/sequence IDs, avoiding an unqualified comparison of different completion subsets.

**Completed local experiments.** The dense 54-trial / three-seed study retained an invalid result (10 invalid trials at 50 sessions) because of missed injections and planned-close accounting; its viewer state was also coupled to reporter state. After correcting those harness issues, the separate two-seed / 36-trial confirmation used 0.2-second spacing and a 1.6-second window. All experiment-validity checks passed, with 0 guarded wrong writes or duplicates over 587 callbacks, 365 control wrong writes over 594 callbacks, and 244/244 ready recoveries. There were still 303 timed-out requests, 69 rejected requests and 151 skipped requests among 4,392 scheduled viewer requests. The denser and confirmation studies changed both code and spacing, so they do not isolate a spacing effect. Exact per-trial counts and common-action latency comparisons are in the reviewed evidence.

**Inconvenient results and limits.** A correct final frame misses the control fault. Blocking a stale write does not prove availability; failed or churning recovery stays blocked and is reported separately. Busy runs can skip measurement preconditions and miss a fault injection, which makes the relevant smoke check invalid instead of silently successful. Local short-run tails are sparse, CPU scheduling and a shared process influence timings, and there is no authorization, discovery, persistence, vendor interoperability or browser-visible latency claim.

**Known starter differences at the timed baseline.** Full importable package, validated transaction path, authoritative lock-protected hub, WebSocket subscriptions, two actual socket clients, serialized observer return, connection generation, bounded reconciliation, independent raw trace judging, open-loop scheduling, exact source bundles, browser replay and 29 application regression tests. Original starters remain unchanged.

## Educational interface upgrade

The initial teaching edition had 37 pytest cases and 12 separately runnable Node UI contracts. New tracked teaching traces cover disconnect/session boundaries, reversed revisions and close/reopen lifetimes using the existing core classes. Their visual timing is illustrative; no new performance claim is made. The original measured source archive is now included as `docs/evidence/measured-source.zip`, with its digest checked against the original manifest. SVG animation, curriculum, static export and accessibility changes do not replace or rerun the headless observer's judgment.

The interface now compares selected work with the visible frame and labels its actual recorded completion separately, so inspecting a finished callback later cannot masquerade as its historical decision point. Invalid imports leave the last good trace intact; strict export startup/focus contracts protect the hosted path.


## Subsequent correctness review

The current **100 pytest / 18 Node** validation concerns correctness and presentation, not new latency measurements. A supplied diagnostic reproduced trust gaps in recovery/open snapshots and insufficient independent checkpoint/provenance checks. The fixes and adversarial controls are in [CORRECTNESS_REVIEW.md](CORRECTNESS_REVIEW.md). The timed baseline remains exactly recoverable from `evidence/measured-source.zip`; current code is deliberately not represented as the code timed by those older runs.

The deterministic switch/stay export uses actual Hub and Subscriber transitions and independent authored expectations. The new Report D source race uses actual local selection requests/completions and a separate fixed-fixture oracle. M1 and M2 have equal values but different source-study/frame provenance. A successful M2 completion must precede visible M2 progress; changing that completion to blocked invalidates the evidence. Source animation and logical steps carry no time units or transport claim.
