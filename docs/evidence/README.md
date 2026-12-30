# Reviewed local evidence

All inputs are synthetic. The following are measured local results, not illustrative examples or vendor performance claims.

## Deterministic failure

The two-subscriber loopback replay records one intentional control wrong write out of one callback attempt and zero guarded wrong writes out of one attempt. Both end with A/M1=7 mm. Load [switch-replay.json](switch-replay.json) in the browser panel. The independent judge is in [switch-summary.json](switch-summary.json); provenance is in [switch-manifest.json](switch-manifest.json).

## Lower-density confirmation

The confirmed run has 36 trials: loads 1/10/50, seeds 17/23, both modes, clean/delayed/disconnect, a 1.6-second scheduling window and 0.2-second spacing, without warm-up. Other lab measurements/builds were paused. Background desktop scheduling was not controlled. All trials satisfied trace/fault-opportunity validity and all 244/244 reconnections reached a verified ready snapshot.

Guarded: **0 wrong writes and 0 duplicate effects / 587 actual callbacks**. Control: **365 wrong writes / 594 callbacks**. Actual callback counts differ; use the declared opportunities and exclusions below. These totals include clean callbacks as well as held callbacks.

All 4392 viewer requests have one terminal outcome: 2564 completed, 1305 superseded, 303 timed out, 69 rejected, 151 skipped and 0 overflow. Across both modes there were 976 scheduled held-callback opportunities, 762 actual held callbacks and 214 missed preconditions. Thus a valid experiment does **not** mean every request completed or every planned injection fired. Misses, rejects and timeouts remain part of the result.

| Sessions | Scenario | Mode | Complete / timeout / supersede / reject / skip | Wrong / actual callbacks | Held opportunities / missed | Median seed p95 ms |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | clean | naive | 12 / 0 / 0 / 0 / 0 | 0 / 4 | 0 / 0 | 13.759 |
| 1 | clean | guarded | 12 / 0 / 0 / 0 / 0 | 0 / 4 | 0 / 0 | 13.165 |
| 1 | delayed | naive | 8 / 0 / 4 / 0 / 0 | 4 / 4 | 4 / 0 | 14.749 |
| 1 | delayed | guarded | 8 / 0 / 4 / 0 / 0 | 0 / 4 | 4 / 0 | 13.124 |
| 1 | disconnect | naive | 8 / 0 / 4 / 0 / 0 | 4 / 4 | 4 / 0 | 12.269 |
| 1 | disconnect | guarded | 8 / 0 / 4 / 0 / 0 | 0 / 4 | 4 / 0 | 11.468 |
| 10 | clean | naive | 120 / 0 / 0 / 0 / 0 | 0 / 40 | 0 / 0 | 34.190 |
| 10 | clean | guarded | 120 / 0 / 0 / 0 / 0 | 0 / 40 | 0 / 0 | 35.717 |
| 10 | delayed | naive | 80 / 0 / 40 / 0 / 0 | 40 / 40 | 40 / 0 | 48.777 |
| 10 | delayed | guarded | 80 / 0 / 40 / 0 / 0 | 0 / 40 | 40 / 0 | 35.265 |
| 10 | disconnect | naive | 65 / 15 / 40 / 0 / 0 | 40 / 40 | 40 / 0 | 41.720 |
| 10 | disconnect | guarded | 67 / 13 / 40 / 0 / 0 | 0 / 40 | 40 / 0 | 66.703 |
| 50 | clean | naive | 358 / 0 / 194 / 23 / 25 | 0 / 155 | 0 / 0 | 500.896 |
| 50 | clean | guarded | 453 / 0 / 123 / 14 / 10 | 0 / 176 | 0 / 0 | 387.179 |
| 50 | delayed | naive | 348 / 0 / 243 / 0 / 9 | 184 / 191 | 200 / 9 | 377.114 |
| 50 | delayed | guarded | 295 / 3 / 259 / 14 / 29 | 0 / 160 | 200 / 40 | 504.594 |
| 50 | disconnect | naive | 265 / 135 / 151 / 11 / 38 | 93 / 116 | 200 / 84 | 525.299 |
| 50 | disconnect | guarded | 257 / 137 / 159 / 7 / 40 | 0 / 119 | 200 / 81 | 461.278 |

The next table compares **the same successfully completed scheduled action IDs** within each matched seed/load/scenario. Values are guarded minus control p95; negative values occurred, but this short study does not establish a speedup. The spread changes sign and the 50-session path is dominated by scheduling and observer overhead. Both components and driver share one Python process, crossing real HTTP/WebSocket serialization boundaries. Browser paint is excluded. Two seeds and sparse tails cannot establish a stable overhead or capacity estimate.

| Sessions | Scenario | Common actions per seed | Median paired p95 delta ms | Range ms |
| --- | --- | --- | --- | --- |
| 1 | clean | 6, 6 | -0.594 | -0.791 to -0.397 |
| 1 | delayed | 4, 4 | -1.625 | -3.998 to 0.748 |
| 1 | disconnect | 4, 4 | -0.802 | -1.193 to -0.410 |
| 10 | clean | 60, 60 | 1.527 | -1.420 to 4.473 |
| 10 | delayed | 40, 40 | -13.513 | -25.771 to -1.254 |
| 10 | disconnect | 32, 32 | 18.407 | 12.501 to 24.313 |
| 50 | clean | 142, 164 | -112.039 | -227.086 to 3.007 |
| 50 | delayed | 124, 141 | 114.346 | -9.898 to 238.590 |
| 50 | disconnect | 108, 101 | -45.765 | -59.672 to -31.859 |

Full per-trial counts, timing distributions, exclusions and recovery outcomes: [confirmation-summary.json](confirmation-summary.json). Exact environment/settings/source hashes: [confirmation-manifest.json](confirmation-manifest.json). Raw schedules, observations, outcomes and exact source archives remain in `runs/load-confirmation/` locally.

## The dense experiment failed validity

The earlier 0.8-second / 0.1-second-spacing matrix completed 54 trials, with 10 invalid trials at 50 sessions. It had missed fault injections, outstanding-work saturation and a harness error that treated planned closure during an acknowledgement as an unexpected receiver error. Its viewer also shared the reporting version state. Those harness issues were corrected before confirmation; a regression now proves that viewer versions continue advancing while the reporting connection is down.

The original [dense-summary.json](dense-summary.json) and [dense-manifest.json](dense-manifest.json) are preserved, including invalid status. Its exact source remains in `runs/load-matrix/source.zip`. Guarded wrong-write and duplicate counts were zero and all 366/366 recoveries reached ready, but the invalid fault-exposure trials cannot support an overall latency comparison. The confirmation changed both harness code and spacing, so the two experiments do not isolate the effect of spacing.

## Reproduce

Run from the project directory after following the README setup:

```sh
.venv/bin/python -m sync_lab benchmark --sessions 1,10,50 --seeds 17,23 --scenarios clean,delayed,disconnect --duration 1.6 --spacing 0.2 --output runs/new-confirmation
```

Use a new directory. Timing variation and missed injections can change results on another machine. Keep every failure and inspect `valid`, `measurement_valid`, `fault_observed`, reader errors, dispatch lag and all outcome counts before interpreting latency. Source archives are created before measurement so later edits cannot erase the measured implementation.
