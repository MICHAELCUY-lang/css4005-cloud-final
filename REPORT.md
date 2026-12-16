# CSS4005 Final Project Report

**IMPLEMENTATION REPORT - VERIFICATION IN PROGRESS.**
AWS resources and the three-node cluster were deployed. PostgreSQL asynchronous streaming,
password settings and backup timers were verified. The application did not reach Ready:
default pod CIDRs conflicted with the VPC. A tested fix is prepared but not applied because
the Learner Lab session revoked its credentials. Failure drills and monitoring remain pending.
Configuration was selected at the user's request; it is not an instructor-issued personal variant.

## 0. Cover

| Field | Value |
|---|---|
| Student | MICHAEL BRYAN MANDEY - S26078853 |
| Course / stream | CSS4005-ENG1 |
| Track | AWS Academy Learner Lab |
| Region / zones | us-east-1; first two available zones chosen by Terraform |
| Repository | https://github.com/MICHAELCUY-lang/css4005-cloud-final |
| Demo video | Not recorded |
| Submission date | Not submitted |

## 1. Variant applied

These are project choices rather than an official variant. Source: `config/project.json`.

| Field | Chosen value | Implementation / live evidence |
|---|---|---|
| theme | campus-library | APP_NAME in generated ConfigMap; live evidence pending |
| resource_prefix | ci-bryan-final | Terraform tags, names and namespace |
| vpc_cidr | 10.42.0.0/16 | Network module |
| traffic_pattern | steady | HPA; fixed-node capacity plan in ADR-003 |
| rpo | 15 min | Async replication, 10-minute logical backup; measured result pending |
| rto | 30 min | Restore and failover drill pending |
| monthly_budget_usd | 15 | Lab credit counter evidence pending; no AWS Budgets in lab |
| db_engine | postgresql | Two VM roles in compute module and bootstrap |
| clickhouse_required | no | No ClickHouse VM |
| cluster | k3s-fixed-3-nodes | One server and two agents |
| hpa_cpu_target | 60 | Generated HPA |
| password_min_length | 14 | credcheck, app configuration, cloud password CI check |
| password_require_symbol | yes | Same three enforcement paths |
| alert_cpu_pct | 70 | CloudWatch CPU alarms |
| alert_5xx_per_min | 10 | CloudWatch target 5xx alarm |
| backup_retention_days | 7 | S3 lifecycle and snapshot cleanup |

## 2. Architecture

### 2.1 Diagram

See `README.md`. Capture deployed zone names and reconcile the diagram after apply.

### 2.2 Shared responsibility

AWS operates physical infrastructure, virtualization and managed service availability.
The project owner manages guest OS patching, k3s, database installation and permissions,
backup/restore, replication, network policies, secrets, application deployments and costs.
Self-hosting PostgreSQL keeps backup validation, patching and failover under the owner's responsibility.

### 2.3 Architecture Decision Records

Five records are in `docs/DECISIONS.md`: Learner Lab identity, single NAT, fixed k3s,
self-hosted PostgreSQL, and TLS/runtime secrets.

## 3. Networking

| Tier | Zone | CIDR | Default route |
|---|---|---|---|
| public | A | 10.42.0.0/24 | Internet gateway |
| public | B | 10.42.1.0/24 | Internet gateway |
| app | A | 10.42.10.0/24 | One NAT in A |
| app | B | 10.42.11.0/24 | One NAT in A |
| db | A | 10.42.20.0/24 | One NAT in A |
| db | B | 10.42.21.0/24 | One NAT in A |

Security-group references permit internet 80/443 only at the ALB, ALB-to-app port 80,
cluster-private 6443/10250/8472, app-to-DB 5432, and DB-to-DB replication 5432.
DB NACL permits database connections from private tier CIDRs plus ephemeral return TCP traffic.
The security group remains the narrower stateful layer. External DB reachability test: pending.

## 4. Compute, Linux and the Kubernetes cluster

Launch templates and cloud-init are in `infra/modules/compute` and `infra/cloud-init.yaml.tftpl`.
Boot uses instance-role access to SSM; no password value is embedded in user data.
SSM replaces public SSH. Database and app run under postgres and UID 10001 respectively;
k3s and provisioning require root. Automatic security updates are enabled.

Manifests contain two replicas, CPU/memory requests/limits, startup/liveness/readiness probes,
zone spread preferences, ConfigMap, runtime Secret, HPA and disruption budget.
Images use git SHA tags. Node placement across us-east-1a and us-east-1b was verified in
`evidence/cloud-configuration.json`. The corrected pod/service ranges are 10.244.0.0/16
and 10.96.0.0/12; non-overlap is tested. The cluster must be rebuilt with these ranges
before rolling update, rollback and failure drills.

## 5. Load balancing and auto scaling

ALB covers both public subnets and forwards to Traefik on private nodes, with /readyz checks.
HTTP redirects to HTTPS using a self-signed lab certificate. HPA ranges from two to six pods.
Node count is fixed; capacity limits and the control-plane single point of failure are in ADR-003.
Run `scripts/load_test.py` and collect actual graphs, scaling and self-healing evidence: pending.

## 6. Storage

Files and backups use separate S3 buckets with public access blocked, AES256 encryption,
versioning, TLS-only policy and lifecycle rules. Signed attachment URLs expire after 60 seconds.
Database data uses encrypted 16 GiB disks separate from encrypted OS disks.
Snapshots are scheduled hourly with seven-day project-scoped retention.
Versioning, encryption, public-access settings and lifecycle were read back from AWS in
`evidence/cloud-configuration.json`. Live URL-expiry and snapshot evidence: pending.

## 7. Self-hosted database

