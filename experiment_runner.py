#!/usr/bin/env python3
"""Run a paired central/Besu trial and sample Besu container resources."""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
BESU = ROOT / "besu" / "besu-test-network"
CONTRACTS = BESU / "smart_contracts"


def run_capture(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, check=True, env=env)
    return result.stdout


def unit_bytes(text: str) -> int:
    match = re.fullmatch(r"\s*([0-9.]+)\s*(B|kB|KB|MB|GB|KiB|MiB|GiB|TB|TiB)\s*", text)
    if not match:
        return 0
    value, unit = float(match.group(1)), match.group(2)
    factor = {"B": 1, "kB": 1000, "KB": 1000, "MB": 1_000_000,
              "GB": 1_000_000_000, "TB": 1_000_000_000_000,
              "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3,
              "TiB": 1024**4}[unit]
    return round(value * factor)


def split_pair(text: str) -> tuple[int, int]:
    parts = text.split(" / ", 1)
    if len(parts) != 2:
        return 0, 0
    return unit_bytes(parts[0]), unit_bytes(parts[1])


def docker_stats() -> dict[str, dict]:
    fmt = "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.NetIO}}|{{.BlockIO}}"
    output = run_capture(["docker", "stats", "--no-stream", "--format", fmt], BESU)
    rows = {}
    for line in output.splitlines():
        columns = line.split("|")
        if len(columns) != 5:
            continue
        name, cpu_text, mem_text, net_text, block_text = columns
        if not ("validator" in name or "rpcnode" in name):
            continue
        cpu_match = re.search(r"([0-9.]+)%", cpu_text)
        memory = mem_text.split(" / ", 1)[0]
        net_rx, net_tx = split_pair(net_text)
        block_read, block_write = split_pair(block_text)
        rows[name] = {
            "cpu_pct": float(cpu_match.group(1)) if cpu_match else 0.0,
            "memory_bytes": unit_bytes(memory), "net_rx_bytes": net_rx,
            "net_tx_bytes": net_tx, "block_read_bytes": block_read,
            "block_write_bytes": block_write,
        }
    return rows


def data_sizes() -> dict[str, int]:
    configured = os.environ.get("BESU_METRIC_CONTAINERS")
    names = configured.split(",") if configured else ["rpcnode"] + [f"besu-test-network-validator{i}-1" for i in range(1, 5)]
    result = {}
    for name in names:
        out = run_capture(["docker", "exec", name, "du", "-sb", "/opt/besu/data"], BESU)
        result[name] = int(out.split()[0])
    return result


