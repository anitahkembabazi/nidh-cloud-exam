"""Run the local exam F1 workload, timestamp the db3 outage, and reconcile it."""
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

from m4_campaign import queues

ROOT = Path(__file__).resolve().parent


def docker(*args, timeout=30):
    return subprocess.check_output(["docker", *args], text=True, timeout=timeout).strip()


def healthy(timeout=30):
    status = docker("exec", "cloud_exam-db1-1", "cockroach", "node", "status",
                    "--insecure", "--host=db1:26257", "--format=csv", timeout=timeout)
    rows = list(csv.DictReader(status.splitlines()))
    return ({r["address"] for r in rows} == {f"db{i}:26257" for i in (1, 2, 3)}
            and all(r["is_available"] == r["is_live"] == "true" for r in rows))


def run_fault(label, service, health_check, recovered, preflight=None):
    node = f"cloud_exam-{service}-1"
    os.chdir(ROOT)
    os.environ.setdefault("COMPOSE_PROJECT_NAME", "cloud_exam")
    with urlopen("http://127.0.0.1:8000/metrics", timeout=10) as response:
        json.load(response)
    ready = preflight() if preflight else health_check() and not any(queues())
    if not ready:
        sys.exit("Check replica health and drain vaccination queues first.")
    out = ROOT / "evidence" / f"E4-{label}-{uuid4()}"
    out.mkdir(parents=True)
    print(f"Evidence: {out}", flush=True)

    def event(message):
        line = f"{datetime.now(timezone.utc).isoformat()} {message}"
        with (out / "fault-events.txt").open("a", encoding="utf-8") as log:
            print(line, file=log)
        print(line, flush=True)

    job = subprocess.Popen([sys.executable, "m4_baseline.py", "--out", str(out), "--seconds", "660"])
    try:
        deadline = time.monotonic() + 180
        manifest = out / "sent.csv"
        while time.monotonic() < deadline and job.poll() is None:
            if manifest.exists():
                with manifest.open() as stream:
                    if next(csv.DictReader(stream), None):
                        break
            time.sleep(1)
        else:
            sys.exit("No active workload detected; inspect the run folder.")
        event("First sent record observed; starting five-minute timer")
        time.sleep(300)
        if job.poll() is not None or not health_check():
            sys.exit("Load stopped or cluster unhealthy before fault")
        event(f"Requesting SIGKILL on {service}")
        try:
            docker("kill", node)
            state = docker("inspect", "--format", "{{.State.Status}} {{.State.ExitCode}}", node)
            event(f"Observed {service} state and exit code: {state}")
            if state != "exited 137":
                raise RuntimeError("Expected a stopped node with exit code 137")
            time.sleep(30)
        finally:
            docker("start", node)
            event(f"Docker started {service}")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            try:
                if health_check():
                    event(recovered)
                    break
            except (subprocess.SubprocessError, OSError) as exc:
                event(f"Recovery probe: {exc}")
            time.sleep(3)
        else:
            sys.exit("Cluster recovery not verified within five minutes")
        if job.wait():
            sys.exit("Workload failed; keep the evidence")
    finally:
        if job.poll() is None:
            job.terminate()
            job.wait()
    return subprocess.call([sys.executable, "m4_reconcile.py", str(out), "--timeout", "1800"])


if __name__ == "__main__":
    sys.exit(run_fault("F1", "db3", healthy, "All three nodes observed live and available"))
