# Harga Logam Global → Rupiah

Dashboard harga tembaga, aluminium, besi scrap (HMS), timah, timbal, seng, nikel, emas, dan perak dalam rupiah per kg / gram,
lengkap dengan naik-turun persen dari hari bursa sebelumnya, 1 minggu, 1 bulan, 3 bulan, 1 tahun.
Data diambil otomatis tiap jam oleh GitHub Actions (Yahoo Finance + kurs USD/IDR).

## Pasang (sekali saja, ±10 menit)

1. **Bikin repo baru** di GitHub, misal `harga-rongsok`, pilih **Public**
   (GitHub Pages gratis hanya untuk repo public).
2. **Upload file**: di halaman repo → *Add file* → *Upload files* → seret `index.html`,
   `README.md`, dan folder `scripts` → *Commit changes*.
3. **Bikin file workflow** (folder `.github` sering tidak ikut ke-upload karena diawali titik):
   *Add file* → *Create new file* → ketik nama file persis
   `.github/workflows/update.yml` → tempel isi file `update.yml` → *Commit changes*.
4. **Izin tulis**: *Settings* → *Actions* → *General* → bagian *Workflow permissions* →
   pilih **Read and write permissions** → *Save*.
5. **Simpan API key MetalCharts**: *Settings* → *Secrets and variables* → *Actions* →
   *New repository secret* → Name `METALCHARTS_KEY`, Secret = API key lu → *Add secret*.
   (Jangan taruh key di file mana pun.)
6. **Jalankan pertama kali**: tab *Actions* → *Update harga* → *Run workflow*.
   Tunggu ±1 menit sampai centang hijau. Sekarang ada file `data.json` di repo.
7. **Nyalakan website**: *Settings* → *Pages* → *Source: Deploy from a branch* →
   Branch **main**, folder **/(root)** → *Save*. Tunggu 1–2 menit.
   Alamatnya: `https://USERNAME.github.io/harga-rongsok/`

Buka link itu di HP → menu Chrome ⋮ → *Tambahkan ke layar utama* biar seperti aplikasi.

## Dua halaman

- `index.html`: tampilan simpel, tulisan besar, NAIK/TURUN dibanding kemarin.
- `detail.html`: grafik, tabel harian, kalkulator harga beli, sisa kuota. Dibuka dari tombol
  "Lihat grafik & detail" di bawah halaman simpel.

## Cara baca (halaman detail)

- **Badge hijau/merah** = perubahan harga rupiah dibanding hari bursa sebelumnya.
- **Harga dolar** vs **efek kurs**: naik-turunnya harga dipecah jadi gerak harga logam di bursa
  dan gerak rupiah. Contoh: tembaga dolar −1%, tapi rupiah melemah 1,5% → harga Rp tetap naik.
- Tap kartu → grafik (7H / 1B / 3B / 1T) + tabel 15 hari terakhir.
- **Harga beli lu**: isi harga beli lu per kg, nanti dihitung harga baru kalau ikut gerak global
  hari ini dan sejak tanggal lu simpan. Tersimpan di browser HP lu saja.

## Catatan

- Tiap jam (Yahoo Finance, COMEX): tembaga, besi scrap (HMS 80/20 CFR Turki, FSF=F), emas, perak, kurs USD/IDR.
- Jam 08, 12, 16 WIB, Senin–Jumat (MetalCharts, harga live): aluminium, timbal, seng, nikel.
  Satu request ambil semua logam, total ±66 request/bulan (batas gratis 200). Run manual
  dari tab Actions juga ambil MetalCharts (1 request), jadi jangan dipencet terus-terusan.
- Harian (harga resmi LME via Westmetall, tanpa key): timah.
- Ini harga bursa global, bukan harga rongsok lokal. Pakai untuk lihat arah & besar perubahan.
- Sabtu–Minggu bursa tutup, jadi angka tidak berubah.
- Kalau ada tanda kuning "sebagian data gagal diambil", Yahoo sedang menolak sementara;
  update jam berikutnya biasanya beres sendiri.
