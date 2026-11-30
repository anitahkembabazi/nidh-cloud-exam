# E5 rolling restart results

Source: Windows run output and acknowledgement-window counts reported by Kembabazi Anitah.

| Restarted node | Records acknowledged from restart request through recovery verification |
| --- | ---: |
| db3 | 1,470 |
| db2 | 1,660 |
| db1 | 3,585 |
| Total | 6,715 |

Each node served SQL again and all three nodes were observed live and available after each restart. The client recorded acknowledgements during all three windows.

Final reconciliation passed. Of 18,330 vaccination records sent, the client logged acknowledgements for 18,245 and the database stored all 18,330. The 85 remaining records were stored without a logged client acknowledgement. The lost, phantom, and logical duplicate lists were empty. These counts are in records. Request-level metrics are recorded separately by the workload.
