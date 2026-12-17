# Panduan presentasi dan ujian lisan

MICHAEL BRYAN MANDEY, S26078853, CSS4005-ENG1.

Deck presentasi tersimpan di Spaces pada percakapan ini. Ekspor sebagai PowerPoint melalui menu ekspor Spaces untuk unggahan LMS. Gunakan sekitar tujuh menit, kemudian siapkan delapan menit tanya jawab. Angka operasional dan batas klaim mengikuti REPORT.md serta evidence/INDEX.md.

## Alokasi tujuh menit

1. Sampul, 20 detik: sebutkan katalog perpustakaan kampus dan AWS Academy.
2. Arsitektur, 65 detik: telusuri HTTPS ALB, ingress, app private dan PostgreSQL di VM terpisah. Tunjukkan kedua zona dan satu NAT.
3. Keamanan, 50 detik: bedakan security group, NACL, SQL role dan secret runtime. Jelaskan hasil penolakan akses dan URL kedaluwarsa.
4. Load test/HPA, 60 detik: 17.478 request, 1 gagal, p95 969 ms, replika 2 ke 6 lalu kembali 2. Target generator 200 rps bukan throughput aktual.
5. Pemulihan database, 60 detik: fencing, promote, ubah endpoint, readiness; RTO 49,578 detik. Nol kehilangan baris hanya hasil drill terkendali. Restore 0,474 detik menggunakan database kecil.
6. CI/CD, 55 detik: tes, scan, ECR git SHA, SSM deploy, readiness. Jelaskan 8/278 kegagalan awal dan preStop 10 detik. Pengamatan rilis terakhir: 0/1.772 selama enam menit; bukan jaminan nol downtime.
7. Monitoring, 40 detik: request_id, metrik, delapan alarm, firing/resolving dan SNS tanpa subscriber manusia.
8. Biaya dan batas HA, 50 detik: baseline USD 143,505/730 jam, Calculator USD 149,35 dengan ilustrasi 1 LCU. Keduanya melampaui USD 15. Academy memakai kredit. Satu server kontrol/NAT membatasi toleransi zona A.
9. Penutup teknis, 20 detik: perbaikan CIDR, sizing, dan pemulihan terukur; sebutkan langkah produksi berikutnya.

## Pertanyaan yang harus bisa dijelaskan

**Mengapa database tidak berada di Kubernetes atau RDS?** Persyaratan tugas meminta database mandiri pada VM terpisah. Operator bertanggung jawab atas patching, replikasi dan recovery.

**Apa beda SG dan NACL?** SG stateful dan dipasang pada interface, dengan referensi antar-SG. NACL stateless pada subnet, sehingga arah balik dan ephemeral ports harus diperhitungkan. Keduanya tidak menggantikan izin SQL.

**Mengapa CIDR awal gagal?** K3s memakai pod 10.42.0.0/16 secara bawaan, sama dengan VPC proyek. Jalur overlay bertabrakan dengan IP VM. Pod diubah menjadi 10.244.0.0/16 dan service menjadi 10.96.0.0/12.

**Apa yang HPA tambah?** Jumlah pod berdasarkan utilisasi CPU terhadap request. Jumlah VM tetap tiga. Jika request, memori, atau node capacity tidak cukup, pod dapat Pending meskipun HPA meminta tambahan.

**Apakah dua replika menjamin tidak ada downtime?** Tidak. Readiness, distribusi ingress, propagasi endpoint, drain koneksi dan layanan DB semuanya berpengaruh. Pengamatan awal menemukan delapan kegagalan, sehingga ditambahkan preStop 10 detik.

**Apa beda RPO dan RTO?** RPO adalah kehilangan data yang ditoleransi, RTO waktu pemulihan layanan. Target 15 menit/30 menit; drill memulihkan readiness dalam 49,578 detik. Zero rows lost pada replica yang sudah menyusul tidak menjamin async replication selalu tanpa kehilangan.

**Mengapa fence primary lama?** Agar dua server tidak menerima write secara bersamaan. Primary lama harus berhenti sebelum standby dipromosikan. Rejoin dilakukan dari base backup baru dengan data lama dipertahankan.

**Mengapa backup harus di-restore?** Keberadaan object dump tidak membuktikan isinya bisa dipulihkan. Tes membuat database baru, restore, memeriksa jumlah baris dan marker, lalu mengukur waktunya.

**Apa batas least privilege di lab?** LabInstanceProfile lebih luas dari kebutuhan app. Kebijakan ideal dipisahkan dalam docs/ideal-app-policy.json. Secret disimpan di SSM, tidak di repo/GitHub access key permanen.

**Apakah sensitive pada Terraform mengenkripsi state?** Tidak. State masih berisi material sensitif. Gitignore/redaksi mencegah publikasi biasa tetapi bukan enkripsi file. Lindungi penyimpanan state dan jangan membagikan plan/state.

**Bagaimana membuktikan alert?** Lihat target tambahan port tertutup, metrik UnHealthyHostCount, perubahan ALARM ke OK, dan riwayat tindakan SNS. Tidak ada bukti email terkirim karena belum ada subscriber manusia.

**Apa yang gagal jika zona A hilang?** Server kontrol dan NAT ada di A. Pod yang sudah berjalan mungkin masih melayani sebagian, tetapi penjadwalan dan egress terpengaruh. Drill zona B tidak membuktikan toleransi simetris.

**Mengapa tidak gratis 24/7?** Kredit Academy menanggung pemakaian terbatas. Tarif resource tetap ada. Estimasi dasar melewati USD 15/bulan, sehingga masa operasi pendek dan teardown diperlukan.

**Apakah full clean rebuild sudah lulus?** Belum. Dua percobaan dari state kosong menghasilkan rencana 105 create, tetapi CloudTrail mencatat automasi Vocareum menghentikan VM salinan. Percobaan kedua juga gagal ketika lima VM utama berhenti. Kebijakan tepatnya belum diketahui. Salinan dibersihkan, layanan utama kembali siap, dan tidak ada angka waktu sukses yang dibuat-buat.

**Apa yang belum dibuktikan?** Full clean destroy/apply yang diukur, toleransi fisik seluruh AZ, email manusia, beban produksi besar, sertifikat publik, dan teardown akhir. Jelaskan batas ini dengan jujur.

## Demonstrasi langsung

Aktifkan Learner Lab dan pastikan credential lokal masih valid. Gunakan terminal lokal dengan perintah runbook, bukan menampilkan file credential. Tunjukkan /info, /readyz, CRUD, lampiran, node/pod/HPA, log request_id, replikasi dan riwayat CI. Sertifikat lab perlu dipercaya melalui CA ekspor untuk pengujian CLI. Jangan menampilkan SSM SecureString, Terraform state, nilai Secret Kubernetes, atau URL signed lengkap.

Jika environment akan dihancurkan sebelum defense, rekam demo maksimal sepuluh menit terlebih dahulu sesuai instruksi tugas. Setelah penilaian, jalankan cleanup proyek dan simpan bukti tidak ada resource tertinggal.
