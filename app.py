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

# ------------------------------------------------------------------ DESAIN
NAVY, TEAL, ORANGE, SLATE = "#0F2A43", "#0E9AA7", "#F28C28", "#64748B"
FONT = "Inter, Segoe UI, Roboto, Arial, sans-serif"
WARNA_STATUS = {
    "Negatif": "#D64545", "Habis": "#9AA5B1", "Dead Stock": "#F28C28",
    "Rawan Habis": "#F2C14E", "Overstock": "#3E7CB1", "Normal": "#3BB273",
}
URUTAN_STATUS = list(WARNA_STATUS)

st.set_page_config(page_title="Dashboard Persediaan", page_icon="📦", layout="wide")

st.markdown(f"""
<style>
html, body, [class*="css"] {{ font-family: {FONT}; }}
#MainMenu, footer {{ visibility: hidden; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.2rem; padding-bottom: 2rem; max-width: 1500px; }}

/* banner */
.banner {{ background: linear-gradient(120deg, {NAVY} 0%, #17476b 55%, {TEAL} 100%);
  color: #fff; padding: 22px 28px; border-radius: 16px; margin-bottom: 18px;
  display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;
  box-shadow: 0 6px 18px rgba(15,42,67,.18); }}
.banner h1 {{ margin:0; font-size: 1.65rem; font-weight: 700; color:#fff; padding:0; letter-spacing:.2px; }}
.banner p  {{ margin:4px 0 0; opacity:.85; font-size:.92rem; }}
.chip {{ background: rgba(255,255,255,.16); border:1px solid rgba(255,255,255,.28);
  padding: 6px 14px; border-radius: 999px; font-size:.85rem; font-weight:600; white-space:nowrap; }}

/* kartu KPI */
.kpi {{ background:#fff; border-radius:14px; padding:16px 18px; border-left:5px solid {NAVY};
  box-shadow: 0 2px 10px rgba(15,42,67,.07); min-height:118px; }}
.kpi .l {{ font-size:.74rem; text-transform:uppercase; letter-spacing:.7px; color:{SLATE}; font-weight:600; }}
.kpi .v {{ font-size:1.85rem; font-weight:700; color:{NAVY}; line-height:1.25; margin-top:2px; }}
.kpi .s {{ font-size:.78rem; color:{SLATE}; margin-top:2px; }}
.kpi.teal {{ border-left-color:{TEAL}; }}  .kpi.orange {{ border-left-color:{ORANGE}; }}
.kpi.red  {{ border-left-color:#D64545; }} .kpi.red .v {{ color:#D64545; }}
.kpi.orange .v {{ color:#D9741A; }}

/* kotak insight */
.ins {{ background:#fff; border-radius:12px; padding:12px 16px; font-size:.88rem; color:#334155;
  box-shadow: 0 2px 8px rgba(15,42,67,.06); border-top:3px solid {TEAL}; height:100%; }}
.ins b {{ color:{NAVY}; }}

/* kartu grafik */
[class*="st-key-card"] {{ background:#fff; border-radius:14px; border:none !important;
  box-shadow: 0 2px 10px rgba(15,42,67,.07); padding: 6px 8px; }}
.ct {{ font-weight:700; color:{NAVY}; font-size:1.0rem; margin:2px 0 0 4px; }}
.cs {{ color:{SLATE}; font-size:.8rem; margin:0 0 4px 4px; }}

/* tab */
button[data-baseweb="tab"] {{ font-weight:600; font-size:.95rem; padding: 10px 16px; }}
div[data-baseweb="tab-list"] {{ gap: 4px; }}

/* sidebar */
section[data-testid="stSidebar"] {{ border-right: 1px solid #E2E8F0; }}
</style>
""", unsafe_allow_html=True)


