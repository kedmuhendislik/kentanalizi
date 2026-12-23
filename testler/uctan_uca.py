"""Uçtan uca çevrimdışı test: sahte kent verisiyle tüm fonksiyonları çalıştırır.

Çalıştırma:  python testler/uctan_uca.py
Ağ gerektirmez (Macrostrat isteği taklit edilir; DEM, NASA ve nüfus sahte dosyalardır).
"""
import contextlib, io, os, sys, shutil, tempfile, traceback

KOK = tempfile.mkdtemp(prefix="ka_test_")
os.environ["KENTANALIZI_KOK"] = KOK
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import geopandas as gpd
import rasterio
import requests
from rasterio.transform import from_origin
from shapely.geometry import LineString, Polygon, Point, box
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
utm = ka._metrik_crs(*Y)          # Türkiye: TUREF/TM42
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
kaydet("su", [nehir.buffer(30), nehir], natural=["water", None], waterway=[None, "river"])
binalar = [affinity.translate(Polygon([(0, 0), (14, 0), (14, 10), (0, 10)]), cx + i * 100 + 20, cy + j * 100 + 20)
           for i in range(-12, 12) for j in range(-12, 12)]
kaydet("bina", binalar, building=["yes"] * len(binalar), **{"building:levels": [str(np.random.randint(1, 9)) for _ in binalar]})
kaydet("yesil", [Point(cx + 400, cy - 500).buffer(150), Point(cx - 600, cy + 200).buffer(20)], leisure=["park", "playground"])
kaydet("tarim", [Polygon([(cx - 1500, cy - 1500), (cx - 700, cy - 1500), (cx - 700, cy - 900), (cx - 1500, cy - 900)])], landuse=["farmland"])
kaydet("sanayi", [Polygon([(cx + 600, cy - 1400), (cx + 1400, cy - 1400), (cx + 1400, cy - 700), (cx + 600, cy - 700)]),
                  Polygon([(cx - 400, cy - 400), (cx - 100, cy - 100), (cx - 100, cy - 400), (cx - 400, cy - 100)])],
       name=["Rafineri", "Papyon (geçersiz geometri)"], landuse=["industrial", "industrial"])
kaydet("saglik", [Point(cx + 300 * k, cy - 200 * k) for k in range(-3, 4)], amenity=["clinic"] * 7,
       name=["1 Nolu Aile Sağlığı Merkezi", "Özel Klinik", None, "BATMAN 3 NOLU AİLE SAĞLIĞI MERKEZİ", None, None, "Diş"])
kaydet("okul", [Point(cx - 250 * k, cy + 150 * k) for k in range(-2, 3)], amenity=["school"] * 4 + ["kindergarten"],
       name=["Atatürk İlkokulu", "CUMHURİYET ORTAOKULU", "Batman Anadolu Lisesi", "Gap İlköğretim Okulu", "Gül Anaokulu"])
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
ADIMLAR.append(("rapor_bolumler", lambda: _rapor_temel()))


def _rapor_temel():
    kok = f"{ka.CIKTI}/{A}/rapor/{A}_{R}_rapor"
    h = open(kok + ".html", encoding="utf-8").read()
    for b in ("Sıvılaşma değerlendirmesi", "Yayımlanmış MASW", "LPI", "Raporun sınırları"):
        assert b in h, b
    assert open(kok + ".pdf", "rb").read(5) == b"%PDF-"


# ---- uydu verisi taklidi (Planetary Computer STAC yerine)
import datetime as _dt


class _Varlik:
    def __init__(self, href):
        self.href = href


class _Oge:
    def __init__(self, kol, i):
        self.id = f"{kol}-{i}"
        self.datetime = _dt.datetime(2023, 7, 10 + i)
        self.properties = {"eo:cloud_cover": 5 + i, "s2:processing_baseline": "05.09",
                           "esa_worldcover:product_version": "2.0.0"}
        anahtar = {"sentinel-2-l2a": ["B04", "B08", "SCL"], "landsat-c2-l2": ["lwir11", "qa_pixel"],
                   "esa-worldcover": ["map"], "jrc-gsw": ["transitions", "occurrence"]}[kol]
        self.assets = {k: _Varlik(f"sahte://{kol}/{k}/{i}") for k in anahtar}


def _sahte_ara(kol, bbox, tarih=None, sorgu=None, n=200):
    return [_Oge(kol, i) for i in range({"esa-worldcover": 1, "jrc-gsw": 1}.get(kol, 3))]


def _sahte_oku(href, tr, shape, crs, yontem="nearest", kayip=None):
    H, W = shape
    gx = tr.c + (np.arange(W) + 0.5) * tr.a
    gy = tr.f + (np.arange(H) + 0.5) * tr.e
    XX, YY = np.meshgrid(gx - cx, gy - cy)
    r = np.hypot(XX, YY)
    nehir_m = np.abs(YY - (300 + 0.15 * np.abs(XX))) < 40
    sahne = int(href.rsplit("/", 1)[1])
    k = href.split("/")[3]
    if k == "B04":
        return (1000 + 900 - 400 * np.exp(-((XX - 400) ** 2 + (YY + 500) ** 2) / 2e4)).astype("float32")
    if k == "B08":
        return (1000 + 2200 + 1500 * np.exp(-((XX - 400) ** 2 + (YY + 500) ** 2) / 2e4) - 800 * (r < 700)).astype("float32")
    if k == "SCL":
        a = np.full(shape, 4.0, "float32")
        a[(r < 200) & (sahne == 0)] = 9
        a[nehir_m] = 6
        return a
    if k == "lwir11":
        K = 303 + 12 * np.exp(-r ** 2 / 8e5) - 6 * nehir_m
        return ((K - 149.0) / 0.00341802).astype("float32")
    if k == "qa_pixel":
        a = np.full(shape, 21824.0, "float32")
        a[(r < 250) & (sahne == 1)] = 21824 | 8
        return a
    if k == "map":
        a = np.full(shape, 30.0, "float32")
        a[r < 1000] = 50
        a[(XX - 400) ** 2 + (YY + 500) ** 2 < 150 ** 2] = 10
        a[(XX < -700) & (YY < -900)] = 40
        a[nehir_m] = 80
        return a
    if k == "transitions":
        return np.where(nehir_m, 1.0, np.nan).astype("float32")
    if k == "occurrence":
        return np.where(nehir_m, 95.0, 0.0).astype("float32")
    raise KeyError(k)


GERCEK_OKU = ka._stac_oku
ka._stac_ara = _sahte_ara
ka._stac_oku = _sahte_oku


def _bitki():
    k, t = ka.bitki(A, Y, R, yil=2023, onizleme=False)
    assert 0.2 < float(np.nanmedian(k.dizi)) < 0.8, np.nanmedian(k.dizi)
    assert "yapılaşmış" in set(t["sinif"])
    return k


def _sicaklik():
    k, t = ka.sicaklik(A, Y, R, yillar=(2023, 2023), onizleme=False)
    fark = float(t.loc[t["gosterge"] == "yüzey ısı adası farkı (K)", "deger"].iloc[0])
    assert fark > 0, fark
    assert 28 < float(np.nanmedian(k.dizi)) < 45
    return k


def _su():
    hk, t, ag = ka.su(A, Y, R, drenaj_km2=0.3, onizleme=False)
    assert len(ag) > 0 and (t["alan_ha"].diff().dropna() >= 0).all()
    return hk


def _yass():
    import pandas as pd
    rng = np.random.default_rng(3)
    nok = []
    for i in range(18):
        dx, dy = rng.uniform(-1300, 1300, 2)
        from pyproj import Transformer
        lon, lat = Transformer.from_crs(utm, 4326, always_xy=True).transform(cx + dx, cy + dy)
        nok.append({"kuyu": f"K{i}", "enlem": lat, "boylam": lon, "yass_m": 3 + 0.002 * (dx + 1300) + rng.normal(0, 0.3)})
    nok.append({"kuyu": "KURU", "enlem": Y[0], "boylam": Y[1], "yass_m": None})
    K, S, cv = ka.yeraltisuyu(A, Y, R, veri=pd.DataFrame(nok), onizleme=False)
    assert cv.iloc[0]["RMSE_m"] < 1.5, cv
    return K


