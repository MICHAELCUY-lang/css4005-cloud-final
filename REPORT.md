# CSS4005 Final Project Report

**Operational implementation with measured evidence.** Campus Library was deployed to AWS Academy behind an HTTPS ALB. Tests below distinguish measured outcomes from design targets and untested scenarios. The last operational verification was on 17 December 2026; later demonstrations require an active Learner Lab session. Configuration is a project selection requested by the student, not an instructor-issued personal variant.

## 0. Cover

| Field | Value |
|---|---|
| Student | MICHAEL BRYAN MANDEY, S26078853 |
| Course / stream | CSS4005-ENG1 |
| Platform | AWS Academy Learner Lab, us-east-1 |
| Availability zones | us-east-1a and us-east-1b |
| Repository | https://github.com/MICHAELCUY-lang/css4005-cloud-final |
| Endpoint, when lab is active | https://ci-bryan-final-alb-192347783.us-east-1.elb.amazonaws.com |
| Report date | 18 December 2026; operational evidence uses UTC |
| Last operational verification | 17 December 2026, 18:10 UTC |
| Demo | Resources retained at last check; video omitted |

## 1. Variant applied

The student chose to skip the missing personal variant. Values below are explicit project choices in `config/project.json`. The rubric caps the report at 12/20 when the official variant is ignored; these choices must be reconciled with the instructor's row to remove that assessment gap.

| Field | Chosen value | Implementation / evidence |
|---|---|---|
| theme | campus-library | APP_NAME in /info; config/project.json |
| resource_prefix | ci-bryan-final | Resource names and Project tags |
| VPC | 10.42.0.0/16 | Six subnets, two zones |
| traffic | steady | Measured HTTPS load and HPA samples |
| rpo | 15 min | Logical backup every 10 min; async streaming |
| rto | 30 min | Restore 0.474 s; controlled failover 49.578 s |
| monthly budget | USD 15 | Continuous deployment exceeds this target |
| db_engine | PostgreSQL | Separate primary and replica VMs |
| clickhouse_required | no | Analytics disabled; /info |
| cluster | k3s-fixed-3-nodes | One server, two agents |
| HPA | CPU 60%, 2 to 6 replicas | Actual scale-up and scale-down recorded |
| password_min_length | 14 | credcheck, app checker and CI password test |
| password_require_symbol | yes | credcheck, app checker and CI password test |
| alert_cpu_pct | 70 | Five EC2 CPU alarms, two 5-minute periods |
| alert_5xx_per_min | 10 | ALB target 5xx alarm, two 1-minute periods |
| backup_retention_days | 7 | Object lifecycle and snapshot cleanup |

## 2. Architecture

### 2.1 Diagram

The diagram shows the application path and database replication. The ALB spans both public subnets. Private S3 gateway access, ECR, CloudWatch and SSM support the workload. Pod CIDR is `10.244.0.0/16`; service CIDR is `10.96.0.0/12`.

### 2.2 Shared responsibility

AWS operates facilities, hardware, virtualization and managed service infrastructure. The project owner manages Linux patching, k3s, PostgreSQL, schema permissions, application releases, backup verification, network rules, secret rotation and cost. PostgreSQL runs outside Kubernetes as required. A managed database would reduce infrastructure administration, but recovery testing and data-access policy would still belong to the owner.

### 2.3 Architecture decisions

`docs/DECISIONS.md` records five decisions: Academy identities, one NAT across two zones, fixed three-node k3s, asynchronous self-hosted PostgreSQL, and lab TLS/runtime secrets. Alternatives and consequences accompany each decision. Single-control-plane, single-NAT and monitoring capacity limitations remain explicit.

## 3. Networking

| Tier | us-east-1a CIDR | us-east-1b CIDR | Default route |
|---|---|---|---|
| public | 10.42.0.0/24 | 10.42.1.0/24 | Internet gateway |
| app | 10.42.10.0/24 | 10.42.11.0/24 | NAT in zone A |
| database | 10.42.20.0/24 | 10.42.21.0/24 | NAT in zone A |

