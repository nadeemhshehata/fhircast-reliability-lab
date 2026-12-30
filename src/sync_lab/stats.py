"""Nearest-rank statistics with visible denominators and terminal outcomes."""
from math import ceil
from statistics import median

def percentile_ms(samples_ns, p):
    values = sorted(samples_ns)
    return values[ceil(p * len(values)) - 1] / 1_000_000 if values else None

def summarize(outcomes):
    counts = {x: 0 for x in ("completed", "superseded", "timed_out", "rejected", "skipped", "overflow")}
    samples = []
    for row in outcomes:
        counts[row["outcome"]] += 1
        if row["outcome"] == "completed":
            samples.append(row["latency_ns"])
    denominator = counts["completed"] + counts["timed_out"]
    return {"counts": counts, "sample_size": len(samples), "p50_ms": percentile_ms(samples, .5), "p95_ms": percentile_ms(samples, .95), "p99_ms": percentile_ms(samples, .99), "sparse_tail": len(samples) < 100, "timeout_fraction": counts["timed_out"] / denominator if denominator else None}

def paired(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["seed"], row["sessions"], row["scenario"]), {})[row["mode"]] = row
    all_sample = {}
    common = {metric: [] for metric in ("p50_ms", "p95_ms", "p99_ms")}
    common_counts = []
    for pair in groups.values():
        if set(pair) != {"naive", "guarded"}:
            continue
        by_mode = {mode: {(x.get("session_index"), x["sequence"]): x["latency_ns"] for x in trial.get("outcomes", []) if x["outcome"] == "completed"} for mode, trial in pair.items()}
        ids = set(by_mode["naive"]) & set(by_mode["guarded"])
        common_counts.append(len(ids))
        if ids:
            for metric, p in (("p50_ms", .5), ("p95_ms", .95), ("p99_ms", .99)):
                common[metric].append(percentile_ms([by_mode["guarded"][key] for key in ids], p) - percentile_ms([by_mode["naive"][key] for key in ids], p))
    def distribution(values):
        return {"pairs": len(values), "median_delta_ms": median(values) if values else None, "range_ms": [min(values), max(values)] if values else None}
    for metric in common:
        deltas = [pair["guarded"][metric] - pair["naive"][metric] for pair in groups.values() if set(pair) == {"naive", "guarded"} and pair["guarded"][metric] is not None and pair["naive"][metric] is not None]
        all_sample[metric] = distribution(deltas)
    return {"all_completed_samples": all_sample, "common_successful_actions": {"metric_deltas": {metric: distribution(values) for metric, values in common.items()}, "action_counts_per_pair": common_counts}, "note": "All-completion subsets can differ by mode; common-action comparison intersects session index and scheduled sequence within each matched seed/load/scenario."}
