# Runbook AWS Academy

## 1. Aktifkan akun lab dan identitas

1. Login AWS Academy, buka Learner Lab, tekan Start Lab, tunggu indikator siap.
2. Catat sisa kredit dan region yang diizinkan. Konfigurasi awal memakai `us-east-1`.
3. Dari AWS Details, gunakan kredensial sesi sementara pada terminal lokal melalui environment
   `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, dan `AWS_DEFAULT_REGION`.
   Jangan simpan nilai tersebut dalam file proyek atau kirim melalui chat.
4. Periksa identitas dengan AWS STS dan pastikan profil `LabInstanceProfile` tersedia.
   Perbarui kredensial setiap sesi lab baru. Jangan menggunakan akun AWS pribadi sebagai pengganti otomatis.
5. Ganti `app_owner` di `infra` dengan nama lengkap dan student ID yang benar.

## 2. Periksa konfigurasi, validasi, dan rencana

`config/project.json` berisi konfigurasi pilihan pengguna, bukan variant resmi.
Jika dosen memberikan variant, sesuaikan file ini dan kode yang terkait sebelum deploy.
Infrastruktur saat ini secara khusus mengimplementasikan PostgreSQL dan `k3s-fixed-3-nodes`.
Jangan hanya mengganti field database/cluster untuk memilih teknologi lain.

```powershell
terraform -chdir=infra init
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
terraform -chdir=infra test
terraform -chdir=infra plan -out=project.tfplan
```

Periksa lima VM, enam subnet, satu NAT, satu ALB, disk dan bucket sebelum apply.
Plan dan state mengandung secret; keduanya diabaikan Git dan tidak boleh dibagikan.
State lokal memakai penguncian lokal. Batasi izin file ke pemilik proyek dan simpan backup terlindungi.
Jangan menjalankan apply dari dua komputer sekaligus dengan salinan state berbeda.

```powershell
terraform -chdir=infra apply project.tfplan
terraform -chdir=infra output -json platform > build/platform.json
```

Tunggu cloud-init selesai di semua VM. Dari SSM, periksa:

```sh
sudo cloud-init status --wait
sudo test -f /opt/cloud-final/bootstrap-ready
sudo systemctl status k3s  # server; k3s-agent pada agent
sudo systemctl status postgresql  # VM database
```

Jika bootstrap gagal, periksa cloud-init dan journal secara lokal. Jangan membagikan log mentah
sebelum memeriksa adanya kredensial. Bukti bootstrap dan operasi aktual ada di direktori evidence/.

## 3. Build dan deploy aplikasi

Docker daemon harus aktif. Repository perlu memiliki commit agar ada git SHA yang sah.
Ambil `server_id`, `registry`, `files_bucket`, dan `primary_ip` dari output Terraform.

```powershell
.\.venv\Scripts\python.exe -m scripts.release --server-id INSTANCE_ID --registry ECR_REPOSITORY_URL --bucket FILES_BUCKET --db-host PRIMARY_PRIVATE_IP --owner "NAMA (STUDENT_ID)" --sha GIT_SHA_40_KARAKTER
.\.venv\Scripts\python.exe -m scripts.install_monitoring --server-id INSTANCE_ID
```

Release mengambil secret dari SSM di server, membuat Kubernetes Secret melalui stdin,
dan menunggu rollout berhasil. Tidak ada password yang ditanam di manifest atau perintah SSM.
Init container menyalin secret ke tmpfs milik UID 10001 dengan mode 0400.

Periksa lewat Session Manager pada server:

```sh
sudo k3s kubectl get nodes -L topology.kubernetes.io/zone
sudo k3s kubectl -n ci-bryan-final get pods -o wide
sudo k3s kubectl -n ci-bryan-final get hpa
sudo k3s kubectl -n ci-bryan-final rollout status deployment/campus-app
```

URL ALB memakai sertifikat lab self-signed. Untuk pengujian CLI, ekspor sertifikat publik
dari ACM dan gunakan `curl --cacert lab-cert.pem https://ALB_DNS/readyz`.
Gunakan domain dan sertifikat terverifikasi jika ingin menghilangkan peringatan browser.

