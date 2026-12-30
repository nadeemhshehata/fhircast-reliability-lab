import argparse
import asyncio
import json
from pathlib import Path
import sys
from .driver import replay_pair, replay_one, write_run, metadata, archive_source


def main():
    parser = argparse.ArgumentParser(description="Synthetic report-switch reliability lab")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="serve loopback hub and replay UI")
    serve.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "localhost"])
    serve.add_argument("--port", type=int, default=8001)
    replay = sub.add_parser("replay", help="replay the same schedule with fresh state")
    replay.add_argument("--case", default="switch", choices=["switch"])
    replay.add_argument("--mode", default="both", choices=["naive", "guarded", "both"])
    replay.add_argument("--seed", type=int, default=17)
    replay.add_argument("--transport", default="loopback", choices=["loopback", "memory"])
    replay.add_argument("--output")
    bench = sub.add_parser("benchmark", help="measure absolute scheduled arrivals on local sockets")
    bench.add_argument("--sessions", default="1,10,50")
    bench.add_argument("--seeds", default="17,23,31,43,59")
    bench.add_argument("--scenarios", default="clean,delayed,disconnect")
    bench.add_argument("--duration", type=float, default=2)
    bench.add_argument("--spacing", type=float, default=.1)
    bench.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.command == "serve":
        import uvicorn
        uvicorn.run("sync_lab.hub:app", host=args.host, port=args.port)
        return
    if args.command == "benchmark":
        from .benchmark import benchmark
        if args.duration <= 0 or args.spacing <= 0:
            parser.error("duration and spacing must be positive")
        try:
            sessions = tuple(map(int, args.sessions.split(",")))
            seeds = tuple(map(int, args.seeds.split(",")))
            scenarios = tuple(args.scenarios.split(","))
            if not sessions or any(n < 1 or n > 100 for n in sessions) or not seeds or not set(scenarios) <= {"clean", "delayed", "disconnect"}:
                raise ValueError()
            if sum(sessions) * len(seeds) * len(scenarios) * args.duration / args.spacing > 200_000:
                parser.error("workload exceeds 200000 scheduled actions; split the experiment")
        except ValueError:
            parser.error("sessions must be 1..100, seeds integers, scenarios clean/delayed/disconnect")
        directory = Path(args.output)
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            parser.error("output directory must be empty")
        marker = directory / "INCOMPLETE"
        marker.write_text("Benchmark did not complete\n")
        provenance = metadata(" ".join(["python", "-m", "sync_lab", *sys.argv[1:]]), vars(args))
        provenance["source_archive_sha256"] = archive_source(directory)
        (directory / "manifest.json").write_text(json.dumps(provenance, indent=2))
        result = asyncio.run(benchmark(sessions, seeds, scenarios, args.duration, args.spacing))
        (directory / "schedule.json").write_text(json.dumps([r["schedule"] for r in result["rows"]]))
        for name in ("outcomes", "events"):
            with (directory / f"{name}.jsonl").open("w") as stream:
                for row in result["rows"]:
                    for event in row[name]:
                        stream.write(json.dumps({"seed": row["seed"], "scenario": row["scenario"], "sessions": row["sessions"], "mode": row["mode"], **event}) + "\n")
        public = {**result, "rows": [{k: v for k, v in r.items() if k not in ("events", "outcomes", "schedule")} for r in result["rows"]]}
        (directory / "summary.json").write_text(json.dumps(public, indent=2))
        marker.unlink()
        print(json.dumps({"valid": result["valid"], "trials": len(result["rows"]), "paired": result["paired"]}, indent=2))
        sys.exit(0 if result["valid"] else 1)
    command = " ".join(["python", "-m", "sync_lab", *sys.argv[1:]])
    if args.output:
        directory = Path(args.output)
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            parser.error("output directory must be empty")
        (directory / "INCOMPLETE").write_text("Replay did not complete\n")
        provenance = metadata(command, vars(args))
        provenance["source_archive_sha256"] = archive_source(directory)
        (directory / "manifest.json").write_text(json.dumps(provenance, indent=2))
    result = asyncio.run(replay_pair(args.seed, args.transport) if args.mode == "both" else replay_one(args.mode, args.seed, args.transport))
    if args.output:
        write_run(args.output, result, command, prepared=True)
    for trial in result.get("trials", [result]):
        print(f"\n{trial['mode'].upper()}")
        for row in trial["events"]:
            if row["phase"] == "checkpoint":
                state = row["state"]
                view = state["view"]
                print(f"{row['action']} {row['label']:<35} {view['report'] if view else '(empty)'} {state['visible']}")
        print(json.dumps(trial["summary"], indent=2))
    valid = result.get("valid", result.get("summary", {}).get("correct", False))
    sys.exit(0 if valid else 1)

if __name__ == "__main__":
    main()
