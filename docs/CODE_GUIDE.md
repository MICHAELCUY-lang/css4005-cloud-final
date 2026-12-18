# Panduan memahami source sebelum defense

Identitas: MICHAEL BRYAN MANDEY, S26078853, CSS4005-ENG1. Gunakan panduan ini sambil membuka file aslinya; penguji dapat meminta penjelasan baris apa pun. AI membantu menyiapkan proyek, sedangkan jawaban lisan harus berasal dari pemahaman mahasiswa.

## Alur satu request

1. Pengguna membuka HTTPS pada ALB. Listener 80 mengarahkan ke 443; target health check memanggil `/readyz`.
2. ALB mengirim ke port 80 private node, lalu Traefik memilih Service `campus-app`. Service memilih pod berdasarkan label, bukan IP pod yang tetap.
3. Pod menjalankan FastAPI sebagai UID 10001. Middleware membuat/meneruskan `request_id` dan mencatat durasi/status dalam JSON.
4. Query memakai koneksi `app_rw` ke PostgreSQL di VM primary. Aplikasi hanya melakukan DML; pembuatan schema oleh aplikasi dimatikan.
5. Lampiran masuk ke S3 privat. Endpoint download memberi redirect ke signed URL yang berlaku 60 detik.
6. `/healthz` memeriksa proses; `/readyz` memeriksa DB dan storage. Karena itu health dan readiness dapat memberikan hasil berbeda.

## Peta file aplikasi

| File | Hal yang perlu dijelaskan |
|---|---|
| app/main.py | Pembuatan aplikasi, lifecycle koneksi, endpoint CRUD, health/readiness, metrics dan signed download |
| app/config.py | Environment dan alternatif `*_FILE`; password dimasukkan ke URL dengan encoding, tidak dicetak |
| app/db.py | Engine SQLAlchemy, inisialisasi schema opsional, parameter SQL dan transaksi |
| app/storage.py | Backend local/S3/GCS, penyimpanan object dan pembuatan signed URL |
| app/security.py | Panjang dan simbol password menurut konfigurasi; bukan pengganti penegakan policy DB |
| app/logs.py | Log JSON, request_id dan durasi untuk penelusuran request |
| app/analytics.py | Integrasi ClickHouse opsional, dimatikan pada konfigurasi proyek ini |
| app/sql/ | Contoh schema/grant PostgreSQL, MySQL dan ClickHouse dari template. Cloud ini memakai PostgreSQL melalui bootstrap |

## Membaca manifest dari awal sampai akhir

Buka `scripts/render_deploy.py` dan ikuti urutan objek yang dikembalikan fungsi `render`.

1. Validasi image menuntut tag git SHA penuh; `latest` ditolak agar release bisa ditelusuri dan di-rollback.
2. Label aplikasi dipakai konsisten oleh Deployment, Service, penyebaran pod dan monitoring.
3. ConfigMap menyimpan identitas, versi, hostname DB, nama bucket dan policy. Nilai password tidak masuk ConfigMap.
4. Namespace menerapkan Pod Security `restricted`. ServiceAccount tidak memasang token API otomatis.
5. Deployment meminta dua replika, maxSurge 1 dan maxUnavailable 0. Replika lama tetap tersedia sampai pengganti Ready.
6. `pod-template-hash` membatasi perhitungan penyebaran pada revisi yang sama. MaxSkew 1 membagi pod di dua zona; `nodeTaintsPolicy: Honor` membuat node gagal tidak memaksa pod tetap menunggu zona tersebut.
7. Toleransi NoExecute 60 detik mempercepat penggantian pod stateless setelah node NotReady/Unreachable. Deteksi kegagalan node dan waktu startup masih menambah waktu pemulihan.
8. Init container menyalin secret ke emptyDir dalam memori dan mengubah mode menjadi 0400. UID/GID 10001 dapat membaca file yang diperlukan.
9. Requests menentukan reservasi scheduler. Limits membatasi penggunaan, sehingga HPA CPU dihitung terhadap requests dan tidak menambah VM.
10. Startup probe memberi waktu boot. Liveness menangani proses macet, sedangkan readiness mengeluarkan pod yang belum bisa melayani dependency.
11. preStop 10 detik memberi waktu propagasi endpoint sebelum server berhenti. Hasil trafik terukur tetap diperlukan untuk menilai dampaknya.
12. Service mengelompokkan pod; Ingress meneruskan ke Service; HPA mengubah jumlah replika; PDB minAvailable 1 membatasi gangguan sukarela.

PDB tidak menjamin dua pod selamat dari kerusakan VM mendadak. Penyebaran zona tidak membuat database, NAT atau control plane otomatis redundant.

