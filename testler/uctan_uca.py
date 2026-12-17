"""Uçtan uca çevrimdışı test: sahte kent verisiyle tüm fonksiyonları çalıştırır.

Çalıştırma:  python testler/uctan_uca.py
Ağ gerektirmez (Macrostrat isteği taklit edilir; DEM, NASA ve nüfus sahte dosyalardır).
"""
import os, sys, shutil, tempfile, traceback

KOK = tempfile.mkdtemp(prefix="ka_test_")
os.environ["KENTANALIZI_KOK"] = KOK
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import geopandas as gpd
import rasterio
import requests
from rasterio.transform import from_origin
from shapely.geometry import LineString, Polygon, Point
from shapely import affinity

import kentanalizi as ka

np.random.seed(0)
Y, A, R = (37.8812, 41.1351), "test", 1500


class _Yanit:
    def raise_for_status(self): pass
    def json(self):
        return {"success": {"data": [{"scale": "small", "name": "Miocene undifferentiated", "lith": "",
                                      "b_int_name": "Miocene", "t_int_name": "Miocene", "source_id": 147}]}}


requests.get = lambda *a, **k: _Yanit()

# ---- sahte veri
c = gpd.GeoSeries([Point(Y[1], Y[0])], crs=4326)
utm = c.estimate_utm_crs()
cx, cy = c.to_crs(utm).iloc[0].coords[0]


def kaydet(k, geoms, **cols):
    g = gpd.GeoDataFrame(cols, geometry=geoms, crs=utm).to_crs(4326) if geoms else gpd.GeoDataFrame(geometry=[], crs=4326)
    g.to_file(ka._vy(A, R, k), driver="GeoJSON")


yollar, hw = [], []
for i in range(-14, 15):
    for d in (0, 1):
        o = i * 100
        yollar.append(LineString([(cx - 1500, cy + o), (cx + 1500, cy + o)] if d == 0 else [(cx + o, cy - 1500), (cx + o, cy + 1500)]))
        hw.append("primary" if i % 10 == 0 else "secondary" if i % 4 == 0 else "residential")
kaydet("yol", yollar, highway=hw, name=[None] * len(hw), length=[1.0] * len(hw))
nehir = LineString([(cx - 1600, cy + 600), (cx, cy + 300), (cx + 1600, cy + 500)])
kaydet("su", [nehir.buffer(30), nehir], natural=["water", None])
binalar = [affinity.translate(Polygon([(0, 0), (14, 0), (14, 10), (0, 10)]), cx + i * 100 + 20, cy + j * 100 + 20)
           for i in range(-12, 12) for j in range(-12, 12)]
kaydet("bina", binalar, building=["yes"] * len(binalar), **{"building:levels": [str(np.random.randint(1, 9)) for _ in binalar]})
kaydet("yesil", [Point(cx + 400, cy - 500).buffer(150)], leisure=["park"])
kaydet("tarim", [Polygon([(cx - 1500, cy - 1500), (cx - 700, cy - 1500), (cx - 700, cy - 900), (cx - 1500, cy - 900)])], landuse=["farmland"])
kaydet("sanayi", [Polygon([(cx + 600, cy - 1400), (cx + 1400, cy - 1400), (cx + 1400, cy - 700), (cx + 600, cy - 700)]),
                  Polygon([(cx - 400, cy - 400), (cx - 100, cy - 100), (cx - 100, cy - 400), (cx - 400, cy - 100)])],
       name=["Rafineri", "Papyon (geçersiz geometri)"], landuse=["industrial", "industrial"])
kaydet("saglik", [Point(cx + 300 * k, cy - 200 * k) for k in range(-3, 4)], amenity=["clinic"] * 7)
kaydet("okul", [Point(cx - 250 * k, cy + 150 * k) for k in range(-2, 3)], amenity=["school"] * 5)
for k in ("ibadet", "toplanma", "demiryolu", "kapali"):
    kaydet(k, [])

n = 130
X, Yg = np.meshgrid(np.arange(n), np.arange(n))
z = (540 + 40 * np.sin(X / 12) + 25 * np.cos(Yg / 17) + 0.5 * Yg).astype("float32")
with rasterio.open(ka._vy(A, R, "dem", "tif"), "w", driver="GTiff", height=n, width=n, count=1, dtype="float32",
                   crs=utm, transform=from_origin(cx - 1950, cy + 1950, 30, 30)) as d:
    d.write(z, 1)
