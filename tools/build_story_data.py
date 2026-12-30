"""Refresh tracked educational assets. No sockets, models, accounts or timed runs."""
import asyncio
from collections import Counter
import json
from pathlib import Path
from shutil import copyfile
from sync_lab.stories import educational_scenarios

root = Path(__file__).resolve().parents[1]
target = root / "src/sync_lab/static/data"
target.mkdir(parents=True, exist_ok=True)
(target / "scenarios.json").write_text(json.dumps(asyncio.run(educational_scenarios()), indent=2) + "\n")
for name in ("switch-replay.json", "confirmation-summary.json", "confirmation-manifest.json", "dense-summary.json", "dense-manifest.json", "paired-common-actions.json"):
    copyfile(root / "docs/evidence" / name, target / name)
confirmed = json.loads((target / "confirmation-summary.json").read_text())
dense = json.loads((target / "dense-summary.json").read_text())
rows = confirmed["rows"]
counts = dict(sum((Counter(row["counts"]) for row in rows), Counter()))
evidence = {
    "label": "Reviewed local loopback study", "confirmation": {
        "valid": confirmed["valid"], "trials": len(rows), "seeds": sorted({row["seed"] for row in rows}),
        "duration_s": confirmed["duration_s"], "spacing_s": confirmed["spacing_s"],
        "counts": counts, "scheduled_requests": sum(counts.values()),
        "recoveries": {"ready": sum(r["ready"] for row in rows for r in row["recoveries"]), "total": sum(len(row["recoveries"]) for row in rows)},
        "rows": rows,
    },
    "dense": {"valid": dense["valid"], "trials": len(dense["rows"]), "invalid_trials": sum(not row["measurement_valid"] for row in dense["rows"]), "duration_s": dense["duration_s"], "spacing_s": dense["spacing_s"]},
    "paired": json.loads((target / "paired-common-actions.json").read_text()),
}
(target / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
archive = root / "runs/load-confirmation/source.zip"
reviewed_archive = root / "docs/evidence/measured-source.zip"
if archive.is_file() and not reviewed_archive.exists():
    copyfile(archive, reviewed_archive)
if reviewed_archive.is_file():
    copyfile(reviewed_archive, target / "measured-source.zip")
print("Refreshed tracked static teaching data.")