ADIMLAR += [
    ("koordinat_cevir_ED50", lambda: _koord()),
    ("vaka_paketi", lambda: (ka.vaka(Y)["kod"] == "batman") or (_ for _ in ()).throw(AssertionError("paket"))),
    ("egriler_dxf", lambda: (lambda g: len(g) > 5 or (_ for _ in ()).throw(AssertionError("eğri")))(ka.egriler(A, Y, R))),
    ("arazi_yer_sekli", lambda: ka.arazi(A, Y, R, onizleme=False)),
    ("profil", lambda: (lambda p: p["kot"].notna().all() or (_ for _ in ()).throw(AssertionError("profil")))(
        ka.profil(A, Y, R, aci=45))),
    ("bitki_ndvi", _bitki),
    ("sicaklik_lst", _sicaklik),
    ("su_hand_taskin", _su),
    ("yeraltisuyu_kriging", _yass),
    ("morfoloji", lambda: ka.morfoloji(A, Y, R)),
    ("gok_gorus_svf", lambda: ka.gok_gorus(A, Y, 600, res=4, yaricap=60, yon=8, onizleme=False)),
    ("lcz", lambda: ka.lcz(A, Y, R, onizleme=False)),
    ("donatilar_ad_ile", lambda: _donati()),
    ("erisim_mpyy_una", lambda: _erisim()),
    ("mekansal_istatistik", lambda: _istat()),
    ("spektrum_tbdy", lambda: _spektrum()),
    ("sivilasma_Ss_zemin", lambda: _sivi_ss()),
    ("faylar_gem", lambda: _fay()),
    ("golge_gunes_BRE209", lambda: _golge()),
    ("puruzluluk_macdonald", lambda: _puruz()),
    ("kent3d_lod1", lambda: _kent3d()),
    ("gorunurluk", lambda: _gorunur()),
    ("denetim", lambda: ka.denetim(ag=False)),
    ("sentez_rehber", lambda: _sentez()),
    ("uygunluk", lambda: _uygunluk()),
    ("sondaj_onerisi", lambda: _sondaj_onerisi()),
    ("taskin", lambda: _taskin()),
    ("yagis", lambda: _yagis()),
    ("vaka_verisi", lambda: _vaka_verisi()),
    ("arazi_modeli_ve_sinama", lambda: _arazi_sinama()),
    ("onbellek_kesme", lambda: _onbellek_kesme()),
    ("veri_katmani", lambda: _veri_katmani()),
    ("urun_hatti", lambda: _urun_hatti()),
    ("derlenmis_cekirdek", lambda: _derlenmis_cekirdek()),
    ("bellek_ve_kalite", lambda: _bellek()),
    ("bina_yasi", lambda: _bina_yasi()),
    ("deprem_hasar", lambda: _deprem_hasar()),
    ("taskin_sondaj_konum_poster", lambda: _yeni_posterler()),
    ("kesit", lambda: ka.kesit(A, Y, R, aci=0, onizleme=False)),
    ("levha_A2", lambda: _levha()),
]
ADIMLAR += [
    ("gorsel_golge_poster", lambda: _gorsel_golge()),
    ("gorsel_golge_animasyon", lambda: _gorsel_anim()),
    ("gorsel_sirt_cizgileri", lambda: _gorsel_sirt()),
    ("gorsel_yonelim_gulu", lambda: ka.yonelim_gulu(A, Y, R, onizleme=False)),
    ("gorsel_iki_degiskenli", lambda: _gorsel_iki()),
    ("gorsel_gunes_yolu", lambda: ka.gunes_yolu(Y, alan=A, onizleme=False)),
    ("gorsel_yonelim_seri", lambda: _gorsel_seri()),
    ("gorsel_kutle_gunes", lambda: _gorsel_kutle()),
    ("gorsel_poster_gunes", lambda: ka.poster(A, Y, R, tema="gunes", format="kare", onizleme=False)),
    ("gorsel_levha_uydusuz", lambda: _gorsel_levha()),
    ("kent3d_gunes_rengi", lambda: ka.kent3d(A, Y, R, renk="gunes", bicimler=("html",), onizleme=False)),
    ("gorsel_ag_mesafe", lambda: _gorsel_ag()),
    ("gorsel_golge_matrisi", lambda: _gorsel_matris()),
]
for tema in ("isi", "bitki", "su"):
    ADIMLAR.append((f"poster_{tema}", lambda t=tema: ka.poster(A, Y, R, tema=t, format="kare", onizleme=False)))
ADIMLAR.append(("rapor_tam", lambda: _rapor_tam()))


def _rapor_tam():
    yol = ka.rapor(A, Y, R, esik=8, su_m=400, kapsam="tam", hazirlayan="Deneme")
    h = open(yol, encoding="utf-8").read()
    for b in ("Özet", "Çalışma alanı", "Arazi", "Jeoloji ve zemin", "Deprem", "Su<", "Bitki örtüsü, sıcaklık ve güneş", "Yapılaşma",
              "Donatılara yürüme mesafesi", "Birleşik değerlendirme ve öneriler", "Raporun sınırları", "Bitki örtüsü yoğunluğu (NDVI)",
              "Yaz yüzey sıcaklığı", "Yerel iklim bölgeleri", "İnceleme önceliği", "Önce incelenmesi önerilen", "Deneme"):
        assert b in h, b
    assert "üretilemeyen kısımlar" not in h, "tam raporda eksik bölüm var"
    govde = h.split("</style>")[1]
    for b in ("⚠", ">nan<", ">None<", "/content/", "İndiriliyor", "_ort", "alan_ha"):
        assert b not in govde, f"ham çıktı rapora sızmış: {b}"
    assert open(yol[:-5] + ".pdf", "rb").read(5) == b"%PDF-"
    assert os.path.getsize(yol[:-5] + "_hesap_gunlugu.txt") > 1000


def _koord():
    import pandas as pd
    t = pd.DataFrame({"kuyu": ["SK1", "AC1"], "x": [4197081.657, 424763.443], "y": [424582.0945, 4196967.011]})
    r = ka.koordinat_cevir(t, "ED50/TM42")
    assert abs(r.loc[0, "enlem"] - 37.901407) < 1e-5 and abs(r.loc[0, "boylam"] - 41.142413) < 1e-5, r
    assert abs(r.loc[1, "enlem"] - 37.9004) < 1e-3, r


def _donati():
    d = ka.donatilar(A, Y, R)
    turler = set(d["tur"])
    beklenen = {"ilkokul", "ortaokul", "lise", "kres_anaokulu", "aile_sagligi", "oyun_alani"}
    assert beklenen <= turler, turler
    assert (d["tur"] == "aile_sagligi").sum() == 2


def _erisim():
    t, b, hx = ka.erisim(A, Y, R, onizleme=False)
    assert {"ilkokul", "aile_sagligi"} <= set(t["donati"]) and t["bina_kapsam_%"].between(0, 100).all()
    assert (b["gravity_ilkokul"] >= 0).all()


def _istat():
    _, _, hx = ka.morfoloji(A, Y, R)
    hx, oz = ka.mekansal_istatistik(hx, "yogunluk_bsf_%", alan=A, onizleme=False)
    rho, p = ka.iliski(hx, alan=A, onizleme=False)
    assert "yogunluk_bsf_%_kume" in hx.columns


def _sentez():
    hx, mat, kt = ka.sentez(A, Y, R, senaryo_m=2.0, onizleme=False)
    assert mat.to_numpy().sum() > 0 and "oncelik" in hx.columns and "on_uygunluk" in hx.columns
    assert {"fay_km", "t_fay", "gunes_2saat_pay", "z0_m"} <= set(hx.columns), hx.attrs.get("durum")
    assert (hx["t_taskin"] <= 2).all() and (hx["t_taskin"] == 2).any(), "doğrulanmamış taşkın düzey 3 veremez"
    t3 = hx[hx["tehlike"] == 3]
    assert ((t3["tetik_sayisi"] >= 2) | (t3[["t_egim", "t_sivilasma", "t_cokme"]].max(axis=1) == 3)).all()
    assert "ndvi_yaz_ort" in hx and hx["belirleyen"].notna().any()
    dsi = f"{ka.VERI}/{A}/{A}_dsi_taskin.geojson"
    hx[hx["t_taskin"] == 2].head(1)[["geometry"]].to_crs(4326).to_file(dsi, driver="GeoJSON")
    hd, _, _ = ka.sentez(A, Y, R, senaryo_m=2.0, onizleme=False)
    os.remove(dsi)
    assert (hd["t_taskin"] == 3).sum() >= 1, "DSİ sınırı düzey 3 vermeli"
    assert (hx["t_fay"] == 2).any() and "R8" in set(kt["kod"]), "fay bandı/rehber R8 yok"
    ka.sentez_harita(hx)


def _uygunluk():
    hx, oz, ih = ka.uygunluk(A, Y, R, onizleme=False)
    assert oz["hucre"].sum() == len(hx) and set(hx["uygunluk"]) <= set(ka.UYG_DURUM)
    assert not (hx["uygunluk"].isin(["uygun", "uygun değil"])).any(), "DSİ ve etüt yokken uygun / uygun değil denemez"
    assert {"DSİ taşkın görüşü", "sondaj ve laboratuvar", "fay zonu etüdü"} <= set(ih["gereken_veri"])
    ka.uygunluk_harita(hx)
    d = f"{ka.VERI}/{A}/{A}"
    # DSİ sınırı: bir hücre UOA-3 olur
    h0 = hx[hx["taskin_pay"] > 0.5].iloc[[0]]
    h0[["geometry"]].to_crs(4326).to_file(d + "_dsi_taskin.geojson", driver="GeoJSON")
    # onaylı etüt: iki hücre; resmî sınıf öne geçer, araçla çelişki gerekçeye yazılır
    e2 = hx[~hx["hex_no"].isin(h0["hex_no"])].iloc[[0, 1]].assign(sinif=["ÖA-5.1", "UA-2"])
    e2[["sinif", "geometry"]].to_crs(4326).to_file(d + "_etut.geojson", driver="GeoJSON")
    h2, _, _ = ka.uygunluk(A, Y, R, onizleme=False)
    os.remove(d + "_dsi_taskin.geojson"), os.remove(d + "_etut.geojson")
    h2 = h2.set_index("hex_no")
    a = h2.loc[h0["hex_no"].iloc[0]]
    assert a["uygunluk"] == "uygun değil" and "UOA-3" in a["uygunluk_kod"], a["uygunluk_kod"]
    b, c = (h2.loc[n] for n in e2["hex_no"])
    assert (b["uygunluk"], b["uygunluk_kod"], c["uygunluk"], c["uygunluk_kod"]) == ("önlemli", "ÖA-5.1", "uygun", "UA-2")
    # kurallar tek tek (yapay hücreler)
    n = 9
    t = gpd.GeoDataFrame({"hex_no": range(n), "egim_maks": [2, 16, 31, 2, 2, 2, 2, 2, 2], "taskin_pay": [0, 0, 0, .3, .1, 0, 0, 0, 0],
                          "lpi_maks": [np.nan] * 5 + [8, 3, np.nan, np.nan], "yass_ort": [np.nan] * 7 + [2.5, np.nan],
                          "zemin_sinifi": ["ZC"] * 8 + ["ZE"], "fay_km": [50.0] * n},
                         geometry=[Point(i * 1e5, 0).buffer(100) for i in range(n)], crs=5258)
    s_ = ka._uygunluk_ata(t, "yok", 5258)
    assert list(s_["uygunluk_kod"]) == ["–", "ÖA-2.1", "AJE", "ÖA-3", "–", "ÖA-1.1", "–", "ÖA-5.3", "ÖA-5.1"], list(s_["uygunluk_kod"])
    assert s_["uygunluk"].iloc[0] == "veri yetersiz" and "sondaj ve laboratuvar" in s_["uygunluk_eksik"].iloc[0]
    # kuyu + DSİ var: ZC hücre uygun; SPT'si eksik ZD hücre ve fay verisi olmayan hücre uygun OLAMAZ
    u = t.iloc[[0, 1, 2]].copy()
    u["egim_maks"], u["dsi_taskin_pay"], u["zemin_sinifi"] = 2.0, 0.0, ["ZC", "ZD", "ZC"]
    u["yass_ort"], u["lpi_maks"], u["fay_km"] = [np.nan, 8.0, np.nan], np.nan, [50, 50, np.nan]
    os.makedirs(f"{ka.VERI}/uyg", exist_ok=True)
    c4 = u.geometry.centroid.to_crs(4326)
    pd.DataFrame({"kuyu": ["a", "b", "c"], "enlem": c4.y.values, "boylam": c4.x.values}).to_csv(f"{ka.VERI}/uyg/uyg_sondaj.csv", index=False)
    v = ka._uygunluk_ata(u, "uyg", 5258)
    u["yass_ort"] = np.nan                               # YASS bilinmiyorsa ZD hücre yine uygun olamaz
    v2 = ka._uygunluk_ata(u.copy(), "uyg", 5258)
    assert v2["uygunluk"].iloc[1] == "veri yetersiz" and "yeraltı suyu" in v2["uygunluk_eksik"].iloc[1]
    u["yass_ort"] = [np.nan, 25.0, np.nan]               # su 25 m'de: sıvılaşma sorusu kapanır (TBDY 16.6: 20 m)
    assert ka._uygunluk_ata(u.copy(), "uyg", 5258)["uygunluk"].iloc[1] == "uygun"
    u["egim_maks"], u["dik_pay"] = 17.0, [0.02, 0.4, np.nan]
    g_ = ka._uygunluk_ata(u.copy(), "uyg", 5258)["uygunluk_gerekce"]
    assert "yol dolgusu" in g_.iloc[0] and "%40" in g_.iloc[1] and "yol dolgusu" not in g_.iloc[1]
    assert list(v["uygunluk"]) == ["uygun", "veri yetersiz", "veri yetersiz"], list(v["uygunluk"])