def parse_metrics(log: str) -> dict[str, float]:
    metrics = {}
    for line in log.splitlines():
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        try:
            metrics[key] = float(value)
        except ValueError:
            continue
    return metrics


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=50)
    p.add_argument("--arrival-rate", type=float, default=20)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--cpu-per-worker", type=float, default=8)
    p.add_argument("--memory-per-worker-mb", type=int, default=8192)
    p.add_argument("--sample-seconds", type=float, default=2)
    args = p.parse_args()
    if min(args.jobs, args.workers) < 1 or args.arrival_rate <= 0:
        p.error("jobs/workers must be positive and arrival-rate must be greater than zero")
    OUT.mkdir(parents=True, exist_ok=True)
    rate_tag = str(int(args.arrival_rate)) if args.arrival_rate.is_integer() else str(args.arrival_rate).replace(".", "p")
    network_tag = os.environ.get("BESU_NETWORK_TAG", "")
    network_part = f"-{network_tag}" if network_tag else ""
    tag = f"jobs{args.jobs}-rate{rate_tag}{network_part}-workers{args.workers}-seed{args.seed}"
    workload = OUT / f"workload-{tag}.csv"
    central_realtime = OUT / f"central-realtime-{tag}.csv"
    chain_csv = OUT / f"besu-chain-{tag}.csv"
    central_log = OUT / f"central-realtime-{tag}.log"
    deploy_log = OUT / f"besu-deploy-{tag}.log"
    deployment_copy = OUT / f"besu-deployment-{tag}.json"
    chain_log = OUT / f"besu-chain-{tag}.log"
    sample_csv = OUT / f"besu-container-samples-{tag}.csv"
    summary_json = OUT / f"experiment-summary-{tag}.json"
    common = ["--workers", str(args.workers), "--jobs", str(args.jobs),
              "--arrival-rate", str(args.arrival_rate), "--seed", str(args.seed),
              "--cpu-per-worker", str(args.cpu_per_worker),
              "--memory-per-worker-mb", str(args.memory_per_worker_mb)]

    sim_log = run_capture([sys.executable, "central_scheduler.py", *common,
                           "--csv", str(workload)], ROOT)
    print(sim_log, end="", flush=True)
    central_log.write_text(run_capture([sys.executable, "central_realtime.py", *common,
                                        "--csv", str(central_realtime)], ROOT))
    print(central_log.read_text(), end="", flush=True)
    deploy_env = os.environ.copy()
    deploy_env["BESU_WORKER_COUNT"] = str(args.workers)
    deploy_log.write_text(run_capture(["npm", "run", "deploy-scheduler"], CONTRACTS, env=deploy_env))
    deployment_copy.write_text((CONTRACTS / "deployments" / "besu-local.json").read_text())
    print(deploy_log.read_text(), end="", flush=True)

    baseline_stats = docker_stats()
    before_storage = data_sizes()
    samples = []
    started = time.monotonic()
    chain_log_handle = chain_log.open("w", encoding="utf-8")
    child = subprocess.Popen(["npm", "run", "run-workload", "--",
                              str(workload), str(chain_csv)], cwd=CONTRACTS,
                             text=True, stdout=chain_log_handle, stderr=subprocess.STDOUT)
    next_sample = started
    while child.poll() is None:
        now = time.monotonic()
        if now >= next_sample:
            stats = docker_stats()
            elapsed = now - started
            for name, item in stats.items():
                samples.append({"elapsed_seconds": elapsed, "container": name, **item})
            next_sample = now + args.sample_seconds
        time.sleep(min(0.25, max(0.01, next_sample - time.monotonic())))
    chain_code = child.wait()
    chain_log_handle.close()
    print(chain_log.read_text(), end="", flush=True)
    if chain_code:
        raise SystemExit(f"Blockchain run failed with exit code {chain_code}; see {chain_log}")
    final_stats = docker_stats()
    after_storage = data_sizes()
    for name, item in final_stats.items():
        samples.append({"elapsed_seconds": time.monotonic() - started,
                        "container": name, **item})
    with sample_csv.open("w", newline="", encoding="utf-8") as f:
        fields = ["elapsed_seconds", "container", "cpu_pct", "memory_bytes",
                  "net_rx_bytes", "net_tx_bytes", "block_read_bytes", "block_write_bytes"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader(); writer.writerows(samples)

    container_summary = {}
    for name in sorted(set(baseline_stats) & set(final_stats)):
        rows = [x for x in samples if x["container"] == name]
        base, final = baseline_stats[name], final_stats[name]
        container_summary[name] = {
            "cpu_avg_pct": round(sum(x["cpu_pct"] for x in rows) / max(1, len(rows)), 3),
            "cpu_peak_pct": round(max((x["cpu_pct"] for x in rows), default=0), 3),
            "memory_peak_bytes": max((x["memory_bytes"] for x in rows), default=0),
            "net_rx_delta_bytes": max(0, final["net_rx_bytes"] - base["net_rx_bytes"]),
            "net_tx_delta_bytes": max(0, final["net_tx_bytes"] - base["net_tx_bytes"]),
            "block_read_delta_bytes": max(0, final["block_read_bytes"] - base["block_read_bytes"]),
            "block_write_delta_bytes": max(0, final["block_write_bytes"] - base["block_write_bytes"]),
            "data_before_bytes": before_storage.get(name, 0),
            "data_after_bytes": after_storage.get(name, 0),
            "data_growth_bytes": after_storage.get(name, 0) - before_storage.get(name, 0),
        }
    summary = {
        "trial": vars(args), "elapsed_wall_seconds": round(time.monotonic() - started, 3),
        "central_simulation_metrics": parse_metrics(sim_log),
        "central_realtime_metrics": parse_metrics(central_log.read_text()),
        "blockchain_metrics": parse_metrics(chain_log.read_text()),
        "validator_and_rpc_container_metrics": container_summary,
        "deployment": json.loads(deployment_copy.read_text()),
        "files": {"workload": str(workload), "central_realtime": str(central_realtime),
                  "blockchain": str(chain_csv), "container_samples": str(sample_csv),
                  "deployment": str(deployment_copy)},
    }
    summary_json.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"container_samples_csv: {sample_csv}")
    print(f"experiment_summary_json: {summary_json}")

if __name__ == "__main__":
    main()