def tata(fig, h=360, legend=False):
    fig.update_layout(
        height=h, margin=dict(l=6, r=10, t=10, b=6), showlegend=legend,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=12, color="#334155"),
        hoverlabel=dict(bgcolor="white", font_size=12, bordercolor="#CBD5E1"),
        legend=dict(orientation="h", yanchor="bottom", y=-0.25, xanchor="center", x=0.5, title=None),
    )
    fig.update_xaxes(showline=False, zeroline=False, gridcolor="#EDF1F6")
    fig.update_yaxes(showline=False, zeroline=False, gridcolor="#EDF1F6")
    return fig


def judul(t, s=""):
    st.markdown(f'<div class="ct">{t}</div>' + (f'<div class="cs">{s}</div>' if s else ""), unsafe_allow_html=True)


def kpi(label, value, sub="", tone=""):
    return f'<div class="kpi {tone}"><div class="l">{label}</div><div class="v">{value}</div><div class="s">{sub}</div></div>'


def fmt(n) -> str:
    return f"{n:,.0f}".replace(",", ".")


# ------------------------------------------------------------------ DATA
@st.cache_data(show_spinner=False)
def baca(query: str, _mtime: float) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(query, conn)


if not DB_PATH.exists():
    st.error(f"Database `{DB_PATH.name}` tidak ditemukan. Jalankan dulu: "
             "`python etl_dwh.py --input <file.xlsx> --tanggal YYYY-MM-DD`")
    st.stop()

mtime = DB_PATH.stat().st_mtime
df_all = baca("SELECT * FROM vw_persediaan", mtime)
log = baca("SELECT * FROM etl_log ORDER BY log_id DESC", mtime)

# ------------------------------------------------------------------ SIDEBAR
st.sidebar.markdown("### 🔎 Filter data")
periode = sorted(df_all["tanggal"].unique())
tgl = st.sidebar.selectbox("Tanggal posisi", periode, index=len(periode) - 1)
df = df_all[df_all["tanggal"] == tgl].copy()

status_pilih = st.sidebar.multiselect("Status stok", URUTAN_STATUS, default=URUTAN_STATUS)
kelompok_pilih = st.sidebar.multiselect("Kelompok kode (2 digit awal)", sorted(df["kelompok_kode"].unique()),
                                        placeholder="Semua kelompok")
cari = st.sidebar.text_input("Cari kode / nama barang", placeholder="mis. INDOMI atau 0001110")
top_n = st.sidebar.slider("Jumlah Top-N pada grafik", 5, 20, 10)

mask = df["status_stok"].isin(status_pilih)
if kelompok_pilih:
    mask &= df["kelompok_kode"].isin(kelompok_pilih)
if cari:
    mask &= (df["nama_barang"].str.contains(cari, case=False, na=False)
             | df["kode_barang"].str.contains(cari, case=False, na=False))
f = df[mask]
st.sidebar.caption(f"Menampilkan **{fmt(len(f))}** dari {fmt(len(df))} SKU")

# ------------------------------------------------------------------ BANNER
st.markdown(f"""
<div class="banner">
  <div><h1>📦 Dashboard Posisi Persediaan</h1>
  <p>Ringkasan stok, penjualan, dan risiko persediaan · satuan: unit</p></div>
  <div class="chip">Posisi per {tgl}</div>
</div>""", unsafe_allow_html=True)

if f.empty:
    st.warning("Tidak ada data yang cocok dengan filter.")
    st.stop()

# ------------------------------------------------------------------ KPI
n = len(f)
rata_stok = ((f["saldo_awal"] + f["saldo_akhir"]) / 2).sum()
perputaran = f["sales"].sum() / rata_stok if rata_stok > 0 else 0
n_dead, n_neg = int((f["status_stok"] == "Dead Stock").sum()), int((f["status_stok"] == "Negatif").sum())
n_rawan = int((f["status_stok"] == "Rawan Habis").sum())

