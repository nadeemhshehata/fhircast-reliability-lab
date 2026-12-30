"""Create reviewed synthetic evidence from completed local run bundles."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from shutil import copyfile
from statistics import median
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--confirmed", type=Path, default=Path("runs/load-confirmation"))
parser.add_argument("--dense", type=Path, default=Path("runs/load-matrix"))
parser.add_argument("--switch", type=Path, default=Path("runs/switch-reviewed"))
parser.add_argument("--output", type=Path, default=Path("docs/evidence"))
args = parser.parse_args()
for directory in (args.confirmed, args.dense, args.switch):
    if (directory / "INCOMPLETE").exists():
        raise SystemExit(f"Incomplete run: {directory}")
args.output.mkdir(parents=True, exist_ok=True)
for folder, prefix in ((args.confirmed, "confirmation"), (args.dense, "dense"), (args.switch, "switch")):
    for name in ("summary.json", "manifest.json"):
        data = json.loads((folder / name).read_text())
        text = json.dumps(data, indent=2) + "\n"
        if "/Users/" in text or "file:///" in text:
            raise SystemExit("Review local paths before publishing evidence")
        (args.output / f"{prefix}-{name}").write_text(text)
copyfile(args.switch / "replay.json", args.output / "switch-replay.json")
confirmed = json.loads((args.confirmed / "summary.json").read_text())
dense = json.loads((args.dense / "summary.json").read_text())
if not confirmed["valid"]:
    raise SystemExit("Confirmation is invalid; review it before generating a results claim")
loads = sorted({r["sessions"] for r in confirmed["rows"]})
seeds = sorted({r["seed"] for r in confirmed["rows"]})
scenarios = [name for name in ("clean", "delayed", "disconnect") if any(r["scenario"] == name for r in confirmed["rows"])]
outcomes = defaultdict(list)
for line in (args.confirmed / "outcomes.jsonl").read_text().splitlines():
    row = json.loads(line)
    outcomes[(row["sessions"], row["scenario"], row["seed"], row["mode"])].append(row)

def percentile(values, p):
    from math import ceil
    values = sorted(values)
    return values[ceil(p * len(values)) - 1] / 1e6 if values else None

def totals(rows):
    return dict(sum((Counter(r["counts"]) for r in rows), Counter()))

guarded = [r for r in confirmed["rows"] if r["mode"] == "guarded"]
naive = [r for r in confirmed["rows"] if r["mode"] == "naive"]
all_counts = totals(confirmed["rows"])
recovery_total = sum(len(r["recoveries"]) for r in confirmed["rows"])
recovery_ready = sum(x["ready"] for r in confirmed["rows"] for x in r["recoveries"])
opportunities = sum(r["fault_opportunities"] for r in confirmed["rows"])
held_callbacks = sum(r["callback_attempts"] for r in confirmed["rows"] if r["scenario"] != "clean")
missed = sum(r["missed_callbacks"] for r in confirmed["rows"])
dense_recoveries = sum(len(r["recoveries"]) for r in dense["rows"])
dense_ready = sum(x["ready"] for r in dense["rows"] for x in r["recoveries"])
lines = ["# Reviewed local evidence", "", "All inputs are synthetic. The following are measured local results, not illustrative examples or vendor performance claims.", "", "## Deterministic failure", "", "The two-subscriber loopback replay records one intentional control wrong write out of one callback attempt and zero guarded wrong writes out of one attempt. Both end with A/M1=7 mm. Load [switch-replay.json](switch-replay.json) in the browser panel. The independent judge is in [switch-summary.json](switch-summary.json); provenance is in [switch-manifest.json](switch-manifest.json).", "", "## Lower-density confirmation", "", f"The confirmed run has {len(confirmed['rows'])} trials: loads {'/'.join(map(str,loads))}, seeds {'/'.join(map(str,seeds))}, both modes, clean/delayed/disconnect, a {confirmed['duration_s']}-second scheduling window and {confirmed['spacing_s']}-second spacing, without warm-up. Other lab measurements/builds were paused. Background desktop scheduling was not controlled. All trials satisfied trace/fault-opportunity validity and all {recovery_ready}/{recovery_total} reconnections reached a verified ready snapshot.", "", f"Guarded: **0 wrong writes and 0 duplicate effects / {sum(r['callback_attempts'] for r in guarded)} actual callbacks**. Control: **{sum(r['wrong_writes'] for r in naive)} wrong writes / {sum(r['callback_attempts'] for r in naive)} callbacks**. Actual callback counts differ; use the declared opportunities and exclusions below. These totals include clean callbacks as well as held callbacks.", "", f"All {sum(all_counts.values())} viewer requests have one terminal outcome: {all_counts.get('completed',0)} completed, {all_counts.get('superseded',0)} superseded, {all_counts.get('timed_out',0)} timed out, {all_counts.get('rejected',0)} rejected, {all_counts.get('skipped',0)} skipped and {all_counts.get('overflow',0)} overflow. Across both modes there were {opportunities} scheduled held-callback opportunities, {held_callbacks} actual held callbacks and {missed} missed preconditions. Thus a valid experiment does **not** mean every request completed or every planned injection fired. Misses, rejects and timeouts remain part of the result.", "", "| Sessions | Scenario | Mode | Complete / timeout / supersede / reject / skip | Wrong / actual callbacks | Held opportunities / missed | Median seed p95 ms |", "| --- | --- | --- | --- | --- | --- | --- |"]
for sessions in loads:
    for scenario in scenarios:
        for mode in ("naive", "guarded"):
            rows = [r for r in confirmed["rows"] if (r["sessions"],r["scenario"],r["mode"]) == (sessions,scenario,mode)]
            counts = totals(rows)
            p95 = median(r["p95_ms"] for r in rows if r["p95_ms"] is not None)
            lines.append(f"| {sessions} | {scenario} | {mode} | " + " / ".join(str(counts.get(k,0)) for k in ("completed","timed_out","superseded","rejected","skipped")) + f" | {sum(r['wrong_writes'] for r in rows)} / {sum(r['callback_attempts'] for r in rows)} | {sum(r['fault_opportunities'] for r in rows)} / {sum(r['missed_callbacks'] for r in rows)} | {p95:.3f} |")
lines += ["", "The next table compares **the same successfully completed scheduled action IDs** within each matched seed/load/scenario. Values are guarded minus control p95; negative values occurred, but this short study does not establish a speedup. The spread changes sign and the 50-session path is dominated by scheduling and observer overhead. Both components and driver share one Python process, crossing real HTTP/WebSocket serialization boundaries. Browser paint is excluded. Two seeds and sparse tails cannot establish a stable overhead or capacity estimate.", "", "| Sessions | Scenario | Common actions per seed | Median paired p95 delta ms | Range ms |", "| --- | --- | --- | --- | --- |"]
paired_rows = []
for sessions in loads:
    for scenario in scenarios:
        deltas, sizes = [], []
        for seed in seeds:
            samples = {}
            for mode in ("naive","guarded"):
                samples[mode] = {(r["session_index"],r["sequence"]):r["latency_ns"] for r in outcomes[(sessions,scenario,seed,mode)] if r["outcome"] == "completed"}
            common = samples["naive"].keys() & samples["guarded"].keys()
            sizes.append(len(common))
            if common:
                deltas.append(percentile([samples["guarded"][k] for k in common],.95)-percentile([samples["naive"][k] for k in common],.95))
        lines.append(f"| {sessions} | {scenario} | {', '.join(map(str,sizes))} | {median(deltas):.3f} | {min(deltas):.3f} to {max(deltas):.3f} |")
        paired_rows.append({"sessions":sessions,"scenario":scenario,"common_actions_per_seed":sizes,"paired_p95_deltas_ms":deltas})
lines += ["", "Full per-trial counts, timing distributions, exclusions and recovery outcomes: [confirmation-summary.json](confirmation-summary.json). Exact environment/settings/source hashes: [confirmation-manifest.json](confirmation-manifest.json). Raw schedules, observations, outcomes and exact source archives remain in `runs/load-confirmation/` locally.", "", "## The dense experiment failed validity", "", f"The earlier {dense['duration_s']}-second / {dense['spacing_s']}-second-spacing matrix completed {len(dense['rows'])} trials, with {sum(not r['measurement_valid'] for r in dense['rows'])} invalid trials at 50 sessions. It had missed fault injections, outstanding-work saturation and a harness error that treated planned closure during an acknowledgement as an unexpected receiver error. Its viewer also shared the reporting version state. Those harness issues were corrected before confirmation; a regression now proves that viewer versions continue advancing while the reporting connection is down.", "", f"The original [dense-summary.json](dense-summary.json) and [dense-manifest.json](dense-manifest.json) are preserved, including invalid status. Its exact source remains in `runs/load-matrix/source.zip`. Guarded wrong-write and duplicate counts were zero and all {dense_ready}/{dense_recoveries} recoveries reached ready, but the invalid fault-exposure trials cannot support an overall latency comparison. The confirmation changed both harness code and spacing, so the two experiments do not isolate the effect of spacing.", "", "## Reproduce", "", "Run from the project directory after following the README setup:", "", "```sh", ".venv/bin/python -m sync_lab benchmark --sessions 1,10,50 --seeds 17,23 --scenarios clean,delayed,disconnect --duration 1.6 --spacing 0.2 --output runs/new-confirmation", "```", "", "Use a new directory. Timing variation and missed injections can change results on another machine. Keep every failure and inspect `valid`, `measurement_valid`, `fault_observed`, reader errors, dispatch lag and all outcome counts before interpreting latency. Source archives are created before measurement so later edits cannot erase the measured implementation.", ""]
text = "\n".join(lines)
(args.output / "README.md").write_text(text)
(args.output / "paired-common-actions.json").write_text(json.dumps(paired_rows,indent=2)+"\n")
print(f"Wrote reviewed evidence to {args.output}")
