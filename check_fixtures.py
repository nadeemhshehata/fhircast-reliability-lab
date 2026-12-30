"""Compare fixed replay checkpoints and validate synthetic relationships only."""
import json
import unittest
from pathlib import Path
from report_replay import Subscriber

BASE = Path(__file__).resolve().parent / "fixtures"


def read(name):
    return json.loads((BASE / (name + ".json")).read_text(encoding="utf-8"))


def resources(event, key):
    return [value["resource"] for value in event["context"] if value["key"] == key]


class FixtureChecks(unittest.TestCase):
    def test_open_relationships(self):
        catalog = read("catalog")
        event = read("open-a.notification")["event"]
        report, = resources(event, "report")
        patient, = resources(event, "patient")
        study, = resources(event, "study")
        self.assertEqual(catalog["reports"][report["id"]], [study["id"]])
        self.assertEqual(report["subject"], {"reference":"Patient/" + patient["id"]})
        self.assertEqual(study["subject"], report["subject"])
        acc = catalog["studies"][study["id"]]["accession"]
        self.assertEqual(report["basedOn"][0]["identifier"]["value"], acc)
        self.assertIn(acc, [item["value"] for item in study["identifier"]])

    def test_unknown_accession_is_actually_unknown(self):
        event = read("open-b-unknown.request")["event"]
        study, = resources(event, "study")
        unknown = [item["value"] for item in study["identifier"]]
        self.assertIn("UNKNOWN", unknown)
        known = [study["accession"] for study in read("catalog")["studies"].values()]
        self.assertNotIn("UNKNOWN", known)

    def test_two_studies_one_patient(self):
        event = read("open-a.notification")["event"]
        for stem, good in (("update-a", True), ("update-a-wrong-study", False)):
            update = read(stem + ".request")["event"]
            for field in ("hub.topic", "context.versionId"):
                self.assertEqual(event[field], update[field])
            changes, = resources(update, "updates")
            measurement = changes["entry"][0]["resource"]
            self.assertEqual(measurement["subject"], {"reference": "Patient/P1"})
            self.assertEqual(measurement["partOf"][0]["reference"] == "ImagingStudy/S1", good)

    def test_mutation_checkpoints(self):
        expected = read("switch.expected")["checkpoints"]
        self.assertEqual([r["action"] for r in expected], [f"a{i}" for i in range(1,7)])
        for guarded in (False, True):
            app = Subscriber(guarded)
            errors = []
            for row in expected:
                step = row["action"]
                if step in ("a1", "a6"):
                    app.open_report("ACC-A")
                elif step == "a2":
                    pending = app.accept("M1", "7 mm")
                elif step == "a3":
                    app.open_report("ACC-B")
                elif step == "a4":
                    app.finish(pending)
                elif step == "a5":
                    app.close_report()
                active = app.active
                header = (dict(patient=active.patient, report=active.report, studies=[active.study])
                          if active else None)
                self.assertEqual(header, row["view"])
                target = {m["measurement"]: f'{m["value"]} {m["unit"]}' for m in row["visible"]}
                if app.visible != target:
                    errors.append(step)
            self.assertEqual(errors, [] if guarded else ["a4"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