cols = st.columns(6)
cards = [
    kpi("Jumlah SKU", fmt(n), "barang aktif terdata", ""),
    kpi("Saldo Akhir", fmt(f["saldo_akhir"].sum()), "total unit di gudang", "teal"),
    kpi("Total Sales", fmt(f["sales"].sum()), "unit terjual periode ini", "teal"),
    kpi("Perputaran Stok", f"{perputaran:.2f}x", "sales ÷ rata-rata stok", ""),
    kpi("Dead Stock", fmt(n_dead), f"{n_dead / n:.0%} SKU tidak terjual", "orange"),
    kpi("Stok Negatif", fmt(n_neg), f"+ {n_rawan} SKU rawan habis", "red"),
]
for c, h in zip(cols, cards):
    c.markdown(h, unsafe_allow_html=True)

# ------------------------------------------------------------------ INSIGHT
terjual = f[f["sales"] > 0].sort_values("sales", ascending=False)
k20 = max(int(len(terjual) * 0.2), 1)
pareto = terjual["sales"].head(k20).sum() / terjual["sales"].sum() if len(terjual) else 0
stok_dead = int(f.loc[f["status_stok"] == "Dead Stock", "saldo_akhir"].sum())
top1 = terjual.iloc[0] if len(terjual) else None

st.write("")
i1, i2, i3 = st.columns(3)
i1.markdown(f'<div class="ins">💡 <b>{pareto:.0%}</b> dari total penjualan datang dari 20% SKU teratas '
            f'({fmt(k20)} dari {fmt(len(terjual))} SKU yang terjual).</div>', unsafe_allow_html=True)
i2.markdown(f'<div class="ins">🧊 Dead stock menahan <b>{fmt(stok_dead)} unit</b> '
            f'({stok_dead / max(f["saldo_akhir"].sum(), 1):.0%} dari total stok) pada {fmt(n_dead)} SKU yang tidak laku.</div>',
            unsafe_allow_html=True)
i3.markdown(f'<div class="ins">🏆 Terlaris: <b>{top1["nama_barang"] if top1 is not None else "-"}</b> '
            f'dengan {fmt(top1["sales"]) if top1 is not None else 0} unit.</div>', unsafe_allow_html=True)
st.write("")

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["📊 Ringkasan", "⚠️ Analisis Stok", "🏷️ Kelompok & Merek", "🗂️ Data Detail", "🛡️ Kualitas Data & DWH"])

