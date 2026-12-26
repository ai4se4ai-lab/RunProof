"""Measure what RunProof adds to a call. Results are descriptive; nothing here is a pass or fail gate.

python benchmarks/overhead.py                 print a table (a few seconds)
python benchmarks/overhead.py --out FILE.json also write the raw summary

Each round runs every mode once on the same workload, in rotating order, so slow drift affects all modes
alike. Incremental time is the paired difference from the uninstrumented call in the same round.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import shutil
import statistics
import subprocess
import tempfile
import time
import tracemalloc
from pathlib import Path

from runproof import JsonlSink, MemorySink, RunProof, __version__

WARMUP = 300


def trivial() -> int:
    return 1


def busy() -> int:
    return sum(range(50))


def spans_plain() -> int:
    return sum(busy() for _ in range(5))


def spans_traced(client: RunProof) -> int:
    """A root run with five child spans: three tools, one function and one model call."""
    total = 0
    with client.run(name="agent", case_id="case-001", variant="baseline") as run:
        for key in ("a", "b", "a"):
            with run.tool("lookup", read_only=True, operation_key=key):
                total += busy()
        with run.span("prepare"):
            total += busy()
        with run.model("example-model", provider="example") as call:
            total += busy()
            call.usage(input_tokens=200, output_tokens=40, source="synthetic")
        run.evaluate(passed=True)
    return total


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[-(-95 * len(ordered) // 100) - 1]


def modes(workload: str, folder: Path) -> tuple[dict, list[RunProof]]:
    memory = RunProof("bench", sink=MemorySink(max_runs=10_000_000))
    disk = RunProof("bench", sink=JsonlSink(folder / f"{workload}.jsonl"))
    disabled = RunProof("bench", sink=MemorySink())
    if workload == "trivial":
        calls = {
            "uninstrumented": trivial,
            "disabled": disabled.monitor()(trivial),
            "memory": memory.monitor()(trivial),
            "jsonl": disk.monitor()(trivial),
        }
    else:
        calls = {
            "uninstrumented": spans_plain,
            "disabled": lambda: spans_traced(disabled),
            "memory": lambda: spans_traced(memory),
            "jsonl": lambda: spans_traced(disk),
        }
    return calls, [memory, disk, disabled]


def timed(name: str, call) -> int:
    if name == "disabled":
        os.environ["RUNPROOF_DISABLED"] = "1"
    try:
        start = time.perf_counter_ns()
        call()
        return time.perf_counter_ns() - start
    finally:
        os.environ.pop("RUNPROOF_DISABLED", None)


def measure(workload: str, rounds: int) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        calls, clients = modes(workload, Path(directory))
        names = list(calls)
        for name in names:
            for _ in range(WARMUP):
                timed(name, calls[name])
        samples: dict[str, list[int]] = {name: [] for name in names}
        gc.collect()
        for index in range(rounds):
            for step in range(len(names)):
                name = names[(index + step) % len(names)]
                samples[name].append(timed(name, calls[name]))
        result = {}
        base = samples["uninstrumented"]
        for name in names:
            added = [(a - b) / 1000 for a, b in zip(samples[name], base, strict=True)]
            tracemalloc.start()
            for _ in range(100):
                timed(name, calls[name])
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            result[name] = {
                "median_us": round(statistics.median(samples[name]) / 1000, 2),
                "added_median_us": round(statistics.median(added), 2) if name != "uninstrumented" else 0,
                "added_p95_us": round(p95(added), 2) if name != "uninstrumented" else 0,
                "runs_per_second": round(1e9 / statistics.mean(samples[name])),
                "peak_memory_100_runs_kib": round(peak / 1024, 1),
            }
        for client in clients:
            client.close()
        path = Path(directory) / f"{workload}.jsonl"
        lines = path.read_bytes().splitlines(keepends=True)
        result["jsonl"]["bytes_per_run"] = round(sum(map(len, lines)) / len(lines))
    return result


def cpu_name() -> str:
    """The model from lscpu where it exists, because /proc/cpuinfo has no name on many Arm systems."""
    if shutil.which("lscpu"):
        text = subprocess.run(["lscpu"], capture_output=True, text=True, check=False, env={"LC_ALL": "C"}).stdout
        names = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("Model name")]
        if names:
            return " + ".join(names)
    return platform.processor() or "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rounds", type=int, default=20_000)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    report = {
        "runproof": __version__,
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.machine()}",
        "cpu": cpu_name(),
        "logical_cpus": os.cpu_count(),
        "warmup": WARMUP,
        "rounds": options.rounds,
        "sink": "JSONL append to a temporary directory, one write per run, no fsync per run",
        "workloads": {w: measure(w, options.rounds) for w in ("trivial", "five_spans")},
    }
    print(f"RunProof {__version__}, Python {report['python']}, {report['system']}, {options.rounds} rounds")
    print(f"{'workload':<12}{'mode':<16}{'median us':>11}{'added us':>10}{'p95 added':>11}{'runs/s':>12}{'KiB':>8}")
    for workload, results in report["workloads"].items():
        for name, row in results.items():
            print(
                f"{workload:<12}{name:<16}{row['median_us']:>11}{row['added_median_us']:>10}"
                f"{row['added_p95_us']:>11}{row['runs_per_second']:>12,}{row['peak_memory_100_runs_kib']:>8}"
            )
    if options.out:
        options.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