Only the ALB accepts internet 80/443. HTTP redirects to HTTPS. Security-group references permit ALB-to-node 80, cluster-private control/kubelet/overlay traffic, app-to-DB 5432 and DB replication 5432. Database NACLs add subnet filtering and ephemeral return ports. All five permanent VMs have private addresses only and use SSM instead of inbound SSH.

| Rule | Source and destination | Protocol / port | Purpose |
|---|---|---|---|
| Public ingress | Internet to ALB SG | TCP 80, 443 | HTTP redirect and HTTPS |
| Ingress path | ALB SG to app SG | TCP 80 | Traefik and readiness checks |
| API | App SG to itself | TCP 6443 | Private Kubernetes API |
| Kubelet | App SG to itself | TCP 10250 | Node and metrics control |
| Host metrics | App SG to itself | TCP 9100 | Prometheus node exporter |
| Overlay | App SG to itself | UDP 8472 | Flannel VXLAN |
| SQL application | App SG to DB SG | TCP 5432 | SQL roles over private network |
| Replication | DB SG to itself | TCP 5432 | Primary/standby traffic |
| ALB egress | ALB SG to app SG | TCP 80 | Restricted backend forwarding |
| Private egress | App and DB SG outbound | All | Updates, AWS APIs and private traffic; internet route uses NAT |

There is no SSH ingress rule. The DB NACL allows inbound 5432 only from the four app/DB /24 subnets, plus TCP 1024–65535 return traffic. Outbound rules permit HTTP/HTTPS for updates, private 5432 and private ephemeral replies. Unmatched traffic is denied. The broad inbound ephemeral rule supports responses to outbound connections; SG state tracking still rejects unsolicited sessions. Exact rules are in `infra/modules/network/main.tf`.

A temporary no-ingress VM in the public subnet attempted TCP 5432 to both database private IPs. Both attempts failed. The VM and its security group were removed afterward. Evidence: `evidence/public-db-isolation.json`. This verifies the tested source tier; it does not substitute for auditing every future network change.

## 4. Compute, Linux and Kubernetes

Terraform launch templates provision Ubuntu 22.04 with cloud-init. The cluster has one t3.medium server (4 GiB) and two t3.small agents (2 GiB each). Two t3.micro VMs host PostgreSQL. Automatic security updates are enabled. App processes use UID 10001, a read-only root filesystem, dropped capabilities, seccomp RuntimeDefault and no service-account token. Kubernetes provisioning and database administration require privileged host access.

The server initially had 2 GiB. Monitoring and control-plane contention justified resizing it to 4 GiB. A maintenance request recording captured 66 failures out of 519 requests during that recovery. A later Terraform metadata refresh restarted four VMs and interrupted a CI attempt. Lifecycle rules now ignore inherited instance user-data and launch-template version drift, and the final plan reported no changes. These maintenance effects are separate from the release test.

The first k3s pod range overlapped the VPC. Rebuilding the three cluster nodes with 10.244.0.0/16 fixed routing; regression tests reject overlapping ranges. Database disks were preserved. This is a measured cluster repair, not evidence of a complete clean destroy/apply of every resource.

The app has two baseline replicas, requests of 100m CPU/128 MiB, limits of 500m/512 MiB, startup/liveness/readiness probes and a PDB with minAvailable 1. Readiness checks database and storage. Zone-spread preferences allow degraded operation when capacity fails. Traefik has two replicas with required zone anti-affinity and a rollout policy allowing one unavailable ingress replica. A pod preStop delay lets endpoint removal propagate before uvicorn shuts down.

The latest scheduling policy groups spread calculations by `pod-template-hash`, preventing old rollout pods from distorting the new revision's zone balance. `DoNotSchedule` enforces maxSkew 1 among eligible zones, and `nodeTaintsPolicy: Honor` excludes failed, untolerated nodes so both replacements can use the surviving zone. Stateless app pods tolerate NotReady/Unreachable NoExecute taints for 60 seconds. The [Kubernetes topology-spread reference](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/) describes these selectors and eligibility rules. Real rollout and failure evidence, rather than configuration alone, checks the result.

## 5. Load balancing and autoscaling

ALB health checks `/readyz` on private nodes. TLS uses a lab self-signed certificate imported into ACM. Automated tests validate the exported public certificate explicitly. Browsers require certificate trust handling. A production deployment needs a domain and trusted certificate.

