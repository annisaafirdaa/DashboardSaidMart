-- =====================================================================
-- DATA WAREHOUSE PERSEDIAAN  |  Star Schema (SQLite; mudah dipindah ke PostgreSQL/MySQL)
-- Grain fact table : 1 baris = 1 barang (SKU) pada 1 tanggal posisi persediaan
-- =====================================================================
PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS vw_persediaan;

-- ---------- DIMENSI ----------
CREATE TABLE IF NOT EXISTS dim_tanggal (
    tanggal_key      INTEGER PRIMARY KEY,          -- format YYYYMMDD
    tanggal          DATE    NOT NULL UNIQUE,
    hari             INTEGER NOT NULL,
    nama_hari        TEXT    NOT NULL,
    bulan            INTEGER NOT NULL,
    nama_bulan       TEXT    NOT NULL,
    kuartal          INTEGER NOT NULL,
    tahun            INTEGER NOT NULL,
    jumlah_hari_bulan INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_barang (
    barang_key       INTEGER PRIMARY KEY AUTOINCREMENT,   -- surrogate key
    kode_barang      TEXT    NOT NULL UNIQUE,             -- natural/business key (7 digit)
    nama_barang      TEXT    NOT NULL,
    nama_barang_asli TEXT    NOT NULL,                    -- "kode - nama" dari sumber
    kelompok_kode    TEXT    NOT NULL,                    -- 2 digit awal kode barang (turunan)
    merek            TEXT    NOT NULL,                    -- kata pertama nama barang (turunan/heuristik)
    flag_nama_ganda  INTEGER NOT NULL DEFAULT 0           -- 1 = nama sama dipakai >1 kode barang
);

CREATE TABLE IF NOT EXISTS dim_status_stok (
    status_key       INTEGER PRIMARY KEY,
    status_stok      TEXT NOT NULL UNIQUE,
    deskripsi        TEXT NOT NULL,
    urutan           INTEGER NOT NULL
);

-- ---------- FAKTA ----------
CREATE TABLE IF NOT EXISTS fact_posisi_persediaan (
    posisi_key           INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal_key          INTEGER NOT NULL REFERENCES dim_tanggal(tanggal_key),
    barang_key           INTEGER NOT NULL REFERENCES dim_barang(barang_key),
    status_key           INTEGER NOT NULL REFERENCES dim_status_stok(status_key),
    -- ukuran asli dari laporan (satuan: unit)
    saldo_awal           INTEGER NOT NULL,
    penerimaan_supplier  INTEGER NOT NULL,
    penerimaan_refund    INTEGER NOT NULL,
    penerimaan_lain      INTEGER NOT NULL,
    pengeluaran_supplier INTEGER NOT NULL,
    sales                INTEGER NOT NULL,
    pengeluaran_lain     INTEGER NOT NULL,
    mpp                  INTEGER NOT NULL,
    selisih_hpp          INTEGER NOT NULL,
    saldo_akhir          INTEGER NOT NULL,
    -- ukuran turunan
    total_penerimaan     INTEGER NOT NULL,
    total_pengeluaran    INTEGER NOT NULL,
    perputaran_stok      REAL,       -- sales / rata-rata(saldo_awal, saldo_akhir); NULL bila rata-rata <= 0
    hari_persediaan      REAL,       -- saldo_akhir / (sales / hari_periode); NULL bila sales = 0
    UNIQUE (tanggal_key, barang_key)
);
CREATE INDEX IF NOT EXISTS ix_fact_barang  ON fact_posisi_persediaan(barang_key);
CREATE INDEX IF NOT EXISTS ix_fact_status  ON fact_posisi_persediaan(status_key);
CREATE INDEX IF NOT EXISTS ix_fact_tanggal ON fact_posisi_persediaan(tanggal_key);

-- ---------- LOG ETL ----------
CREATE TABLE IF NOT EXISTS etl_log (
    log_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    waktu_proses  TEXT NOT NULL,
    tanggal_posisi DATE NOT NULL,
    sumber_file   TEXT NOT NULL,
    baris_sumber  INTEGER NOT NULL,
    baris_load    INTEGER NOT NULL,
    baris_ditolak INTEGER NOT NULL,
    cek_rekonsiliasi TEXT NOT NULL,      -- PASS / FAIL + detail
    catatan       TEXT
);

-- ---------- VIEW untuk BI / dashboard ----------
CREATE VIEW vw_persediaan AS
SELECT  f.posisi_key, t.tanggal, t.nama_bulan, t.tahun,
        b.kode_barang, b.nama_barang, b.kelompok_kode, b.merek, b.flag_nama_ganda,
        s.status_stok, s.urutan AS urutan_status,
        f.saldo_awal, f.penerimaan_supplier, f.penerimaan_refund, f.penerimaan_lain,
        f.pengeluaran_supplier, f.sales, f.pengeluaran_lain, f.mpp, f.selisih_hpp, f.saldo_akhir,
        f.total_penerimaan, f.total_pengeluaran, f.perputaran_stok, f.hari_persediaan
FROM fact_posisi_persediaan f
JOIN dim_tanggal     t ON t.tanggal_key = f.tanggal_key
JOIN dim_barang      b ON b.barang_key  = f.barang_key
JOIN dim_status_stok s ON s.status_key  = f.status_key;
