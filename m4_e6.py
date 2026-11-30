"""E6 duplicate uploads and competing clinic edits against the running local pipeline."""
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg

from m4_reconcile import ROOT, wait_for_drain
from save_vaccinations import DATABASE_URL


def batch(records):
    return {"batch_id": str(uuid4()), "records": records}


def submit(payload):
    request = Request("http://127.0.0.1:8000/batch-sync", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=300) as response:
        reply = json.load(response)
        if response.status != 202 or reply != {"batch_id": payload["batch_id"],
                                               "confirmed": len(payload["records"])}:
            raise RuntimeError(f"Unexpected acknowledgement: {reply}")
    return reply


def run():
    out = ROOT / "evidence" / f"E6-{uuid4()}"
    out.mkdir(parents=True)
    print("E6 evidence:", out, flush=True)
    children = secrets.SystemRandom().sample(range(8000000000, 9999999999), 599)
    records = [dict(record_id=str(uuid4()), child_id=f"SYN-{n}", vaccine_code="BCG",
                    dose_no=1, district_id="D002", facility_id="F0002") for n in children]
    originals = [batch(records[:500])] + [batch([r]) for r in records[500:]]
    edits = [batch([dict(r, facility_id=facility) for r in records[:100]])
             for facility in ("F0003", "F0004")]
    (out / "inputs.json").write_text(json.dumps(originals + edits), encoding="utf-8")
    ids = [r["record_id"] for r in records]
    with psycopg.connect(DATABASE_URL, autocommit=True) as db, (out / "acks.jsonl").open("w") as log:
        if db.execute("SELECT count(*) FROM vaccination_dose WHERE child_id = ANY(%s)",
                      ([r["child_id"] for r in records],)).fetchone()[0]:
            raise RuntimeError("Generated child IDs overlap existing data. Start a fresh E6 run.")

        def record(label, reply):
            print(json.dumps(dict(stage=label, **reply)), file=log, flush=True)

        for payload in originals:
            record("original", submit(payload))
        for payload in originals[1:4]:
            record("one replay", submit(payload))
        for _ in range(3):
            record("500-record replay", submit(originals[0]))

        print("Replays acknowledged. Waiting for original doses to be stored.", flush=True)
        deadline = monotonic() + 1800
        while db.execute("SELECT count(*) FROM vaccination_dose WHERE record_id = ANY(%s::UUID[])",
                         (ids,)).fetchone()[0] != len(ids):
            if monotonic() >= deadline:
                raise TimeoutError("Original doses pending. Check the worker terminal.")
            sleep(5)

        start = Barrier(2)

        def edit(payload):
            start.wait(timeout=15)
            return submit(payload)

        with ThreadPoolExecutor(2) as pool:
            for reply in pool.map(edit, edits):
                record("concurrent edit", reply)
        print("Edits acknowledged. Checking queues and database.", flush=True)
        report = {}
        wait_for_drain(1800, report)
        rows = db.execute("SELECT record_id, child_id, vaccine_code, dose_no, district_id, facility_id "
                          "FROM vaccination_dose WHERE child_id = ANY(%s)",
                          ([r["child_id"] for r in records],)).fetchall()
        expected = {(r["record_id"], r["child_id"], "BCG", 1, "D002", "F0002") for r in records}
        actual = {(str(row[0]), *row[1:]) for row in rows}
        reasons = [f"Record ID {i} already exists with different vaccination data." for i in ids[:100]]
        rejects = db.execute("SELECT raw_body FROM rejected_message WHERE reason = ANY(%s)",
                             (reasons,)).fetchall()
        rejected = [json.loads(bytes(row[0])) for row in rejects]
        (out / "rejected-edits.json").write_text(json.dumps(rejected), encoding="utf-8")
        wanted = {(r["record_id"], r["facility_id"]) for payload in edits for r in payload["records"]}
        seen = {(r["record_id"], r["facility_id"]) for r in rejected}
        report.update(original_batches=100, batches_replayed_once=3, large_batch_replays=3,
                      concurrent_edit_children=100, stored_doses=len(rows), rejected_edits=len(rejected),
                      ok=actual == expected and len(rows) == 599 and seen == wanted and len(rejected) == 200)
        (out / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return report["ok"]


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
