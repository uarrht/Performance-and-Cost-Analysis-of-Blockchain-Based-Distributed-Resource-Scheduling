#!/usr/bin/env python3
"""Small, reproducible centralized resource-scheduling experiment."""

from __future__ import annotations

import argparse
import csv
import random
import resource
import statistics
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Job:
    job_id: str
    cpu: float
    memory_mb: int
    submitted_at: float
    duration: float
    started_at: float | None = None
    finished_at: float | None = None
    worker_id: str | None = None
    dispatch_compute_ms: float = 0.0


@dataclass
class Worker:
    worker_id: str
    cpu_capacity: float
    memory_capacity_mb: int
    cpu_used: float = 0.0
    memory_used_mb: int = 0

    def can_fit(self, job: Job) -> bool:
        return (
            self.cpu_used + job.cpu <= self.cpu_capacity
            and self.memory_used_mb + job.memory_mb <= self.memory_capacity_mb
        )


def percentile95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)]


def make_jobs(count: int, arrival_rate: float, seed: int,
              cpu_capacity: float, memory_capacity_mb: int) -> list[Job]:
    rng = random.Random(seed)
    jobs: list[Job] = []
    for i in range(count):
        # A seeded mix of small and larger jobs; each job fits an empty worker.
        cpu = round(rng.uniform(cpu_capacity * 0.05, cpu_capacity * 0.65), 2)
        memory = rng.randint(max(1, memory_capacity_mb // 20),
                             max(1, memory_capacity_mb * 2 // 3))
        jobs.append(Job(
            job_id=f"job-{i + 1:05d}",
            cpu=cpu,
            memory_mb=memory,
            submitted_at=i / arrival_rate,
            duration=round(rng.uniform(0.2, 2.0), 3),
        ))
    return jobs


def run_experiment(args: argparse.Namespace) -> tuple[list[Job], dict[str, float]]:
    workers = [Worker(f"worker-{i + 1}", args.cpu_per_worker,
                      args.memory_per_worker_mb)
               for i in range(args.workers)]
    jobs = make_jobs(args.jobs, args.arrival_rate, args.seed,
                     args.cpu_per_worker, args.memory_per_worker_mb)
    pending: list[Job] = []
    active: list[tuple[float, Worker, Job]] = []
    next_job = 0
    now = 0.0
    started_cpu = time.process_time()

    while next_job < len(jobs) or pending or active:
        next_arrival = jobs[next_job].submitted_at if next_job < len(jobs) else float("inf")
        next_finish = min((entry[0] for entry in active), default=float("inf"))
        now = min(next_arrival, next_finish)

        # Free all resources released at this simulated time.
        still_active: list[tuple[float, Worker, Job]] = []
        for finish, worker, job in active:
            if finish <= now:
                worker.cpu_used -= job.cpu
                worker.memory_used_mb -= job.memory_mb
                job.finished_at = finish
            else:
                still_active.append((finish, worker, job))
        active = still_active

        while next_job < len(jobs) and jobs[next_job].submitted_at <= now:
            pending.append(jobs[next_job])
            next_job += 1

        # Scan jobs in FIFO order; blocked jobs wait while later fitting jobs may run.
        queued: list[Job] = []
        for job in pending:
            decision_started = time.perf_counter()
            worker = next((w for w in workers if w.can_fit(job)), None)
            job.dispatch_compute_ms = (time.perf_counter() - decision_started) * 1000
            if worker is None:
                queued.append(job)
                continue
            worker.cpu_used += job.cpu
            worker.memory_used_mb += job.memory_mb
            job.started_at = now
            job.worker_id = worker.worker_id
            active.append((now + job.duration, worker, job))
        pending = queued

    wall_cpu_seconds = time.process_time() - started_cpu
    makespan = max((job.finished_at or 0.0 for job in jobs), default=0.0)
    dispatch_compute_ms = [job.dispatch_compute_ms for job in jobs]
    queue_waits = [(job.started_at or 0.0) - job.submitted_at for job in jobs]
    scheduling_latencies = [wait + job.dispatch_compute_ms / 1000
                            for wait, job in zip(queue_waits, jobs)]
    durations = [max(0.0, (job.finished_at or 0.0) - job.submitted_at) for job in jobs]
    rss_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports ru_maxrss in bytes; this experiment targets macOS.
    metrics = {
        "makespan_seconds": makespan,
        "throughput_jobs_per_simulated_second": len(jobs) / makespan if makespan else 0.0,
        "average_scheduling_latency_seconds": statistics.mean(scheduling_latencies) if jobs else 0.0,
        "p95_scheduling_latency_seconds": percentile95(scheduling_latencies),
        "average_dispatch_compute_ms": statistics.mean(dispatch_compute_ms) if jobs else 0.0,
        "average_queue_wait_seconds": statistics.mean(queue_waits) if jobs else 0.0,
        "p95_end_to_end_seconds": percentile95(durations),
        "scheduler_cpu_seconds": wall_cpu_seconds,
        "peak_process_memory_mb": rss_bytes / (1024 * 1024),
        "allocation_correct": float(check_allocations(jobs, workers)),
    }
    return jobs, metrics


def check_allocations(jobs: list[Job], workers: list[Worker]) -> bool:
    """Check that every assignment respects worker CPU and memory at all times."""
    by_id = {worker.worker_id: worker for worker in workers}
    events: dict[str, list[tuple[float, int, Job]]] = {key: [] for key in by_id}
    for job in jobs:
        if (job.worker_id not in by_id or job.started_at is None
                or job.finished_at is None or job.finished_at < job.started_at):
            return False
        events[job.worker_id].append((job.finished_at, 0, job))
        events[job.worker_id].append((job.started_at, 1, job))

    for worker_id, worker_events in events.items():
        worker = by_id[worker_id]
        cpu_used = 0.0
        memory_used = 0
        for _, kind, job in sorted(worker_events, key=lambda event: (event[0], event[1])):
            if kind == 0:
                cpu_used -= job.cpu
                memory_used -= job.memory_mb
            else:
                cpu_used += job.cpu
                memory_used += job.memory_mb
                if (cpu_used > worker.cpu_capacity + 1e-9
                        or memory_used > worker.memory_capacity_mb):
                    return False
    return True


def write_csv(path: Path, jobs: list[Job]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "job_id", "submitted_at_s", "cpu_requirement", "memory_requirement_mb",
            "duration_s", "worker_id", "scheduled_at_s", "finished_at_s",
            "queue_wait_s", "scheduling_latency_s", "dispatch_compute_ms",
        ])
        for job in jobs:
            writer.writerow([
                job.job_id, f"{job.submitted_at:.6f}", f"{job.cpu:.2f}",
                job.memory_mb, f"{job.duration:.3f}", job.worker_id,
                f"{(job.started_at or 0.0):.6f}", f"{(job.finished_at or 0.0):.6f}",
                f"{((job.started_at or 0.0) - job.submitted_at):.6f}",
                f"{((job.started_at or 0.0) - job.submitted_at + job.dispatch_compute_ms / 1000):.6f}",
                f"{job.dispatch_compute_ms:.6f}",
            ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2, help="logical worker nodes")
    parser.add_argument("--jobs", type=int, default=100, help="number of generated jobs")
    parser.add_argument("--arrival-rate", type=float, default=10.0,
                        help="job submissions per simulated second")
    parser.add_argument("--cpu-per-worker", type=float, default=4.0,
                        help="abstract CPU capacity per worker")
    parser.add_argument("--memory-per-worker-mb", type=int, default=4096)
    parser.add_argument("--seed", type=int, default=42, help="random workload seed")
    parser.add_argument("--csv", type=Path, default=Path("central-results.csv"))
    args = parser.parse_args()
    if args.workers < 1 or args.jobs < 1 or args.arrival_rate <= 0:
        parser.error("workers/jobs must be positive and arrival-rate must be greater than zero")
    if args.cpu_per_worker <= 0 or args.memory_per_worker_mb < 1:
        parser.error("worker resource capacities must be positive")

    jobs, metrics = run_experiment(args)
    write_csv(args.csv, jobs)
    print(f"Central scheduler baseline: {len(jobs)} jobs, {args.workers} logical workers")
    for name, value in metrics.items():
        print(f"{name}: {value:.6f}")
    print(f"per_job_results_csv: {args.csv.resolve()}")
    print(f"csv_size_bytes: {args.csv.stat().st_size}")
    print("network_traffic_bytes: 0 (single-process centralized baseline)")


if __name__ == "__main__":
    main()