## 4. Aktifkan CI/CD

1. Buat repository GitHub publik milik sendiri dari kode ini.
2. Tes, pemindaian secret/image/IaC, dan validasi Terraform berjalan pada push/PR.
3. Daftarkan self-hosted runner pada VM lab dengan label `cloud-final`, Linux, Docker dan Python 3.12.
   Runner memakai LabInstanceProfile dan tidak memerlukan access key permanen.
   Gunakan repository milik sendiri; jangan menjalankan kode PR tidak tepercaya pada runner lab.
4. Isi repository variables: `CLOUD_SERVER_ID`, `CLOUD_REGISTRY`, `CLOUD_BUCKET`, `CLOUD_DB_HOST`,
   `CLOUD_APP_OWNER`. Setelah runner siap, set `CLOUD_DEPLOY_ENABLED=true`.
5. Merge/push ke `main` akan build, scan, push ECR, deploy dan memeriksa readiness.

Runner proyek sudah didaftarkan dengan persetujuan pengguna dan deployment main sudah aktif.
Run 49904272632 berhasil sampai deployment. Periksa status runner setelah setiap sesi lab dimulai.

## 5. Bukti operasi

- Upload lampiran; periksa respons redirect ke S3; uji URL segera dan setelah 60 detik.
- Lakukan load test menggunakan `scripts/load_test.py` dan simpan output, metrik HPA serta grafik.
- Rolling update: jalankan trafik terus-menerus saat release commit baru; hitung kegagalan.
- Rollback yang telah diuji: deploy ulang image immutable SHA lama yang sudah dipindai menggunakan renderer saat ini, lalu verifikasi `/info`, readiness dan CRUD. Pertahankan endpoint DB dan secret saat ini. `rollout undo` hanya alternatif; ConfigMap versi aplikasi tidak ikut kembali otomatis, sehingga nilainya harus diselaraskan agar `/info` tidak menampilkan versi yang keliru.
- Bunuh satu pod; buktikan controller membuat penggantinya dan endpoint tetap melayani.
- Drill zone B: hentikan agent B dan standby DB, catat lokasi pod sebelum/sesudah dan dampaknya. Pada drill tercatat, app pod sudah berada di A; migrasi app pod dari B tidak terbukti.
  Jangan menyatakan semua kegagalan zone tertangani: server kontrol dan NAT ada di zone A.
- PostgreSQL: tampilkan replikasi; buktikan `app_ro` ditolak untuk INSERT dan `app_rw` ditolak untuk CREATE TABLE.
- Sebagai admin DB, coba password lemah dan simpan error yang sudah disanitasi.
- Restore logical dump ke database baru; periksa jumlah/baris data dan ukur waktunya.
- Failover DB: stop primary, promote replica (`pg_ctlcluster 14 main promote`), ubah host DB di ConfigMap,
  rollout restart aplikasi; ukur downtime dan kehilangan data. Fence primary lama sebelum menghidupkannya kembali.
  Setelah promote, replica lama menjadi primary baru; rebuild replikasi sebelum drill berikutnya.
- Observability: Prometheus/Grafana hanya internal. Akses melalui SSM port forwarding, bukan public ingress.
- Isi email notifikasi jika diperlukan dan konfirmasi subscription SNS. Buktikan satu alert firing lalu resolving.

## 6. Setelah penilaian

Rekam demo dan simpan bukti sebelum teardown. Bersihkan image ECR dan seluruh versi object bucket
proyek saja, lalu jalankan `terraform destroy`. Hapus snapshot terjadwal dengan tag
`Project=ci-bryan-final` dan `ManagedBy=CloudFinalBackup` setelah memastikan backup tidak dibutuhkan lagi.
Terraform sengaja tidak memaksa penghapusan bucket berisi data.

Periksa semua region yang dipakai untuk VM, volume, snapshot, ALB, NAT, EIP, ECR dan bucket tersisa.
Simpan screenshot hasil pemeriksaan dan penghitung biaya lab. Jangan menghapus resource milik lab/kelas lain.
