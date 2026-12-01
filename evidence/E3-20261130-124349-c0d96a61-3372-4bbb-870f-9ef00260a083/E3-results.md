# E3 — Concurrent dashboard users and clinic uploads

During the 10-minute dashboard workload, 200 simulated users attempted
5,600 summary reads and 2,400 facility reads. None returned successfully
to the clients. Dashboard p95 latency was therefore unavailable.

Clinic clients attempted 18,330 vaccination records. They received
confirmation for 3,690 records; 2,928 five-record batch requests timed out.
After the queues drained, reconciliation found all 18,330 records stored,
with zero missing acknowledged records, phantom records, or duplicate doses.

Successful vaccination requests had a p95 of 894 ms. This excludes timeouts.
Ingestion elapsed time was 3,744 seconds, extending beyond the 10-minute
dashboard workload. All 1,590 sensor readings received publisher confirmation.
