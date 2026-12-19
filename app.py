"""
Dashboard Persediaan  |  Streamlit + Plotly
Sumber data : warehouse_persediaan.db (hasil etl_dwh.py)

Jalankan :  streamlit run app.py
"""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DB_PATH = Path(__file__).parent / "warehouse_persediaan.db"

WARNA_STATUS = {
    "Negatif": "#C0392B",
    "Habis": "#7F8C8D",
    "Dead Stock": "#E67E22",
    "Rawan Habis": "#F1C40F",
    "Overstock": "#2980B9",
    "Normal": "#27AE60",
}
URUTAN_STATUS = list(WARNA_STATUS.keys())

st.set_page_config(page_title="Dashboard Persediaan", page_icon="📦", layout="wide")


# ----------------------------------------------------------------- DATA
@st.cache_data(show_spinner=False)
def baca(query: str, _mtime: float) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn)


def fmt(n) -> str:
    """Format angka gaya Indonesia: 12.345"""
    return f"{n:,.0f}".replace(",", ".")


if not DB_PATH.exists():
    st.error(f"Database `{DB_PATH.name}` tidak ditemukan. Jalankan dulu: `python etl_dwh.py --input <file.xlsx> --tanggal YYYY-MM-DD`")
    st.stop()

mtime = DB_PATH.stat().st_mtime
df_all = baca("SELECT * FROM vw_persediaan", mtime)
log = baca("SELECT * FROM etl_log ORDER BY log_id DESC", mtime)

# ----------------------------------------------------------------- SIDEBAR
st.sidebar.title("📦 Filter")
periode = sorted(df_all["tanggal"].unique())
tgl = st.sidebar.selectbox("Tanggal posisi", periode, index=len(periode) - 1)
df = df_all[df_all["tanggal"] == tgl].copy()

status_pilih = st.sidebar.multiselect("Status stok", URUTAN_STATUS, default=URUTAN_STATUS)
kelompok_opsi = sorted(df["kelompok_kode"].unique())
kelompok_pilih = st.sidebar.multiselect("Kelompok kode (2 digit awal)", kelompok_opsi,
                                        placeholder="Semua kelompok")
cari = st.sidebar.text_input("Cari kode / nama barang", placeholder="mis. INDOMIE atau 0001110")
top_n = st.sidebar.slider("Jumlah Top-N pada grafik", 5, 30, 10)

mask = df["status_stok"].isin(status_pilih)
if kelompok_pilih:
    mask &= df["kelompok_kode"].isin(kelompok_pilih)
if cari:
    mask &= (df["nama_barang"].str.contains(cari, case=False, na=False)
             | df["kode_barang"].str.contains(cari, case=False, na=False))
f = df[mask]

st.sidebar.caption(f"Menampilkan **{fmt(len(f))}** dari {fmt(len(df))} SKU")

# ----------------------------------------------------------------- HEADER + KPI
st.title("Dashboard Posisi Persediaan")
st.caption(f"Posisi per **{tgl}** · sumber: data warehouse (star schema) · satuan: unit")

if f.empty:
    st.warning("Tidak ada data yang cocok dengan filter.")
    st.stop()

rata_stok = ((f["saldo_awal"] + f["saldo_akhir"]) / 2).sum()
perputaran = f["sales"].sum() / rata_stok if rata_stok > 0 else 0

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Jumlah SKU", fmt(len(f)))
k2.metric("Saldo Akhir", fmt(f["saldo_akhir"].sum()))
k3.metric("Total Sales", fmt(f["sales"].sum()))
k4.metric("Perputaran Stok", f"{perputaran:.2f}x")
k5.metric("SKU Dead Stock", fmt((f["status_stok"] == "Dead Stock").sum()),
          f"{(f['status_stok'] == 'Dead Stock').mean():.0%} dari SKU", delta_color="off")
k6.metric("SKU Stok Negatif", fmt((f["status_stok"] == "Negatif").sum()),
          "perlu stock opname", delta_color="off")

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["📊 Ringkasan", "⚠️ Analisis Stok", "🏷️ Kelompok & Merek", "🗂️ Data Detail", "🛡️ Kualitas Data & DWH"])

