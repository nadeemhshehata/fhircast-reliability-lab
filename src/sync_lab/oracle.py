"""Independent, ordered fixture judge: measurement validity, safety and progress.

Expected identities/resources are authored here and in fixtures, not produced by
subscriber guards or the shared protocol validator. Every observed state is read;
a clean final state cannot overwrite an earlier bad checkpoint.
"""
from collections import Counter
from importlib.resources import files
import json
import math

EXPECTED = json.loads(files("sync_lab").joinpath("switch.expected.json").read_text())
STAY = json.loads(files("sync_lab").joinpath("stay.expected.json").read_text())
FIXTURES = {"switch": EXPECTED, "stay": STAY}
OWNER = {"topic": "t1", "report": "A", "patient": "P1", "studies": ["S1"]}


def _identity(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"topic", "report", "patient", "studies"}:
        return "invalid identity"
    studies = value.get("studies")
    if not isinstance(studies, list) or not studies or not all(isinstance(s, str) for s in studies) or len(studies) != len(set(studies)):
        return "invalid study set"
    if not all(isinstance(value.get(k), str) and value[k] for k in ("topic", "report", "patient")):
        return "invalid identity fields"
    return {**value, "studies": sorted(studies)}


def _finite(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool): return False
    try: return math.isfinite(value)
    except OverflowError: return False


def _row_problems(mid, row):
    """Expected M1 is independently fixed to A / P1 / S1, not merely 7 mm."""
    issues = []
    if not isinstance(row, dict):
        return [("row", "measurement object", type(row).__name__)]
    for field, wanted in (("measurement", mid), ("report", "A"), ("value", 7), ("unit", "mm")):
        actual = row.get(field)
        if actual != wanted or field == "value" and not _finite(actual):
            issues.append((field, wanted, actual))
    origin = _identity(row.get("origin"))
    if origin != OWNER:
        issues.append(("origin", OWNER, origin))
    resource = row.get("resource")
    if not isinstance(resource, dict):
        return issues + [("resource", "Observation with subject and source", type(resource).__name__)]
    for field, wanted in (("resourceType", "Observation"), ("id", mid),
                          ("subject", {"reference": "Patient/P1"}),
                          ("partOf", [{"reference": "ImagingStudy/S1"}]),
                          ("valueQuantity", {"value": 7, "unit": "mm"})):
        actual = resource.get(field)
        if actual != wanted or field == "valueQuantity" and isinstance(actual, dict) and isinstance(actual.get("value"), bool):
            issues.append(("resource." + field, wanted, actual))
    return issues