def _sondaj_onerisi():
    import itertools
    # açgözlü seçim: kaba kuvvetle bulunan en iyinin ≥ %63'ü, kazançlar azalan, mevcut kuyu tekrar seçilmez
    rg = np.random.default_rng(3)
    for _ in range(20):
        P = rg.uniform(0, 3000, (12, 2))
        G = np.exp(-6 * np.hypot(*(P[:, None] - P[None]).transpose(2, 0, 1)) / 2000)
        W = rg.uniform(0.1, 1, 12)
        s_, p_ = ka._acgozlu(W, G, 3)
        eniyi = max(W @ G[list(c)].max(axis=0) for c in itertools.combinations(range(12), 3)) / W.sum()
        assert 0.632 * eniyi <= p_[-1] <= eniyi + 1e-9
        k = np.diff([0] + p_)
        assert (np.diff(k) <= 1e-9).all()
        assert s_[0] not in ka._acgozlu(W, G, 3, once=[s_[0]])[0]
    hx, _, _ = ka.uygunluk(A, Y, R, onizleme=False)
    t, eg = ka.sondaj_onerisi(A, Y, R, n=6, hx=hx, onizleme=False)
    assert len(t) == 6 and t["hex_no"].is_unique and list(t["amac"]) == ["risk"] * 4 + ["temsil"] * 2
    assert not t["neden"].str.contains("taşkın|fay").any(), "sondajın çözemeyeceği soru gerekçe olamaz"
    # taşkın göstergesi tek başına sondaj yerini değiştirmez; homojen pay en uzak hücreyi yaklaştırır
    h_ = hx.copy()
    h_["tehlike"], h_["fay_km"] = 0, 99.0
    assert list(ka.sondaj_onerisi(A, Y, R, n=6, hx=h_, onizleme=False)[0]["hex_no"]) == list(t["hex_no"])

    def uzak(v):
        m_ = v.set_index("hex_no").index
        c_ = hx.set_index("hex_no").centroid
        return max(min(c_[k].distance(c_[q]) for q in m_) for k in c_.index)
    assert uzak(t) <= uzak(ka.sondaj_onerisi(A, Y, R, n=6, hx=hx, homojen=0, onizleme=False)[0])
    assert eg["bilgi_yuzde"].iloc[-1] > eg["bilgi_yuzde"].iloc[0]
    assert not set(t["hex_no"]) & set(hx.loc[hx["kuyu_sayisi"] > 0, "hex_no"])
    assert t["derinlik_m"].isin([20, 30]).all() and (t["bina_yol_bosluk_m"] >= 5).all()
    b, _, _ = ka._binalar_m(A, Y, R)
    assert min(b.distance(q).min() for q in t.to_crs(b.crs).geometry) >= 5, "öneri binaya çok yakın"
    ic = gpd.sjoin(t[["oneri", "geometry"]], hx[["hex_no", "geometry"]].to_crs(t.crs), predicate="within")
    assert list(ic["hex_no"]) == list(t["hex_no"])
    import xml.dom.minidom as xm
    d = xm.parse(f"{ka.CIKTI}/{A}/qgis/{A}_{R}_sondaj_onerisi.kml")
    assert len(d.getElementsByTagName("Placemark")) == 6
    ka.sondaj_onerisi_harita(t, hx), ka.sondaj_onerisi_harita(t)


def _taskin():
    from scipy.stats import norm
    N, W_ = 480, 7200                                    # 14,4 km: batıya akan vadi, su bölümü doğuda 5 km'de
    xs = (np.arange(N) - N / 2) * 30 + 15
    XX, YY = np.meshgrid(xs, -xs)
    zz = 600 + 0.006 * np.where(XX < 5000, XX, 10000 - XX) + np.where(np.abs(YY) < 3500, np.abs(YY) * 0.015, 105 - np.abs(YY) * 0.015)
    with rasterio.open(ka._vy(A, 6000, "dem", "tif"), "w", driver="GTiff", height=N, width=N, count=1, dtype="float32",
                       crs=utm, transform=from_origin(cx - W_, cy + W_, 30, 30)) as f:
        f.write(zz.astype("float32"), 1)
    gpd.GeoDataFrame({"waterway": ["river"], "name": ["Deneme Deresi"]}, geometry=[LineString([(cx - 6000, cy), (cx + 4000, cy)])],
                     crs=utm).to_crs(4326).to_file(ka._vy(A, 6000, "akarsu"), driver="GeoJSON")
    d_ = f"{ka.VERI}/{A}/{A}"
    pd.DataFrame({"yil": range(1980, 2020), "mm": np.exp(3.5 + 0.35 * norm.ppf((np.arange(40) + 0.5) / 40))}).to_csv(
        d_ + "_yagis_yillik.csv", index=False)
    olay = {"ad": "deneme", "debi": 60.0, "havza_km2": 30.0, "alan_ha": 50, "bina": 100, "nufus": 100, "kaynak": "test"}
    kat, kt, mt = ka.taskin(A, Y, R, havza_dist=6000, kanal={"kapasite": 0.0, "havza_km2": 1e9}, olay=olay, onizleme=False)
    assert set(kat) == {"100normal", "100doygun", "500normal", "500doygun", "olay", "olay_tikali", "olay_yan"}
    ana = kt.iloc[0]
    assert ana["dere"] == "Deneme Deresi" and 25 < ana["havza_km2"] < 60 and not ana["havza_kesik"], ana
    assert ana["Q100_normal"] < ana["Q500_normal"] < ana["Q500_doygun"] and ana["Q100_normal"] < ana["Q100_doygun"]
    assert abs(ana["yatak_egimi"] - 0.006) < 0.0015, ana["yatak_egimi"]
    m_ = mt.set_index("senaryo")
    assert m_.loc["100normal", "alan_ha"] <= m_.loc["500doygun", "alan_ha"] and m_.loc["500doygun", "bina"] > 0
    # bina ayıklama: eğimli düzlemde bloklar silinir, vadi ve kent dışı değişmez
    yy, xx = np.mgrid[0:80, 0:80]
    duz = 500 + 0.2 * xx + 0.0
    kentli = np.zeros((80, 80), bool)
    kentli[10:70, 10:70] = True
    blok = duz + 9.0 * (kentli & (yy % 6 < 3) & (xx % 6 < 3))
    ay = ka._bina_ayikla(blok, kentli)
    assert np.abs((ay - duz)[20:60, 20:60]).max() < 1.0 and np.allclose(ay[:4], duz[:4]), np.abs((ay - duz)[20:60, 20:60]).max()
    # ana dere, yan derelerin su toplama sınırını aşıp yayılır: ana_kol eşiği açıkken alan en az kapalıyken kadardır
    k3, _, m3 = ka.taskin(A, Y, R, havza_dist=6000, ana_kol_km2=10.0, kanal={"kapasite": 0.0, "havza_km2": 1e9}, olay=olay, onizleme=False)
    a1, a3 = (m.set_index("senaryo").loc["olay", "alan_ha"] for m in (mt, m3))
    assert a3 >= 0.9 * a1, (a1, a3)
    assert m3.set_index("senaryo").loc["olay_tikali", "alan_ha"] >= a3
    # su yalnız vadi tabanında; kanal kapasitesi düşülünce ana kol kurur
    k_ = kat["500doygun"]
    satir_y = k_.transform.f + (np.arange(k_.dizi.shape[0]) + 0.5) * k_.transform.e - cy
    assert k_.dizi[np.abs(satir_y) < 45].max() > 0.3 and k_.dizi[:, 5][np.abs(satir_y) > 400].max() == 0
    _, k2, _ = ka.taskin(A, Y, R, havza_dist=6000, kanal={"kapasite": 1e4, "havza_km2": 20.0}, olay=olay, onizleme=False)
    assert k2.iloc[0]["h500_doygun"] == 0
    ka.taskin(A, Y, R, havza_dist=6000, kanal={"kapasite": 0.0, "havza_km2": 1e9}, olay=olay, onizleme=False)
    ka.taskin_harita(kat, kt)
    # sentez artık debi hesabını kullanır
    hx, _, _ = ka.sentez(A, Y, R, onizleme=False)
    assert hx.attrs.get("durum", {}).get("taşkın hesabı") == "var" or "taskin_derinlik" in hx
    assert (hx["t_taskin"] <= 2).all()


