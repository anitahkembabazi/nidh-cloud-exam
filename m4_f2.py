"""E4 F2: stop one local RabbitMQ replica during baseline ingestion."""
import json
import subprocess
import sys

from m4_f1 import docker, run_fault
from m4_reconcile import VACCINATION_QUEUES


def brokers_healthy(require_empty=False):
    expected = {"rabbit@rabbit1", "rabbit@rabbit2", "rabbit@rabbit3"}
    required = VACCINATION_QUEUES | {"sensors.temperature"}
    for attempt in range(2):
        try:
            data = docker("exec", "cloud_exam-rabbit1-1", "rabbitmqctl", "-q", "--timeout", "60",
                          "--formatter", "json", "list_queues", "name", "type", "members", "online",
                          "messages_ready", "messages_unacknowledged", timeout=80)
            break
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
            print(f"RabbitMQ health probe {attempt + 1}/2 failed: {exc}", flush=True)
    else:
        return False
    rows = {row["name"]: row for row in json.loads(data) if row["name"] in required}
    if require_empty and any(rows[q][field] != 0 for q in VACCINATION_QUEUES & rows.keys()
                             for field in ("messages_ready", "messages_unacknowledged")):
        print("Vaccination messages still pending.", flush=True)
        return False
    return rows.keys() == required and all(
        row["type"] == "quorum" and set(row["members"]) == set(row["online"]) == expected
        for row in rows.values()
    )


if __name__ == "__main__":
    sys.exit(run_fault("F2", "rabbit3", brokers_healthy,
                       "All three replicas online for each vaccination and sensor queue",
                       preflight=lambda: brokers_healthy(require_empty=True)))
