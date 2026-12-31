# Release notes

## Original timed baseline (local study)

This release reproduces a transient report-switch error through an HTTP/WebSocket hub and two loopback subscribers. The unsafe control writes A's M1 into B once; the guarded implementation blocks the real callback and restores A's saved value on explicit reopen. A final-frame-only check would miss the fault.

Setup and commands are in the project README. Validation includes 29 application tests, seven preserved replay tests and four preserved fixture checks. The browser panel explains the paired trace and accepts validated local exports. The load runner records absolute arrivals, exclusions, real observer returns and paired common-action comparisons; reviewed measurements are in `docs/evidence/`.

The reviewed lower-density study ran 36 trials across 1/10/50 sessions and two seeds. Guarded callbacks produced zero wrong writes or duplicate effects over 587 attempts; the control produced 365 wrong writes over 594 attempts. All 244 recoveries reached ready, while 303 request timeouts and all other exclusions remain in the evidence. An earlier dense 54-trial experiment is retained as invalid for its missed-fault comparisons. Paired latency spread changes sign; no stable speedup or production capacity is claimed.

This is an independent synthetic educational application. At the time of this baseline study, no remote repository or release had been published. Its loopback-only, unauthenticated subset is unsuitable for clinical deployment. The short local load study is not a steady-state capacity estimate. Browser paint, real hospital systems and vendor compatibility were not measured.

## Interactive teaching edition

The primary demo is [the hosted interactive lab](https://nadeemhshehata.github.io/fhircast-reliability-lab/). It provides four controlled lessons, selectable SVG architecture, saved-content ownership, inspectable callback guards, guided predictions, keyboard/scrubber playback and denominator-aware evidence charts. The independent static export builds from tracked files using Python's standard library. Local API mode remains available.

That teaching edition was validated with 37 pytest cases and 12 Node model/static-startup contracts, with tests for malformed imports, strict missing elements and focus retention across dynamic controls. Original timed evidence remains unchanged and its exact source archive is available. Earlier MP4/PNG demonstrations are archival views of the previous interface.


## Snapshot trust, independent proof and source-image edition

The current edition has **100 passing pytest cases and 18 Node contracts**. Shared validation now covers all snapshot entrances and prevents a malformed candidate from partially installing a different report. The independent switch judge enforces full provenance, exact ordered checkpoints and real callback progress. Reproduced corruptions and their revised results are documented in [the correctness review](CORRECTNESS_REVIEW.md).

A fifth lesson executes the local Python source-image controller: two 7 mm resources in Report D resolve to different studies and fictional frames. Selection freshness is checked at commit, including view/session, exact resource edition and selection epoch. This is a synthetic local policy, not a FHIRcast-select implementation or DICOM viewer. The independent source judge requires actual applied effects to match visible frames.

Stable case/action links restore paused moments, support Back/Forward and show a copyable fallback URL. The gallery receives deterministic real-engine switch and stay branch artifacts with hand-authored expected checkpoints. Original timed source archives and measurements are unchanged; no timings were rerun for this correctness edition.