The selected fixed-three-node variant uses a capacity plan instead of a node autoscaler. Six app replicas request 600m CPU and 768 MiB in aggregate, with combined limits of 3 CPU and 3 GiB. The three nodes provide 6 vCPU and 8 GiB before OS/control-plane reservations. Grafana, Prometheus, ingress and node services also consume capacity; requests are scheduling reservations, while limits can overlap and cause contention. Keep two app replicas under steady load, let HPA target 60% CPU within 2–6, and add/re-size agents through Terraform before raising maxReplicas. CPU alarms at 70% and memory/pending-pod monitoring indicate when to reassess. Fixed node count remains three during HPA tests; no VM scale-out is claimed.

The 180-second test used 64 concurrent workers with a target rate of 200 requests/second. The generator completed 17,478 requests, with 1 failure (0.0057%) and overall p95 latency 969 ms. The achieved throughput was below the configured target; client/network latency and concurrency constrain this closed-loop generator. This test does not establish sustained production capacity or an SLA.

![Measured throughput, latency and errors from the HTTPS load test](evidence/figures/load-test.png)

Forty-one HPA observations show desired replicas rising from 2 to 6 and ready replicas following, then returning to 2 after load ceased and the scale-down stabilization interval elapsed. Nodes remain fixed, so HPA cannot add host capacity.

![Ready and desired replicas measured during scaling and stabilization](evidence/figures/hpa-scaling.png)

## 6. Storage

Separate files and backup buckets enforce block-public-access, AES256 encryption, versioning, TLS-only access and lifecycle retention. Files use a 60-second signed URL. The live attachment test observed redirect 307, immediate object retrieval 200 and expired retrieval 403. Signed URLs and credential values were excluded from evidence.

Five encrypted 12 GiB OS disks and two encrypted 16 GiB database disks separate data from root filesystems. Logical backups run every ten minutes and upload to S3. Snapshot timers run hourly and retain project-tagged snapshots for seven days. Read-back settings and snapshot metadata appear in cloud evidence.

## 7. Self-hosted database

PostgreSQL 14 uses asynchronous streaming between two private VM data disks. `admin` owns the schema, `app_rw` has DML/sequence access and `app_ro` has SELECT. Cloud deployment disables automatic schema creation by the application. Live negative tests rejected app_rw CREATE TABLE, app_ro INSERT and a weak login password. credcheck reports minimum length 14 and at least one special character.

A logical dump restored into a fresh database in **0.474 seconds**, preserving the test marker and the source row count at that point. Logical backup upload and encrypted snapshot creation also passed. This tiny test database does not predict restore time for a larger dataset.

The failover drill checked a caught-up replica, fenced the old primary, promoted the standby, changed the app endpoint and waited for public readiness. Recovery took **49.578 seconds**, below the 1,800-second target. All three rows and the restore marker survived. The observed row loss was zero in this controlled test. Asynchronous replication still permits loss of transactions that have not reached the replica; zero-loss failover is not guaranteed.

Both data directories were preserved before rejoining from fresh base backups. Failback restored primary 10.42.20.10 and replica 10.42.21.10, with one streaming standby and matching row counts. Evidence: `evidence/database-verification.json` and `evidence/db-failover.json`.

| Responsibility | Self-hosted implementation | Managed database alternative |
|---|---|---|
| Backup and recovery | Owner schedules dumps/snapshots and tests restore | Service automates configured backups; owner tests recovery |
| Patching | Owner patches OS, engine and extension | Service handles supported infrastructure/engine maintenance |
| Failover | Operator fences, promotes and changes endpoint | Configured multi-AZ service can automate failover |
| Monitoring | Owner installs agents and metrics | Service provides native metrics; owner configures alerts |
| Cost | VM/storage charges plus operating effort | Service charges with reduced infrastructure administration |

## 8. Identity and secrets

Academy supplies voclabs and LabInstanceProfile. Its permissions exceed application needs, which remains an accepted lab restriction. `docs/ideal-app-policy.json` documents the narrower production policy and is not attached to the lab profile. IMDSv2 is required.

