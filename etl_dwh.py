"""
ETL  : Staging (Excel)  ->  Data Warehouse (SQLite, star schema)
Sumber : LAPORAN_POSISI_PERSEDIAAN_30_SEP.xlsx
         - sheet 'Persediaan Cleaning'  -> data hasil cleaning + kolom 'Keputusan Load'
         - sheet 'Persediaan'           -> baris TOTAL, dipakai untuk rekonsiliasi

Pemakaian:
    python etl_dwh.py --input LAPORAN_POSISI_PERSEDIAAN_30_SEP.xlsx --tanggal 2026-09-30
    python etl_dwh.py --input ... --tanggal ... --reset      # hapus & bangun ulang seluruh DWH
"""
import argparse
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ KONFIGURASI
SHEET_CLEAN = "Persediaan Cleaning"
SHEET_RAW = "Persediaan"
HARI_PERIODE = 30          # asumsi: laporan mencakup 30 hari (1-30 Sep). Ubah bila berbeda.
BATAS_RAWAN_HABIS = 7      # hari persediaan <= 7  -> Rawan Habis
BATAS_OVERSTOCK = 60       # hari persediaan > 60  -> Overstock

MEASURES = {   # kolom sumber -> kolom fact
    "SALDO AWAL": "saldo_awal",
    "PENERIMAAN SUPPLIER": "penerimaan_supplier",
    "PENERIMAAN REFUND": "penerimaan_refund",
    "PENERIMAAN LAIN-LAIN": "penerimaan_lain",
    "PENGELUARAN SUPPLIER": "pengeluaran_supplier",
    "SALES": "sales",
    "PENGELUARAN LAIN-LAIN": "pengeluaran_lain",
    "M.P.P.": "mpp",
    "SELISIH H.P.P.": "selisih_hpp",
    "SALDO AKHIR": "saldo_akhir",
}

STATUS_STOK = [  # key, nama, deskripsi, urutan
    (1, "Negatif", "Saldo akhir < 0 (anomali pencatatan, perlu stock opname)", 1),
    (2, "Habis", "Saldo akhir = 0", 2),
    (3, "Dead Stock", "Ada stok tetapi tidak ada penjualan dalam periode", 3),
    (4, "Rawan Habis", f"Hari persediaan <= {BATAS_RAWAN_HABIS} hari", 4),
    (5, "Overstock", f"Hari persediaan > {BATAS_OVERSTOCK} hari", 5),
    (6, "Normal", "Stok sehat (di luar kategori lain)", 6),
]
STATUS_KEY = {n: k for k, n, _, _ in STATUS_STOK}

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
              "Agustus", "September", "Oktober", "November", "Desember"]


# ------------------------------------------------------------------ EXTRACT
def extract(path: Path) -> tuple[pd.DataFrame, pd.Series]:
    clean = pd.read_excel(path, sheet_name=SHEET_CLEAN, dtype={"KODE BARANG": str})
    # kolom hasil validasi (P:AC) bernama duplikat '.1' -> hanya ambil kolom data utama + keputusan
    kolom = ["KODE BARANG", "NAMA BARANG", "BARANG (ASLI)", *MEASURES.keys()]
    keputusan = clean["Keputusan Load"] if "Keputusan Load" in clean else pd.Series(dtype=object)
    df = clean[kolom].copy()
    if keputusan.notna().sum() == 0:
        print("PERINGATAN: kolom 'Keputusan Load' kosong (rumus belum terhitung). "
              "Semua baris dianggap LOAD.", file=sys.stderr)
        keputusan = pd.Series("LOAD", index=df.index)
    df["keputusan_load"] = keputusan.astype(str).str.upper().str.strip()

    raw = pd.read_excel(path, sheet_name=SHEET_RAW, dtype={"KODE BARANG": str})
    total = raw[raw["NO."].astype(str).str.upper().str.strip() == "TOTAL"]
    total_row = total.iloc[0][list(MEASURES.keys())] if len(total) else pd.Series(dtype=float)
    return df.dropna(subset=["KODE BARANG"]), total_row