with rasterio.open(ka._vy(A, R, "nasa_duyarlilik", "tif"), "w", driver="GTiff", height=20, width=20, count=1,
                   dtype="uint8", crs="EPSG:4326", transform=from_origin(41.05, 37.96, 1 / 120, 1 / 120), nodata=0) as d:
    d.write(np.random.randint(1, 6, (20, 20)).astype("uint8"), 1)
os.makedirs(ka.KURESEL, exist_ok=True)
with rasterio.open(f"{ka.KURESEL}/tur_ppp_2019_constrained.tif", "w", driver="GTiff", height=800, width=800, count=1,
                   dtype="float32", crs="EPSG:4326", transform=from_origin(40.97, 38.05, 1 / 1200, 1 / 1200), nodata=-99999) as d:
    d.write((np.random.rand(800, 800) * 20).astype("float32"), 1)

# ikinci alan (seri testi için): aynı veriyi kopyala
import glob
os.makedirs(f"{ka.VERI}/test2", exist_ok=True)
for f in glob.glob(f"{ka.VERI}/{A}/*"):
    shutil.copy(f, f"{ka.VERI}/test2/" + os.path.basename(f).replace(f"{A}_", "test2_", 1))

pd_rows = [["SK-1", Y[0], Y[1], d, n, "CL", 6.0, 1, 1, 1.2, 1, None, 18, 30, 18.5, None]
           for d, n in zip([1.5, 3, 4.5, 6, 9, 12], [12, 16, 12, 9, 19, 21])]
# SK-2: YASS 2 m, gevşek siltli kum (sıvılaşma beklenir), 13,5 m'de sıkı kum (N1,60 ≥ 30), 22 m (20 m altı), Vs verili
pd_rows += [["SK-2", Y[0] + 0.003, Y[1] - 0.002, d, n, z, 2.0, 0.75, 1, 1, None, idi, None, None, 19.0, vs]
            for d, n, z, idi, vs in [(1.5, 6, "SM", 12, 160), (3, 7, "SM", 12, 140), (4.5, 8, "SP-SM", 8, 170),
                                    (6, 10, "SM", 15, 180), (7.5, 30, "SC", 40, 230), (9, 9, "ML", 60, 185),
                                    (13.5, 60, "SP", 3, 280), (22, 12, "SM", 10, 200)]]
import pandas as pd
pd.DataFrame(pd_rows, columns=ka.SONDAJ_SUTUN + ka.SONDAJ_EK).to_csv(f"{ka.VERI}/{A}/{A}_sondaj.csv", index=False)


def _sivi_denetle():
    d, k = ka.sivilasma(A, SDS=0.485, Mw=7.5)
    s1 = d[d["kuyu"] == "SK-1"]
    assert (s1["sonuc"] == "gerekmez").all(), "CL/PI ≥ 12 elenmeliydi"
    s2 = d[d["kuyu"] == "SK-2"].set_index("derinlik_m")
    assert s2.loc[1.5, "sonuc"] == "gerekmez", "YASS üstü elenmeliydi"
    assert s2.loc[3.0, "sonuc"] == "sıvılaşma bekleniyor", s2.loc[3.0, "sonuc"]
    assert "16.6.5" in s2.loc[13.5, "degerlendirme"], s2.loc[13.5, "degerlendirme"]
    assert "20 m" in s2.loc[22.0, "degerlendirme"]
    assert s2.loc[3.0, "FS_vs"] < 1.1 and "Vs1" in s2.columns
    r = k.set_index("kuyu")
    assert r.loc["SK-2", "LPI"] > 0 and r.loc["SK-1", "LPI"] == 0
    assert os.path.exists(f"{ka.CIKTI}/{A}/tablo/{A}_sivilasma_profil.svg")
    # DTS=4: IDI > 35 ve N1,60 > 20 olan 7,5 m deneyi muaf
    d4, _ = ka.sivilasma(A, SDS=0.485, dts=4, grafik=False)
    assert "16.6.6" in d4.set_index(["kuyu", "derinlik_m"]).loc[("SK-2", 7.5), "degerlendirme"]
    try:
        ka.sivilasma(A)
        raise AssertionError("SDS yokken hata vermeliydi")
    except ValueError:
        pass
    # MASW profili ile Vs ataması (satırda Vs yok)
    g = pd.DataFrame({"kuyu": "M", "derinlik_m": [3.0, 6.0], "N": [8, 9], "zemin": "SM", "yass_m": 1.0})
    dv, _ = ka.sivilasma(veri=g, SDS=0.4, vs_profil=[(0, 4, 170), (4, 10, 190)], grafik=False)
    assert list(dv["Vs"]) == [170, 190]
    return k


