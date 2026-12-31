#!/usr/bin/env python3
"""Export deterministic, independently checked Case07 switch/stay branch data."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from sync_lab.case_branches import case_branches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(case_branches())
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.output.exists() or args.output.read_text() != payload:
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(payload); temporary.replace(args.output)
    print(json.dumps({"output": str(args.output), "schema_version": 1,
                      "switch_guarded": result["branches"]["switch"]["modes"]["guarded"]["verdict"]["correct"],
                      "stay_guarded": result["branches"]["stay"]["modes"]["guarded"]["verdict"]["correct"]}))

if __name__ == "__main__": main()