# ------------------------------------------------------------------ TAB 1
with tab1:
    c1, c2 = st.columns([3, 2])
    with c1, st.container(key="card_wf"):
        judul("Alur mutasi stok", "Dari saldo awal sampai saldo akhir")
        s = f[["saldo_awal", "total_penerimaan", "pengeluaran_supplier", "sales",
               "pengeluaran_lain", "mpp", "saldo_akhir"]].sum()
        y = [s.saldo_awal, s.total_penerimaan, -s.pengeluaran_supplier, -s.sales, -s.pengeluaran_lain, s.mpp, s.saldo_akhir]
        wf = go.Figure(go.Waterfall(
            orientation="v", x=["Saldo awal", "Terima", "Retur supplier", "Sales", "Keluar lain", "M.P.P.", "Saldo akhir"],
            measure=["absolute", "relative", "relative", "relative", "relative", "relative", "total"], y=y,
            text=[fmt(v) for v in y], textposition="outside", cliponaxis=False,
            connector={"line": {"color": "#CBD5E1", "width": 1}},
            increasing={"marker": {"color": "#3BB273"}}, decreasing={"marker": {"color": "#D64545"}},
            totals={"marker": {"color": NAVY}}))
        st.plotly_chart(tata(wf, 380).update_yaxes(title=None).update_xaxes(tickangle=0, tickfont_size=11), width="stretch")
    with c2, st.container(key="card_pie"):
        judul("Komposisi status stok", "Jumlah SKU per status")
        ds = f["status_stok"].value_counts().reindex(URUTAN_STATUS).dropna().reset_index()
        ds.columns = ["status_stok", "jumlah"]
        ds["label"] = ds["status_stok"] + " · " + ds["jumlah"].map(fmt)
        pie = px.pie(ds, names="label", values="jumlah", hole=0.62, color="label",
                     color_discrete_map={r.label: WARNA_STATUS[r.status_stok] for r in ds.itertuples()})
        pie.update_traces(textinfo="none", sort=False,
                          marker=dict(line=dict(color="#fff", width=2)),
                          hovertemplate="<b>%{label}</b><br>%{value} SKU (%{percent})<extra></extra>")
        pie.add_annotation(text=f"<b>{fmt(n)}</b><br><span style='font-size:11px;color:#64748B'>SKU</span>",
                           x=0.5, y=0.58, xref="paper", yref="paper", showarrow=False,
                           font=dict(size=22, color=NAVY))
        st.plotly_chart(tata(pie, 380, legend=True).update_layout(
            margin=dict(l=6, r=6, t=6, b=6),
            legend=dict(orientation="h", x=0.5, xanchor="center", y=-0.02, yanchor="top", font_size=11)),
            width="stretch")

    c3, c4 = st.columns(2)
    with c3, st.container(key="card_top_sales"):
        judul(f"Top {top_n} penjualan", "Unit terjual, urut terbesar")
        t = f.nlargest(top_n, "sales").sort_values("sales")
        fg = go.Figure(go.Bar(x=t["sales"], y=t["nama_barang"], orientation="h",
                              marker_color=TEAL, text=t["sales"].map(fmt), textposition="outside",
                              cliponaxis=False, customdata=t[["kode_barang", "saldo_akhir"]],
                              hovertemplate="<b>%{y}</b><br>Kode %{customdata[0]}<br>Sales %{x:,.0f}<br>Stok akhir %{customdata[1]:,.0f}<extra></extra>"))
        st.plotly_chart(tata(fg, 420).update_xaxes(visible=False).update_yaxes(gridcolor="rgba(0,0,0,0)"),
                        width="stretch")
    with c4, st.container(key="card_top_stok"):
        judul(f"Top {top_n} saldo akhir", "Unit stok terbanyak, warna = status")
        t = f.nlargest(top_n, "saldo_akhir").sort_values("saldo_akhir")
        fg = go.Figure(go.Bar(x=t["saldo_akhir"], y=t["nama_barang"], orientation="h",
                              marker_color=[WARNA_STATUS[x] for x in t["status_stok"]],
                              text=t["saldo_akhir"].map(fmt), textposition="outside", cliponaxis=False,
                              customdata=t[["kode_barang", "status_stok", "sales"]],
                              hovertemplate="<b>%{y}</b><br>Kode %{customdata[0]}<br>Stok %{x:,.0f}<br>Status %{customdata[1]}<br>Sales %{customdata[2]:,.0f}<extra></extra>"))
        st.plotly_chart(tata(fg, 420).update_xaxes(visible=False).update_yaxes(gridcolor="rgba(0,0,0,0)"),
                        width="stretch")

    if len(periode) > 1:
        with st.container(key="card_tren"):
            judul("Tren antar periode")
            tren = df_all.groupby("tanggal")[["saldo_akhir", "sales"]].sum().reset_index()
            st.plotly_chart(tata(px.line(tren, x="tanggal", y=["saldo_akhir", "sales"], markers=True,
                                         color_discrete_sequence=[NAVY, TEAL]), 340, legend=True), width="stretch")

