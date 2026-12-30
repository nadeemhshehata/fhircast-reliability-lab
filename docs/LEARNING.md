# Reading the project together

Start with the six-frame browser replay. Pause on a4. A correct final frame says nothing about whether every earlier frame was correct: that is the central reason this project has an event trace and an independent judge.

1. **Context versus content.** Open `fixtures/catalog.json` and `src/sync_lab/fixtures.py`. Context is the selected topic/report/patient/study identity. Content is the saved Observation M1. A and B deliberately share a patient. D contains two studies, so replacing a context list with a dictionary would discard information.
2. **One source of truth.** Read `Hub.process` in `src/sync_lab/hub.py`. Follow the lock, complete transaction validation, candidate copy, version assignment and notification enqueue. A successful request records a decision; retrying that exact event returns the decision without another mutation. Two different writers using the same version cannot both win.
3. **A callback outlives its view.** Read `Callback`, `Subscriber.receive` and `Subscriber.finish`. Acceptance increments a revision and starts work; completion checks ownership again. The view can change between these moments. Report identity alone cannot protect a closed and reopened A; its view generation must change. Connection session and per-measurement revision solve different stale-work problems.
4. **A separate observer.** Read `driver.py`, then `oracle.py`, then the expected fixture. The driver barriers on B before releasing A's callback. The oracle checks origin, displayed identity and every checkpoint; it never decides safety from the client's explanation. Removing the callback record makes the run incomplete.
5. **Recovery is also a race.** Read `begin_recovery`, `install_snapshot` and `reconcile`. A GET response can already be obsolete when it arrives. The recovery generation rejects work from an older connection; the notification epoch rejects a snapshot overtaken by new events. With too much churn, the client stays blocked instead of asserting that it is synchronized.
6. **Measure the whole declared path.** Read `benchmark.py` and `stats.py`. Planned arrivals do not wait for the previous action. Hub acknowledgement is different from display readiness. A display receipt crosses the HTTP observer channel; an authoritative version check excludes stale returns. Only verified completions enter percentiles, while every timeout, rejection, skipped precondition, supersession and overflow remains visible.

Useful experiments after the passing suite: alter the callback guard so it checks only the patient; remove generation equality; compare values instead of revisions; remove the version check; omit a callback from a saved trace. Make one change at a time in a disposable copy and identify the test that detects it. The intentionally unsafe control is already available, so the main implementation need not be damaged to demonstrate the failure.

The project models software state ownership. It does not interpret images, make a clinical decision, connect to an EHR or establish a clinical benefit.

## Use the educational interface

Start with the hosted Report switch lesson in Guided story mode. Predict the answer before releasing the callback. Use the saved-content panel to distinguish the hub's measurement owner from the screen header. Click each architecture component to see its responsibility, and select a queued job to compare its own counters with the visible frame. The recorded completion badge refers to the actual attempt; the comparison cards describe the currently selected frame.

Then explore Reconnect, Out-of-order edits and Close & reopen. These extra schedules come from `src/sync_lab/stories.py` and run the existing Hub/Subscriber classes. `static/trace-model.js` validates imports and projects the recordings into frames; `story.js` supplies the explanations; `flow.js` draws illustrative packet movement; `app.js` connects the controls. The presentation does not decide benchmark correctness.

For hosting, `tools/build_site.py` copies tracked data and assets into an independent static artifact. It does not need the ignored `runs/` directory. `tools/build_story_data.py` is the optional developer refresh command for educational assets after an intentional core change. The original performance source remains downloadable and its archive digest is tested.