# ----------------------------------------------------------------- TAB 1 RINGKASAN
with tab1:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Alur mutasi stok")
        s = f[["saldo_awal", "total_penerimaan", "pengeluaran_supplier", "sales",
               "pengeluaran_lain", "mpp", "saldo_akhir"]].sum()
        wf = go.Figure(go.Waterfall(
            orientation="v",
            measure=["absolute", "relative", "relative", "relative", "relative", "relative", "total"],
            x=["Saldo Awal", "Penerimaan", "Pengeluaran Supplier", "Sales", "Pengeluaran Lain", "M.P.P.", "Saldo Akhir"],
            y=[s.saldo_awal, s.total_penerimaan, -s.pengeluaran_supplier, -s.sales,
               -s.pengeluaran_lain, s.mpp, s.saldo_akhir],
            text=[fmt(v) for v in [s.saldo_awal, s.total_penerimaan, -s.pengeluaran_supplier, -s.sales,
                                   -s.pengeluaran_lain, s.mpp, s.saldo_akhir]],
            textposition="outside",
            increasing={"marker": {"color": "#27AE60"}},
            decreasing={"marker": {"color": "#C0392B"}},
            totals={"marker": {"color": "#2C3E50"}},
        ))
        wf.update_layout(height=380, margin=dict(t=20, b=10), showlegend=False, yaxis_title="Unit")
        st.plotly_chart(wf, width="stretch")
    with c2:
        st.subheader("Komposisi status stok")
        ds = f["status_stok"].value_counts().reindex(URUTAN_STATUS).dropna().reset_index()
        ds.columns = ["status_stok", "jumlah_sku"]
        pie = px.pie(ds, names="status_stok", values="jumlah_sku", hole=0.55,
                     color="status_stok", color_discrete_map=WARNA_STATUS)
        pie.update_layout(height=380, margin=dict(t=20, b=10))
        st.plotly_chart(pie, width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        st.subheader(f"Top {top_n} penjualan (unit)")
        t = f.nlargest(top_n, "sales").sort_values("sales")
        fig = px.bar(t, x="sales", y="nama_barang", orientation="h", text="sales",
                     color_discrete_sequence=["#2980B9"], hover_data=["kode_barang", "saldo_akhir"])
        fig.update_layout(height=420, margin=dict(t=10), yaxis_title=None, xaxis_title="Sales (unit)")
        st.plotly_chart(fig, width="stretch")
    with c4:
        st.subheader(f"Top {top_n} saldo akhir (unit)")
        t = f.nlargest(top_n, "saldo_akhir").sort_values("saldo_akhir")
        fig = px.bar(t, x="saldo_akhir", y="nama_barang", orientation="h", text="saldo_akhir",
                     color="status_stok", color_discrete_map=WARNA_STATUS,
                     hover_data=["kode_barang", "sales"])
        fig.update_layout(height=420, margin=dict(t=10), yaxis_title=None, xaxis_title="Saldo akhir (unit)")
        st.plotly_chart(fig, width="stretch")

    if len(periode) > 1:
        st.subheader("Tren antar periode")
        tren = (df_all.groupby("tanggal")[["saldo_akhir", "sales"]].sum().reset_index())
        st.plotly_chart(px.line(tren, x="tanggal", y=["saldo_akhir", "sales"], markers=True),
                        width="stretch")

# ----------------------------------------------------------------- TAB 2 ANALISIS STOK
with tab2:
    st.subheader("Sales vs saldo akhir per SKU")
    pos = f[(f["sales"] > 0) & (f["saldo_akhir"] > 0)]
    sc = px.scatter(pos, x="sales", y="saldo_akhir", color="status_stok", log_x=True, log_y=True,
                    color_discrete_map=WARNA_STATUS, hover_name="nama_barang",
                    hover_data=["kode_barang", "hari_persediaan", "perputaran_stok"], opacity=0.7)
    sc.update_layout(height=430, margin=dict(t=10), xaxis_title="Sales (unit, skala log)",
                     yaxis_title="Saldo akhir (unit, skala log)")
    st.plotly_chart(sc, width="stretch")
    st.caption("Hanya SKU dengan sales > 0 dan saldo akhir > 0 (skala logaritmik). Titik di kiri-atas = "
               "stok besar tetapi penjualan kecil (indikasi overstock).")

    kolom = ["kode_barang", "nama_barang", "saldo_awal", "total_penerimaan", "sales",
             "saldo_akhir", "hari_persediaan", "perputaran_stok"]

    def daftar(judul, status, urut, asc, bantu):
        sub = f[f["status_stok"] == status].sort_values(urut, ascending=asc)
        with st.expander(f"{judul} — {fmt(len(sub))} SKU", expanded=False):
            st.caption(bantu)
            st.dataframe(sub[kolom], width="stretch", hide_index=True,
                         column_config={"hari_persediaan": st.column_config.NumberColumn("hari persediaan", format="%.1f"),
                                        "perputaran_stok": st.column_config.NumberColumn("perputaran", format="%.2f")})
            st.download_button("Unduh CSV", sub[kolom].to_csv(index=False).encode("utf-8"),
                               file_name=f"{status.lower().replace(' ', '_')}.csv", mime="text/csv",
                               key=f"dl_{status}")

    daftar("🔴 Stok negatif", "Negatif", "saldo_akhir", True,
           "Saldo akhir minus: umumnya penjualan tercatat sebelum faktur pembelian diinput. Prioritas stock opname.")
    daftar("🟠 Dead stock", "Dead Stock", "saldo_akhir", False,
           "Ada stok tetapi tidak terjual sama sekali dalam periode. Diurutkan dari stok terbesar.")
    daftar("🟡 Rawan habis", "Rawan Habis", "hari_persediaan", True,
           "Stok diperkirakan habis dalam ≤ 7 hari berdasarkan laju penjualan periode ini. Segera pesan ulang.")
    daftar("🔵 Overstock", "Overstock", "hari_persediaan", False,
           "Stok cukup untuk > 60 hari penjualan. Pertimbangkan promosi / tunda pembelian.")

# ----------------------------------------------------------------- TAB 3 KELOMPOK & MEREK
with tab3:
    st.caption("Kelompok = 2 digit awal kode barang dan merek = kata pertama nama barang. "
               "Keduanya atribut turunan (belum ada master kategori di sumber data).")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Per kelompok kode")
        g = (f.groupby("kelompok_kode")
               .agg(sku=("kode_barang", "count"), sales=("sales", "sum"), saldo_akhir=("saldo_akhir", "sum"))
               .reset_index().sort_values("sales", ascending=False))
        fig = px.bar(g.head(20), x="kelompok_kode", y=["sales", "saldo_akhir"], barmode="group",
                     color_discrete_sequence=["#2980B9", "#2C3E50"])
        fig.update_layout(height=400, margin=dict(t=10), xaxis_title="Kelompok kode", yaxis_title="Unit",
                          legend_title=None)
        st.plotly_chart(fig, width="stretch")
        st.dataframe(g, width="stretch", hide_index=True)
    with c2:
        st.subheader(f"Top {top_n} merek berdasarkan sales")
        m = (f.groupby("merek")
               .agg(sku=("kode_barang", "count"), sales=("sales", "sum"), saldo_akhir=("saldo_akhir", "sum"))
               .reset_index().sort_values("sales", ascending=False).head(top_n))
        fig = px.treemap(m, path=["merek"], values="sales", color="saldo_akhir",
                         color_continuous_scale="Blues", hover_data=["sku", "saldo_akhir"])
        fig.update_layout(height=400, margin=dict(t=10))
        st.plotly_chart(fig, width="stretch")
        st.dataframe(m, width="stretch", hide_index=True)

# ----------------------------------------------------------------- TAB 4 DATA DETAIL
with tab4:
    tampil = ["kode_barang", "nama_barang", "kelompok_kode", "merek", "status_stok", "saldo_awal",
              "penerimaan_supplier", "pengeluaran_supplier", "sales", "pengeluaran_lain", "mpp",
              "saldo_akhir", "hari_persediaan", "perputaran_stok"]
    st.dataframe(f[tampil], width="stretch", hide_index=True, height=520,
                 column_config={"hari_persediaan": st.column_config.NumberColumn(format="%.1f"),
                                "perputaran_stok": st.column_config.NumberColumn(format="%.2f")})
    st.download_button("Unduh data terfilter (CSV)", f[tampil].to_csv(index=False).encode("utf-8"),
                       file_name=f"persediaan_{tgl}.csv", mime="text/csv")

# ----------------------------------------------------------------- TAB 5 KUALITAS DATA & DWH
with tab5:
    st.subheader("Riwayat ETL & rekonsiliasi")
    if log.empty:
        st.info("Belum ada log ETL.")
    else:
        terakhir = log.iloc[0]
        lulus = terakhir["cek_rekonsiliasi"].startswith("PASS")
        (st.success if lulus else st.error)(
            f"Rekonsiliasi terakhir: **{terakhir['cek_rekonsiliasi'].split('|')[0].strip()}** · "
            f"{fmt(terakhir['baris_load'])} baris dimuat dari {fmt(terakhir['baris_sumber'])} "
            f"({fmt(terakhir['baris_ditolak'])} ditolak) · {terakhir['waktu_proses']}")
        with st.expander("Detail rekonsiliasi (DWH vs baris TOTAL laporan)"):
            st.text(terakhir["cek_rekonsiliasi"].replace("; ", "\n"))
        st.dataframe(log.drop(columns=["cek_rekonsiliasi"]), width="stretch", hide_index=True)

    st.subheader("Skema bintang")
    st.code(
        "dim_tanggal ──┐\n"
        "dim_barang  ──┼──► fact_posisi_persediaan (grain: 1 SKU × 1 tanggal posisi)\n"
        "dim_status_stok ┘\n",
        language="text")
    st.markdown(
        "- **Perputaran stok** = sales ÷ rata-rata(saldo awal, saldo akhir)\n"
        "- **Hari persediaan** = saldo akhir ÷ (sales ÷ jumlah hari periode); kosong bila sales = 0\n"
        "- **Status stok**: Negatif → Habis → Dead Stock → Rawan Habis (≤ 7 hari) → Overstock (> 60 hari) → Normal\n"
        "- Jumlah hari periode & ambang batas diatur di bagian konfigurasi `etl_dwh.py`.")
    st.subheader("Profil nilai kosong & duplikasi (data yang dimuat)")
    q = pd.DataFrame({
        "pemeriksaan": ["Nilai kosong", "Kode barang duplikat", "SKU dengan nama sama (kode berbeda)", "Saldo akhir negatif"],
        "jumlah": [int(df.isna().drop(columns=["hari_persediaan", "perputaran_stok"]).sum().sum()),
                   int(df["kode_barang"].duplicated().sum()),
                   int(df["flag_nama_ganda"].sum()),
                   int((df["saldo_akhir"] < 0).sum())],
    })
    st.dataframe(q, width="stretch", hide_index=True)
