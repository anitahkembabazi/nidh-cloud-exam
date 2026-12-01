"""Run the local E3 dashboard experiment alongside the E1 ingestion workload."""
import base64
import json
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from district_dashboard import DEMO_USERS
from m4_baseline import metrics

ROOT = Path(__file__).resolve().parent
SECONDS = 600
USERS = 200


def read_dashboard(path):
    token = base64.b64encode(("national:" + DEMO_USERS["national"][0]).encode()).decode()
    request = Request("http://127.0.0.1:8000" + path, headers={"Authorization": "Basic " + token})
    with urlopen(request, timeout=15) as response:
        if not isinstance(json.load(response), list):
            raise ValueError("Expected dashboard totals")


def visit(user, start):
    samples = {"summary": [], "facility": []}
    errors = {"summary": Counter(), "facility": Counter()}
    step = 0
    # Stagger the first requests across ten seconds and pace each user's reads.
    time.sleep(max(0, start + user / 20 - time.monotonic()))
    while time.monotonic() < start + SECONDS:
        slot = (user + step) % 10
        kind = "summary" if slot < 7 else "facility"
        path = "/api/district-totals" if kind == "summary" else f"/api/facility-totals/F{1+(user+step)%112:04d}"
        began = time.monotonic()
        try:
            read_dashboard(path)
        except (OSError, HTTPException, ValueError) as exc:
            errors[kind][str(exc)] += 1
        else:
            samples[kind].append(1000 * (time.monotonic() - began))
        step += 1
        time.sleep(max(0, min(start + SECONDS, began + 10) - time.monotonic()))
    return samples, errors


def main():
    for path in ("/api/district-totals", "/api/facility-totals/F0001"):
        read_dashboard(path)
    out = ROOT / "evidence" / f"E3-{datetime.now():%Y%m%d-%H%M%S}-{uuid4()}"
    out.mkdir(parents=True)
    print(f"E3 evidence: {out}", flush=True)
    with subprocess.Popen([sys.executable, str(ROOT / "m4_baseline.py"), "--out", str(out),
                           "--seconds", str(SECONDS)]) as ingestion:
        # The baseline flushes this header immediately before its load clock starts.
        manifest = out / "sent.csv"
        while not (manifest.exists() and manifest.stat().st_size):
            if ingestion.poll() is not None:
                raise SystemExit("Baseline stopped before ingestion started")
            time.sleep(0.1)
        start = time.monotonic()
        with ThreadPoolExecutor(USERS) as pool:
            jobs = [pool.submit(visit, user, start) for user in range(USERS)]
            results = [job.result() for job in jobs]
        elapsed = time.monotonic() - start
        report = {"users": USERS, "seconds": SECONDS, "elapsed_seconds": elapsed,
                  "per_user_interval_s": 10, "target_summary_fraction": 0.7}
        for kind in ("summary", "facility"):
            latencies = [ms for samples, _ in results for ms in samples[kind]]
            errors = Counter()
            for _, failures in results:
                errors.update(failures[kind])
            report[kind] = metrics(len(latencies) + sum(errors.values()), len(latencies),
                                   errors, latencies, elapsed)
        (out / "dashboard.json").write_text(json.dumps(report, indent=2))
        if ingestion.wait():
            raise SystemExit("Baseline ingestion failed; partial dashboard evidence saved")
    print("Read metrics saved in dashboard.json; ingestion metrics in summary.json.", flush=True)
    raise SystemExit(subprocess.call([sys.executable, str(ROOT / "m4_reconcile.py"), str(out),
                                      "--timeout", "1800"], cwd=ROOT))


if __name__ == "__main__":
    main()
