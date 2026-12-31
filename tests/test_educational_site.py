import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient
import pytest
from sync_lab.hub import create_app
from sync_lab.stories import educational_scenarios

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/sync_lab/static"


def builder():
    spec = importlib.util.spec_from_file_location("site_builder", ROOT / "tools/build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_site


@pytest.mark.parametrize("case,unsafe,safe", [("reconnect", 1, 0), ("revisions", 2, 0), ("lifetime", 1, 0)])
def test_teaching_schedules_are_generated_by_core_with_expected_actual_effects(case, unsafe, safe):
    scenarios = asyncio.run(educational_scenarios())
    trace = scenarios[case]
    assert trace["provenance"]["measured"] is False
    metric = {"reconnect": "wrong_writes", "revisions": "stale_revision_writes", "lifetime": "obsolete_view_writes"}[case]
    naive, guarded = trace["trials"]
    assert naive["summary"][metric] == unsafe
    assert guarded["summary"][metric] == safe
    saved = json.loads((STATIC / "data/scenarios.json").read_text())[case]
    # Versions are opaque/random; compare visible state and explicit queue identity instead.
    for live, recorded in zip(trace["trials"], saved["trials"]):
        actual_points = [event for event in live["events"] if event["phase"] == "checkpoint"]
        recorded_points = [event for event in recorded["events"] if event["phase"] == "checkpoint"]
        for actual, frozen in zip(actual_points, recorded_points):
            for key in ("view", "visible", "generation", "session", "ready"):
                assert actual["state"][key] == frozen["state"][key]
        assert live["summary"] == recorded["summary"]


def test_local_app_serves_modules_data_and_explicit_configuration(monkeypatch):
    monkeypatch.setenv("LAB_DASHBOARD_URL", "http://127.0.0.1:8123")
    with TestClient(create_app()) as http:
        html = http.get("/").text
        assert '"mode": "local"' in html
        assert '"traceUrl": "./api/replay"' in html
        assert "8123" in html
        assert "__LAB_CONFIG__" not in html
        for name in ("app.js", "trace-model.js", "flow.js", "story.js", "styles.css", "data/evidence.json", "data/scenarios.json"):
            assert http.get("/assets/" + name).status_code == 200
        assert http.get("/api/replay").json()["valid"] is True


def test_static_export_is_independent_of_ignored_runs_and_has_no_backend_link(tmp_path):
    output = tmp_path / "site"
    result = builder()(output, "../gallery/")
    assert result["files"] >= 15
    html = (output / "index.html").read_text()
    configuration = json.loads(html.split('id="lab-config" type="application/json">')[1].split("</script>")[0])
    assert configuration["mode"] == "static"
    assert configuration["homeUrl"] == "../gallery/"
    assert "127.0.0.1" not in html and 'href="./docs"' not in html
    for key in ("traceUrl", "scenariosUrl", "evidenceUrl"):
        assert (output / configuration[key]).is_file()
    for name in ("app.js", "trace-model.js", "flow.js", "story.js", "styles.css"):
        assert (output / "assets" / name).is_file()
    assert (output / ".nojekyll").exists()
    # Rebuild only an explicitly owned output. Keep unrelated directories intact.
    builder()(output)
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("keep")
    with pytest.raises(ValueError, match="nonempty"):
        builder()(unrelated)
    assert (unrelated / "keep.txt").read_text() == "keep"
    with pytest.raises(ValueError, match="HTTP"):
        builder()(tmp_path / "unsafe", "javascript:alert(1)")


def test_export_builds_from_tracked_assets_without_importing_backend(tmp_path):
    clean = tmp_path / "minimal-clone"
    (clean / "tools").mkdir(parents=True)
    (clean / "src/sync_lab").mkdir(parents=True)
    shutil.copyfile(ROOT / "tools/build_site.py", clean / "tools/build_site.py")
    shutil.copytree(STATIC, clean / "src/sync_lab/static")
    result = subprocess.run([sys.executable, str(clean / "tools/build_site.py"), "--output", str(tmp_path / "public")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "public/assets/data/evidence.json").read_text())["confirmation"]["counts"]["timed_out"] == 303


def test_exact_measured_source_archive_matches_recorded_provenance():
    archive = STATIC / "data/measured-source.zip"
    manifest = json.loads((STATIC / "data/confirmation-manifest.json").read_text())
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == manifest["source_archive_sha256"]
    with zipfile.ZipFile(archive) as source:
        assert "src/sync_lab/subscriber.py" in source.namelist()
        assert all(not name.startswith("/") and ".." not in Path(name).parts for name in source.namelist())


def test_browser_model_contracts_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is optional locally; run node --test tests/ui-model.test.mjs for UI model checks")
    result = subprocess.run([node, "--test", str(ROOT / "tests/ui-model.test.mjs"), str(ROOT / "tests/ui-static-startup.test.mjs"), str(ROOT / "tests/ui-routes.test.mjs")], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
