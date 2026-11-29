#!/usr/bin/env python3
"""Real-time replay of the centralized scheduler using central_scheduler's workload generator."""
from __future__ import annotations
import argparse
import csv
import resource
import statistics
import time
from pathlib import Path
from central_scheduler import Job, Worker, check_allocations, make_jobs, percentile95


def run(args):
    workers = [Worker(f"worker-{i+1}", args.cpu_per_worker, args.memory_per_worker_mb)
               for i in range(args.workers)]
    jobs = make_jobs(args.jobs, args.arrival_rate, args.seed,
                     args.cpu_per_worker, args.memory_per_worker_mb)
    pending = []
    active = []
    next_job = 0
    started = time.perf_counter()
    cpu_started = time.process_time()

    while next_job < len(jobs) or pending or active:
        now = time.perf_counter() - started

        still_active = []
        for finish, worker, job in active:
            if finish <= now:
                worker.cpu_used -= job.cpu
                worker.memory_used_mb -= job.memory_mb
                job.finished_at = now
            else:
                still_active.append((finish, worker, job))
        active = still_active

        while next_job < len(jobs) and jobs[next_job].submitted_at <= now:
            pending.append(jobs[next_job])
            next_job += 1

        queued = []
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

        if next_job < len(jobs):
            next_event = jobs[next_job].submitted_at
        else:
            next_event = float("inf")
        if active:
            next_event = min(next_event, min(item[0] for item in active))
        if next_event != float("inf"):
            time.sleep(max(0, next_event - (time.perf_counter() - started)))

    elapsed = time.perf_counter() - started
    cpu_seconds = time.process_time() - cpu_started
    waits = [job.started_at - job.submitted_at for job in jobs]
    end_to_end = [job.finished_at - job.submitted_at for job in jobs]
    latency = [w + job.dispatch_compute_ms / 1000 for w, job in zip(waits, jobs)]
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    metrics = {
        "wall_makespan_seconds": elapsed,
        "throughput_jobs_per_wall_second": len(jobs) / elapsed,
        "average_scheduling_latency_seconds": statistics.mean(latency),
        "p95_scheduling_latency_seconds": percentile95(latency),
        "average_queue_wait_seconds": statistics.mean(waits),
        "p95_end_to_end_seconds": percentile95(end_to_end),
        "scheduler_cpu_seconds": cpu_seconds,
        "peak_process_memory_mb": rss,
        "allocation_correct": float(check_allocations(jobs, workers)),
    }
    return jobs, metrics


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--jobs", type=int, default=100)
    p.add_argument("--arrival-rate", type=float, default=10.0)
    p.add_argument("--cpu-per-worker", type=float, default=4.0)
    p.add_argument("--memory-per-worker-mb", type=int, default=4096)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--csv", type=Path, default=Path("central-realtime-results.csv"))
    args = p.parse_args()
    if args.workers < 1 or args.jobs < 1 or args.arrival_rate <= 0:
        p.error("workers/jobs must be positive and arrival-rate must be greater than zero")
    jobs, metrics = run(args)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["job_id", "submitted_at_s", "cpu_requirement", "memory_requirement_mb",
                    "duration_s", "worker_id", "scheduled_at_s", "finished_at_s",
                    "queue_wait_s", "scheduling_latency_s", "dispatch_compute_ms"])
        for j in jobs:
            w.writerow([j.job_id, f"{j.submitted_at:.6f}", f"{j.cpu:.2f}", j.memory_mb,
                        f"{j.duration:.3f}", j.worker_id, f"{j.started_at:.6f}",
                        f"{j.finished_at:.6f}", f"{j.started_at-j.submitted_at:.6f}",
                        f"{(j.started_at-j.submitted_at)+j.dispatch_compute_ms/1000:.6f}",
                        f"{j.dispatch_compute_ms:.6f}"])
    print(f"Central real-time scheduler: {len(jobs)} jobs, {args.workers} logical workers")
    for k, v in metrics.items(): print(f"{k}: {v:.6f}")
    print(f"per_job_results_csv: {args.csv.resolve()}")

if __name__ == "__main__": main()
