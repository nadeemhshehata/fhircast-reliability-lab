#!/usr/bin/env python3
"""Replay one synthetic report-switch race. Python 3.8+, standard library only.

    python3 report_replay.py
    python3 report_replay.py --test

The driver controls callback order without threads, timers or network access.
The simulated store is always available. Local counters assume a single
writer. The replay implements no FHIRcast protocol, concurrency or networking
and measures no latency. Both subscribers are fictional.

Workflow inspiration: IHE IRA, section 1:53.4.2.3 (suspend and resume).
https://profiles.ihe.net/RAD/IRA/volume-1.html
"""

import argparse
import unittest
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    report: str
    patient: str
    study: str


# Checking the patient alone cannot distinguish these reports.
A = Case("A", "P1", "S1")
B = Case("B", "P1", "S2")
CATALOG = {"ACC-A": A, "ACC-B": B}


@dataclass(frozen=True)
class Callback:
    origin: Case
    generation: int
    measurement: str
    revision: int
    value: str


class Subscriber:
    def __init__(self, guarded: bool):
        self.guarded = guarded
        self.active = None
        self.generation = 0  # Local view lifetime, independent of any wire version.
        self.store = {A: {}, B: {}}  # Authoritative snapshots in this simulation.
        self.revisions = {}  # Per (case, measurement), local to this program.
        self.visible = {}
        self.wrong_report_writes = 0

    def open_report(self, accession: str) -> bool:
        case = CATALOG.get(accession)
        if case is None:
            return False  # An unresolved accession must leave the view unchanged.
        self.generation += 1
        self.active = case
        self.visible = self.store[case].copy()
        return True

    def close_report(self):
        self.generation += 1
        self.active = None
        self.visible.clear()

    def accept(self, measurement: str, value: str) -> Callback:
        """Save first. Simulate a display update that can finish much later."""
        if self.active is None:
            raise ValueError("No report is open")
        key = (self.active, measurement)
        revision = self.revisions.get(key, 0) + 1
        self.revisions[key] = revision
        self.store[self.active][measurement] = value
        return Callback(self.active, self.generation, measurement, revision, value)

    def finish(self, callback: Callback) -> str:
        """Run a pending callback. Check the view again at the point of mutation."""
        if self.active is None:
            return "no active report"
        if self.guarded and (
            callback.origin != self.active or callback.generation != self.generation
        ):
            return "stale callback blocked"
        # Values can repeat, so compare revisions even when the text is identical.
        key = (self.active, callback.measurement)
        if self.guarded and self.revisions.get(key) != callback.revision:
            return "superseded revision blocked"

        # The naive strategy writes to whichever view happens to be active.
        self.visible[callback.measurement] = callback.value
        if callback.origin != self.active:
            self.wrong_report_writes += 1
            return "WRONG REPORT"
        return "applied"

    def view(self) -> str:
        if self.active is None:
            return "(empty)"
        values = ", ".join(f"{k}={v}" for k, v in self.visible.items()) or "no values"
        return f"{self.active.report}/{self.active.study}  {values}"


def replay(guarded: bool):
    app = Subscriber(guarded)
    print("\n" + ("GUARDED" if guarded else "NAIVE"))

    def show(action):
        print(f"  {action:<44} {app.view()}")

    app.open_report("ACC-A")
    show("Open A")
    pending = app.accept("M1", "7 mm")
    show("Save M1 in A, defer display")
    app.open_report("ACC-B")
    show("Interrupt with B")
    show("Finish A callback: " + app.finish(pending))
    app.close_report()
    show("Close B")
    app.open_report("ACC-A")
    show("Explicitly reopen A from snapshot")
    print(f"  Wrong-report display writes: {app.wrong_report_writes}")


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.app = Subscriber(guarded=True)
        self.app.open_report("ACC-A")
        self.pending = self.app.accept("M1", "7 mm")

    def test_on_time_and_duplicate(self):
        self.assertEqual(self.app.finish(self.pending), "applied")
        self.app.finish(self.pending)
        self.assertEqual(self.app.visible, {"M1": "7 mm"})

    def test_unknown_accession_leaves_valid_callback_live(self):
        self.assertFalse(self.app.open_report("BAD"))
        self.assertEqual(self.app.active, A)
        self.assertEqual(self.app.finish(self.pending), "applied")

    def test_switch_close_and_resume(self):
        self.app.open_report("ACC-B")
        self.app.finish(self.pending)
        self.assertEqual(self.app.visible, {})
        self.assertEqual(self.app.wrong_report_writes, 0)
        self.app.close_report()
        self.assertIsNone(self.app.active)
        self.app.finish(self.pending)
        self.assertEqual(self.app.visible, {})
        self.app.open_report("ACC-A")
        self.assertEqual(self.app.visible, {"M1": "7 mm"})

    def test_old_callback_cannot_overwrite_a_revision_after_reopen(self):
        self.app.open_report("ACC-B")
        self.app.close_report()
        self.app.open_report("ACC-A")
        self.app.finish(self.app.accept("M1", "8 mm"))
        self.assertEqual(self.app.finish(self.pending), "stale callback blocked")
        self.assertEqual(self.app.visible, {"M1": "8 mm"})

    def test_out_of_order_edits_in_one_view(self):
        self.app.finish(self.app.accept("M1", "9 mm"))
        self.assertEqual(self.app.finish(self.pending), "superseded revision blocked")
        self.assertEqual(self.app.visible, {"M1": "9 mm"})

    def test_return_to_original_value_still_rejects_first_revision(self):
        self.app.accept("M1", "9 mm")
        latest = self.app.accept("M1", "7 mm")
        self.app.accept("M2", "5 mm")  # Edits to M2 must not invalidate M1.
        self.assertEqual(self.app.finish(self.pending), "superseded revision blocked")
        self.assertEqual(self.app.finish(latest), "applied")

    def test_naive_control_exposes_transient_error(self):
        app = Subscriber(guarded=False)
        app.open_report("ACC-A")
        pending = app.accept("M1", "7 mm")
        app.open_report("ACC-B")
        app.finish(pending)
        self.assertEqual(app.visible, {"M1": "7 mm"})
        self.assertEqual(app.store[B], {})
        self.assertEqual(app.wrong_report_writes, 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay a synthetic report switch.")
    parser.add_argument("--test", action="store_true", help="run the regression tests")
    if parser.parse_args().test:
        unittest.main(argv=["report_replay.py"], verbosity=2)
    else:
        print("Synthetic patient P1, two reports, different studies. Steps show order only.")
        replay(guarded=False)
        replay(guarded=True)
        print("\nBoth end on the same view. Checking only the final state misses the race.")
