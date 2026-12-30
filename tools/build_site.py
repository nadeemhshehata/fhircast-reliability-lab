#!/usr/bin/env python3
"""Export a standalone GitHub Pages site using tracked assets; standard library only."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from urllib.parse import urlparse

PROJECT = "fhircast-reliability-lab"
GALLERY = "https://nadeemhshehata.github.io/radiology-engineering-labs/"
REPOSITORY = "https://github.com/nadeemhshehata/fhircast-reliability-lab"


def build_site(output, home_url=GALLERY):
    parsed = urlparse(home_url)
    if parsed.scheme not in ("", "https", "http") or any(c in home_url for c in '<>"\n\r'):
        raise ValueError("home-url must be a relative path or an HTTP(S) URL")
    root = Path(__file__).resolve().parents[1]
    source = root / "src/sync_lab/static"
    output = Path(output).resolve()
    if output == root or source == output or source in output.parents or output in source.parents:
        raise ValueError("Choose an output directory separate from the project source")
    marker = output / "site-manifest.json"
    if output.exists() and any(output.iterdir()):
        try:
            owned = json.loads(marker.read_text()).get("project") == PROJECT
        except (OSError, ValueError):
            owned = False
        if not owned:
            raise ValueError("Output is nonempty and is not an earlier export of this project")
        if (output / "assets").exists():
            shutil.rmtree(output / "assets")
    output.mkdir(parents=True, exist_ok=True)
    assets = output / "assets"
    shutil.copytree(source, assets, ignore=shutil.ignore_patterns("index.html", "package.json", "__pycache__"))
    configuration = {
        "mode": "static", "traceUrl": "./assets/data/switch-replay.json",
        "scenariosUrl": "./assets/data/scenarios.json", "evidenceUrl": "./assets/data/evidence.json",
        "homeUrl": home_url, "repositoryUrl": REPOSITORY,
    }
    encoded = json.dumps(configuration).replace("<", "\\u003c")
    html = (source / "index.html").read_text().replace("__LAB_CONFIG__", encoded)
    html = html.replace('<a id="api-link" href="./docs" hidden>Local API ↗</a>', '')
    (output / "index.html").write_text(html)
    (output / ".nojekyll").write_text("")
    checksums = {str(path.relative_to(output)): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(output.rglob("*")) if path.is_file() and path != marker}
    marker.write_text(json.dumps({"schema": 1, "project": PROJECT, "mode": "static",
                                  "built_utc": datetime.now(timezone.utc).isoformat(), "home_url": home_url,
                                  "files": checksums}, indent=2) + "\n")
    return {"output": str(output), "files": len(checksums), "entry": "index.html"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--home-url", default=GALLERY)
    args = parser.parse_args()
    try:
        result = build_site(args.output, args.home_url)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
