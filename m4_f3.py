"""Run F3 against an API-only local server; own and restart the test processor."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
from uuid import uuid4

import save_sensor_readings
import save_vaccinations
from m4_baseline import now
from m4_campaign import queues

ROOT = Path(__file__).resolve().parent


def event(out, text):
    line = f"{now()} {text}"
    with (out / "fault-events.txt").open("a", encoding="utf-8") as stream:
        print(line, file=stream)
    print(line, flush=True)


def processor(out, replacement):
    held = out / "held.json"
    wanted = json.loads(held.read_text())["record_id"] if replacement else None

    def before_ack(body, properties, delivery):
        nonlocal wanted
        if wanted is None and (replacement or not (out / "armed").exists()):
            return
        rid = json.loads(body)["record_id"]
        if replacement:
            if rid == wanted and delivery.redelivered:
                event(out, f"Replacement observed committed redelivery {rid} before acknowledgement")
                (out / "redelivery.txt").write_text(rid)
                wanted = None
        else:
            item = {"record_id": rid, "batch_id": properties.correlation_id}
            temp = held.with_suffix(".tmp")
            temp.write_text(json.dumps(item))
            temp.replace(held)
            while True:  # Parent kills only this child, with the delivery outstanding.
                time.sleep(1)

    while True:
        save_vaccinations.main(before_ack)
        save_sensor_readings.main()
        time.sleep(1)


def run():
    os.chdir(ROOT)
    os.environ.setdefault("COMPOSE_PROJECT_NAME", "cloud_exam")
    with urlopen("http://127.0.0.1:8000/metrics", timeout=10) as response:
        json.load(response)
    if any(queues()):
        sys.exit("Drain vaccination queues first.")
    out = ROOT / "evidence" / f"E4-F3-{uuid4()}"
    out.mkdir(parents=True)
    print(f"Evidence: {out}", flush=True)
    children = []

    def launch(*args):
        child = subprocess.Popen([sys.executable, "-u", *args])
        children.append(child)
        return child

    def wait_until(test, timeout):
        deadline = time.monotonic() + timeout
        while not test():
            if worker.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Processor exited or observation timed out; keep evidence.")
            time.sleep(0.5)

    worker = launch(__file__, "processor", str(out))
    try:
        workload = launch("m4_baseline.py", "--out", str(out), "--seconds", "660")
        def sending():
            if workload.poll() is not None:
                raise RuntimeError("Workload stopped before first send")
            manifest = out / "sent.csv"
            if manifest.exists():
                with manifest.open() as stream:
                    return next(csv.DictReader(stream), None)
        wait_until(sending, 180)
        event(out, "First sent record observed; starting five-minute timer")
        time.sleep(300)
        (out / "armed").touch()
        wait_until((out / "held.json").exists, 90)
        if workload.poll() is not None:
            raise RuntimeError("Load ended before fault")
        event(out, f"Killing processor PID {worker.pid} with committed delivery pending: {(out / 'held.json').read_text()}")
        worker.kill()
        event(out, f"Observed processor exit code {worker.wait()}")
        worker = launch(__file__, "replacement", str(out))
        event(out, f"Replacement processor started PID {worker.pid}")
        wait_until(lambda: workload.poll() is not None, 3600)
        if workload.returncode:
            raise RuntimeError("Workload failed; keep evidence")
        checker = launch("m4_reconcile.py", str(out), "--timeout", "1800")
        wait_until(lambda: checker.poll() is not None, 1900)
        if checker.returncode:
            raise RuntimeError("Reconciliation incomplete; resume normal pipeline and check this run")
        if not (out / "redelivery.txt").exists():
            raise RuntimeError("Could not verify redelivery of the interrupted record")
        event(out, "Reconciliation passed and interrupted record redelivery verified")
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                child.wait()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    else:
        processor(Path(sys.argv[2]), sys.argv[1] == "replacement")