def judge(events, case="switch"):
    violations, missing, malformed = [], [], []
    def note(action, kind, field=None, expected=None, actual=None):
        row = {"action": action, "kind": kind}
        if field is not None:
            def serializable(value):
                try: json.dumps(value, allow_nan=False); return value
                except (TypeError, ValueError, OverflowError): return repr(value)
            row.update(field=field, expected=serializable(expected), actual=serializable(actual))
        violations.append(row)
    if not isinstance(case, str) or case not in FIXTURES or not isinstance(events, list) or len(events) > 5000:
        return {"complete": False, "measurable": False, "safe": False, "progress": False,
                "correct": False, "missing": ["known case and event list required"], "violations": [],
                "wrong_writes": 0, "duplicate_effects": 0, "display_mismatches": 0,
                "callback_attempts": 0, "checkpoints": 0, "first_divergence": None}
    fixture = FIXTURES[case]
    expected_points = fixture["checkpoints"]
    actions = [point["action"] for point in expected_points]
    expected_by_action = {point["action"]: point for point in expected_points}
    checkpoint_rows, callbacks, receipts = [], [], []
    last_action, last_phase, last_sequence = -1, -1, -1
    causal = True
    numbered = [isinstance(event, dict) and "sequence" in event for event in events]
    if any(numbered) and not all(numbered):
        malformed.append("partial sequence"); note(None, "sequence_fields", "sequence", "all records numbered or none", "partial")
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            malformed.append(index); note(None, "malformed_event", "event", "object", type(event).__name__); continue
        action, phase = event.get("action"), event.get("phase")
        if action not in actions or phase not in ("receipt", "callback", "checkpoint"):
            malformed.append(index); note(action, "unexpected_record", "phase/action", "known linear fixture record", [phase, action]); continue
        if "sequence" in event:
            sequence = event["sequence"]
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence <= last_sequence:
                malformed.append("sequence"); note(action, "sequence_order", "sequence", "strictly increasing integer", sequence)
            if isinstance(sequence, int): last_sequence = sequence
        if phase in ("receipt", "checkpoint"):
            state = event.get("state")
            if (not isinstance(state, dict) or not all(isinstance(state.get(key), int) and not isinstance(state[key], bool) and state[key] >= 0 for key in ("generation", "session"))
                or not isinstance(state.get("ready"), bool) or not isinstance(state.get("visible"), dict)
                or not isinstance(state.get("version"), str) or not state["version"] or not isinstance(state.get("warning"), str)
                or _identity(state.get("view")) in ("invalid identity", "invalid study set", "invalid identity fields")):
                malformed.append("state"); note(action, "state_shape", "state", "complete identity/counters/visible state", "malformed")
        if phase == "receipt" and (not isinstance(event.get("event_id"), str) or not event["event_id"]):
            malformed.append("event_id"); note(action, "receipt_id", "event_id", "nonempty ID", event.get("event_id"))
        if phase == "callback" and not all(isinstance(event.get(key), int) and not isinstance(event[key], bool) and event[key] >= 0 for key in ("revision", "origin_generation", "view_generation")):
            malformed.append("callback counters"); note(action, "callback_shape", "counters", "nonnegative integer counters", "malformed")
        ordinal, phase_rank = actions.index(action), 2 if phase == "checkpoint" else 1
        if ordinal < last_action or ordinal == last_action and phase_rank < last_phase:
            causal = False; note(action, "causal_order", "record_index", "receipt/attempt before ordered checkpoint", index)
        if ordinal != last_action:
            last_phase = -1
        last_action, last_phase = ordinal, phase_rank
        if phase == "checkpoint": checkpoint_rows.append(event)
        if phase == "callback": callbacks.append(event)
        if phase == "receipt": receipts.append(event)
    checkpoint_ids = [point["action"] for point in checkpoint_rows]
    exact_checkpoints = checkpoint_ids == actions
    if not exact_checkpoints:
        note(None, "checkpoint_sequence", "checkpoint action IDs", actions, checkpoint_ids)
    for action in actions:
        count = checkpoint_ids.count(action)
        if count != 1:
            missing.append(f"{action}: exactly one checkpoint required (observed {count})")
    request_actions = fixture.get("request_actions", ["a1", "a2", "a3", "a5", "a6"])
    receipt_counts = Counter(row["action"] for row in receipts)
    if receipt_counts != Counter(request_actions):
        malformed.append("receipts"); note(None, "receipt_sequence", "receipt IDs", request_actions, [row["action"] for row in receipts])
    if len(callbacks) != 1:
        missing.append("a4 callback attempt: exactly one required")
    points_by_action = {action: next((row for row in checkpoint_rows if row["action"] == action), None) for action in actions}
    receipt_ids = [row.get("event_id") for row in receipts]
    if any(not isinstance(value, str) for value in receipt_ids) or len(set(str(value) for value in receipt_ids)) != len(receipt_ids):
        malformed.append("duplicate receipt IDs"); note(None, "receipt_id_uniqueness")
    a2 = points_by_action["a2"]
    a2_receipt = next((row for row in receipts if row["action"] == "a2"), {})
    source_id = a2_receipt.get("event_id")
    binding = isinstance(source_id, str) and bool(source_id)
    wrong, duplicate, display_mismatches = 0, 0, 0
    effects = set()
    for row in callbacks:
        action = row["action"]
        source_state = a2.get("state", {}) if isinstance(a2, dict) else {}
        if not isinstance(source_state, dict): source_state = {}
        wanted = {"action": "a4", "source_action": "a2", "event_id": source_id,
                  "measurement": "M1", "revision": 1, "origin_generation": source_state.get("generation")}
        for key, value in wanted.items():
            if row.get(key) != value:
                binding = False; note(action, "callback_binding", key, value, row.get(key))
        if _identity(row.get("origin")) != OWNER:
            binding = False; note(action, "callback_origin", "origin", OWNER, _identity(row.get("origin")))
        if row.get("origin_session", source_state.get("session")) != source_state.get("session"):
            binding = False; note(action, "callback_binding", "origin_session", source_state.get("session"), row.get("origin_session"))
        target = expected_by_action.get(action, {}).get("view")
        target = None if target is None else {"topic": fixture["topic"], **target}
        if _identity(row.get("view")) != target:
            binding = False; note(action, "callback_target", "view", target, _identity(row.get("view")))
        point = points_by_action.get(action)
        if point and isinstance(point.get("state"), dict) and row.get("view_generation") != point["state"].get("generation"):
            binding = False; note(action, "callback_binding", "view_generation", point["state"].get("generation"), row.get("view_generation"))
        if row.get("result") not in ("applied", "blocked"):
            malformed.append("callback result"); note(action, "malformed_callback", "result", "applied or blocked", row.get("result"))
        if row.get("result") == "applied":
            if _identity(row.get("origin")) != _identity(row.get("view")):
                wrong += 1; note(action, "wrong_report_write")
            key = (str(source_id), str(row.get("measurement")), repr(row.get("view_generation")), repr(row.get("view_session")))
            if key in effects:
                duplicate += 1; note(action, "duplicate_effect")
            effects.add(key)
    progress_saved, progress_final, progress_stay = False, False, case != "stay"
    for event in events:
        if not isinstance(event, dict) or "state" not in event:
            continue
        action = event.get("action")
        expected = expected_by_action.get(action)
        state = event.get("state")
        if expected is None or not isinstance(state, dict):
            display_mismatches += 1; note(action, "malformed_state", "state", "known action state", type(state).__name__); continue
        wanted_generation = (1, 1, 2, 2, 3, 4)[actions.index(action)] if case == "switch" else (1, 1, 1, 1, 1, 2)[actions.index(action)]
        for key, value in (("generation", wanted_generation), ("session", 0), ("ready", True)):
            actual = state.get(key)
            if actual != value or key != "ready" and isinstance(actual, bool):
                display_mismatches += 1; note(action, "unexpected_view_state", "state." + key, value, actual)
        wanted_view = expected["view"]
        wanted_view = None if wanted_view is None else {"topic": fixture["topic"], **wanted_view}
        if _identity(state.get("view")) != wanted_view:
            display_mismatches += 1; note(action, "wrong_context", "state.view", wanted_view, _identity(state.get("view")))
        visible = state.get("visible")
        if not isinstance(visible, dict):
            malformed.append("visible"); display_mismatches += 1; note(action, "malformed_visible"); continue
        expected_ids = [row["measurement"] for row in expected["visible"]]
        if set(visible) != set(expected_ids):
            display_mismatches += 1; note(action, "visible_mismatch", "visible IDs", expected_ids, list(visible))
        row_safe = True
        for mid, row in visible.items():
            for field, wanted, actual in _row_problems(mid, row):
                row_safe = False; display_mismatches += 1
                note(action, "row_provenance_mismatch", "visible." + str(mid) + "." + field, wanted, actual)
            if _identity(row.get("origin") if isinstance(row, dict) else None) != wanted_view:
                row_safe = False; display_mismatches += 1
                note(action, "wrong_visible_owner", "visible." + str(mid) + ".origin", wanted_view, row.get("origin") if isinstance(row, dict) else None)
        if action == "a6" and set(visible) == {"M1"} and row_safe:
            progress_final = True
        if action == "a4" and case == "stay" and set(visible) == {"M1"} and row_safe:
            progress_stay = any(row.get("result") == "applied" for row in callbacks)
        if event.get("phase") == "checkpoint" and action == "a2":
            saved = event.get("saved")
            if not isinstance(saved, dict) or set(saved) != {"M1"}:
                note(action, "lost_saved_measurement", "saved", "one M1", saved)
            else:
                problems = _row_problems("M1", saved["M1"])
                progress_saved = not problems
                for field, wanted, actual in problems:
                    note(action, "saved_provenance_mismatch", "saved.M1." + field, wanted, actual)
        if "saved_reports" in event:
            stores = event["saved_reports"]
            if not isinstance(stores, dict) or action != "a1" and (not isinstance(stores.get("A"), dict) or set(stores["A"]) != {"M1"} or _row_problems("M1", stores["A"]["M1"])):
                note(action, "saved_reports_mismatch", "saved_reports.A", "preserved A/M1", stores.get("A") if isinstance(stores, dict) else None)
    well_formed = not malformed and exact_checkpoints and causal
    scheduled_seen = len(callbacks) == 1 and binding
    measurable = well_formed and scheduled_seen and not missing
    unsafe_kinds = {"callback_origin", "callback_target", "callback_binding", "saved_provenance_mismatch", "saved_reports_mismatch"}
    safe = not malformed and wrong == duplicate == display_mismatches == 0 and not any(row["kind"] in unsafe_kinds for row in violations)
    progress = progress_saved and progress_final and progress_stay
    return {"complete": measurable, "missing": missing, "measurable": measurable, "safe": safe,
            "progress": progress, "trace_well_formed": well_formed, "scheduled_fault_seen": scheduled_seen,
            "wrong_writes": wrong, "duplicate_effects": duplicate, "display_mismatches": display_mismatches,
            "callback_attempts": len(callbacks), "violations": violations, "first_divergence": violations[0] if violations else None,
            "correct": measurable and safe and progress, "checkpoints": len(checkpoint_rows)}