Generated secrets live in SSM SecureString. Instance-role access fetches them at boot or deployment; they do not appear in user data, Git or the image. Kubernetes secret encryption is enabled. An init container copies app secrets into memory-backed storage owned by UID 10001 with mode 0400. Terraform state and local plan files remain sensitive and are ignored by Git. Rotation procedure: create replacement credentials with equivalent grants, update SSM, roll out and verify new connections, then revoke the old account.

## 9. Containers and CI/CD

The upstream multi-stage Dockerfile retains only runtime dependencies and application code under a non-root user. The Python base image uses a digest-pinned public ECR mirror. Official GHCR Gitleaks and public ECR Trivy mirrors avoid the Docker Hub authentication/rate-limit failures observed during implementation.

Push to main runs Ruff, 28 pytest cases, Terraform formatting/validation and one mocked topology test, a complete-history secret scan, image build, CRITICAL image vulnerability scan and CRITICAL IaC scan. A repository-specific runner on agent A uses the lab instance profile to build/scan/push an immutable git-SHA image to ECR and waits for Kubernetes rollout readiness. The student explicitly approved this runner. No permanent cloud access key is stored in GitHub.

Run 49898236707 completed all four jobs successfully after a maintenance-interrupted attempt was rerun. URL: https://github.com/MICHAELCUY-lang/css4005-cloud-final/actions/runs/49898236707. `evidence/ci-success.json` records job timestamps and commit 5b02ca5c05145149a80e5289d5a8222c3360f85b.

The initial release observation recorded **8 failures from 278 requests** in a 60-second interval covering rollout. A preStop endpoint-propagation delay was added afterward. The first transition to that policy still recorded 7 failures from 281 requests while replacing pods without the policy. The following rollback/roll-forward observation recorded 0 failures from 1,022 requests. Finally, CI run **49904272632**, commit **372ebbf4bddefbeb7ee936af21a80d040058967d**, completed all jobs and the six-minute release observation recorded **0 failures from 1,772 requests**, p95 640 ms. These are finite observations, not a guarantee of zero downtime. The full earlier recording spans maintenance and database drills and must not be cited as release-only. See `evidence/ci-final.json`, `evidence/graceful-rollout-interval.json`, `evidence/rollback.json` and `evidence/final-release-watch.json`.

