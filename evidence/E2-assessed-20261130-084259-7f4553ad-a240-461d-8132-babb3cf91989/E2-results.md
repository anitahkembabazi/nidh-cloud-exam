# Milestone 4 — E2 campaign burst

The campaign sent 39,997 synthetic vaccination records. The client logged
39,877 acknowledgements. After the queues drained, all 39,997 records were
present in the database, including the 120 without a logged acknowledgement.
Reconciliation passed with zero lost acknowledged records, zero unexpected
records, and zero duplicate logical doses.

The run detected saturation during the 2× stress step. The target was
81.5 records/s. The client offered 43.03 records/s and confirmed 42.69
records/s during that step. The script stopped before the 3× step.

Three queue readings timed out: one during the plateau and two during decay.
The phase measurements are in phases.csv and the integrity check is in
reconciliation.json.
