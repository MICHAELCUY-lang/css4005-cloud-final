# Evidence index

Dates and timestamps in machine records use UTC. Historical tests describe their own window and application SHA. Latest operational readiness is recorded separately; observations do not guarantee future availability.

| Requirement | Files | Observed result and boundary |
|---|---|---|
| Final deployment | ci-final.json, final-release-watch.json/.csv | Run 49904272632, application SHA 372ebbf; four jobs passed. Six-minute window: 1,772 requests, 0 failed, p95 640 ms. |
| Current recovery | final-readiness.json, cloud-configuration.json | 17 Dec: HTTPS DB/S3 readiness, five running VMs, three Ready nodes, PostgreSQL streaming. |
| Local checks | verification-summary.json, security-validation.json | 28 pytest cases, Ruff, Terraform validation and one mocked topology test. |
| API and storage | http-checks.json | CRUD, identity and S3 signed URL immediate 200 then expired 403; historical release. No signed URL retained. |
| SQL security and backup | database-verification.json | app_rw DDL, app_ro writes and weak password rejected. Encrypted snapshot and logical backup; fresh restore 0.474 s on small database. |
| DB failover | db-failover.json | Fenced promotion and public readiness in 49.578 s. Three rows retained on caught-up async replica. Failback restored original topology. |
| Network isolation | public-db-isolation.json | Both private DB endpoints blocked from public-subnet probe; probe resources removed. |
| Load and scaling | load-test.json/.csv, hpa-samples.json, figures/load-test.png, figures/hpa-scaling.png | 17,478 requests, 1 failure, p95 969 ms. HPA 2 to 6 to 2. Target 200 rps differs from achieved approximately 97 rps. |
| Pod recovery | pod-heal.json, pod-heal-availability.json/.csv | Replacement ready in 11.688 s; 452 requests, 0 failed. |
| Zone-B workload failure | zone-b-drill.json, zone-b-availability.json/.csv | Agent B and standby DB VM stopped then restored. 2,532 requests, 25 failed. App pods already in A; no claim of physical AZ loss or pod migration. |
| Alarm exercise | alarm-drill.json, cloud-operations.json | Additional unhealthy target caused ALARM then OK; SNS actions succeeded. No human subscription/delivery. |
| Metrics and logs | cloud-operations.json, monitoring-verification.json, cloudwatch-series.json, figures/cloudwatch-dashboard.png | Eight alarms, request_id JSON logs, app scrapes, private Grafana health. Dashboard figure uses real exported metrics, not console screenshot. |
| Release investigation | rolling-update.json, graceful-rollout.json/.csv, graceful-rollout-interval.json | Initial 8/278 failures. First transition to preStop: 7/281. Later rollback/forward observation: 0/1,022. Final window above is separate. |
| Rollback | rollback.json | Verified older immutable image SHA and rolled forward again. Current renderer preserves runtime policy/secrets. |
| Maintenance windows | control-recovery.json/.csv, release-availability.json/.csv, ci-rollout-watch.json/.csv | Mixed maintenance recordings retain failures; do not describe them as release-only. |
| Calculator and cost | aws-calculator.json, aws-calculator-table.csv, cost-estimate.json | Public saved Calculator USD 149.35/730 h with illustrative LCU. Manual baseline USD 143.505 excludes variable charges. Local CSV transcribes the verified UI table. |
| Full rebuild constraint | rebuild.json, rebuild-maintenance.json | Two isolated empty-state attempts blocked by Vocareum termination. Exact policy unknown. No successful full rebuild time. |
| Disposable cleanup | rebuild-first-cleanup.json, rebuild-cleanup.json, rebuild-cleanup-verification.json | Reviewed destroys of 92 then 91 resources. Listed resource classes absent afterward. Main deployment retained. |

Security checks are point-in-time results. Runtime credentials, Terraform state/plans, private keys and signed URLs are excluded. Configuration values are student-selected because the personal variant was skipped at the student's request.