def _deprem_hasar():
    hx, oz = ka.deprem_hasar(A, Y, R, Ss=0.868, onizleme=False)
    b, _, _ = ka._binalar_m(A, Y, R)
    assert abs(oz["ortanca_bina"].sum() - hx["bina"].sum()) <= 0.15 * len(b) and 0 < hx["bina"].sum() <= len(b)
    assert (oz["dusuk_%10"] <= oz["ortanca_bina"]).all() and (oz["ortanca_bina"] <= oz["yuksek_%90"]).all()
    assert (hx["agir_yikik"] <= hx["bina"] + 1e-9).all() and hx["ilk20_payi"].between(0, 1).all()
    h2, o2 = ka.deprem_hasar(A, Y, R, Ss=0.3, onizleme=False)
    assert h2["agir_yikik"].sum() < hx["agir_yikik"].sum()
    ka.deprem_hasar(A, Y, R, onizleme=False)             # Batman vaka kestirimi
    ka.deprem_hasar(A, Y, R, pga_g=0.3, onizleme=False)
    try:
        ka.deprem_hasar("x", (39.9, 32.8), R)
        raise AssertionError("Ss olmadan çalışmamalı")
    except ValueError as ex:
        assert "Ss" in str(ex)


def _vaka_verisi():
    assert sum(a for a, _ in ka.HASAR_2006.values()) == 971 + 34 + 70 and sum(o for _, o in ka.HASAR_2006.values()) == 159 + 4 + 1
    y = ka.vaka_verisi_yukle("vv", Y)
    assert len(y) == 2 and ka.vaka_verisi_yukle("vv", Y) == []      # ikinci kez dokunmaz
    k = ka.sondaj("vv", grafik=False)
    assert len(k) == 8 and k["enlem"].between(37.86, 37.88).all() and k["boylam"].between(41.11, 41.14).all()
    n = k.attrs["deneyler"].set_index(["kuyu", "derinlik_m"])["N60"]
    assert abs(n["SK-1", 5.0] - 19.635) < 0.06 and abs(n["SK-4", 5.0] - 4.675) < 0.06    # tezdeki N60
    for su in (3.0, 21.0):                                # su 3 m'de de olsa sıvılaşma çıkmaz
        _, q = ka.sivilasma("vv", SDS=0.485, yass_m=su, grafik=False)
        assert (q["LPI"] == 0).all()
    assert len(ka.sisme(f"{ka.VERI}/vv/vv_lab.csv")) == 13
    # mahalle kıyası: yapay sınırlar
    adlar = ["19 Mayıs", "Karşıyaka", "Çay", "Hilal", "Petrol"]
    g = gpd.GeoDataFrame({"mahalle": adlar}, geometry=[Point(cx + 500 * i - 1000, cy + 350 - 80 * i).buffer(230) for i in range(5)], crs=utm).to_crs(4326)
    g.to_file(f"{ka.VERI}/{A}/{A}_mahalle.geojson", driver="GeoJSON")
    dz = np.zeros((100, 100), "float32")
    dz[35:42] = 1.0
    kt_ = ka.Katman("t", dz, from_origin(cx - 1500, cy + 1500, 30, 30), utm)
    r = ka.taskin_kiyas(A, Y, R, {"olay": kt_, "olay_tikali": kt_}, senaryo=("olay", "olay_tikali"))
    assert len(r) == 5 and r["resmi_hasarli"].iloc[0] == 254 and (r["olay"] <= r["bina"]).all() and r["olay"].sum() > 0
    assert ka.taskin_kiyas(A, (39.9, 32.8), R, {}) is None


def _arazi_sinama():
    """Binasız arazi modeli: ölçek algılama, ızgara uyumu; çukur eşiği; dört düzenli sınama."""
    z6, tr6, _ = ka.dem(A, Y, 6000)
    f = f"{ka.VERI}/{A}/_g.tif"
    with rasterio.open(f, "w", driver="GTiff", height=z6.shape[0], width=z6.shape[1], count=1, dtype="int32", crs=utm, transform=tr6,
                       nodata=-2147483647) as h:
        h.write(np.round((z6 - 1.0) * 10).astype("int32"), 1)       # desimetre
    eski, url = ka._stac_oku, ka.GEDTM30_URL
    ka._stac_oku, ka.GEDTM30_URL = GERCEK_OKU, f
    try:
        a, tr_, _ = ka.arazi_modeli(A, Y, 6000)
        assert a.shape == z6.shape and abs(np.nanmedian(a - z6) + 1.0) < 0.06
        olay = {"ad": "deneme", "debi": 60.0, "havza_km2": 30.0, "alan_ha": 50, "bina": 100, "nufus": 100, "kaynak": "test"}
        ay = dict(havza_dist=6000, kanal={"kapasite": 0.0, "havza_km2": 1e9}, olay=olay)
        k1, _, m1 = ka.taskin(A, Y, R, arazi="gedtm30", onizleme=False, **ay)
        k2, _, m2 = ka.taskin(A, Y, R, arazi="gedtm30", esik_m=0.0, onizleme=False, **ay)
        x1, x2 = (m.set_index("senaryo")["alan_ha"] for m in (m1, m2))
        assert (x2 <= x1 + 1e-6).all() and x2["500doygun"] > 0.5 * x1["500doygun"]      # eşik yalnız daraltır, ana vadiyi kurutmaz
        assert x1["olay_yan"] >= x1["olay"]
        ka._stac_oku = eski
        t_, s_ = ka.taskin_sinama(A, Y, R, **ay)
        assert set(t_["duzen"]) == {"glo30", "glo30+eşik", "gedtm30", "gedtm30+eşik"} and len(t_) == 12
        assert (t_["yakalanan"] <= t_["cok_hasarli"]).all()
        ka._stac_oku = GERCEK_OKU
        ay["ana_kol_km2"] = 5.0
        kg, tg = ka.taskin_guven(A, Y, R, onizleme=False, **ay)
        assert tg.loc[tg["guven"].str.startswith("güçlü"), "alan_ha"].min() > 0
        G, D = (ka.taskin(A, Y, R, arazi=q_, onizleme=False, **ay)[0] for q_ in ("glo30", "gedtm30"))
        c_ = kg["500doygun"].dizi
        assert ((c_ > 0) == ((G["500doygun"].dizi >= 0.1) | (D["500doygun"].dizi >= 0.1))).all()      # sınıflar birleşimi tam örter
        assert ((c_ == 3) == ((G["500doygun"].tablo >= 0.1) & (D["500doygun"].tablo >= 0.1))).all()
        assert (G["500doygun"].tablo <= G["500doygun"].dizi + 1e-6).all() and set(tg["senaryo"]) == {"500doygun", "olay_tikali"}
        assert os.path.exists(ka._vy(A, R, "taskinguven_500doygun", "tif"))
    finally:
        ka._stac_oku, ka.GEDTM30_URL = eski, url
    # çukur: dere kotunun altındaki kapalı çukura su, eşiği aşmadan girmez
    z_ = np.full((9, 30), 105.0)
    z_[4] = np.linspace(101, 100, 30)                    # dere
    z_[1, 10:14] = 99.0                                  # çukur; dereyle arasında 105 m set
    zf_ = ka._priority_flood(z_.astype("float64"))
    acc_, hd_ = ka._akis(zf_, ka._d8(zf_, 30))
    dr_ = np.zeros(z_.shape, bool)
    dr_[4] = True
    e_ = ka._esik_yuksekligi(z_, zf_, hd_, dr_, z_)
    ok = np.isfinite(e_[1, 10:14])
    assert (~ok | (e_[1, 10:14] > 3)).all(), e_[1, 10:14]


def _urun_hatti():
    """Satış paketi: boyut ve oran, ilan sınırları, marka uyarısı, bozulmuş paketin yakalanması, kaldığı yerden sürme."""
    import json
    from PIL import Image
    yol_ = ka._vy(A, R, "yerlesim_yili", "tif")
    tr_, sh_, crs_, _ = ka._izgara(Y, R, 30)
    ka._raster_yaz(yol_, np.broadcast_to(np.linspace(1985, 2015, sh_[1]).round(), sh_).astype("float32"), tr_, crs_)
    try:
        _urun_hatti_sina(json, Image)
    finally:
        os.remove(yol_)


def _urun_hatti_sina(json, Image):
    k = ka.urun_paketi(A, Y, "Test City", R, "yil", 2000, boylar=("11x14",), dpi=150, zorla=True, onizleme=False)
    assert ka.urun_denetimi(k) == [], ka.urun_denetimi(k)
    f = [f"{k}/satis/{q}" for q in os.listdir(f"{k}/satis")][0]
    im = Image.open(f)
    assert abs(im.width - 1650) <= 1 and abs(im.height - 2100) <= 1 and round(im.info["dpi"][0]) == 150
    gurultu = Image.fromarray(np.random.default_rng(1).integers(0, 255, (900, 700, 3), dtype="uint8"))
    mb, d = ka._jpg_yaz(gurultu, f"{k}/satis/x.jpg", 300, sinir_mb=0.5)
    assert mb <= 0.5 and d < 300                          # sınıra sığana kadar küçülür
    assert ka.urun_denetimi(k)                            # fazladan dosya yakalanır
    os.remove(f"{k}/satis/x.jpg")
    for kent in ("İstanbul", "San Francisco", "Llanfairpwllgwyngyll"):
        for tur in ka.URUN_TUR:
            i = ka.ilan_metni(kent, tur, 1990)
            assert len(i["baslik"]) <= 140 and len(i["etiketler"]) <= 13 and all(len(e) <= 20 for e in i["etiketler"]), (kent, i)
    assert ka._sade_ad("Şanlıurfa") == "sanliurfa" and ka._sade_ad("São Paulo", "-") == "sao-paulo"
    j = json.load(open(f"{k}/paket.json", encoding="utf-8"))
    j["kent"] = "Batman"
    open(f"{k}/paket.json", "w", encoding="utf-8").write(json.dumps(j))
    assert any("marka" in q for q in ka.urun_denetimi(k))
    for yanlis in (dict(yil=1970), dict(tur="yok"), dict(palet="yok")):
        try:
            ka.urun_paketi(A, Y, "Test City", R, **yanlis)
            raise AssertionError(yanlis)
        except ValueError:
            pass
    # hat: uygun kent üretilir, hatalı kent ötekini durdurmaz, ikinci çalıştırma yeniden çizmez
    eu, ep, say = ka.urun_uygun, ka.urun_paketi, []
    def uygun(a, yer, *z):
        if a == "bozuk":
            raise RuntimeError("veri yok")
        return a != "zayif", {"bina": 1}, "" if a != "zayif" else "az bina"
    def paket(a, yer, kent, dist, tur, yil, pl, boylar, dpi, onizleme):
        say.append(kent)
        return ep(A, yer, kent, dist, tur, yil, pl, boylar, dpi, zorla=True, onizleme=False)
    ck = ka._ck
    ka.urun_uygun, ka.urun_paketi = uygun, paket
    ka._ck = lambda a, t: ck(A, t)
    try:
        for _ in range(2):
            t = ka.urun_hatti({"Bozuk": Y, "Zayif": Y, "Iyi": Y}, R, "yil", (1995,), boylar=("11x14",), dpi=150)
            assert t["durum"].tolist() == ["hata", "elendi", "hazır"], t
    finally:
        ka.urun_uygun, ka.urun_paketi, ka._ck = eu, ep, ck
    assert say == ["Iyi"] and len(pd.read_csv(f"{ka.CIKTI}/urun_katalogu.csv", encoding="utf-8-sig")) == 3


