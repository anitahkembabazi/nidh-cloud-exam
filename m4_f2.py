"""E4 F2: stop one local RabbitMQ replica during baseline ingestion."""
import json
import sys

from m4_f1 import docker, run_fault
from m4_reconcile import VACCINATION_QUEUES


def brokers_healthy():
    expected = {"rabbit@rabbit1", "rabbit@rabbit2", "rabbit@rabbit3"}
    required = VACCINATION_QUEUES | {"sensors.temperature"}
    data = docker("exec", "cloud_exam-rabbit1-1", "rabbitmqctl", "-q", "--formatter",
                  "json", "list_queues", "name", "type", "members", "online")
    rows = {row["name"]: row for row in json.loads(data) if row["name"] in required}
    return rows.keys() == required and all(
        row["type"] == "quorum" and set(row["members"]) == set(row["online"]) == expected
        for row in rows.values()
    )


if __name__ == "__main__":
    sys.exit(run_fault("F2", "rabbit3", brokers_healthy,
                       "All three replicas online for each vaccination and sensor queue"))
