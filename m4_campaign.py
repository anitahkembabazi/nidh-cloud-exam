"""Run the E2 k=20 vaccination campaign against the local Windows pipeline."""
import argparse
import csv
import json
import math
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

from m4_reconcile import VACCINATION_QUEUES, compose_exec

PORT = "http://127.0.0.1:8000"
PEAK = 40.75
RULE = ("During stress, stop after three consecutive samples in that step "
        "with strictly increasing ready+unacknowledged vaccination counts, "
        "or three consecutive sampling intervals each missing at least one "
        "due batch while all client slots were occupied.")


def profile(practice):
    durations = (4, 6, 4, 5, 5) if practice else (300, 900, 600, 300, 300)
    return list(zip(("ramp", "plateau", "decay", "2x", "3x"), durations,
                    (0, PEAK, PEAK, 2*PEAK, 3*PEAK),
                    (PEAK, PEAK, 0, 2*PEAK, 3*PEAK)))


def target(t, duration, initial, final):
    return math.floor(initial*t + (final-initial)*t*t/(2*duration))


def queues():
    result = compose_exec(["rabbit1", "rabbitmqctl", "-q", "--formatter", "json",
                           "list_queues", "name", "messages_ready", "messages_unacknowledged"], 30)
    rows = {r["name"]: r for r in json.loads(result) if r["name"] in VACCINATION_QUEUES}
    if rows.keys() != VACCINATION_QUEUES:
        raise ValueError("Missing vaccination queues")
    return tuple(sum(row[key] for row in rows.values())
                 for key in ("messages_ready", "messages_unacknowledged"))


def api_counts():
    with urlopen(PORT + "/metrics", timeout=10) as response:
        data = json.load(response)
    return data["successful_batches"], data["http_error_count"], data["window_seconds"]


def preflight(out, needed):
    import psycopg
    from save_vaccinations import DATABASE_URL

    counts = api_counts()
    if any(queues()):
        raise RuntimeError("Pending vaccination messages before snapshot")
    with psycopg.connect(DATABASE_URL, autocommit=True, connect_timeout=10) as db:
        query = "SELECT record_id,child_id,vaccine_code,dose_no FROM vaccination_dose"
        rows = set(db.execute(query))
        with (out / "before.txt").open("x", encoding="utf-8") as stream:
            stream.writelines(f"{rid}\n" for rid, *_ in rows)
        if any(queues()) or set(db.execute(query)) != rows:
            raise RuntimeError("Vaccination activity during preflight")
    end = api_counts()
    if end[:2] != counts[:2] or end[2] <= counts[2]:
        raise RuntimeError("API writer activity or process restart during preflight")
    used = {child for _, child, vaccine, dose in rows if vaccine == "OPV" and dose == 1}
    children = []
    for i in range(10**10):
        child = f"SYN-{i:010d}"
        if child not in used:
            children.append(child)
            if len(children) == needed:
                return children
    raise RuntimeError("Synthetic child ID space exhausted")


