# Milestone 4 experiment log

## E1 baseline on the Windows workstation

Start the existing Milestone 3 pipeline first. Use an otherwise idle pipeline, drain earlier messages and keep the same Docker project name. The reconciliation compares snapshots and assumes the generator is the only writer. Leave existing database volumes in place. Use a separate output directory for every run. Record the Git revision, available disk, workstation memory, Docker limits and whether the load generator shares the machine.

Selected divisor (assumed): k = 20, the lightest Annex A profile, because the student reported 7.9 GiB system memory and a 3.783 GiB Docker limit. Calculated vaccination rate: 611/20 = 30.55 records/s. Calculated sensor rate: 53/20 = 2.65 readings/s. Each ten-minute run targets 18,330 vaccinations and 1,590 sensor readings. Three runs target 54,990 vaccinations in total. Reserve space for SQL ranges and replicated queues as well as the evidence logs. Check free space between runs.

Use the short practice run to verify both streams, resource sampling, acknowledgement logs and reconciliation. For assessed E1, run three 600-second repetitions with the same settings. Record achieved rates, sample counts, p50/p95/p99 successful batch acknowledgement times, error rate, peak CPU/memory, and missing, phantom and duplicate counts for each run. Report all three values and their spread. Compare achieved throughput against offered load and examine backlog before interpreting latency. Label observations Measured, extrapolations Calculated, and hardware/scaling choices Assumed.

## Later experiments

E2 applies the 5/15/10-minute campaign profile then step-stress. E3 mixes 200 dashboard users with ingestion. E4 tests at least three faults including F1 or F5. E5 rolls a component under baseline load. E6 exercises replay and concurrent edits. Annex C also requires 20 acknowledgement-boundary durability trials. Complete reconciliation, the scaling model, the before/after optimisation and the supervised demonstration as specified in the exam.

## AI-use log for this stage

Codex drafted the baseline generator, resource sampler, reconciliation utility and experiment instructions. Record the exact revision you used, any changes you made, how you verified the outputs and your own interpretation when writing the submission.

## Windows results reported by the student, 29 November

Measured: run 1 sent and acknowledged 18,330 records. Reconciliation found 18,330 new rows and passed after draining. Generator elapsed time was 655.35 seconds for a scheduled 600 seconds. Calculated confirmed throughput was 27.97 records/s. Retrieve the per-stream percentiles and sensor totals from this run's summary.json.

Measured: the interrupted second attempt sent 18,330 records, logged 17,965 acknowledgements and ultimately stored 18,320 new rows. Reconciliation passed after database recovery. Calculated: 355 stored records had no logged acknowledgement; 10 sent records had neither an acknowledgement nor a stored row. No complete performance summary was saved. Preserve the run folder and failure report separately from the completed repetitions.

## Evidence to capture after E1

| Experiment | Run profile at k = 20 | Evidence |
| --- | --- | --- |
| E2 | 5-minute ramp, 15-minute plateau at 40.75 records/s, 10-minute decline. Target about 55,000 records. Then test 81.5 and 122.25 records/s for up to five minutes each or until saturation. | Offered and achieved rates by phase, backlog, errors and saturation behaviour |
| E3 | 200 concurrent readers, 70% hot summaries and 30% facility-level reads for 10 minutes under baseline ingestion | Compare write acknowledgement p95 against E1. Implement and verify a scoped facility query before the test. |
| E4 | Select at least three menu faults including F1 or F5. For each, 5 minutes steady load, inject fault, then observe for 5 minutes. | Timestamp injection, first detected symptom, recovery and reconciled outcome |
| E5 | Restart one component at a time over 10 minutes of continued baseline ingestion | Count failed and acknowledged requests and verify records afterwards |
| E6 | Replay 3% of batches once, one 500-record batch three times, and concurrently edit at least 100 children's records | Compare final rows and rejection records with the declared conflict policy |
| D1 | After acknowledgement, hard-stop the handling node, restart and check the batch; repeat at least 20 times | Record acknowledged IDs, node, restart and lookup result for each trial |

