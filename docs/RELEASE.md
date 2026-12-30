# Release notes

## Original timed baseline (local study)

This release reproduces a transient report-switch error through an HTTP/WebSocket hub and two loopback subscribers. The unsafe control writes A's M1 into B once; the guarded implementation blocks the real callback and restores A's saved value on explicit reopen. A final-frame-only check would miss the fault.

Setup and commands are in the project README. Validation includes 29 application tests, seven preserved replay tests and four preserved fixture checks. The browser panel explains the paired trace and accepts validated local exports. The load runner records absolute arrivals, exclusions, real observer returns and paired common-action comparisons; reviewed measurements are in `docs/evidence/`.

The reviewed lower-density study ran 36 trials across 1/10/50 sessions and two seeds. Guarded callbacks produced zero wrong writes or duplicate effects over 587 attempts; the control produced 365 wrong writes over 594 attempts. All 244 recoveries reached ready, while 303 request timeouts and all other exclusions remain in the evidence. An earlier dense 54-trial experiment is retained as invalid for its missed-fault comparisons. Paired latency spread changes sign; no stable speedup or production capacity is claimed.

This is an independent synthetic educational application. At the time of this baseline study, no remote repository or release had been published. Its loopback-only, unauthenticated subset is unsuitable for clinical deployment. The short local load study is not a steady-state capacity estimate. Browser paint, real hospital systems and vendor compatibility were not measured.

## Interactive teaching edition

The primary demo is [the hosted interactive lab](https://nadeemhshehata.github.io/fhircast-reliability-lab/). It provides four controlled lessons, selectable SVG architecture, saved-content ownership, inspectable callback guards, guided predictions, keyboard/scrubber playback and denominator-aware evidence charts. The independent static export builds from tracked files using Python's standard library. Local API mode remains available.

Validation now includes 37 pytest cases and 12 Node model/static-startup contracts, with tests for malformed imports, strict missing elements and focus retention across dynamic controls. Original timed evidence remains unchanged and its exact source archive is available. Earlier MP4/PNG demonstrations are archival views of the previous interface.