def send(payload):
    request = Request(PORT + "/batch-sync", json.dumps(payload).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        reply = json.load(response)
        if (response.status != 202 or not isinstance(reply, dict)
                or reply.get("batch_id") != payload["batch_id"]
                or reply.get("confirmed") != len(payload["records"])):
            raise ValueError("Incomplete acknowledgement")


def run(out, practice, clients, children, phases):
    from m4_baseline import BATCH_SIZE, batch, now

    report = {"saturation_rule": RULE, "max_inflight": clients, "phases": []}
    first = index = 0
    period = 1 if practice else 10
    with ((out / "sent.csv").open("x", newline="") as sent,
          (out / "ack.csv").open("x", newline="") as ack,
          (out / "queues.csv").open("x", newline="") as samples,
          (out / "phases.csv").open("x", newline="") as totals,
          ThreadPoolExecutor(clients) as pool, ThreadPoolExecutor(1) as monitor):
        for log in (sent, ack):
            csv.writer(log).writerow(("timestamp", "record_id"))
        writer = csv.writer(samples)
        writer.writerow(("timestamp", "phase", "ready", "unacknowledged", "client_blocked", "sample_error"))
        for name, duration, initial, final in phases:
            pending = {}
            errors = Counter()
            attempted = confirmed = growth = pressure = missed = 0
            blocked = saturated = False
            previous = sample = None
            start = next_sample = time.monotonic()

            def collect(done):
                nonlocal confirmed
                for future in done:
                    ids = pending.pop(future)
                    try:
                        future.result()
                    except (OSError, HTTPException, ValueError) as exc:
                        errors[str(exc)] += 1
                    else:
                        stamp = now()
                        csv.writer(ack).writerows((stamp, rid) for rid in ids)
                        ack.flush()
                        confirmed += len(ids)

            def observe(future):
                nonlocal previous, growth, pressure, saturated, missed
                error = ""
                try:
                    ready, unacked = future.result()
                except (subprocess.SubprocessError, OSError, RuntimeError, ValueError) as exc:
                    ready = unacked = depth = None
                    error = str(exc)
                    missed += 1
                    print(f"{name}: queue reading missed; continuing ({error})", flush=True)
                else:
                    depth = ready + unacked
                growth = growth + 1 if previous is not None and depth is not None and depth > previous else 0
                previous = depth
                pressure = pressure + 1 if blocked else 0
                saturated = name in ("2x", "3x") and (growth >= 2 or pressure >= 3)
                writer.writerow((now(), name, ready, unacked, blocked, error))
                samples.flush()

            while (elapsed := time.monotonic() - start) < duration:
                collect([f for f in pending if f.done()])
                if sample and sample.done():
                    observe(sample)
                    sample = None
                    blocked = False
                    if saturated:
                        break
                if sample is None and time.monotonic() >= next_sample:
                    sample = monitor.submit(queues)
                    next_sample = time.monotonic() + period
                # Release each batch at the scheduled time of its first record.
                total = target(duration, duration, initial, final)
                if attempted < total and attempted <= target(elapsed, duration, initial, final):
                    if len(pending) < clients:
                        count = min(BATCH_SIZE, total-attempted)
                        payload = batch(children, first, count, index, index % 5 == 0)
                        ids = [r["record_id"] for r in payload["records"]]
                        stamp = now()
                        csv.writer(sent).writerows((stamp, rid) for rid in ids)
                        sent.flush()
                        pending[pool.submit(send, payload)] = ids
                        first += count
                        attempted += count
                        index += 1
                        continue
                    blocked = True
                delay = min(0.05, max(0, duration - elapsed))
                if len(pending) == clients:
                    wait(pending, timeout=delay, return_when=FIRST_COMPLETED)
                else:
                    time.sleep(delay)
            active = min(duration, time.monotonic()-start)
            collect(list(pending))
            wall = time.monotonic()-start
            if sample is not None:
                observe(sample)
            row = dict(phase=name, scheduled_s=duration, active_s=active, elapsed_s=wall,
                       target_records=target(active, duration, initial, final),
                       attempted=attempted, confirmed=confirmed, offered_rps=attempted/active,
                       achieved_rps=confirmed/wall, client_errors=sum(errors.values()),
                       missed_queue_samples=missed, saturated=saturated)
            if not report["phases"]:
                csv.writer(totals).writerow(row)
            csv.writer(totals).writerow(row.values())
            totals.flush()
            report["phases"].append(dict(row, errors_by_request=dict(errors)))
            (out / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            if saturated:
                break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--practice", action="store_true")
    parser.add_argument("--clients", type=int, default=8, help="maximum concurrent HTTP batches")
    args = parser.parse_args()
    if args.clients < 1:
        parser.error("--clients must be positive")
    args.out.mkdir(parents=True, exist_ok=False)
    phases = profile(args.practice)
    needed = sum(target(d, d, a, b) for _, d, a, b in phases)
    children = preflight(args.out, needed)
    run(args.out, args.practice, args.clients, children, phases)


if __name__ == "__main__":
    main()