Use the same loads for the optimisation comparison. Report measured per-node capacity and calculate nodes for both peak writes and read surge with stated headroom. Record assumptions about linear scaling and limitations of shared host resources. Each experiment needs its own evidence and reconciliation.

## Completed E1 repetitions on Windows

Measured from the student's three 600-second summaries and reconciliations. The interrupted attempt is recorded separately. Error percentage is the share of attempted vaccination records without a client acknowledgement. Percentiles cover successful batch requests.

| Run | Elapsed s | Confirmed records/s | Error % | p50 ms | p95 ms | p99 ms | Sensors confirmed |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 655.3 | 27.97 | 0.000 | 1069 | 3042 | 4716 | 1590 |
| 2 (replacement) | 851.1 | 21.49 | 0.191 | 1411 | 4158 | 7360 | 1590 |
| 3 | 689.5 | 26.53 | 0.218 | 1189 | 2994 | 4185 | 1590 |

Calculated throughput spread was 6.48 records/s from slowest to fastest. All three achieved rates fell below the 30.55 records/s target. The successful-request p95 ranged from 2.994 to 4.158 seconds against the 0.5-second design target. Across the completed runs, all 54,990 sent IDs were newly stored. All 54,915 acknowledged IDs were present; 75 stored records had no logged acknowledgement. The sensor publisher confirmed 4,770 readings. Use the hardware.json and resources.csv files for each run to report CPU and memory alongside these measurements.

## Run the E2 campaign on Windows

Leave the existing M3 pipeline running. From a second PowerShell terminal in the M4 worktree, use `powershell -NoProfile -ExecutionPolicy Bypass -File .\m4_campaign.ps1`. The optional `-Practice` switch uses a shortened schedule. Give the generator exclusive use of the pipeline during generation and reconciliation. Each invocation writes its own E2 folder under evidence. The vaccination queue must drain before comparing the sent and acknowledged IDs with the database. If the reconciliation deadline expires, preserve the report, allow the worker to catch up and rerun m4_reconcile.py against that same E2 folder.

The calculated k=20 plateau is 40.75 vaccination records/s. The campaign lasts 30 minutes; the stress portion can add up to ten minutes. Clock time for database draining is additional. An overloaded generator can deliver fewer records than scheduled. Report achieved counts alongside the planned counts, observed backlog and error behaviour. Report a saturation point only when supported by the evidence.

## National scaling estimate and read-path remeasurement

Measured on one shared Windows host with one ingestion API, a worker, three database replicas and three brokers: completed E1 confirmed 21.49–27.97 vaccination records/s, median 26.53. This measures publisher-confirmed ingestion. Drain time is additional and the experiment did not isolate a single database replica's capacity.

Assumed: one sizing unit is a host-equivalent copy of the measured pipeline. Use 70% of measured throughput to reserve 30% headroom. Assume work can be evenly partitioned across units. Calculated: 815 / (26.53 × 0.70), rounded up, gives 44 host equivalents at the campaign plateau. Using the slowest and fastest E1 rates gives a range of 42–55. These estimates cover intake only. Worker backlog, replication traffic, the hot district and cross-zone latency can increase the requirement. Validate sustained database writes and the latency target independently.

Measured: under mixed ingestion and reads, all 5,600 summary and 2,400 facility requests timed out. Successful read capacity was zero and successful-read p95 is undefined. Assumed: each of 20,500 national users issues one request per ten seconds as in E3, giving a calculated 2,050 requests/s. There is no finite measured sizing estimate from the original run. After remeasurement use ceiling(2050 / (0.70 × successful reads per elapsed second)), conditional on meeting latency objectives and sustaining writes. A client-limited successful test supplies an observed operating point, not maximum capacity.

Optimisation under test: two covering SQL indexes support the district/vaccine/child grouping and facility-filtered aggregation. They add write and disk cost. Apply m4_read_indexes.sql to nidh and repeat m4_concurrent.py with the original reader mix and ingestion profile. Record both dashboard success rates, successful p95 where available, ingestion throughput, errors and reconciliation. Record current data size because prior experiments populated additional rows. Compare observed results before attributing changes to the indexes.
