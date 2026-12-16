# Campus Library Cloud Platform

Proyek final CSS4005 menggunakan aplikasi `campus-app` resmi, AWS Academy Learner Lab,
Terraform, k3s, PostgreSQL primary/replica, S3, ECR, dan SSM Parameter Store.

**Status: infrastruktur AWS dan replikasi database terverifikasi; aplikasi belum Ready.**
CIDR bawaan pod k3s bertabrakan dengan VPC. Perbaikan dan tes regresinya sudah dibuat,
tetapi belum diterapkan karena sesi lab membatalkan kredensial sementara.
CI GitHub untuk tes, scan secret, build image, dan scan image/IaC sudah lulus.
Drill failover, biaya aktual, dan bukti aplikasi berjalan masih perlu diselesaikan.
Konfigurasi dalam `config/project.json` dipilih untuk proyek ini atas permintaan pengguna,
bukan personal variant resmi dosen. Pemilik: MICHAEL BRYAN MANDEY (S26078853), CSS4005-ENG1.

## Arsitektur yang dikodekan

```mermaid
flowchart TB
  U[Pengguna HTTPS] --> ALB[Application Load Balancer]
  subgraph AWS[VPC 10.42.0.0/16]
    subgraph A[Availability Zone A]
      PA[Public 10.42.0.0/24: ALB dan satu NAT]
      S[App 10.42.10.0/24: k3s server dan agent A]
      DB1[DB 10.42.20.0/24: PostgreSQL primary]
    end
    subgraph B[Availability Zone B]
      PB[Public 10.42.1.0/24: ALB]
      W[App 10.42.11.0/24: k3s agent B]
      DB2[DB 10.42.21.0/24: PostgreSQL replica]
    end
    ALB --> S
    ALB --> W
    S --> DB1
    W --> DB1
    DB1 -->|Streaming replication| DB2
    S --> S3[S3 privat: lampiran dan backup]
    W --> S3
    ECR[ECR: image dengan tag git SHA] --> S
    ECR --> W
    SSM[SSM SecureString dan Session Manager] --> S
    SSM --> W
  end
```

- Lima VM privat: tiga `t3.small` untuk k3s dan dua `t3.micro` untuk database.
- CIDR pod yang telah diperbaiki: `10.244.0.0/16`; service: `10.96.0.0/12`.
- Tidak ada public IP atau port SSH pada VM. Akses administrasi menggunakan SSM.
- Database tetap di luar Kubernetes; disk data terenkripsi terpisah dari OS.
- Satu NAT dipakai kedua zone. Kontrol Kubernetes menggunakan satu server.
  Keduanya merupakan keterbatasan ketersediaan yang dijelaskan dalam ADR.
- IAM menggunakan `LabInstanceProfile`; tidak membuat IAM user atau role baru.
- TLS lab menggunakan sertifikat self-signed. Browser akan menampilkan peringatan.
- S3 privat, versioning, lifecycle; tautan unduhan lampiran berlaku 60 detik.
- Logical backup setiap 10 menit, snapshot per jam, retensi tujuh hari.

## Menjalankan pemeriksaan lokal

PowerShell, dari direktori proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app scripts tests
.\.venv\Scripts\ruff.exe format --check app scripts tests
terraform -chdir=infra init -backend=false
terraform -chdir=infra validate
terraform -chdir=infra test
```

Tes Terraform menggunakan provider tiruan dan tidak membuat resource AWS.
Petunjuk aplikasi asli dan Docker Compose ada dalam [README template](docs/UPSTREAM_README.md).
Compose adalah lingkungan lokal; arsitektur cloud tidak menggunakan database di container.

## Deployment AWS Academy

Repository: [MICHAELCUY-lang/css4005-cloud-final](https://github.com/MICHAELCUY-lang/css4005-cloud-final).
Ikuti [runbook deployment](docs/RUNBOOK.md). Mulai Learner Lab terlebih dahulu,
periksa sisa kredit, lalu gunakan kredensial sesi sementara pada terminal lokal.
Jangan menaruh kredensial di chat, repository, `.env` yang dibagikan, atau image.

Terraform membuat ALB, NAT, lima VM, storage, registry, secret, dan monitoring.
Resource menghabiskan kredit lab selama hidup. Jangan menjalankan platform 24/7
dengan menganggap batas proyek USD 15 akan menghentikan pemakaian secara otomatis.
Learner Lab tidak menyediakan AWS Budgets; screenshot penghitung kredit menjadi buktinya.

## Struktur

| Lokasi | Fungsi |
|---|---|
| `app/` | Aplikasi FastAPI resmi dengan penyesuaian password, schema initialization, signed URL |
| `config/project.json` | Satu sumber konfigurasi proyek pilihan pengguna |
| `infra/modules/` | Network, compute/database, storage, secrets, monitoring |
| `infra/bootstrap.py` | Startup Linux, k3s, replikasi dan hardening database |
| `infra/backup.py` | Backup, snapshot dan metrik DB melalui systemd timer |
| `scripts/render_deploy.py` | Manifest Deployment, HPA, probes, zone spreading, PDB |
| `scripts/release.py` | Build, scan, push ECR dan deploy melalui SSM |
| `scripts/install_monitoring.py` | Prometheus/Grafana privat dan dashboard aplikasi |
| `.github/workflows/ci.yml` | Tes, scan secret/image/IaC, validasi Terraform, deployment bersyarat |
| `docs/` | Runbook, keputusan arsitektur, checklist bukti |
| `REPORT.md` | Draf laporan dengan status bukti yang belum dikumpulkan |

## Asal kode dan referensi

Template: [weeebdev-edu/css4005-final-project](https://github.com/weeebdev-edu/css4005-final-project),
commit `2130e2b56864c4f24a1c8f9594def5a1977ad043`.
Instruksi/rubrik berasal dari [folder tugas dosen](https://drive.google.com/drive/folders/11zghe3L-_XIoirLv9z6myDC7Qx8KS3Wn).
Penegakan password PostgreSQL memakai [credcheck](https://github.com/HexaCluster/credcheck).
Konfigurasi mengikuti dokumentasi [k3s](https://docs.k3s.io/installation/configuration),
[Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/), dan
[topology spread](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/).
AI digunakan untuk membantu implementasi dan pemeriksaan; pemilik proyek tetap perlu memahami
setiap file sebelum presentasi dan ujian lisan.

Hasil CI yang teramati: [run lulus](https://github.com/MICHAELCUY-lang/css4005-cloud-final/actions/runs/49850513394).
Langkah pemulihan sesi dan pekerjaan tersisa: [status pengerjaan](docs/STATUS.md).
