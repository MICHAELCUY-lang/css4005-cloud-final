# Status proyek CSS4005

Pemilik: MICHAEL BRYAN MANDEY, S26078853, CSS4005-ENG1.

Aplikasi, database primary/replica, penyimpanan, monitoring dan CI/CD telah berjalan di AWS Academy us-east-1. Lihat REPORT.md untuk batas pengujian dan bukti aktual. Nilai konfigurasi merupakan pilihan proyek karena pengguna meminta melewati personal variant yang belum tersedia.

Hasil terukur:
- 28 tes aplikasi/konfigurasi lulus, validasi dan satu mock test Terraform lulus.
- CI aplikasi run 49904272632 lulus sampai deployment ke ECR/k3s; observasi enam menit terakhir mencatat 1.772 request, 0 gagal, p95 640 ms.
- Load test 17.478 request, 1 gagal, p95 969 ms; HPA 2 ke 6 lalu kembali 2.
- Restore logical 0,474 detik; failover database 49,578 detik dengan 0 baris hilang yang teramati pada replica yang sudah sinkron.
- Uji role SQL dan password lemah ditolak. URL S3 kedaluwarsa menghasilkan 403.
- Kedua database tidak dapat diakses dari VM uji subnet publik. Resource probe sudah dibersihkan.
- Primary dan replica semula kembali streaming setelah failback.
- Terraform plan terakhir: no changes.

Pada 17 Desember, lima VM utama berjalan kembali, ketiga node Ready, HTTPS readiness DB/S3 lulus, dan primary/replica kembali streaming. Dua percobaan rebuild terisolasi dari state kosong gagal karena automasi Vocareum menghentikan VM salinan, termasuk saat lima VM utama berhenti. Kebijakan lab tepatnya belum terverifikasi. Salinan dibersihkan melalui destroy plan yang diperiksa (92 lalu 91 resource); kelas resource yang diperiksa tidak tersisa. Full clean rebuild belum lulus dan waktu suksesnya tidak diklaim.

Catatan lain: SNS belum memiliki subscription manusia, sertifikat self-signed, satu server kontrol dan satu NAT, serta estimasi 24/7 melampaui USD 15/bulan. Calculator resmi tersimpan menunjukkan USD 149,35/730 jam dengan ilustrasi 1 LCU; baseline tanpa biaya variabel USD 143,505. Kredit AWS Academy dipakai, bukan klaim gratis tanpa batas. Video belum direkam; resource utama belum di-teardown karena disiapkan untuk demonstrasi. Rekam demo sebelum teardown bila dilakukan sebelum defense.

Lihat evidence/ untuk data mentah. Drill tambahan dan release setelah perbaikan graceful shutdown dicatat pada indeks bukti. Jangan menganggap kegagalan dalam rekaman maintenance sebagai seluruhnya akibat rolling update.
