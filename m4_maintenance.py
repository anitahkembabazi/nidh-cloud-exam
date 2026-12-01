"""E5: roll the local CockroachDB cluster under ten minutes of E1 load."""
import csv
import json
import os
import subprocess
import sys
import time
from urllib.request import urlopen
from uuid import uuid4

from m4_baseline import BATCH_SIZE, now
from m4_f1 import ROOT, docker, healthy
from m4_f2 import brokers_healthy


def requests_report(summary):
    data = summary["vaccinations"]
    return {"attempted_batches": (data["attempted"] + BATCH_SIZE - 1) // BATCH_SIZE,
            "acknowledged_batches": (data["confirmed"] + BATCH_SIZE - 1) // BATCH_SIZE,
            "failed_batches": sum(data["errors_by_request"].values()),
            "acknowledged_records": data["confirmed"]}


def cluster_ready(log):
    for attempt in range(1, 4):
        try:
            if healthy(timeout=60):
                return True
            log(f"Health check {attempt}/3: waiting for all three nodes")
        except subprocess.SubprocessError as exc:
            log(f"Health check {attempt}/3: {exc}")
        if attempt < 3:
            time.sleep(3)
    return False


def run():
    os.chdir(ROOT)
    os.environ.setdefault("COMPOSE_PROJECT_NAME", "cloud_exam")
    with urlopen("http://127.0.0.1:8000/metrics", timeout=10) as response:
        json.load(response)
    if not brokers_healthy(require_empty=True) or not cluster_ready(print):
        sys.exit("Check replica health and drain vaccination queues before maintenance.")
    out = ROOT / "evidence" / f"E5-{uuid4()}"
    out.mkdir(parents=True)
    print(f"E5 evidence: {out}", flush=True)

    def log(message):
        line = f"{now()} {message}"
        print(line, flush=True)
        with (out / "maintenance.txt").open("a", encoding="utf-8") as stream:
            print(line, file=stream)

    job = subprocess.Popen([sys.executable, "-u", "m4_baseline.py", "--out", str(out), "--seconds", "600"])
    try:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline and job.poll() is None:
            ack = out / "ack.csv"
            if ack.exists():
                with ack.open() as stream:
                    if next(csv.DictReader(stream), None):
                        break
            time.sleep(1)
        else:
            sys.exit("No confirmed uploads observed before maintenance.")
        log("Confirmed uploads observed; beginning rolling restart after 30 seconds")
        time.sleep(30)
        for service in ("db3", "db2", "db1"):
            if not cluster_ready(log) or job.poll() is not None:
                sys.exit("Workload stopped or database unhealthy; remaining nodes left running.")
            container = f"cloud_exam-{service}-1"
            before = docker("inspect", "--format", "{{.State.StartedAt}}", container)
            log(f"Requesting graceful restart of {service}")
            docker("restart", "--timeout", "120", container, timeout=160)
            after = docker("inspect", "--format", "{{.State.StartedAt}}", container)
            if before == after:
                sys.exit(f"Could not confirm restart of {service}")
            log(f"{service} restarted at {after}; checking SQL and cluster health")
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                try:
                    docker("exec", container, "cockroach", "sql", "--insecure",
                           f"--host={service}:26257", "--execute=SELECT 1", timeout=60)
                    if healthy(timeout=60):
                        break
                except subprocess.SubprocessError as exc:
                    log(f"Recovery check pending: {exc}")
                time.sleep(3)
            else:
                sys.exit(f"Recovery of {service} unverified; stopping the roll.")
            log(f"{service} serves SQL; all three nodes live and available")
        if job.wait():
            sys.exit("Ingestion workload failed; retain evidence.")
        result = requests_report(json.loads((out / "summary.json").read_text()))
        log(json.dumps(result))
    finally:
        if job.poll() is None:
            job.terminate()
            job.wait()
    return subprocess.call([sys.executable, "m4_reconcile.py", str(out), "--timeout", "1800"])


if __name__ == "__main__":
    sys.exit(run())