Ubuntu PostgreSQL 14 is configured as primary and streaming replica on separate private VM subnets.
`admin` owns the schema; `app_rw` has DML and sequence access; `app_ro` has SELECT.
The app does not create schema in cloud deployment. credcheck enforces password length and character rules.
Logical backups use pg_dump every ten minutes and S3 upload; snapshots run hourly.

Streaming replication, replica recovery mode, minimum password length 14, one required symbol,
and three systemd timers were verified on AWS. Restore timing, denied-role actions,
weak-password rejection and measured failover RPO/RTO still need real-cloud tests.

| Responsibility | This self-hosted design | Managed RDS alternative |
|---|---|---|
| Backups | Owner schedules and verifies scripts/snapshots | Service automates configured backups; owner still tests recovery |
| Patching | Owner patches OS, database and extensions | Service manages infrastructure and supported DB maintenance |
| Failover | Operator promotes replica and changes endpoint | Configured multi-AZ service can automate failover |
| Monitoring | Owner installs agents and configures alarms | Built-in service metrics plus owner-defined alerts |
| Cost and effort | VMs/disks plus significant operator time | Managed-service charges, with less infrastructure operation |

The assignment requires self-hosting. A real organization should compare measured workload cost,
availability needs and staffing before choosing a managed database.

## 8. Identity and secrets

Learner Lab forces LabInstanceProfile rather than newly scoped roles. This is a documented least-privilege gap.
An ideal app policy is in `docs/ideal-app-policy.json`; it is explanatory and is not attached in the lab.
SSM SecureString stores generated passwords, app key, cluster join token and Grafana password.
The deployment fetches secrets at runtime; app files use mode 0400 and k3s secret encryption is enabled.
Terraform state remains sensitive despite redaction and gitignore. Rotation plan: ADR-005.
Git-history and image secret scans passed in the completed GitHub CI run recorded below.

## 9. Containers and CI/CD

Dockerfile retains the upstream multi-stage build and non-root runtime.
CI defines lint, tests, Terraform validation/mock tests, gitleaks, Trivy image/IaC scans,
and an optional self-hosted deploy job using the instance profile.
CI passed at https://github.com/MICHAELCUY-lang/css4005-cloud-final/actions/runs/49850513394.
This covers tests, Terraform validation/mock tests, gitleaks, image build, Trivy image and IaC checks.
An earlier run failed because gitignore excluded the secrets module; the root-only ignore rule fixed it.
The image tagged 4afc8bd074fd4b91bac8a28c3f0f20d2fd4389de was scanned and pushed to ECR.
Deployment timed out because of the pod-network conflict. The user approved a dedicated runner,
but registration could not proceed after the lab session revoked credentials.
Deploy-on-main remains disabled until the runner and repository variables exist. Rollback is pending.

## 10. Security checks - findings table

| Check | Finding | Severity | Status |
|---|---|---|---|
| App DB privileges | Template app initialized schema as app_rw | Medium | Cloud mode disables DDL; actual denied-action evidence pending |
| Password configuration | Template required symbols unconditionally | Medium | Symbol requirement now configurable and tested |
| Attachment delivery | Template proxied downloads through app | Requirement gap | S3 presigned redirect implemented; expiry evidence pending |
| IAM | LabRole has more access than an app needs | Medium | Accepted lab restriction; ideal policy documented |
| TLS trust | Self-signed lab certificate | Medium | Accepted lab choice; verified domain/cert needed for public deployment |
| Control plane/NAT | Single failure points in zone A | Availability limitation | Documented; drill supports zone B failure only |
| gitleaks / Trivy | Completed CI checks passed | No blocking finding | CI run 49850513394; one synthetic test fixture is specifically excluded |
| Network / storage review | Bucket settings read back; live network denial tests pending | Pending | Complete end-to-end checks after the session resumes |

## 11. Infrastructure as Code

Modules: network, compute (including external database), storage, secrets and monitoring.
Provider selections are locked in `.terraform.lock.hcl`. State and plan files are ignored by Git.
Terraform validate and one mocked topology test passed locally. AWS resources were provisioned after
the documented Learner Lab adjustments; a clean destroy/apply rebuild has not yet been measured.
Timed destroy/apply rebuild: pending.

## 12. Monitoring and logging

CloudWatch definitions cover ALB traffic, errors and p95 latency, CPU alarms for all five VMs,
unhealthy targets, centralized app/DB logs and a request_id query.
Agents send host memory/disk metrics and the DB timer sends connections/lag/disk metrics.
The private Prometheus/Grafana installer adds Kubernetes/node dashboards and app RED metrics.
Dashboard screenshots, SNS delivery and one firing/resolving alert: pending.

## 13. High availability, Well-Architected and cost

Zone and database failure results: pending. Single server/NAT limitations must remain visible in the defense.

- Operational excellence: infrastructure, deployment and backup procedures are code; live rebuild/drill evidence pending.
- Security: private tiers, references between SGs, encrypted storage, runtime secrets and scans are specified.
- Reliability: replica, backup schedules, pod replicas and probes are specified; actual recovery must be measured.
- Performance efficiency: HPA and resource limits exist; rightsizing awaits load-test data.
- Cost optimization: k3s instead of EKS, single NAT, S3 gateway endpoint, short retention and prompt teardown.
- Sustainability: keep capacity small and avoid running the temporary platform after evidence collection.

Pricing Calculator estimate, actual lab spend, available credit screenshot and teardown proof: pending.
No claim is made that the platform can run continuously within USD 15/month.

## 14. Reflection

The student's own hardest problem, learning and next steps must be written after hands-on operation.
Sources: official assignment/rubric, upstream repository commit recorded in README, k3s/Kubernetes,
AWS/Terraform documentation and credcheck. AI assisted implementation and local verification.
The student must review and understand the source before defense.