def _veri_katmani():
    """Meşgul sunucu, boş alan, yarım yazma, bozuk dosya, resmî değer, yükseklik kesme."""
    from osmnx import _overpass as op
    from osmnx._errors import InsufficientResponseError
    say = []
    def mesgul():
        say.append(ka.ox.settings.overpass_url)
        if len(say) < 3:
            op.time.sleep(55)                            # osmnx'in meşgul sunucudaki davranışı
        return "tamam"
    assert ka._indir(mesgul) == "tamam" and len(set(say)) == 3 and not isinstance(op.time, ka._KisaBekleme)
    def bos():
        raise InsufficientResponseError("No matching features. Check query location, tags, and log.")
    try:
        ka._indir(bos)
        raise AssertionError("boş alan hata sayılmadı")
    except ka.VeriYok:
        pass
    a_ = "katmandenemesi"
    eski = ka._indir
    ka._indir = lambda f, tur=2: (_ for _ in ()).throw(ka.VeriYok("yok"))
    try:
        assert len(ka.getir(a_, Y, 900, "okul")) == 0 and os.path.exists(ka._vy(a_, 900, "okul") + ".yok")
        ka._indir = lambda f, tur=2: (_ for _ in ()).throw(AssertionError("yeniden soruldu"))
        assert len(ka.getir(a_, Y, 900, "okul")) == 0
        # bozuk dosya: kenara alınır, yeniden indirilir
        f = ka._vy(a_, 900, "bina")
        open(f, "w").write('{"type": "FeatureCollection", "features": [{"type"')
        g_ = gpd.GeoDataFrame({"building": ["yes"], "name": [None]}, geometry=[Point(Y[1], Y[0]).buffer(1e-4)], crs=4326)
        ka._indir = lambda f, tur=2: g_
        assert len(ka.getir(a_, Y, 900, "bina")) == 1 and os.path.exists(f + ".bozuk")
    finally:
        ka._indir = eski
    # sondaj dosyasının kökeni: şablon veri sayılmaz, yayımlanmış veri resmî sayılmaz
    ka.sondaj_sablon("kokensablon"), ka.lab_sablon("kokensablon")
    ka.vaka_verisi_yukle("kokenyayin", Y)
    for ek in ("sondaj.csv", "lab.csv"):
        assert ka._kuyu_kokeni("kokensablon", ek, Y)[0] == "ŞABLON" and ka._kuyu_kokeni("kokenyayin", ek, Y)[0] == "yayın"
    f = f"{ka.VERI}/kokenyayin/kokenyayin_sondaj.csv"
    t_ = pd.read_csv(f, encoding="utf-8-sig")
    pd.concat([t_, t_.iloc[[0]].assign(kuyu="K-1", N=31)]).to_csv(f, index=False, encoding="utf-8-sig")
    assert ka._kuyu_kokeni("kokenyayin", "sondaj.csv", Y)[0] == "hazır"
    # yarıda kesilen yazma eski dosyayı bozmaz
    f = ka._vy(a_, 900, "x", "txt")
    open(f, "w").write("eski")
    def yarim(g):
        open(g, "w").write("yarı")
        raise KeyboardInterrupt
    try:
        ka._guvenli_yaz(f, yarim)
    except KeyboardInterrupt:
        pass
    assert open(f).read() == "eski" and not [q for q in os.listdir(os.path.dirname(f)) if "yaziliyor" in q]
    # yükseklik modeli genişten kesilir; değerler aynı kalır
    z_ = np.arange(300 * 300, dtype="float32").reshape(300, 300)
    ka._raster_yaz(ka._vy(a_, 3900, "dem", "tif"), z_, from_origin(cx - 4500, cy + 4500, 30, 30), utm)
    k_, kt, _ = ka.dem(a_, Y, 900)
    c_, r_ = round((kt.c - (cx - 4500)) / 30), round(((cy + 4500) - kt.f) / 30)
    assert np.array_equal(k_, z_[r_:r_ + k_.shape[0], c_:c_ + k_.shape[1]]) and k_.shape[0] * 30 > 1900
    # resmî değer
    ka.resmi_deger(A, Ss=0.41)
    s_ = io.StringIO()
    with contextlib.redirect_stdout(s_):
        ka.deprem_hasar(A, Y, R, yas=False, onizleme=False)
        t_ = ka.veri_durumu(A, Y, R)
    assert "Ss = 0.41" in s_.getvalue() and "AFAD değeri girilmedi" not in s_.getvalue()
    assert t_.set_index("veri").loc["bina", "durum"] == "hazır" and t_.set_index("veri").loc["Ss (DD-2)", "durum"] == "hazır"
    os.remove(f"{ka.VERI}/{A}/{A}_resmi.json")
    for kotu in (41, "0,41"):
        try:
            ka.resmi_deger(A, Ss=kotu)
            raise AssertionError("hatalı Ss kabul edildi")
        except ValueError:
            pass


def _derlenmis_cekirdek():
    """Derlenmiş havza döngüleri Python yoluyla bire bir aynı sonucu vermeli."""
    from scipy.ndimage import gaussian_filter as gf
    rg = np.random.default_rng(7)
    z_ = gf(rg.normal(size=(260, 240)), 6) * 60 + np.linspace(80, 0, 240)[None, :]
    z_[100:110, 50:58] = np.nan
    if "doldur" not in ka._cekirdek():
        print("numba yok; Python yolu kullanılıyor")
        return
    def kos():
        f = ka._priority_flood(z_)
        a_, h_ = ka._akis(f, ka._d8(f, 30))
        return f, a_, h_, ka._hand(z_, f, h_, a_ > 200)
    hizli = kos()
    sakli = dict(ka._DERLI)
    ka._DERLI.clear(), ka._DERLI.update(yok=True)
    try:
        yavas = kos()
    finally:
        ka._DERLI.clear(), ka._DERLI.update(sakli)
    for u, v in zip(hizli, yavas):
        assert np.array_equal(u, v, equal_nan=True)


def _bellek():
    a1 = ka.getir(A, Y, R, "bina")
    a1["yeni_sutun"] = 1                                 # dönen kopya değişse de bellek bozulmaz
    assert "yeni_sutun" not in ka.getir(A, Y, R, "bina").columns
    f = ka._vy(A, R, "_bellek", "tif")
    ka._raster_yaz(f, np.ones((5, 5), "float32"), from_origin(0, 0, 1, 1), utm)
    q = ka._raster_oku(f)[0]
    q[:] = 9
    assert ka._raster_oku(f)[0].max() == 1
    ka._raster_yaz(f, np.full((6, 6), 3, "float32"), from_origin(0, 0, 1, 1), utm)      # dosya değişince yeniden okunur
    assert ka._raster_oku(f)[0].shape == (6, 6)
    for d_, kat in (("ekran", 1), ("yuksek", 2)):
        ka.kalite(d_)
        assert ka._dpi(ka.Figure(figsize=(3.6, 4.8))) == 300 * kat
    assert ka._dpi(ka.Figure(figsize=(16.5, 23.4))) == 300
    ka.bellek_temizle()
    assert not ka._BELLEK


def _onbellek_kesme():
    a_ = "kesme"
    g = gpd.GeoDataFrame({"building": ["yes"] * 3}, geometry=[Point(cx, cy).buffer(9), Point(cx + 900, cy).buffer(9), Point(cx + 2500, cy).buffer(9)], crs=utm).to_crs(4326)
    g.to_file(ka._vy(a_, 3000, "bina"), driver="GeoJSON")
    ka._raster_yaz(ka._vy(a_, 3000, "dem", "tif"), np.ones((230, 230), "float32"), from_origin(cx - 3450, cy + 3450, 30, 30), utm)
    assert len(ka.getir(a_, Y, 1000, "bina")) == 2 and os.path.exists(ka._vy(a_, 1000, "bina"))
    assert ka._buyukten(a_, (Y[0] + 0.03, Y[1]), 1000, "bina") is None      # başka merkez: geniş alan kapsamıyor


