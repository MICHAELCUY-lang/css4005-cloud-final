# Architecture Decision Records

Status: diterapkan pada AWS Academy; bukti dan batas pengujian dijelaskan dalam REPORT.md.

## ADR-001: AWS Academy dan role bawaan

Konteks: pengguna memiliki Learner Lab dan meminta penggunaan fasilitas gratis.
Keputusan: gunakan `us-east-1`, LabInstanceProfile, SSM SecureString dan SSM Session Manager.
Alternatif: akun AWS pribadi atau GCP memerlukan pengaturan billing dan kredensial berbeda.
Konsekuensi: tidak membuat IAM user/role; hak LabRole lebih luas daripada kebutuhan aplikasi.
Laporan harus memuat kebijakan ideal yang lebih sempit dan bukti penghitung kredit lab.
Kredit tetap berkurang saat resource berjalan; tidak ada klaim bahwa infrastruktur ini gratis tanpa batas.

Hasil deployment: role sesi bernama `voclabs` menyediakan `LabInstanceProfile`.
Service control policy menolak `s3:GetBucketObjectLockConfiguration` yang dipanggil
provider Terraform saat refresh bucket. Bucket dipertahankan, kemudian lifecycle-nya
dikelola `terraform_data` dan helper dengan API create/head/tag/delete-empty yang diizinkan.
Enkripsi, pencegahan akses publik, versioning, policy TLS dan lifecycle tetap dikelola
resource Terraform native. Tidak ada upaya mengubah atau melemahkan policy lab.

## ADR-002: Dua zone dengan satu NAT

Konteks: private subnet perlu mengunduh paket dan menghubungi AWS API.
Keputusan: enam subnet di dua zone, satu NAT di public subnet zone A, dan endpoint gateway S3.
Alternatif: dua NAT memberi pemisahan kegagalan lebih baik dengan biaya lebih tinggi;
public IP pada node mengurangi biaya tetapi menyimpang dari persyaratan jaringan private.
Konsekuensi: trafik S3 melewati gateway endpoint; egress zone B dapat menambah biaya lintas zone.
Gangguan zone A memutus egress private tier sampai NAT/routing dipulihkan.

## ADR-003: k3s fixed tiga node

Konteks: tugas memerlukan Kubernetes lintas zone; managed control plane menambah penggunaan kredit.
Keputusan: satu server dan dua agent pada tiga VM, aplikasi minimal dua replika dan HPA 60%.
Alternatif: EKS, autoscaled agents, atau tiga server dengan embedded etcd.
Konsekuensi: pod dapat bertambah dari dua ke enam; node tidak otomatis bertambah.
Kapasitas awal tiga VM ber-RAM 2 GiB. Server kemudian menjadi t3.medium 4 GiB setelah
monitoring dan control plane mengalami contention. Agent tetap t3.small 2 GiB.
Permintaan aplikasi 100m CPU/128 MiB per pod. Pengukuran menunjukkan HPA 2 ke 6 lalu kembali 2.
Kegagalan server kontrol menghentikan penjadwalan baru walaupun pod yang sudah berjalan dapat tetap melayani.
Drill zone B membuktikan skenario yang didukung, bukan toleransi terhadap setiap kegagalan zone.

## ADR-004: PostgreSQL mandiri, disk terpisah dan replikasi asynchronous

Konteks: rubrik melarang RDS dan penempatan database di Kubernetes.
Keputusan: dua VM database private pada zone berbeda, disk data EBS terenkripsi,
streaming replication, logical backup 10 menit, snapshot per jam dan retensi tujuh hari.
`credcheck` menegakkan password di server; `admin` memiliki schema dan app_rw hanya DML.
Alternatif: synchronous replication mengurangi kehilangan data tetapi dapat menahan write saat replica gagal.
Konsekuensi: async replication dapat kehilangan transaksi yang belum direplikasi.
RPO 15 menit dan RTO 30 menit merupakan target desain. Drill failover terukur 49,578 detik,
0 baris hilang pada standby yang sudah menyusul; ini tidak menjamin RPO nol pada crash mendadak.
Operator bertanggung jawab atas patching, failover, restore dan verifikasi backup.

## ADR-005: TLS lab dan secret pada runtime

Konteks: belum ada domain maupun sertifikat publik, dan secret tidak boleh masuk repository/image/user data.
Keputusan: ALB menggunakan sertifikat self-signed yang diimpor ke ACM; HTTP diarahkan ke HTTPS.
Secret dibuat sebagai SSM SecureString dan diambil melalui instance role saat boot/deploy.
Alternatif: domain milik sendiri dan sertifikat ACM terverifikasi cocok untuk penggunaan publik nyata.
Konsekuensi: browser memperingatkan trust certificate. Terraform state tetap menyimpan material sensitif
dan harus dilindungi; flag sensitive atau gitignore tidak mengenkripsi state.
Rencana rotasi app_rw: buat akun pengganti dengan grant sama, simpan secret baru, rollout bertahap,
verifikasi koneksi, lalu cabut akun lama setelah semua pod memakai kredensial baru.
