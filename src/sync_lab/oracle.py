"""Trace judge uses independently authored checkpoints, never client reason text."""
from importlib.resources import files
import json

EXPECTED = json.loads(files("sync_lab").joinpath("switch.expected.json").read_text())

def identity_without_topic(value):
    if value is None:
        return None
    return {k: value[k] for k in ("patient", "report", "studies")}


def judge(events, case="switch"):
    checkpoints = [x for x in events if x.get("phase") == "checkpoint"]
    attempts = [x for x in events if x.get("phase") == "callback"]
    violations = []
    wrong = 0
    duplicate = 0
    seen = set()
    for row in attempts:
        if row["result"] == "applied":
            if row.get("origin") != row.get("view"):
                wrong += 1
                violations.append({"action": row.get("action"), "kind": "wrong_report_write"})
            key = (row["event_id"], row["measurement"], row["view_generation"])
            if key in seen:
                duplicate += 1
                violations.append({"action": row.get("action"), "kind": "duplicate_effect"})
            seen.add(key)
    by_action = {x["action"]: x for x in checkpoints}
    incomplete = []
    for expected in EXPECTED["checkpoints"]:
        observed = by_action.get(expected["action"])
        if observed is None:
            incomplete.append(expected["action"])
            continue
        if identity_without_topic(observed["state"]["view"]) != expected["view"]:
            violations.append({"action": expected["action"], "kind": "wrong_context"})
        wanted = {x["measurement"]: (x["report"], x["value"], x["unit"]) for x in expected["visible"]}
        actual = {key: (x["report"], x["value"], x["unit"]) for key, x in observed["state"]["visible"].items()}
        if actual != wanted:
            violations.append({"action": expected["action"], "kind": "visible_mismatch", "expected": wanted, "actual": actual})
        if expected["action"] == "a2" and observed.get("saved", {}).get("M1", {}).get("value") != 7:
            violations.append({"action": "a2", "kind": "lost_saved_measurement"})
    if not any(x.get("action") == "a4" and x.get("source_action") == "a2" for x in attempts):
        incomplete.append("a4 callback attempt")
    return {"complete": not incomplete, "missing": incomplete, "wrong_writes": wrong, "duplicate_effects": duplicate, "callback_attempts": len(attempts), "violations": violations, "correct": not violations and not incomplete, "checkpoints": len(checkpoints)}
