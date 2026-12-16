# Status proyek CSS4005

Pemilik: MICHAEL BRYAN MANDEY, S26078853, CSS4005-ENG1.

Aplikasi, database primary/replica, penyimpanan, monitoring dan CI/CD telah berjalan di AWS Academy us-east-1. Lihat REPORT.md untuk batas pengujian dan bukti aktual. Nilai konfigurasi merupakan pilihan proyek karena pengguna meminta melewati personal variant yang belum tersedia.

Hasil terukur:
- 28 tes aplikasi/konfigurasi lulus, validasi dan satu mock test Terraform lulus.
- CI run 49898236707 lulus sampai deployment ke ECR/k3s.
- Load test 17.478 request, 1 gagal, p95 969 ms; HPA 2 ke 6 lalu kembali 2.
- Restore logical 0,474 detik; failover database 49,578 detik dengan 0 baris hilang yang teramati pada replica yang sudah sinkron.
- Uji role SQL dan password lemah ditolak. URL S3 kedaluwarsa menghasilkan 403.
- Kedua database tidak dapat diakses dari VM uji subnet publik. Resource probe sudah dibersihkan.
- Primary dan replica semula kembali streaming setelah failback.
- Terraform plan terakhir: no changes.

Catatan yang tidak boleh ditutupi: full clean destroy/apply belum diukur, SNS belum memiliki subscription manusia, sertifikat self-signed, satu server kontrol dan satu NAT, serta estimasi 24/7 melampaui USD 15/bulan. Kredit AWS Academy dipakai, bukan klaim gratis tanpa batas. Video belum direkam; resource utama belum di-teardown karena disiapkan untuk demonstrasi.

Lihat evidence/ untuk data mentah. Drill tambahan dan release setelah perbaikan graceful shutdown dicatat pada indeks bukti. Jangan menganggap kegagalan dalam rekaman maintenance sebagai seluruhnya akibat rolling update.