# ------------------------------------------------------------------ TAB 2
with tab2:
    with st.container(key="card_scatter"):
        judul("Sales vs saldo akhir per SKU",
              "Skala logaritmik. Titik di kiri-atas = stok besar tetapi penjualan kecil (indikasi overstock)")
        pos = f[(f["sales"] > 0) & (f["saldo_akhir"] > 0)]
        sc = px.scatter(pos, x="sales", y="saldo_akhir", color="status_stok", log_x=True, log_y=True,
                        color_discrete_map=WARNA_STATUS, hover_name="nama_barang",
                        hover_data={"kode_barang": True, "hari_persediaan": ":.1f", "perputaran_stok": ":.2f"},
                        opacity=0.75, category_orders={"status_stok": URUTAN_STATUS})
        sc.update_traces(marker=dict(size=8, line=dict(width=.6, color="#fff")))
        st.plotly_chart(tata(sc, 440, legend=True).update_xaxes(title="Sales (unit)", tickvals=[1, 10, 100, 1000], ticktext=["1", "10", "100", "1.000"])
                        .update_yaxes(title="Saldo akhir (unit)", tickvals=[1, 10, 100, 1000], ticktext=["1", "10", "100", "1.000"]),
                        width="stretch")

    kolom = ["kode_barang", "nama_barang", "saldo_awal", "total_penerimaan", "sales",
             "saldo_akhir", "hari_persediaan", "perputaran_stok"]
    cfg = {"hari_persediaan": st.column_config.NumberColumn("hari persediaan", format="%.1f"),
           "perputaran_stok": st.column_config.NumberColumn("perputaran", format="%.2f")}

    def daftar(judul_, status, urut, asc, bantu, ikon):
        sub = f[f["status_stok"] == status].sort_values(urut, ascending=asc)
        with st.expander(f"{ikon}  {judul_} — {fmt(len(sub))} SKU"):
            st.caption(bantu)
            st.dataframe(sub[kolom], width="stretch", hide_index=True, column_config=cfg, height=300)
            st.download_button("⬇ Unduh CSV", sub[kolom].to_csv(index=False).encode("utf-8"),
                               file_name=f"{status.lower().replace(' ', '_')}.csv", mime="text/csv",
                               key=f"dl_{status}")

    st.write("")
    daftar("Stok negatif", "Negatif", "saldo_akhir", True,
           "Saldo akhir minus: umumnya penjualan tercatat sebelum faktur pembelian diinput. Prioritas stock opname.", "🔴")
    daftar("Dead stock", "Dead Stock", "saldo_akhir", False,
           "Ada stok tetapi tidak terjual sama sekali dalam periode. Diurutkan dari stok terbesar.", "🟠")
    daftar("Rawan habis", "Rawan Habis", "hari_persediaan", True,
           "Stok diperkirakan habis dalam ≤ 7 hari berdasarkan laju penjualan periode ini. Segera pesan ulang.", "🟡")
    daftar("Overstock", "Overstock", "hari_persediaan", False,
           "Stok cukup untuk > 60 hari penjualan. Pertimbangkan promosi atau tunda pembelian.", "🔵")

# ------------------------------------------------------------------ TAB 3
with tab3:
    st.caption("Kelompok = 2 digit awal kode barang; merek = kata pertama nama barang. "
               "Keduanya atribut turunan (belum ada master kategori di sumber data).")
    c1, c2 = st.columns(2)
    with c1, st.container(key="card_kel"):
        judul("Per kelompok kode", "20 kelompok dengan sales terbesar")
        g = (f.groupby("kelompok_kode").agg(sku=("kode_barang", "count"), sales=("sales", "sum"),
                                            saldo_akhir=("saldo_akhir", "sum"))
             .reset_index().sort_values("sales", ascending=False))
        fig = px.bar(g.head(20), x="kelompok_kode", y=["sales", "saldo_akhir"], barmode="group",
                     color_discrete_sequence=[TEAL, NAVY])
        fig.update_xaxes(title=None, type="category").update_yaxes(title=None)
        st.plotly_chart(tata(fig, 380, legend=True), width="stretch")
        st.dataframe(g, width="stretch", hide_index=True, height=260)
    with c2, st.container(key="card_merek"):
        judul(f"Top {top_n} merek", "Luas kotak = sales, warna = saldo akhir")
        m = (f.groupby("merek").agg(sku=("kode_barang", "count"), sales=("sales", "sum"),
                                    saldo_akhir=("saldo_akhir", "sum"))
             .reset_index().sort_values("sales", ascending=False).head(top_n))
        fig = go.Figure(go.Treemap(
            labels=m["merek"], parents=[""] * len(m), values=m["sales"],
            marker=dict(colors=m["saldo_akhir"], colorscale=["#D9F0F2", TEAL, NAVY],
                        line=dict(color="#fff", width=2), pad=dict(t=0, l=0, r=0, b=0)),
            tiling=dict(pad=0), texttemplate="<b>%{label}</b><br>%{value}", textfont=dict(size=13),
            customdata=m[["sku", "saldo_akhir"]], pathbar=dict(visible=False),
            hovertemplate="<b>%{label}</b><br>Sales %{value:,.0f}<br>SKU %{customdata[0]}<br>Saldo akhir %{customdata[1]:,.0f}<extra></extra>"))
        st.plotly_chart(tata(fig, 380), width="stretch")
        st.dataframe(m, width="stretch", hide_index=True, height=260)