def _geokod(sorgu):
    if "Gap" in sorgu:
        return gpd.GeoDataFrame(geometry=[Point(Y[1], Y[0]).buffer(0.003)], crs=4326)
    if "Hilal" in sorgu:
        return gpd.GeoDataFrame(geometry=[Point(Y[1] + 0.004, Y[0] - 0.003)], crs=4326)
    raise ValueError("yok")


ka.ox.geocode_to_gdf = _geokod


def _kiyas_denetle():
    g = ka.vs30_kiyas(A, Y, R)
    gr = g.set_index("ad")
    assert gr.loc["Gap", "konum"] == "sınır" and pd.notna(gr.loc["Gap", "tahmin_vs30"])
    assert gr.loc["Hilal", "konum"] == "nokta+400 m"
    assert gr.loc["Kardelen", "konum"] == "bulunamadı" and gr.loc["Kardelen", "olculen_sinif"] == "ZC"
    o = pd.DataFrame({"ad": ["P1", "P2"], "vs30": [250, 420], "enlem": [Y[0], 38.5], "boylam": [Y[1], 41.5]})
    p = ka.vs30_kiyas(A, Y, R, olcum=o).set_index("ad")
    assert pd.notna(p.loc["P1", "tahmin_vs30"]) and "alan dışı" in p.loc["P2", "konum"]
    return g


def _kiyas_tezi():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import kiyas_alpaslan2025 as kk
    ok, _, _ = kk.denetle()
    assert ok, "Alpaslan (2025) kıyası başarısız"

pd.DataFrame([["Test çökme", Y[0] + 0.002, Y[1] + 0.001, "test", 50, ""]], columns=ka.OBRUK_SUTUN).to_csv(
    f"{ka.VERI}/{A}/{A}_obruk.csv", index=False)

# Türkçe Excel biçimli sondaj CSV'si (; ayırıcı, virgüllü ondalık, Windows-1254, Türkçe karakterli kuyu adı)
os.makedirs(f"{ka.VERI}/excel", exist_ok=True)
with open(f"{ka.VERI}/excel/excel_sondaj.csv", "w", encoding="cp1254") as fh:
    fh.write("kuyu;enlem;boylam;derinlik_m;N;zemin;yass_m;CE;CB;CS;CR\n")
    for d, n in [("1,5", 10), ("3,0", 14), ("4,5", 18)]:
        fh.write(f"ŞK-1;37,8812;41,1351;{d};{n};CL;2,5;1;1;1,2;0,85\n")

