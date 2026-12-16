# Status pengerjaan

Pemilik: MICHAEL BRYAN MANDEY, S26078853, CSS4005-ENG1.
Status ini menyatakan hasil yang benar-benar diperiksa, bukan checklist kelulusan final.

## Sudah terverifikasi

- Repository publik dibuat dari template dosen: https://github.com/MICHAELCUY-lang/css4005-cloud-final.
- Terraform membuat VPC, enam subnet, NAT, ALB HTTPS, lima VM privat, ECR, bucket,
  secret SSM, log groups, alarm dan dashboard CloudWatch.
- Tiga node k3s sempat Ready pada dua zone; semua VM tanpa public IP dan memakai SSM.
- PostgreSQL primary dan replica menunjukkan streaming asynchronous dan recovery mode pada replica.
- Pengaturan password server: panjang minimum 14 dan minimal satu simbol.
- Timer logical backup, snapshot dan metrik database tersedia.
- Bucket menunjukkan versioning, enkripsi, lifecycle dan seluruh public-access blocks aktif.
- Uji Docker dengan PostgreSQL nyata lulus: readiness, CRUD, attachment, non-root,
  root filesystem read-only dan penolakan DDL oleh app_rw.
- Tes lokal: 28 lulus; satu tes topologi Terraform dengan provider tiruan lulus.
- GitHub CI tes, gitleaks, build dan pemindaian image/IaC lulus pada run 49850513394.
- Image aplikasi yang telah dipindai tersedia di ECR dengan tag
  `4afc8bd074fd4b91bac8a28c3f0f20d2fd4389de`.

## Penyebab pekerjaan cloud tertahan

Sesi Learner Lab mencabut kredensial melalui policy `voc-cancel-cred`.
Ini memblokir EC2 dan SSM sampai pengguna memulai sesi lab dan memperbarui kredensial lokal.
Halaman AWS Academy meminta login kembali. Jangan kirim credential atau password melalui chat.

Perbaikan CIDR belum diterapkan: VPC memakai 10.42.0.0/16, yang sama dengan default pod k3s.
`infra/bootstrap.py` kini menetapkan pod 10.244.0.0/16 dan service 10.96.0.0/12, dengan tes
yang menolak overlap. Aplikasi dan monitoring belum Ready, sehingga belum ada klaim live demo berhasil.

## Setelah sesi lab aktif kembali

1. Perbarui profil AWS lokal dengan credential sementara dari AWS Details.
2. Jalankan `python -m scripts.preflight`; pastikan akun dan LabInstanceProfile benar.
3. Verifikasi VM sudah running/SSM Online, lalu `python -m scripts.rebuild_cluster`.
   Skrip hanya membangun ulang k3s, tidak menghapus database atau bucket.
4. Jalankan `python -m scripts.deploy_existing --sha 4afc8bd074fd4b91bac8a28c3f0f20d2fd4389de`.
5. Jalankan installer monitoring dan `python -m scripts.setup_ci_runner`.
   Pengguna telah menyetujui runner khusus proyek. Registrasi belum berhasil dilakukan.
6. Kumpulkan bukti aplikasi, signed URL expiry, role denials, password rejection,
   backup/restore, load test/HPA, rolling update/rollback, pod/node/zone drill dan DB failover.
7. Tampilkan satu alert firing/resolving, log request_id, grafik monitoring dan biaya/kredit lab.
8. Perbarui REPORT.md, ekspor ulang PDF, siapkan presentasi dan rekam demo.
9. Sinkronkan launch template dengan bootstrap terbaru dan ukur rebuild yang bersih.
10. Setelah penilaian, hapus runner serta resource proyek dan simpan bukti teardown.

## Ketentuan yang tetap berlaku

Konfigurasi ini merupakan pilihan pengguna karena personal variant dilewati.
Rubrik dapat membatasi nilai karena variant resmi belum diikuti.
Biaya 24/7 belum dihitung; resource lab menghabiskan kredit selama hidup.
NAT dan ALB tidak otomatis dihapus oleh skrip saat credential dicabut.
Laporan PDF yang tersedia adalah laporan kemajuan, belum siap dianggap laporan pengumpulan final.