# ------------------------------------------------------------------ TRANSFORM
def transform(df: pd.DataFrame):
    ditolak = df[df["keputusan_load"] != "LOAD"].copy()
    d = df[df["keputusan_load"] == "LOAD"].copy()

    d["kode_barang"] = d["KODE BARANG"].astype(str).str.strip().str.zfill(7)
    d["nama_barang"] = d["NAMA BARANG"].astype(str).str.strip()
    d["nama_barang_asli"] = d["BARANG (ASLI)"].astype(str).str.strip()
    d["kelompok_kode"] = d["kode_barang"].str[:2]
    kata = d["nama_barang"].str.upper().str.split()
    # kata pertama; bila terlalu pendek (mis. "LE" dari "LE MINERALE") gabung dengan kata kedua
    d["merek"] = kata.map(lambda k: " ".join(k[:2]) if len(k) > 1 and len(k[0]) <= 2 else k[0])
    d["flag_nama_ganda"] = d["nama_barang"].duplicated(keep=False).astype(int)

    d = d.rename(columns=MEASURES)
    for c in MEASURES.values():
        d[c] = pd.to_numeric(d[c], errors="raise").astype(int)

    d["total_penerimaan"] = d.penerimaan_supplier + d.penerimaan_refund + d.penerimaan_lain
    d["total_pengeluaran"] = d.pengeluaran_supplier + d.sales + d.pengeluaran_lain

    rata2 = (d.saldo_awal + d.saldo_akhir) / 2
    d["perputaran_stok"] = np.where(rata2 > 0, d.sales / rata2.where(rata2 > 0), np.nan)
    # kalikan dulu baru bagi (hindari galat floating point pada batas, mis. 22/(11/30) = 60.00000000000001)
    d["hari_persediaan"] = np.where(d.sales > 0, d.saldo_akhir * HARI_PERIODE / d.sales.where(d.sales > 0), np.nan)

    hp = d["hari_persediaan"]
    d["status_stok"] = np.select(
        [d.saldo_akhir < 0, d.saldo_akhir == 0, (d.saldo_akhir > 0) & (d.sales == 0),
         hp <= BATAS_RAWAN_HABIS, hp > BATAS_OVERSTOCK],
        ["Negatif", "Habis", "Dead Stock", "Rawan Habis", "Overstock"],
        default="Normal",
    )
    d["status_key"] = d["status_stok"].map(STATUS_KEY)
    return d, ditolak


def buat_dim_tanggal(tgl: date) -> tuple:
    kuartal = (tgl.month - 1) // 3 + 1
    if tgl.month == 12:
        hari_bln = 31
    else:
        hari_bln = (date(tgl.year, tgl.month + 1, 1) - date(tgl.year, tgl.month, 1)).days
    return (int(tgl.strftime("%Y%m%d")), tgl.isoformat(), tgl.day, NAMA_HARI[tgl.weekday()],
            tgl.month, NAMA_BULAN[tgl.month - 1], kuartal, tgl.year, hari_bln)


# ------------------------------------------------------------------ LOAD
def load(conn: sqlite3.Connection, d: pd.DataFrame, tgl: date) -> None:
    cur = conn.cursor()
    cur.executemany("INSERT OR REPLACE INTO dim_status_stok VALUES (?,?,?,?)", STATUS_STOK)

    dt = buat_dim_tanggal(tgl)
    cur.execute("INSERT OR REPLACE INTO dim_tanggal VALUES (?,?,?,?,?,?,?,?,?)", dt)
    tanggal_key = dt[0]

    # dim_barang : SCD Tipe 1 (upsert atribut terbaru)
    dim = d[["kode_barang", "nama_barang", "nama_barang_asli", "kelompok_kode", "merek", "flag_nama_ganda"]]
    cur.executemany(
        """INSERT INTO dim_barang (kode_barang, nama_barang, nama_barang_asli, kelompok_kode, merek, flag_nama_ganda)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(kode_barang) DO UPDATE SET
             nama_barang=excluded.nama_barang, nama_barang_asli=excluded.nama_barang_asli,
             kelompok_kode=excluded.kelompok_kode, merek=excluded.merek,
             flag_nama_ganda=excluded.flag_nama_ganda""",
        dim.itertuples(index=False, name=None),
    )
    kamus = dict(cur.execute("SELECT kode_barang, barang_key FROM dim_barang").fetchall())

    # fact : idempotent -> hapus posisi tanggal yang sama lalu isi ulang
    cur.execute("DELETE FROM fact_posisi_persediaan WHERE tanggal_key = ?", (tanggal_key,))
    f = d.copy()
    f["tanggal_key"] = tanggal_key
    f["barang_key"] = f["kode_barang"].map(kamus)
    kolom = ["tanggal_key", "barang_key", "status_key", *MEASURES.values(),
             "total_penerimaan", "total_pengeluaran", "perputaran_stok", "hari_persediaan"]
    f = f[kolom].astype(object).where(f[kolom].notna(), None)
    cur.executemany(
        f"INSERT INTO fact_posisi_persediaan ({','.join(kolom)}) VALUES ({','.join('?' * len(kolom))})",
        f.itertuples(index=False, name=None),
    )
    conn.commit()