def _bina_yasi():
    # iki 2°'lik karo yerine küçük, sınırı noktayı içeren yapay karo; ilk ad adayı yanlış karoyu verir
    lon0, lat0 = Y[1], Y[0]
    p_ = 0.00027
    H = 900
    tr_ = from_origin(lon0 - H / 2 * p_, lat0 + H / 2 * p_, p_, p_)
    v = np.zeros((H, H), "uint16")
    v[:, :H // 2] = 1985
    v[:, H // 2:] = 2012
    v[:, H // 2 + 60:H // 2 + 62] = 0                    # ince boşluk: en yakın yerleşim hücresinden dolmalı
    from rasterio.io import MemoryFile
    def karo(dizi, tr):
        with MemoryFile() as m:
            with m.open(driver="GTiff", height=dizi.shape[0], width=dizi.shape[1], count=1, dtype="uint16", crs=4326, transform=tr) as h:
                h.write(dizi, 1)
            return m.read()
    dogru, yanlis = karo(v, tr_), karo(np.zeros((9, 9), "uint16"), from_origin(0, 0, p_, p_))
    istek = []
    class C:
        def __init__(s, b): s.content = b
        def raise_for_status(s):
            if s.content is None: raise IOError("404")
    def al(u, timeout=0, **kw):
        istek.append(u)
        return C([yanlis, dogru][min(len(istek) - 1, 1)])
    H2 = 60
    mol = "ESRI:54009"
    mx, my = gpd.GeoSeries([Point(cx, cy)], crs=utm).to_crs(mol).iloc[0].coords[0]
    yk = f"{ka.VERI}/{A}/_yuk.tif"
    with rasterio.open(yk, "w", driver="GTiff", height=H2, width=H2, count=1, dtype="float32", crs=mol, transform=from_origin(mx - 3000, my + 3000, 100, 100)) as h:
        h.write(np.full((H2, H2), 9.0, "float32"), 1)
    eski = ka._stac_oku, ka._ghsl_bul, requests.get
    onekler = []
    ka._stac_oku, ka._ghsl_bul, requests.get = GERCEK_OKU, lambda onek, p: onekler.append(onek) or yk, al
    try:
        b, t = ka.bina_yasi(A, Y, R, onizleme=False)
        assert istek[0].startswith(ka.WSF_URL + "/WSFevolution_v1_") and onekler == ["ghs-built-h-anbh"]
        assert set(b["donem"].dropna()) == {1.0, 5.0} and "yukseklik_hatasi" in b.attrs
        lo = b.geometry.centroid.to_crs(4326).x
        emin = np.abs(lo - lon0) > 0.0007
        assert (b["yil"].to_numpy()[emin] == np.where(lo < lon0, 1985, 2012)[emin]).all()
        assert list(ka._donem([1985, 1986, 1990, 1991, 2000, 2001, 2010, 2011, 2015, np.nan])) == [1, 2, 2, 3, 3, 4, 4, 5, 5, 0]
        h1, o1 = ka.deprem_hasar(A, Y, R, Ss=0.868, onizleme=False)                 # yaşa bağlı
        h2, o2 = ka.deprem_hasar(A, Y, R, Ss=0.868, yas=False, onizleme=False)
        s1 = h1[h1["bina"] > 0]
        bati = s1.centroid.x < cx - 600
        assert s1.loc[bati, "agir_payi"].mean() > 1.5 * s1.loc[~bati & (s1.centroid.x > cx + 600), "agir_payi"].mean()
        s2 = h2[h2["bina"] > 0]["agir_payi"]
        assert s1["agir_payi"].max() / s1["agir_payi"].min() > s2.max() / s2.min()
        for p in ka.YAS_PALET:
            y_ = ka.yas_poster(A, Y, R, palet=p, onizleme=False)
            assert "binalar" in open(y_ + ".svg", encoding="utf-8").read()
        # kent kaydıyla sınama: doğru sıra geçer, ters sıra ve yanlış alan oranı geçmez
        w = lambda a, b_: box(cx + a, cy - 2500, cx + b_, cy + 2500)
        km = f"{ka.VERI}/{A}/{A}_mahalle_gelisim.geojson"
        def yaz_(sira):
            gpd.GeoDataFrame({"mahalle": list("abcdef"), "sira": sira}, geometry=[w(-1400, -1000), w(-950, -550), w(-500, -100), w(100, 500),
                             w(550, 950), w(1000, 1400)], crs=utm).to_crs(4326).to_file(km, driver="GeoJSON")
        ky = {"alan_ha": {1985: 1000, 2016: 2000}, "nufus": {1985: 10000}, "mahalle": [["a"], ["d"]], "dist": R, "kaynak": "test"}
        yaz_([0, 0, 0, 1, 1, 1])
        ok, ts = ka.yas_sinama(A, Y, R, kayit=ky)
        assert ok is True and len(ts) == 2
        assert ka.yas_sinama(A, Y, R, kayit={**ky, "alan_ha": {1985: 1000, 2016: 6000}})[0] is False
        yaz_([1, 1, 1, 0, 0, 0])
        assert ka.yas_sinama(A, Y, R, kayit=ky)[0] is False
        os.remove(km)
        # kent büyümesi: batı 1985, doğu 2012; doğudaki şerit taşkında → yeni büyümenin payı elle hesaplananla aynı
        k_ = ka.yerlesim_yili(A, Y, R)
        z_, gx_, gy_, rs_ = ka._dem_kare(A, Y, R)
        gt_ = from_origin(gx_, gy_, rs_, rs_)
        gv = np.zeros(z_.shape, "float32")
        xs_ = gx_ + (np.arange(z_.shape[1]) + 0.5) * rs_
        gv[:, (xs_ > cx + 300) & (xs_ < cx + 600)] = 3
        fg = ka._vy(A, R, "taskinguven_500doygun", "tif")
        ka._raster_yaz(fg, gv, gt_, utm)
        eski_s = ka.yas_sinama
        ka.yas_sinama = lambda *a, **q: (False, None)
        try:
            ka.kent_buyumesi(A, Y, R, onizleme=False)
            raise AssertionError("sınamayı geçmeyen veriyle hesap yapıldı")
        except RuntimeError:
            pass
        ka.yas_sinama = lambda *a, **q: (True, None)
        try:
            bt, bs, _ = ka.kent_buyumesi(A, Y, R, onizleme=False)
        finally:
            ka.yas_sinama = eski_s
        w0, w1 = bt.set_index("donem").loc["1985 ve öncesi"], bt.set_index("donem").loc["2011–2015"]
        assert w0["taskin_guclu_%"] == 0 and 17 < w1["taskin_guclu_%"] < 23             # 300 m / 1500 m
        assert w1["yon"].startswith("doğu") and abs(bs["taskin_guclu"].iloc[-1] - 1) < 0.1      # doğudaki bütün boş yer doldu: seçicilik 1
        assert abs(bt["alan_ha"].sum() - np.isfinite(k_.dizi).sum() * 0.09) < 2
        # kentten kopuk köy hesaba girmez; seçenek alanı yalnız kentin çevresidir
        a2 = np.full(k_.dizi.shape, np.nan, "float32")
        a2[40:60, 40:50], a2[40:60, 50:56], a2[5:9, 90:94] = 1985, 2005, 2005
        yv_ = ka._vy(A, R, "yerlesim_yili", "tif")
        ka._raster_yaz(yv_, a2, k_.transform, k_.crs)
        ka.yas_sinama = lambda *a, **q: (True, None)
        try:
            b2, s2_, _ = ka.kent_buyumesi(A, Y, R, onizleme=False)
        finally:
            ka.yas_sinama = eski_s
        assert abs(b2["alan_ha"].sum() - (200 + 120) * 0.09) < 1.1 and s2_["secenek_ha"].iloc[0] < 700
        ka._raster_yaz(yv_, k_.dizi, k_.transform, k_.crs)
        for p in ka.BUYUME_PALET:
            y_ = ka.buyume_poster(A, Y, R, palet=p, onizleme=False)
            assert "yayilis_1985" in open(y_ + ".svg", encoding="utf-8").read()
        os.remove(fg)
        # hizmet: 100 m'lik dik ağda en yakın tesise mesafe = Manhattan mesafesi
        M_, xy_, ana_, _ = ka._ag_seyrek(A, Y, R, utm)
        ok_ = np.array([[cx - 700.0, cy + 200.0]])
        u_ = ka._uzaklik(M_, xy_, ana_, ok_)
        ic_ = np.abs(xy_ - ok_[0]).max(axis=1) < 650
        assert ic_.sum() > 50 and np.allclose(u_[ic_], np.abs(xy_[ic_] - ok_[0]).sum(axis=1), atol=1)
        eski_h, eski_v = ka._hizmet_yerleri, ka.VAKALAR["batman"]["resmi_tesis"]
        bati_ = np.array([[cx + x_, cy + y_] for x_ in (-1200.0, -700.0, -200.0) for y_ in (-1000.0, -400.0, 200.0, 800.0)])
        ka._hizmet_yerleri = lambda *a, **q: ({"okul": bati_, "saglik": bati_ + [1400, 0], "park": np.empty((0, 2)), "cami": np.vstack([bati_, bati_ + [1400, 0]])},
                                              {"okul": 12, "saglik": 12, "park": 0, "cami": 24})
        ka.yas_sinama = lambda *a, **q: (True, None)
        try:
            def karar(n_):
                ka.VAKALAR["batman"]["resmi_tesis"] = {"okul": {"sayi": n_, "kaynak": "test"}, "saglik": {"sayi": 12, "kaynak": "test"}}
                ht, hd, hq = ka.hizmet_buyume(A, Y, R, tekrar=20, onizleme=False)
                return ht.set_index("donem"), hd.set_index("hizmet")
            ht, hd = karar(12)
            o1 = hd.loc["okul (ilk ve orta)"]
            assert o1["eski_%"] > 70 and o1["yeni_%"] < 50 and o1["karar"] == "fark sağlam"
            assert hd.loc["sağlık (ASM, klinik, hastane)", "karar"] == "fark yok ya da yeni daha iyi" and "park_m" not in ht
            _, hd = karar(60)                            # 48 eksik okul farkı açıklayabilir
            assert hd.loc["okul (ilk ve orta)", "karar"] == "belirsiz: eksik veri farkı açıklayabilir"
        finally:
            ka._hizmet_yerleri, ka.VAKALAR["batman"]["resmi_tesis"], ka.yas_sinama = eski_h, eski_v, eski_s
        P_, n_ = ka._hizmet_yerleri(A, Y, R, utm)
        assert n_["okul"] == 3 and n_["park"] == 2 and len(P_["park"]) > 10 and n_["saglik"] == 7
        for p in ka.ISIK_PALET:
            y_ = ka.hizmet_poster(A, Y, R, palet=p, onizleme=False)
            assert "hizmet_0" in open(y_ + ".svg", encoding="utf-8").read()
        # görsel diller
        ka._raster_yaz(fg, gv, gt_, utm)
        for f_, kw, im in ((ka.desen_poster, {"palet": "kiremit"}, "donem_1"), (ka.iki_olcek, {}, "yuksek")):
            y_ = f_(A, Y, R, onizleme=False, **kw)
            assert im in open(y_ + ".svg", encoding="utf-8").read(), im
        for v_ in ("donem", "taskin"):
            y_ = ka.kutle(A, Y, R, veri=v_, onizleme=False)
            assert y_.endswith(v_)
        os.remove(fg)
        eski_h = ka._hizmet_yerleri
        ka._hizmet_yerleri = lambda *a, **q: ({"okul": np.array([[cx + x_, cy + y_] for x_ in (-900.0, 0.0, 900.0) for y_ in (-900.0, 0.0, 900.0)]), "saglik": np.empty((0, 2)),
                                               "park": np.empty((0, 2)), "cami": np.empty((0, 2))}, {})
        try:
            cikti = io.StringIO()
            with contextlib.redirect_stdout(cikti):
                y_ = ka.odak_poster(A, Y, R, tur="okul", onizleme=False)
            assert "9 odak" in cikti.getvalue() and "ortanca bağ 900 m" in cikti.getvalue()      # 3 × 3 ızgarada komşular 900 m
        finally:
            ka._hizmet_yerleri = eski_h
        # ufuk ve kabartma: 30 km'lik DEM yerine yapay arazi
        N_ = 700
        xs_ = (np.arange(N_) - N_ / 2) * 90
        zz = (550 + 700 * np.exp(-(((xs_[None, :]) / 9000) ** 2 + ((-xs_[:, None] + 14000) / 3000) ** 2))).astype("float32")      # 14 km güneyde dağ
        eski_d = ka._dem_kare
        ka._dem_kare = lambda a_, y_, d_: (zz, cx - N_ * 45, cy + N_ * 45, 90) if d_ > 5000 else eski_d(a_, y_, d_)
        try:
            y_ = ka.ufuk_poster(A, Y, R, onizleme=False)
            assert abs(int(y_.split("_ufuk_")[1].split("_")[0]) - 180) <= 12 and "binalar" in open(y_ + ".svg", encoding="utf-8").read()
            sn_ = gpd.GeoSeries([Point(cx, cy - 8000).buffer(15000)], crs=utm).to_crs(4326).iloc[0]
            assert os.path.getsize(ka.kabartma_poster(A, sn_, piksel=300, onizleme=False) + ".png") > 50000
        finally:
            ka._dem_kare = eski_d
        kule = np.zeros((60, 60), "float32")             # 10 px yüksek kule, tan = 0,5 → gölge 20 px
        kule[30, 30] = 10
        gg = ka._golge_yuru(kule, -1.0, 0.0, 0.5, 40)
        assert gg[30, 31:46].min() > 0.9 and gg[30, 52:].max() == 0 and gg[30, :30].max() == 0 and gg[31].max() == 0
    finally:
        ka._stac_oku, ka._ghsl_bul, requests.get = eski
        yv = ka._vy(A, R, "yerlesim_yili", "tif")
        if os.path.exists(yv): os.remove(yv)
    # S3 listesi: sayfalı yanıt, küresel dosya karoya tercih edilir
    class L:
        def __init__(s, t): s.text = t
        def raise_for_status(s): pass
    sayfa = ["<R><Contents><Key>ghs-age/x/GHS_AGE_1980102020_GLOBE_R2025A_54009_100_V1_0_R5_C22.tif</Key><Size>10</Size></Contents>"
             "<NextContinuationToken>abc</NextContinuationToken></R>",
             "<R><Contents><Key>ghs-age/x/GHS_AGE_1980102020_GLOBE_R2025A_54009_100_V1_0.tif</Key><Size>999</Size></Contents>"
             "<Contents><Key>ghs-age/x/GHS_AGE_1980102020_GLOBE_R2025A_54009_1000_V1_0.tif</Key><Size>99999</Size></Contents></R>"]
    e_, requests.get = requests.get, lambda u, params=None, timeout=0: L(sayfa[1 if "continuation-token" in params else 0])
    try:
        assert ka._ghsl_bul("ghs-age/", ("GHS_AGE_1980102020", "_54009_100_")).endswith("_54009_100_V1_0.tif")
    finally:
        requests.get = e_


def _yagis():
    d_ = f"{ka.VERI}/yag/yag"
    os.makedirs(os.path.dirname(d_), exist_ok=True)
    gun = pd.date_range("1990-01-01", "2020-12-31")
    mm = np.random.default_rng(2).gamma(0.3, 6, len(gun))

    class Y_:
        def raise_for_status(self): pass
        def json(self): return {"daily": {"time": [str(g.date()) for g in gun], "precipitation_sum": list(mm)}}
    eski, requests.get = requests.get, lambda *a, **k: Y_()
    try:
        m = ka.yagis_tekerrur("yag", Y, {"mm": 80.0, "ilk": 1950, "son": 2023})
    finally:
        requests.get = eski
    assert m["yil"] == 31 and 0.7 <= m["olcek"] <= 3
    # ölçekten sonra 74 yıllık medyan rekor = gözlenen rekor
    if 0.7 < m["olcek"] < 3:
        assert abs(m["P"](1 / (1 - 0.5 ** (1 / 74)), 24) / ka.GUNLUK_24S - 80) < 0.1
    assert m["P"](100, 1) < m["P"](100, 6) < m["P"](100, 24) < m["P"](500, 24)
    # sunucu yanıt vermezse: rekorla yedek hesap; rekor yoksa anlaşılır hata
    def coken(*a, **k): raise ConnectionError("deneme")
    eski, requests.get, uyku = requests.get, coken, __import__("time").sleep
    __import__("time").sleep = lambda s_: None
    try:
        y_ = ka.yagis_tekerrur("yag2", Y, {"mm": 69.5, "ilk": 1952, "son": 2025})
        assert "varsayım" in y_["kaynak"] and abs(y_["P"](1 / (1 - 0.5 ** (1 / 74)), 24) / ka.GUNLUK_24S - 69.5) < 0.1
        assert not os.path.exists(f"{ka.VERI}/yag2/yag2_yagis_era5.csv")
        try:
            ka.yagis_tekerrur("yag2", Y)
            raise AssertionError("hata beklenirdi")
        except RuntimeError as ex:
            assert "yagis_yillik.csv" in str(ex)
    finally:
        requests.get, __import__("time").sleep = eski, uyku
    # MGM tablosu verilirse aynen geri üretir
    from scipy.stats import norm
    T = [2, 5, 10, 25, 50, 100]
    pd.DataFrame([[dk] + [round(np.exp(a + 0.3 * norm.ppf(1 - 1 / t)), 3) for t in T] for dk, a in ((60, 2.8), (360, 3.4), (1440, 3.8))],
                 columns=["sure_dk"] + [str(t) for t in T]).to_csv(d_ + "_yagis_idf.csv", index=False)
    m = ka.yagis_tekerrur("yag", Y)
    assert abs(m["P"](100, 6) - np.exp(3.4 + 0.3 * norm.ppf(0.99))) < 0.05 and "MGM" in m["kaynak"]


def _yeni_posterler():
    hx, _, _ = ka.uygunluk(A, Y, R, onizleme=False)
    on, _ = ka.sondaj_onerisi(A, Y, R, n=5, hx=hx, onizleme=False)
    yol_ = [ka.taskin_poster(A, Y, R, palet=q, onizleme=False) for q in ka.TASKIN_PALET]
    yol_ += [ka.sondaj_poster(A, Y, R, on, palet=q, onizleme=False) for q in ka.SONDAJ_PALET]
    yol_ += [ka.konum_haritasi(A, Y, R, cevre=5000, onizleme=False)]
    for y_, gid in zip(yol_, ["su_derinligi"] * 2 + ["halkalar"] * 2 + ["<image"]):
        svg = open(y_ + ".svg", encoding="utf-8").read()
        assert gid in svg and "atif" in svg and os.path.getsize(y_ + ".png") > 10000, y_


def _sahte_fay():
    from pyproj import Transformer
    tf = Transformer.from_crs(utm, 4326, always_xy=True)
    h1 = LineString([tf.transform(cx - 20000, cy + 700), tf.transform(cx + 20000, cy + 900)])
    h2 = LineString([tf.transform(cx - 50000, cy - 60000), tf.transform(cx + 30000, cy - 90000)])
    return gpd.GeoDataFrame({"name": ["Test fayı", None], "slip_type": ["Dextral", "Reverse"],
                             "net_slip_rate": ["(1.5,1.0,2.0)", "(0.5,,)"], "average_dip": ["(90,,)", "(40,,)"],
                             "catalog_name": ["TEST", "TEST"]}, geometry=[h1, h2], crs=4326)


ka._gem_faylar = _sahte_fay


def _spektrum():
    p, sp = ka.tasarim_spektrumu(0.868, 0.218, "ZD", alan=A, onizleme=False)
    assert abs(p["SDS"] - 1.0006304) < 1e-9 and p["DTS"] == "1"
    assert os.path.exists(f"{ka.CIKTI}/{A}/tablo/{A}_spektrum_dd2_ZD.png")


def _sivi_ss():
    d, k = ka.sivilasma(A, Ss=0.30, zemin_sinifi="ZD", Mw=7.5, grafik=False)
    d2, _ = ka.sivilasma(A, SDS=0.30 * float(np.interp(0.30, ka.TBDY_SS, ka.TBDY_FS["ZD"])), Mw=7.5, grafik=False)
    assert np.allclose(d["FS"].fillna(-1), d2["FS"].fillna(-1)), "Ss yolu ile SDS yolu farklı"


def _fay():
    f = ka.faylar(A, Y, R, onizleme=False)
    en = f.iloc[0]
    assert 0.75 < en["uzaklik_km"] < 0.85 and en["kayma_turu"] == "Dextral", en
    assert abs(en["Mw_wc94"] - round(5.16 + 1.12 * np.log10(en["uzunluk_km"]), 1)) < 1e-9
    assert len(f) == 2 and f["kayma_hizi_mm_yil"].iloc[0] == 1.5
    ka.fay_harita(f, Y)


def _golge():
    k, t = ka.golge(A, Y, R, res=8, adim_dk=30, onizleme=False)
    a = k.dizi
    assert 5 < np.median(a[k.acik]) <= 12.6 and np.median(a[~k.acik]) >= np.median(a[k.acik])
    assert len(t) >= 1 and set(t["BRE209"]) <= {"uygun", "yetersiz"}, t


def _puruz():
    hx = ka.puruzluluk(A, Y, R, onizleme=False)
    d = hx.dropna(subset=["z0_m"])
    assert len(d) and (d["z0_m"] >= 0).all() and d["z0_m"].median() > 0 and d["lambda_p"].between(0, 1).all()
    assert d["davenport"].notna().all()
    h1 = ka.puruzluluk(A, Y, R, ruzgar=0, onizleme=False)
    h2 = ka.puruzluluk(A, Y, R, ruzgar=90, onizleme=False)
    assert h1["lambda_f"].sum() > h2["lambda_f"].sum(), "14×10 m binalarda kuzey rüzgârı daha geniş cepheye çarpmalı"


def _kent3d():
    import json, ezdxf
    b = ka.kent3d(A, Y, R, renk="zemin", onizleme=False)
    d = f"{ka.CIKTI}/{A}/3b"
    cj = json.load(open(f"{d}/{A}_{R}_lod1.city.json", encoding="utf-8"))
    assert cj["type"] == "CityJSON" and len(cj["CityObjects"]) == len(b)
    obj = open(f"{d}/{A}_{R}_lod1.obj", encoding="utf-8").read()
    assert obj.count("\ng bina_") == len(b) and "\nf " in obj
    dxf = [f for f in os.listdir(d) if f.endswith(".dxf")][0]
    msp = ezdxf.readfile(f"{d}/{dxf}").modelspace()
    assert len(msp.query("LWPOLYLINE[layer=='BINA_LOD1']")) == len(b) and len(msp.query("MESH")) == 1
    html = open(f"{d}/{A}_{R}_lod1.html", encoding="utf-8").read()
    assert "deck.DeckGL" in html and "SimpleMeshLayer" in html and "OpenStreetMap" in html
    assert "id='saat'" in html and '"gunes":{"t":' in html, "gölge kaydırıcısı yok"
    assert (b["cati_kot"] > b["taban_kot"]).all()


def _gorunur():
    k = ka.gorunurluk(A, Y, R, gozlemciler=[Y, (Y[0] + 0.004, Y[1])], res=10, onizleme=False)
    assert k.dizi.max() == 2 and (k.dizi > 0).mean() > 0.01


def _gorsel_golge():
    for pal, fmt, saat in (("maket", "ig", "10:00"), ("kiremit", "kare", "15:00"), ("gece", "dikey", "12:00")):
        ad = ka.golge_poster(A, Y, R, saat=saat, palet=pal, format=fmt, onizleme=False)
        svg = open(ad + ".svg", encoding="utf-8").read()
        assert all(g in svg for g in ("golgeler", "binalar", "atif")), "gölge posteri katmanları eksik"
    assert ka.poster(A, Y, R, tema="golge", renk="murekkep", onizleme=False).endswith("murekkep_ig")
    try:
        ka.golge_poster(A, Y, R, saat="23:00", onizleme=False)
        raise AssertionError("gece saatinde hata beklenirdi")
    except ValueError:
        pass


def _gorsel_anim():
    yol = ka.golge_animasyon(A, Y, R, adim_dk=30, onizleme=False)
    assert os.path.getsize(yol) > 10000 and os.path.exists(yol.rsplit(".", 1)[0] + "_ogle.png")


def _gorsel_sirt():
    ad = ka.sirt_cizgileri(A, Y, R, cizgi=40, palet="kiremit", onizleme=False)
    ad2 = ka.sirt_cizgileri(A, Y, R, cizgi=40, palet=("#0b0d12", "#ffffff"), renk_skala=["#2a3d66", "#d9603b", "#f6e7b0"],
                            onizleme=False)
    assert os.path.exists(ad2 + ".png")
    assert os.path.exists(ad + ".png") and ka.poster(A, Y, R, tema="sirt", onizleme=False).endswith("sirt_gece_ig")


def _gorsel_iki():
    _, _, hx = ka.morfoloji(A, Y, R)
    d, yol = ka.iki_degiskenli(hx, "yogunluk_bsf_%", "boyut_yukseklik_ort" if "boyut_yukseklik_ort" in hx else
                               "yogunluk_emsal", alan=A, onizleme=False)
    assert os.path.exists(yol + ".png") and d.filter(like="_sinif").notna().any().any()


def _gorsel_seri():
    import shutil
    shutil.copy(ka._vy(A, R, "yol"), ka._vy("test2", R, "yol"))
    ad = ka.yonelim_seri({A: Y, "test2": Y}, dist=R, onizleme=False)
    svg = open(ad + ".svg", encoding="utf-8").read()
    assert "gul_test" in svg and "gul_test2" in svg


def _gorsel_kutle():
    ad = ka.kutle(A, Y, R, format="ig", gunes=("2026-12-21", "10:00"), onizleme=False)
    svg = open(ad + ".svg", encoding="utf-8").read()
    assert ad.endswith("_gunes") and "golgeler" in svg


def _gorsel_levha():
    ad = ka.levha(A, Y, R, aci=0, uydu=False, onizleme=False)
    svg = open(ad + ".svg", encoding="utf-8").read()
    paneller = [p for p in ("panel_topografya", "panel_zemin", "panel_su", "panel_gunes", "panel_golge", "panel_emsal")
                if p in svg]
    assert len(paneller) == 6, paneller


def _gorsel_ag():
    import io, contextlib, re
    f = io.StringIO()
    with contextlib.redirect_stdout(f):
        ad = ka.ag_mesafe(A, Y, R, onizleme=False)
    km = float(re.search(r"≤500 m: ([0-9.]+)", f.getvalue()).group(1))
    # 100 m ızgarada r ağ mesafesi içindeki sokak uzunluğu = 4r²/a → r = 500 m: 10 km
    assert abs(km - 10.0) < 0.6, f.getvalue()
    assert "mesafe_bantlari" in open(ad + ".svg", encoding="utf-8").read()
    # kopuk parça: kaynağın yanına ana ağa bağlı olmayan küçük bir yol eklenir → kaynak ana ağa taşınmalı
    import io as _io2, contextlib as _cl
    yol = gpd.read_file(ka._vy(A, R, "yol"))
    from pyproj import Transformer
    tf = Transformer.from_crs(4326, utm, always_xy=True)
    x0_, y0_ = tf.transform(Y[1], Y[0])
    t2 = Transformer.from_crs(utm, 4326, always_xy=True)
    ada = LineString([t2.transform(x0_ + 30, y0_ + 30), t2.transform(x0_ + 70, y0_ + 30)])
    yol2 = pd.concat([yol, gpd.GeoDataFrame({"highway": ["service"]}, geometry=[ada], crs=4326)], ignore_index=True)
    import shutil
    shutil.copy(ka._vy(A, R, "yol"), "/tmp/_yol_yedek.geojson")
    yol2.to_file(ka._vy(A, R, "yol"), driver="GeoJSON")
    f2 = _io2.StringIO()
    with _cl.redirect_stdout(f2):
        ka.ag_mesafe(A, Y, R, kaynak=(Y[0] + 30 / 111000, Y[1] + 50 / 88000), onizleme=False)
    shutil.copy("/tmp/_yol_yedek.geojson", ka._vy(A, R, "yol"))
    km2 = float(re.search(r"≤500 m: ([0-9.]+)", f2.getvalue()).group(1))
    assert km2 > 5 and "kopuk" in f2.getvalue(), f2.getvalue()
    # Drive'daki OSMnx graphml yolu: yönlü ızgara grafı (kaydedilip yüklenir) → yönsüz yürüme ağı
    import networkx as nx, osmnx as ox
    from pyproj import Transformer as _T
    t3 = _T.from_crs(utm, 4326, always_xy=True)
    Gd = nx.MultiDiGraph(crs="epsg:4326")
    for i in range(-15, 16):
        for j in range(-15, 16):
            lo, la = t3.transform(cx + i * 100, cy + j * 100)
            Gd.add_node((i + 15) * 100 + (j + 15), x=lo, y=la)
    for i in range(-15, 16):
        for j in range(-15, 16):
            n = (i + 15) * 100 + (j + 15)
            for di, dj in ((1, 0), (0, 1)):
                if i + di <= 15 and j + dj <= 15:
                    Gd.add_edge(n, (i + di + 15) * 100 + (j + dj + 15), length=100.0)   # tek yön
    gml = ka._vy(A, R, "yol", "graphml")
    ox.save_graphml(Gd, gml)
    f3 = _io2.StringIO()
    with _cl.redirect_stdout(f3):
        ka.ag_mesafe(A, Y, R, onizleme=False)
    os.remove(gml)
    km3 = float(re.search(r"≤500 m: ([0-9.]+)", f3.getvalue()).group(1))
    assert abs(km3 - 10.0) < 0.6, f3.getvalue()


def _gorsel_matris():
    ad = ka.golge_matrisi(A, Y, R, onizleme=False)
    svg = open(ad + ".svg", encoding="utf-8").read()
    assert all(f"panel_{t_}_{s_}" in svg for t_ in ("03-21", "06-21", "12-21") for s_ in ("0900", "1200", "1500"))
    import pandas as pd
    m = pd.read_csv(f"{ka.CIKTI}/{A}/tablo/{A}_{R}_golge_matrisi.csv")
    k = m.set_index(["tarih", "saat"])["golge_boyu_10m"]
    assert k[("06-21", "12:00")] < k[("03-21", "12:00")] < k[("12-21", "12:00")], k


def _levha():
    ad = ka.levha(A, Y, R, aci=0, onizleme=False)
    svg = open(ad + ".svg", encoding="utf-8").read()
    assert all(g in svg for g in ("panel_kesit", "zemin_cizgisi", "kesit_hatti")), "levha grupları eksik"

hatalar = []
for ad, f in ADIMLAR:
    try:
        f()
        print(f"✓ {ad}")
    except Exception:
        hatalar.append(ad)
        print(f"✗ {ad}")
        traceback.print_exc()
if not os.environ.get("KA_KALSIN"):
    shutil.rmtree(KOK, ignore_errors=True)
print(f"\n{len(ADIMLAR) - len(hatalar)}/{len(ADIMLAR)} başarılı", "| HATALI: " + ", ".join(hatalar) if hatalar else "")
sys.exit(1 if hatalar else 0)