## Terraform dan bootstrap

| Bagian | Penjelasan |
|---|---|
| infra/main.tf | Menghubungkan konfigurasi pilihan proyek, provider terkunci, modul dan output ID/endpoint yang tidak berisi secret |
| modules/network | Enam subnet, IGW, satu NAT, endpoint S3, SG dengan referensi dan NACL DB |
| modules/compute | Lima VM dari launch template; tiga node k3s dan dua DB. Disk OS/data terenkripsi. User data berisi kode/konfigurasi, tidak berisi password |
| modules/secrets | Password acak ke SSM SecureString. Material sensitif tetap berada dalam state lokal, meskipun output tidak menampilkannya |
| modules/storage | Bucket privat/versioning/lifecycle/enkripsi dan registry ECR. Helper bucket menjaga fallback terhadap pembatasan provider di Academy |
| modules/monitoring | Log groups, delapan alarm, SNS, dashboard dan query request_id |
| infra/cloud-init.yaml.tftpl | Memasang dependency, menulis bootstrap, mematikan SSH publik dan menjalankan provisioning |
| infra/bootstrap.py | Role server/agent/primary/replica mengambil SSM melalui instance profile. Mengatur k3s/ECR credential provider, PostgreSQL/grants/credcheck dan systemd timers |
| infra/backup.py | Logical dump, upload S3, snapshot ber-tag dan cleanup retensi, serta metrik koneksi/replication heartbeat |

Pada PostgreSQL, jelaskan `admin` sebagai pemilik schema, `app_rw` untuk DML dan sequence, `app_ro` untuk SELECT, serta `replication` untuk WAL streaming. `pg_basebackup` membangun standby. Promosi tanpa fencing dapat menghasilkan dua primary. Replication asynchronous tetap dapat kehilangan write yang belum sampai.

## CI dan script operasi

`.github/workflows/ci.yml` menjalankan test dan Gitleaks lebih dahulu. Image/Trivy menunggu keduanya. Deployment menunggu semua gate, hanya pada push main, lalu memakai runner khusus repository. `release.py` memakai temporary Docker auth, image SHA immutable dan SSM untuk rollout. Secret aplikasi diambil di VM saat deploy, bukan disimpan sebagai access key permanen di GitHub.

| Kelompok script | Kegunaan |
|---|---|
| variant, preflight, cloud_status, control_health | Validasi konfigurasi dan akses/health tanpa menampilkan credential |
| render_deploy, release, deploy_existing | Membuat manifest, merilis image, atau memakai kembali image yang telah dipindai |
| setup_ci_runner, github_api, github_repository, ci_status, ci_diagnostics | Runner repository, API GitHub dan bukti pipeline |
| load_test, http_checks, plot_evidence, monitoring_chart | Trafik HTTPS, CRUD/signed URL, serta grafik dari data mentah |
| db_failover_drill, alarm_drill, node_failure_drill, zone_reschedule_drill, verify_public_isolation | Drill yang mempunyai guard Project dan menyimpan pengukuran nyata |
| collect_evidence, collect_cloud_evidence, final_verification | Pembacaan status, log/metric dan bukti konfigurasi tersanitasi |
| repair_bootstrap, rebuild_cluster, inspect_bootstrap, cancel_control_tasks | Pemulihan/diagnostik yang dipakai saat pembangunan; periksa scope sebelum menjalankan |
| rebuild_proof, cleanup_rebuild, run_rebuild_validation | Percobaan salinan terisolasi dan cleanup dengan guard prefix/tag |
| complete_rebuild_cycle | Rencana pemeliharaan empat VM yang belum disetujui. Memerlukan flag eksplisit; jangan jalankan sebelum persetujuan penghapusan VM utama |
| export_report, export_cost_record, package_submission | Menghasilkan PDF, catatan Calculator dan ZIP dengan manifest hash, tanpa state/credential |
| infra/*drill*, observe_monitoring, sample_cluster, pod_heal | Payload operasi di VM melalui SSM. Output dibatasi ke bukti yang diperlukan |

Branch `codex/ci-gate-proof` sengaja berisi satu tes gagal untuk menunjukkan gate menahan image/deploy. Branch itu tidak digabung ke main. Jelaskan konteksnya saat menunjukkan run merah.

## Latihan singkat

Buka satu request_id, tunjukkan lognya, lalu jelaskan path ALB–Service–pod–DB. Tunjukkan satu grant yang ditolak, satu signed URL yang kedaluwarsa, dan perbedaan RPO/RTO. Terakhir, buka renderer dan jelaskan sendiri mengapa policy penyebaran tetap memungkinkan recovery ke zona yang tersisa.