# ------------------------------------------------------------------ VALIDASI
def rekonsiliasi(conn, tanggal_key: int, total_row: pd.Series) -> str:
    """Bandingkan SUM(fact) dengan baris TOTAL laporan sumber."""
    if total_row.empty:
        return "SKIP: baris TOTAL tidak ditemukan"
    hasil, gagal = [], []
    for src, tgt in MEASURES.items():
        nilai = conn.execute(
            f"SELECT COALESCE(SUM({tgt}),0) FROM fact_posisi_persediaan WHERE tanggal_key=?",
            (tanggal_key,)).fetchone()[0]
        ok = int(nilai) == int(total_row[src])
        hasil.append(f"{tgt}: DWH={nilai} vs laporan={int(total_row[src])} {'OK' if ok else 'BEDA'}")
        if not ok:
            gagal.append(tgt)
    # persamaan saldo: akhir = awal + penerimaan - pengeluaran + mpp + selisih_hpp
    selisih = conn.execute(
        """SELECT COUNT(*) FROM fact_posisi_persediaan WHERE tanggal_key=? AND
           saldo_akhir <> saldo_awal + total_penerimaan - total_pengeluaran + mpp + selisih_hpp""",
        (tanggal_key,)).fetchone()[0]
    if selisih:
        gagal.append(f"persamaan_saldo({selisih} baris)")
    return ("PASS | " if not gagal else f"FAIL ({', '.join(gagal)}) | ") + "; ".join(hasil)


# ------------------------------------------------------------------ MAIN
def main():
    ap = argparse.ArgumentParser(description="ETL persediaan: staging Excel -> data warehouse SQLite")
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--db", default="warehouse_persediaan.db", type=Path)
    ap.add_argument("--tanggal", default="2026-09-30",
                    help="tanggal posisi persediaan (YYYY-MM-DD). Nama file hanya memuat '30 SEP', tanpa tahun.")
    ap.add_argument("--reset", action="store_true", help="hapus semua tabel DWH lalu bangun ulang")
    a = ap.parse_args()
    tgl = datetime.strptime(a.tanggal, "%Y-%m-%d").date()

    print(f"[1/4] Extract  : {a.input.name}")
    df, total_row = extract(a.input)
    print(f"[2/4] Transform: {len(df)} baris sumber")
    d, ditolak = transform(df)
    if d["kode_barang"].duplicated().any():
        sys.exit("GAGAL: kode barang duplikat pada baris berstatus LOAD.")

    print(f"[3/4] Load     : {a.db}")
    conn = sqlite3.connect(a.db)
    if a.reset:
        for t in ["vw_persediaan"]:
            conn.execute(f"DROP VIEW IF EXISTS {t}")
        for t in ["fact_posisi_persediaan", "dim_barang", "dim_tanggal", "dim_status_stok", "etl_log"]:
            conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    load(conn, d, tgl)

    print("[4/4] Validasi : rekonsiliasi terhadap baris TOTAL laporan")
    cek = rekonsiliasi(conn, int(tgl.strftime("%Y%m%d")), total_row)
    conn.execute(
        "INSERT INTO etl_log (waktu_proses,tanggal_posisi,sumber_file,baris_sumber,baris_load,baris_ditolak,cek_rekonsiliasi,catatan) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"), tgl.isoformat(), a.input.name, len(df), len(d),
         len(ditolak), cek, f"hari_periode={HARI_PERIODE}"))
    conn.commit()

    if len(ditolak):
        ditolak.to_csv(a.db.with_name("baris_ditolak.csv"), index=False)
        print(f"  ! {len(ditolak)} baris ditolak -> baris_ditolak.csv")
    print(f"  Baris dimuat : {len(d)}")
    print(f"  Rekonsiliasi : {cek.split('|')[0].strip()}")
    print(d["status_stok"].value_counts().to_string())
    conn.close()


if __name__ == "__main__":
    main()