# ------------------------------------------------------------------ TAB 4
with tab4:
    with st.container(key="card_detail"):
        judul("Data detail SKU", f"{fmt(len(f))} baris sesuai filter")
        tampil = ["kode_barang", "nama_barang", "kelompok_kode", "merek", "status_stok", "saldo_awal",
                  "penerimaan_supplier", "pengeluaran_supplier", "sales", "pengeluaran_lain", "mpp",
                  "saldo_akhir", "hari_persediaan", "perputaran_stok"]
        st.dataframe(f[tampil], width="stretch", hide_index=True, height=520,
                     column_config={"hari_persediaan": st.column_config.NumberColumn(format="%.1f"),
                                    "perputaran_stok": st.column_config.NumberColumn(format="%.2f")})
        st.download_button("⬇ Unduh data terfilter (CSV)", f[tampil].to_csv(index=False).encode("utf-8"),
                           file_name=f"persediaan_{tgl}.csv", mime="text/csv")

# ------------------------------------------------------------------ TAB 5
with tab5:
    c1, c2 = st.columns([3, 2])
    with c1, st.container(key="card_etl"):
        judul("Riwayat ETL & rekonsiliasi")
        if log.empty:
            st.info("Belum ada log ETL.")
        else:
            t0 = log.iloc[0]
            lulus = t0["cek_rekonsiliasi"].startswith("PASS")
            (st.success if lulus else st.error)(
                f"Rekonsiliasi terakhir: **{t0['cek_rekonsiliasi'].split('|')[0].strip()}** · "
                f"{fmt(t0['baris_load'])} baris dimuat dari {fmt(t0['baris_sumber'])} "
                f"({fmt(t0['baris_ditolak'])} ditolak) · {t0['waktu_proses']}")
            with st.expander("Detail rekonsiliasi (DWH vs baris TOTAL laporan)"):
                st.text(t0["cek_rekonsiliasi"].replace("; ", "\n"))
            st.dataframe(log.drop(columns=["cek_rekonsiliasi"]), width="stretch", hide_index=True)
        judul("Profil kualitas data (data yang dimuat)")
        q = pd.DataFrame({
            "pemeriksaan": ["Nilai kosong", "Kode barang duplikat", "SKU dengan nama sama (kode berbeda)", "Saldo akhir negatif"],
            "jumlah": [int(df.isna().drop(columns=["hari_persediaan", "perputaran_stok"]).sum().sum()),
                       int(df["kode_barang"].duplicated().sum()), int(df["flag_nama_ganda"].sum()),
                       int((df["saldo_akhir"] < 0).sum())]})
        st.dataframe(q, width="stretch", hide_index=True)
    with c2, st.container(key="card_skema"):
        judul("Skema bintang")
        st.markdown("`dim_tanggal` + `dim_barang` + `dim_status_stok`  →  **`fact_posisi_persediaan`**  \n(grain: 1 SKU × 1 tanggal posisi)")
        st.markdown(
            "**Definisi metrik**\n"
            "- **Perputaran stok** = sales ÷ rata-rata(saldo awal, saldo akhir)\n"
            "- **Hari persediaan** = saldo akhir ÷ (sales ÷ hari periode); kosong bila sales = 0\n"
            "- **Status stok**: Negatif → Habis → Dead Stock → Rawan Habis (≤ 7 hari) → Overstock (> 60 hari) → Normal\n\n"
            "Jumlah hari periode dan ambang batas diatur di konfigurasi `etl_dwh.py`.")