A controlled negative test on the isolated `codex/ci-gate-proof` branch demonstrates a blocked release. [Run 50118084485](https://github.com/MICHAELCUY-lang/css4005-cloud-final/actions/runs/50118084485) failed at pytest; image and deploy jobs were skipped while the secret scan passed. Its single intentionally failing test never entered main. This verifies the dependency gate rather than claiming a vulnerability was found. See `evidence/ci-blocked-release.json`.

The latest application release is [run 50119783462](https://github.com/MICHAELCUY-lang/css4005-cloud-final/actions/runs/50119783462), SHA `0f23d3c9be3547842ea46318316456a64baf4bd3`. All four jobs passed. The 73-second deploy-job window encloses the rollout and overlaps **323 requests, 0 failures**. From deploy start through the end of the recording, **1,229 requests had 0 failures**, p95 921 ms. The entire six-minute recording contains 1,611 requests and two status-0 connection errors; both completed before deploy started, so their cause cannot be assigned to that rollout. See `evidence/ci-zone-policy.json` and `evidence/zone-policy-release-interval.json`.

![ci-bryan-final: successful CI run 50119783462 with all four jobs passing](evidence/figures/ci-success.jpg)

![ci-bryan-final: isolated negative test run 50118084485 blocks image and deployment](evidence/figures/ci-blocked.jpg)

## 10. Security findings

| Check | Finding | Severity | Outcome |
|---|---|---|---|
| DB privilege | Upstream app initialized schema with app_rw | Medium | Cloud schema initialization disabled; live denied-action tests pass |
| Password | Symbols were not configurable in upstream app | Medium | Configurable policy plus server credcheck enforcement |
| Signed files | App proxy did not demonstrate expiry | Requirement gap | S3 redirect and 200-to-403 expiry verified |
| Network | Public-tier access to DB must fail | High if exposed | Both TCP tests blocked; probe resources removed |
| IAM | Lab profile broader than ideal policy | Medium | Documented lab limitation |
| TLS | Lab certificate is self-signed | Medium | Explicit CA validation for tests; public trust remains a limitation |
| Availability | Single control plane and NAT in zone A | Material limitation | No claim of full zone-A tolerance |
| Release | Eight transient failed requests observed | Reliability issue | Added graceful endpoint-propagation delay; repeat observation retained |
| Secret/image/IaC scans | CI passed CRITICAL gates | No blocking result at tested commit | Historical synthetic URL fixture excluded by exact fingerprint only |

Scans are point-in-time checks, not proof that all lower-severity findings or all possible attacks are absent. The cloud DB and object-storage checks complement the scanners.

## 11. Infrastructure as Code

Modules cover network, compute, storage, secrets and monitoring. Provider versions are locked. State and plans stay local and outside the public repository. Terraform validation and mocked topology tests pass. The final read-back plan reported no changes after lifecycle correction.

An Academy service policy denies GetBucketObjectLockConfiguration, called by the provider during bucket refresh. The implementation keeps the policy intact: a narrowly scoped helper handles bucket create/head/tag/delete-empty, while native Terraform resources manage encryption, versioning, public block, lifecycle and TLS-only policy. Ownership and project tags guard destructive helper actions. Non-empty buckets require explicit cleanup.

A full clean rebuild was attempted twice in a separate 10.43.0.0/16 VPC from empty Terraform state, with 105 planned creates. CloudTrail records Vocareum automation terminating disposable instances during apply. The second attempt also failed while all five original VMs were stopped; the exact lab policy is unverified. Therefore no successful full rebuild time is claimed. The two partial environments were removed by reviewed destroy plans (92 and 91 resources). Read-back found no remaining disposable VPC, volume, snapshot, EIP, active NAT, ALB or bucket. The original five VMs returned to running, all three Kubernetes nodes returned Ready, HTTPS readiness passed for DB and S3, and PostgreSQL streaming resumed on 17 December. See `evidence/rebuild.json`, `evidence/rebuild-cleanup-verification.json` and `evidence/final-readiness.json`.

Rebuilding all three k3s nodes earlier while preserving the database demonstrated the cluster-repair path, but does not replace a successful full-environment rebuild. `docs/RUNBOOK.md` gives apply and teardown procedures. Resolving the Academy automation constraint is still required before claiming that rubric item.

An alternative maintenance plan retains the original primary VM/data and both buckets while recreating the three app nodes and standby after the copy test. Its reviewed plan has 13 deletes: four replaceable VMs, three target attachments, five CPU alarms and one dashboard. A fresh logical backup and snapshot succeeded, and the original table checksum covers three rows. This live maintenance has **not** been executed; see `evidence/rebuild-maintenance-plan.json`. Local state is outside Git and the ZIP, with the reviewed NTFS access boundary recorded in `evidence/state-protection.json`.

## 12. Monitoring and logging

CloudWatch centralizes app and PostgreSQL logs with seven-day retention. A real query returned JSON request events containing method, path, status, duration_ms and request_id. The saved request query supports tracing by a chosen ID. Host agents publish memory/disk metrics; database timers publish connections, disk usage and replication heartbeat lag.

CloudWatch dashboards cover ALB requests/5xx/p95, VM CPU, host memory and database metrics. Eight alarms cover CPU on all five VMs plus target errors, p95 latency and unhealthy targets. Alarm and OK actions publish to the project SNS topic. No human email subscription has been configured, so SNS publication must not be described as confirmed email delivery.

The private kube-prometheus-stack installation is deployed, with Prometheus scraping app endpoints and node metrics and Grafana reporting database health OK. Kubernetes dashboards and the campus RED dashboard are installed. Grafana/Prometheus are not publicly exposed. This small monitoring deployment is itself not highly available.

The controlled alarm test used an additional registered target on closed port 18080. It exercised real health-check metrics and removed only the injected target afterward. The alarm changed from OK to ALARM at 20:55:30 UTC and returned to OK at 20:58:30 UTC. CloudWatch recorded successful SNS actions for both transitions. No email delivery is claimed. Evidence: `evidence/alarm-drill.json` and `evidence/cloud-operations.json`.

The final private Grafana API read-back verified seven campus dashboard panels, including app RED, DB status, HPA current/desired replicas and container restarts. Prometheus returned two ready app pods, three Ready nodes, HPA current/desired 2/2 and zero current app container restarts. A separate HTTPS request carrying a unique request_id returned 200 and was matched in centralized logs using the recorded query. See `evidence/monitoring-final.json` and `evidence/request-trace.json`; the query template remains managed by Terraform.

![Custom dashboard exported from actual CloudWatch datapoints, covering load, maintenance and drills](evidence/figures/cloudwatch-dashboard.png)

This chart is an export of metric data, not a console screenshot. ALB target response time excludes client-side network/TLS latency and differs from the load generator's end-to-end timing. Replica heartbeat age includes the heartbeat interval and is not a direct measurement of WAL byte lag. Missing datapoints are not filled with zero.

## 13. High availability, Well-Architected and cost

The zone-B drill stopped agent B and the standby DB VM while the zone-A primary remained active. It simulated failure of workload VMs, not physical loss of all AWS AZ services. The nine-minute request recording measured **25 failures from 2,532 requests**, p95 703 ms. Both VMs were restarted and the node returned Ready. Observations are in `evidence/zone-b-drill.json` and `evidence/zone-b-availability.csv`. Application pods were already on zone A at this drill's start, so it demonstrates continued service and ingress failure impact rather than app-pod migration from B. The control plane and NAT remain in zone A, so the design cannot claim symmetric zone-failure tolerance.

Two subsequent drills began with a real ready app pod in each zone. With the earlier eviction policy, its replacement became Ready in A after 388.765 seconds (55 failures from 2,296 requests). After the per-revision spread policy and 60-second eviction tolerations, the latest drill measured **140.953 seconds** to a ready replacement in A. Its six-minute recording contained **52 failures from 1,362 requests**, p95 2,344 ms. These figures include ingress health-check convergence and VM restart effects, so the drill does not demonstrate uninterrupted service. Both VMs were restarted, primary/standby streaming resumed and app replicas returned to one per zone. See `evidence/zone-reschedule-drill.json`, `evidence/zone-reschedule-availability.csv` and the preserved `evidence/zone-reschedule-initial.json`.

A separate pod deletion test measured a new ready replacement in **11.688 seconds**, with **0 failures from 452 requests** during its 90-second availability recording. Evidence: `evidence/pod-heal.json` and `evidence/pod-heal-availability.csv`.

**Operational excellence.** Terraform modules, guarded SSM commands and CI gates make changes repeatable. The runbook records restore, fencing and rollback steps, and the negative CI test shows a failed check blocks downstream jobs. Full clean rebuild timing remains unproven under the documented lab constraint; the maintenance alternative has been prepared rather than claimed as executed.

**Security.** Private tiers, SG references, DB NACLs, encrypted disks/buckets and runtime secrets reduce exposure. Live denied SQL actions and the public-tier DB probe test the controls rather than relying only on configuration. Gitleaks and Trivy complement these checks. The broader LabInstanceProfile is an accepted lab exception with an ideal policy supplied; self-signed TLS still requires explicit trust handling.

**Reliability.** Two app replicas, ingress in two zones, a streaming standby and actual restore/failover drills provide several recovery paths. The caught-up standby retained all three test rows during a 49.578-second failover. Zone-A control-plane/NAT loss remains unsupported, monitoring is not redundant, and asynchronous WAL delivery can lose outstanding writes. Application node failures therefore need separate evidence from database failover.

**Performance efficiency.** The measured load test completed 17,478 requests, with HPA scaling from two to six pods and back. Observed memory contention justified a larger control-plane VM. The fixed-node capacity plan distinguishes pod scaling from VM scaling, and the new scheduling policy limits rollout imbalance. Production sizing would need longer runs and a generator that can sustain its target rate.

**Cost optimization.** Applied choices include one NAT instead of two, an S3 gateway endpoint, small database VMs and short log/backup retention. Self-managed k3s avoids a separate EKS control-plane charge. These choices reduce expense but also reduce redundancy. The Calculator baseline still exceeds USD 15/month, so a short demonstration period and teardown after grading are necessary to limit Academy credit use.

**Sustainability.** HPA scale-down removes idle app replicas, while small DB VMs and short retention reduce allocated capacity and stored data. Fixed VMs continue consuming resources after pods scale in, so lab shutdown and final teardown matter more than pod count alone. Reuse the same environment for rehearsals and retain sanitized evidence instead of keeping duplicate test environments running.

At published us-east-1 on-demand rates and 730 hours/month, the baseline is **USD 143.505/month**, before LCU usage, transfer, S3/ECR, logs, snapshots, surplus T3 CPU credits and tax. One illustrative ALB LCU adds USD 5.84/month. The [saved AWS Pricing Calculator scenario](https://calculator.aws/#/estimate?id=7cda3b8b308b694be85f02be332f33e29b80e76e) shows **USD 149.35/month** after per-service rounding and includes that illustrative LCU. It assumes 1 GB/hour processed by the ALB, not a prediction of actual traffic. The quote aggregates the 92 GB storage capacity; the physical deployment has seven volumes. The VPC form required Regional NAT inputs even for the zonal NAT estimate; those input placeholders are explicitly labelled as undeployed in its description. The quoted VPC subtotal is USD 43.80, matching one zonal NAT plus three IPv4 addresses; no extra regional NAT is deployed. Native Calculator downloads were not retrievable; the verified public share link and a local transcription of its UI table are supplied in evidence/aws-calculator.json and evidence/aws-calculator-table.csv. Both estimates assume no Free Tier discount and exceed the chosen USD 15 continuous-month target. Academy credit supports limited lab operation, not an unlimited free deployment.

| Baseline component | USD/month |
|---|---|
| One t3.medium control plane | 30.368 |
| Two t3.small agents | 30.368 |
| Two t3.micro database VMs | 15.184 |
| One NAT gateway, hours only | 32.850 |
| ALB, hours only | 16.425 |
| Three public IPv4 addresses, assumed minimum | 10.950 |
| 92 GiB gp3 | 7.360 |
| Total before variable charges | 143.505 |

On 16 December, the Academy page showed **USD 30.10 used of USD 50**, leaving USD 19.90. This is cumulative account credit use and cannot all be attributed to this project. `evidence/cost-estimate.json` records the scope and rates. Sources: [AWS EC2 rightsizing price examples](https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/right-size-selection.html), [VPC pricing](https://aws.amazon.com/vpc/pricing/), [ALB pricing](https://aws.amazon.com/elasticloadbalancing/pricing/) and [AWS gp3 pricing example](https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/ebs-migrate-gp2-gp3.html).

Keep the deployment only for the required demonstration period. After grading, remove the dedicated runner, empty only project buckets/ECR, destroy Terraform resources and delete project backup snapshots. Verify no project ALB, NAT/EIP, VM, volume, image or bucket remains. Teardown has not been executed; the live environment is retained for defense. Record the required demo first if tearing down before defense.

## 14. Reflection and disclosure

The most consequential implementation issue was the overlap between the original k3s pod range and the VPC. Separating address spaces resolved routing rather than weakening probes or network controls. Monitoring contention also demonstrated why instance sizing needs observed memory and readiness data. The metadata-triggered restart showed that an in-place Terraform update can still interrupt a service, and led to a lifecycle correction.

Recovery testing distinguished a backup file from a usable restore and a configured standby from a working failover. The measured 49.578-second promotion and restored marker provide concrete evidence, while the small database and caught-up replica limit what can be generalized. The next production changes would be redundant control-plane/egress capacity, scoped workload identity, trusted TLS, monitoring redundancy and automated fenced DB failover.

AI assisted implementation, troubleshooting, documentation and test automation. The student must review the repository, repeat the demonstration and explain the decisions during oral defense. This report does not claim an instructor-issued variant, unmeasured clean rebuild, human SNS delivery, or completed teardown. Sources include the supplied assignment/rubric, the official campus-app template at commit 2130e2b56864c4f24a1c8f9594def5a1977ad043 and the linked provider documentation.