# ---- testler
ADIMLAR = [
    ("durum", lambda: ka.durum()),
    ("ozet", lambda: ka.ozet(A, Y, R)),
    ("harita", lambda: ka.harita(A, Y, R, ["yol", "su", "saglik"], egim_esik=8)),
    ("disa_aktar", lambda: ka.disa_aktar(A, Y, R)),
    ("topografya", lambda: ka.topografya(A, Y, R, harita_goster=False)),
    ("dik_alanlar", lambda: ka.dik_alanlar(A, Y, R, 8)),
    ("jeoloji", lambda: ka.jeoloji(Y)),
    ("baglam", lambda: ka.baglam(A, Y, R)),
    ("vs30", lambda: ka.vs30(A, Y, R)),
    ("vs30_onbellek", lambda: ka.vs30(A, Y, R)),
    ("zemin_harita", lambda: ka.zemin_harita(A, Y, R)),
    ("sondaj_sablon", lambda: ka.sondaj_sablon("bos_alan")),
    ("sondaj", lambda: ka.sondaj(A, Y, R)),
    ("sondaj_harita", lambda: ka.sondaj_harita(A, Y, R)),
    ("sondaj_turkce_excel", lambda: (lambda k: k if (k["kuyu"].iloc[0] == "ŞK-1" and abs(k["yass_m"].iloc[0] - 2.5) < 1e-9
                                                       and k["son_derinlik_m"].iloc[0] == 4.5) else (_ for _ in ()).throw(
        AssertionError("Türkçe Excel CSV yanlış okundu")))(ka.sondaj("excel", grafik=False))),
    ("sondaj_sablon_sivilasma", lambda: ka.sivilasma("bos_alan", SDS=0.4, grafik=False)),
    ("sivilasma", _sivi_denetle),
    ("sivilasma_harita", lambda: ka.sivilasma_harita(A, Y, R, SDS=0.485)),
    ("kiyas_alpaslan2025", _kiyas_tezi),
    ("vs30_kiyas", _kiyas_denetle),
    ("vs30_kiyas_harita", lambda: ka.vs30_kiyas_harita(A, Y, R)),
    ("lab_sablon_sisme", lambda: ka.sisme(ka.lab_sablon(A))),
    ("obruk", lambda: ka.obruk(A, Y, R)),
    ("obruk_harita", lambda: ka.obruk_harita(A, Y, R)),
    ("adaylar", lambda: ka.adaylar(A, Y, R, esik=8, su_m=400, yapi_m=100)),
    ("harita_aday", lambda: ka.harita(A, Y, R, ["yol"], aday=ka.adaylar(A, Y, R, esik=8, su_m=400))),
    ("hekzagon", lambda: ka.hekzagon(A, Y, R, boyut=250)),
    ("hex_harita", lambda: ka.hex_harita(ka.hekzagon(A, Y, R, boyut=250), "nufus")),
]
for tema in ("pafta", "monokrom", "gece", "nolli", "topo", "eskiz", "zemin"):
    ADIMLAR.append((f"poster_{tema}", lambda t=tema: ka.poster(A, Y, R, tema=t, format="kare", vurgu=["saglik"], onizleme=False)))
ADIMLAR += [
    ("poster_A3_bosluk", lambda: ka.poster(A, Y, R, "monokrom", "A3", renk="#1d4e89", kenar=0.05, ust_bosluk=0.25, onizleme=False)),
    ("katmanli", lambda: ka.katmanli(A, Y, R, ("su", "yesil", "yol", "aday"), onizleme=False)),
    ("poster_aday_olcek", lambda: ka.poster(A, Y, R, "pafta", "ig", vurgu=["aday", "saglik"], olcek_cubugu=True,
                                            kuzey=True, onizleme=False)),
    ("seri", lambda: ka.seri({A: Y, "test2": Y}, dist=R, tema="pafta", format="kare", onizleme=False)),
]
ADIMLAR.append(("kutle", lambda: ka.kutle(A, Y, R, format="kare", vurgu=["x"], onizleme=False)))
ADIMLAR.append(("rapor", lambda: ka.rapor(A, Y, R, esik=8, su_m=400, SDS=0.485, vs30_olcum=True)))
ADIMLAR.append(("rapor_bolumler", lambda: (lambda h: h if all(b in h for b in ("4c-2. Sıvılaşma", "4b-2. Vs30", "LPI"))
                                           else (_ for _ in ()).throw(AssertionError("rapor bölümü eksik")))(
    open(f"{ka.CIKTI}/{A}/rapor/{A}_{R}_rapor.html", encoding="utf-8").read())))

hatalar = []
for ad, f in ADIMLAR:
    try:
        f()
        print(f"✓ {ad}")
    except Exception:
        hatalar.append(ad)
        print(f"✗ {ad}")
        traceback.print_exc()
shutil.rmtree(KOK, ignore_errors=True)
print(f"\n{len(ADIMLAR) - len(hatalar)}/{len(ADIMLAR)} başarılı", "| HATALI: " + ", ".join(hatalar) if hatalar else "")
sys.exit(1 if hatalar else 0)
