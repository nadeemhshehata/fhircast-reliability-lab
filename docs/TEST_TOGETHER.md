# A joint test session

Open [the hosted interactive lab](https://nadeemhshehata.github.io/fhircast-reliability-lab/) or start the local engine using the README. The source strip should say saved trace on the hosted site and local generated trace for the local switch case.

| Action | Expected observation |
| --- | --- |
| Start Report switch | A / P1 / S1 appears in both applications. |
| Save & hold | M1 is saved in A while display work remains queued. |
| Open B | The header changes to B / S2. The job still belongs to A / S1. |
| Answer the prediction | Patient equality alone is insufficient; feedback explains why. |
| Jump to fault | Unsafe B displays A's 7 mm; guarded B stays empty. Both actual callback attempts remain recorded. |
| Inspect the guard | Identity and view generation mismatch; session and measurement revision still match. |
| Close, then restore A | Empty context appears first; explicit reopen restores one saved M1. Both final frames agree. |
| Inspect a finished job later | The helper distinguishes current-frame comparisons from its earlier recorded completion. |
| Select Reconnect | The stale A header is visibly blocked while the viewer advances to B. Recovery installs B; old-session work is blocked; fresh M2 works. |
| Select Out-of-order edits | Revision 1 and revision 3 both contain 7, but only revision 3 is current. The unsafe final screen rolls back to 9. |
| Select Close & reopen | Report identity matches again; the generation changes. The guarded screen preserves the fresh 9. |
| Scrub, step, play and change speed | Both modes remain aligned on the same action ID. Guided playback pauses for an unanswered prediction. |
| Export then import | The selected trace returns with its fields preserved. |
| Import malformed JSON | An error appears; the last valid replay stays usable. |
| Tab and Enter through controls | Focus remains on the selected timeline/quiz/scenario/job/component/outcome control after it rerenders. |
| Open keyboard shortcuts | Arrow keys, Home/End, Space and guided/explore keys are documented. Motion reduction remains available; system reduced-motion preference is honored. |
| Select 50-session evidence | Timeouts, rejects, skips and missed fault opportunities remain visible alongside callback counts. |
| Inspect the invalid dense study | It is explicitly preserved as invalid for its missed-fault comparisons. |

Run `.venv/bin/python -m pytest -q` and `node --test tests/ui-model.test.mjs tests/ui-static-startup.test.mjs`. Inspect a rollback test, interrupted recovery test, the missing-callback oracle test and the strict exported-DOM startup/focus test. A green control test means the deliberate error was detected.

For actual sockets run `.venv/bin/python -m sync_lab replay --case switch --mode both --seed 17 --output runs/joint-test`. Use a new directory each time. Import `replay.json`, inspect `summary.json`, and verify `INCOMPLETE` is absent. The command starts an ephemeral loopback hub, connects two socket subscribers and returns state through the independent observer channel.

To check hosting independently, run `python3 tools/build_site.py --output dist` followed by `python3 -m http.server 8080 --directory dist`. This path serves only static files and should make no request to a backend API.
