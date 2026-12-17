"""kentanalizi — açık veriden kent katmanları, sayılar ve ürünler.

Veri: © OpenStreetMap katkıcıları (ODbL). Görsel çıktılarda atıf zorunludur.
"""
import os
import math

import osmnx as ox
import geopandas as gpd
import pandas as pd
import folium
from shapely.geometry import box

SURUM = "0.22.0"

if int(ox.__version__.split(".")[0]) < 2:
    raise ImportError(f"kentanalizi OSMnx 2.x gerektirir (yüklü: {ox.__version__}). Başlat hücresinde: !pip install -U osmnx")
ox.settings.log_console = False
ox.settings.requests_timeout = 60
ox.settings.overpass_rate_limit = False

KOK = os.environ.get("KENTANALIZI_KOK", "/content/drive/MyDrive/kentanalizi")
VERI, CIKTI = f"{KOK}/veri", f"{KOK}/cikti"
for _d in (VERI, CIKTI):
    os.makedirs(_d, exist_ok=True)

# Drive'daki eski (0.1–0.4) modül dosyası artık kullanılmıyor; bir kez temizlenir.
_eski = f"{KOK}/kentanalizi.py"
if KOK.startswith("/content/drive") and os.path.exists(_eski):
    os.remove(_eski)
    print("Eski modül dosyası silindi:", _eski)

# ---------------------------------------------------------------- klasör düzeni
#   kentanalizi/
#     veri/<alan>/<alan>_<dist>_<katman>.geojson | .graphml | _dem.tif
#     cikti/<alan>/tablo | qgis | poster
import re as _re
import shutil as _sh

_DESEN = _re.compile(r"^(.+?)_(\d+)_(.+)\.(geojson|graphml|tif)$")


def _vy(alan, dist, katman, uz="geojson"):
    d = f"{VERI}/{alan}"
    os.makedirs(d, exist_ok=True)
    return f"{d}/{alan}_{dist}_{katman}.{uz}"


def _ck(alan, tur):
    d = f"{CIKTI}/{alan}/{tur}"
    os.makedirs(d, exist_ok=True)
    return d


def _duzenle():
    """Eski düz yerleşimdeki dosyaları alan klasörlerine taşır (bir kez)."""
    tasinan = 0
    for f in os.listdir(VERI):
        m = _DESEN.match(f)
        if m and os.path.isfile(f"{VERI}/{f}"):
            os.makedirs(f"{VERI}/{m.group(1)}", exist_ok=True)
            _sh.move(f"{VERI}/{f}", f"{VERI}/{m.group(1)}/{f}")
            tasinan += 1
    for f in os.listdir(CIKTI):
        m = _re.match(r"^(.+?)_(\d+)\.gpkg$", f)
        if m:
            _sh.move(f"{CIKTI}/{f}", f"{_ck(m.group(1), 'qgis')}/{f}")
            tasinan += 1
    eski_poster = f"{CIKTI}/poster"
    if os.path.isdir(eski_poster):
        for f in os.listdir(eski_poster):
            alan = f.split("_")[0]
            _sh.move(f"{eski_poster}/{f}", f"{_ck(alan, 'poster')}/{f}")
            tasinan += 1
        os.rmdir(eski_poster)
    benioku = f"{KOK}/BENIOKU.txt"
    if not os.path.exists(benioku):
        with open(benioku, "w", encoding="utf-8") as fh:
            fh.write("kentanalizi — Drive klasör düzeni\n\n"
                     "veri/<alan>/     indirilen katmanlar (önbellek; silinirse yeniden iner)\n"
                     "cikti/<alan>/tablo   özet tabloları (CSV)\n"
                     "cikti/<alan>/qgis    QGIS GeoPackage dosyaları\n"
                     "cikti/<alan>/poster  posterler (SVG, PDF, PNG)\n\n"
                     "Kod: github.com/kedmuhendislik/kentanalizi\n")
    if tasinan:
        print(f"Klasör düzeni güncellendi: {tasinan} dosya taşındı.")


_duzenle()

ATIF = "Veri © OpenStreetMap katkıcıları (ODbL)"

SUNUCULAR = [
    "https://maps.mail.ru/osm/tools/overpass/api",
    "https://overpass.private.coffee/api",
    "https://overpass-api.de/api",
]

# ---------------------------------------------------------------- katmanlar
KATMANLAR = {
    "bina":      {"building": True},
    "okul":      {"amenity": ["school", "kindergarten", "university"]},
    "saglik":    {"amenity": ["hospital", "clinic", "doctors", "pharmacy"]},
    "yesil":     {"leisure": ["park", "playground"], "landuse": ["grass", "recreation_ground"]},
    "su":        {"natural": "water", "waterway": True},
    "toplanma":  {"emergency": "assembly_point"},
    "demiryolu": {"railway": ["rail"]},
    "sanayi":    {"landuse": ["industrial"]},
    "tarim":     {"landuse": ["farmland", "orchard", "vineyard", "meadow"]},
    "ibadet":    {"amenity": ["place_of_worship"]},
    "kapali":    {"landuse": ["military"], "military": True, "amenity": ["prison"]},
    "obruk":     {"natural": ["sinkhole"]},
}
RENK = {"bina": "#b08d57", "okul": "#2b6cb0", "saglik": "#c53030", "yesil": "#2f855a",
        "su": "#3182ce", "toplanma": "#d69e2e", "demiryolu": "#1a202c", "sanayi": "#805ad5",
        "tarim": "#b7791f", "ibadet": "#319795", "kapali": "#4a5568", "obruk": "#6b2c91"}
VARSAYILAN = ["yol"] + [k for k in KATMANLAR if k not in ("bina", "obruk")]

# Yol hiyerarşisi (OSM highway etiketinden)
YOL_SINIFLARI = {
    "arter":  ["motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"],
    "cadde":  ["secondary", "tertiary", "secondary_link", "tertiary_link"],
    "sokak":  ["residential", "unclassified", "living_street", "road"],
    "servis": ["service", "track"],
    "yaya":   ["footway", "path", "pedestrian", "steps", "cycleway", "bridleway", "corridor"],
}
YOL_RENK = {"arter": "#1a1a1a", "cadde": "#4d4d4d", "sokak": "#808080",
            "servis": "#a6a6a6", "yaya": "#bfbfbf", "diger": "#d9d9d9"}

# Uyarı eşikleri
NOKTA_ORANI = 0.7        # bu oranın üstünde nokta varsa alan değeri güvenilmez
YERLESKE_HA = 50         # bu alanın üstündeki tek parça sanayi/kapalı poligon = yerleşke şüphesi
ALAN_KATMANLARI = {"bina", "okul", "saglik", "yesil", "sanayi", "tarim", "kapali"}

ALTLIKLAR = {
    "Açık gri": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    "Uydu": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
}


# ---------------------------------------------------------------- yardımcılar
_konumlar = {}


def konum(yer):
    """Yer adı ya da (enlem, boylam) → (enlem, boylam)."""
    if not isinstance(yer, str):
        return tuple(yer)
    if yer not in _konumlar:
        try:
            _konumlar[yer] = ox.geocode(yer)
        except Exception as ex:
            raise ValueError(f"'{yer}' bulunamadı ({type(ex).__name__}). Daha açık yazın (ör. 'Hasankeyf, Batman, Türkiye') "
                             f"ya da (enlem, boylam) verin.") from None
        print(f"{yer} → {_konumlar[yer]}")
    return _konumlar[yer]


def _tablo_oku(yol, sayisal=()):
    """CSV/Excel okur; Türkçe Excel CSV'lerini (; ayırıcı, virgüllü ondalık, Windows-1254) de tanır."""
    if str(yol).lower().endswith((".xlsx", ".xls")):
        t = pd.read_excel(yol)
    else:
        t = None
        for kod in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                t = pd.read_csv(yol, sep=None, engine="python", encoding=kod)
                break
            except UnicodeDecodeError:
                continue
        if t is None:
            raise ValueError(f"Dosya okunamadı: {yol}")
    t.columns = [str(c).strip() for c in t.columns]
    for c in sayisal:
        if c in t.columns and not pd.api.types.is_numeric_dtype(t[c]):
            t[c] = pd.to_numeric(t[c].astype(str).str.strip().str.replace(",", ".", regex=False)
                                 .replace({"": None, "nan": None}), errors="coerce")
    return t


def yol_sinifi(highway):
    if not isinstance(highway, str):
        return "diger"
    ilk = highway.split(",")[0].strip()
    for sinif, liste in YOL_SINIFLARI.items():
        if ilk in liste:
            return sinif
    return "diger"


def calisma_alani(yer, dist):
    """İndirilen verinin gerçek sınırı: merkez etrafında 2*dist kenarlı kare."""
    return box(*ox.utils_geo.bbox_from_point(konum(yer), dist))


def _indir(fonk):
    for url in SUNUCULAR:
        try:
            ox.settings.overpass_url = url
            return fonk()
        except Exception as e:
            print("  olmadı:", url, type(e).__name__)
    raise RuntimeError


def _bos():
    return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


# ---------------------------------------------------------------- veri
def getir(alan, yer, dist, katman):
    """Katmanı Drive önbelleğinden okur; yoksa indirip kaydeder."""
    yol = _vy(alan, dist, katman)
    if os.path.exists(yol):
        gdf = gpd.read_file(yol)
    else:
        gdf = _indir_katman(yer, dist, katman, yol)
    if len(gdf):
        gdf = _onar(gdf)
    if katman == "yol" and len(gdf) and "highway" in gdf.columns:
        gdf["sinif"] = gdf["highway"].map(yol_sinifi)
    return gdf


def _onar(gdf):
    """Geçersiz geometrileri onarır (OSM'de kendini kesen poligonlar yaygındır); boşları atar."""
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty]
    bozuk = ~gdf.geometry.is_valid
    if bozuk.any():
        gdf = gdf.copy()
        gdf.loc[bozuk, "geometry"] = gdf.loc[bozuk, "geometry"].make_valid()
        # make_valid karma koleksiyon döndürebilir: yalnız asıl geometri türünü tut
        def sade(g):
            if g.geom_type != "GeometryCollection":
                return g
            from shapely.ops import unary_union
            parca = [x for x in g.geoms if x.geom_type in ("Polygon", "MultiPolygon")] or \
                    [x for x in g.geoms if x.geom_type in ("LineString", "MultiLineString")] or list(g.geoms)
            return unary_union(parca)
        gdf.loc[bozuk, "geometry"] = gdf.loc[bozuk, "geometry"].map(sade)
    return gdf


def _indir_katman(yer, dist, katman, yol):
    print("İndiriliyor:", katman)
    merkez = konum(yer)
    try:
        if katman == "yol":
            G = _indir(lambda: ox.graph_from_point(merkez, dist=dist, network_type="all"))
            ox.save_graphml(G, yol.replace(".geojson", ".graphml"))
            gdf = ox.graph_to_gdfs(ox.convert.to_undirected(G), nodes=False).reset_index()
            sutunlar = ["geometry", "highway", "name", "length"]
        else:
            gdf = _indir(lambda: ox.features_from_point(merkez, tags=KATMANLAR[katman], dist=dist)).reset_index()
            sutunlar = ["geometry", "name"] + list(KATMANLAR[katman])
            if katman == "bina":
                sutunlar += ["building:levels", "height", "amenity"]
    except RuntimeError:
        print("  veri yok ya da sunucular yanıt vermedi:", katman)
        return _bos()
    gdf = gdf[[c for c in sutunlar if c in gdf.columns]].copy()
    for c in gdf.columns:
        if c != "geometry":
            gdf[c] = gdf[c].apply(lambda v: ", ".join(map(str, v)) if isinstance(v, list) else v)
    gdf.to_file(yol, driver="GeoJSON")
    return gdf


def yenile(alan, dist, katmanlar):
    """Önbellekteki katmanları siler; sonraki çağrıda güncel veri iner. 'dem' verilirse Vs30 türevleri de silinir."""
    if "dem" in katmanlar:
        for f in (f"{CIKTI}/{alan}/qgis/{alan}_{dist}_zemin_sinifi.geojson", f"{CIKTI}/{alan}/tablo/{alan}_{dist}_vs30.csv"):
            if os.path.exists(f):
                os.remove(f)
                print("silindi:", f)
    for k in katmanlar:
        for uz in ("geojson", "graphml", "tif"):
            f = _vy(alan, dist, k, uz)
            if os.path.exists(f):
                os.remove(f)
                print("silindi:", f)


def durum():
    print(f"kentanalizi {SURUM} | {KOK}")
    for alan in sorted(os.listdir(VERI)):
        d = f"{VERI}/{alan}"
        if not os.path.isdir(d):
            continue
        dosyalar = sorted(f for f in os.listdir(d) if f.endswith((".geojson", ".tif")))
        print(f"  veri/{alan}: {len(dosyalar)} katman")
        cd = f"{CIKTI}/{alan}"
        if os.path.isdir(cd):
            for tur in sorted(os.listdir(cd)):
                print(f"  cikti/{alan}/{tur}: {len(os.listdir(f'{cd}/{tur}'))} dosya")


# ---------------------------------------------------------------- ölçüm
def _olc(ad, gdf, km2):
    s = {"katman": ad, "adet": len(gdf), "alan_ha": 0.0, "uzunluk_km": 0.0}
    if len(gdf):
        p = gdf.to_crs(gdf.estimate_utm_crs())
        s["alan_ha"] = round(p[p.geom_type.isin(["Polygon", "MultiPolygon"])].area.sum() / 1e4, 1)
        s["uzunluk_km"] = round(p[p.geom_type.isin(["LineString", "MultiLineString"])].length.sum() / 1000, 1)
    s["adet_km2"] = round(len(gdf) / km2, 2)
    s["km_km2"] = round(s["uzunluk_km"] / km2, 2)
    return s


def _denetle(k, gdf):
    """Verinin güvenilirliği için otomatik uyarılar."""
    if not len(gdf):
        return [f"{k}: OSM'de kayıt yok — veri eksik olabilir, resmî kaynakla karşılaştırın."]
    uyarilar = []
    if k in ALAN_KATMANLARI:
        oran = gdf.geom_type.isin(["Point", "MultiPoint"]).mean()
        if oran > NOKTA_ORANI:
            uyarilar.append(f"{k}: kayıtların %{oran*100:.0f}'i nokta — alan değeri güvenilmez, adet kullanın.")
    if k in ("sanayi", "kapali"):
        p = gdf.to_crs(gdf.estimate_utm_crs())
        poly = p[p.geom_type.isin(["Polygon", "MultiPolygon"])]
        for idx in poly.index[poly.area > YERLESKE_HA * 1e4]:
            ad = gdf.loc[idx, "name"] if "name" in gdf.columns and isinstance(gdf.loc[idx, "name"], str) else "adsız"
            uyarilar.append(f"{k}: '{ad}' tek parça {poly.area[idx]/1e4:.0f} ha — kapalı/karma yerleşke olabilir, sahada doğrulayın.")
    return uyarilar


def ozet(alan, yer, dist, katmanlar=None):
    """Katman başına adet, alan, uzunluk ve yoğunluk tablosu + veri uyarıları."""
    katmanlar = katmanlar or VARSAYILAN
    kutu = calisma_alani(yer, dist)
    km2 = (2 * dist / 1000) ** 2
    satirlar, uyarilar = [], []
    for k in katmanlar:
        gdf = getir(alan, yer, dist, k)
        if len(gdf):
            gdf = gdf.clip(kutu)
        if k == "yol" and len(gdf):
            for s in list(YOL_SINIFLARI) + ["diger"]:
                satirlar.append(_olc(f"yol:{s}", gdf[gdf["sinif"] == s], km2))
        else:
            satirlar.append(_olc(k, gdf, km2))
            uyarilar += _denetle(k, gdf)
    print(f"Çalışma alanı: {km2:.1f} km² (kare, kenar {2*dist/1000:.1f} km)")
    for u in uyarilar:
        print("⚠", u)
    tablo = pd.DataFrame(satirlar)
    tablo.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_ozet.csv", index=False, encoding="utf-8-sig")
    return tablo


# ---------------------------------------------------------------- çıktılar
def harita(alan, yer, dist, katmanlar=None, egim_esik=None, aday=False):
    """Katmanlı etkileşimli harita (altlık: açık gri / uydu).

    egim_esik: ör. 15 → eğimi 15°'den büyük DEM hücrelerini kırmızı noktalarla gösterir.
    aday     : adaylar() sonucu (önerilen) ya da True (varsayılan ayarlarla hesaplar); turuncu gösterilir.
    """
    katmanlar = katmanlar or VARSAYILAN
    m = folium.Map(location=konum(yer), zoom_start=14, tiles=None)
    for ad, url in ALTLIKLAR.items():
        folium.TileLayer(url, attr=f"Esri | {ATIF}", name=ad, show=(ad == "Açık gri")).add_to(m)
    for k in katmanlar:
        gdf = getir(alan, yer, dist, k)
        if not len(gdf):
            continue
        if k == "yol":
            for s in ["yaya", "servis", "diger", "sokak", "cadde", "arter"]:
                parca = gdf[gdf["sinif"] == s]
                if len(parca):
                    parca.explore(m=m, color=YOL_RENK[s], name=f"yol: {s} ({len(parca)})")
        else:
            gdf.explore(m=m, color=RENK[k], name=f"{k} ({len(gdf)})")
    if egim_esik:
        d = dik_alanlar(alan, yer, dist, egim_esik)
        if len(d):
            d.explore(m=m, color="#e00000", marker_kwds={"radius": 3}, name=f"eğim > {egim_esik}° ({len(d)})")
    if aday is not False and aday is not None:
        a = aday if isinstance(aday, gpd.GeoDataFrame) else adaylar(alan, yer, dist)
        if len(a):
            a.explore(m=m, color="#ff7a00", style_kwds={"fillOpacity": 0.45, "weight": 2},
                      name=f"inceleme adayı ({len(a)})")
    folium.LayerControl().add_to(m)
    return m


def disa_aktar(alan, yer, dist, katmanlar=None):
    """Tüm katmanları QGIS için tek GeoPackage dosyasına yazar."""
    katmanlar = katmanlar or VARSAYILAN
    yol = f"{_ck(alan, 'qgis')}/{alan}_{dist}.gpkg"
    if os.path.exists(yol):
        os.remove(yol)
    for k in katmanlar:
        gdf = getir(alan, yer, dist, k)
        if len(gdf):
            gdf.to_file(yol, layer=k, driver="GPKG")
    print("QGIS dosyası:", yol)
    print("Atıf:", ATIF)


# ================================================================ POSTER
# Kodla üretilen, yazısız, katmanlı (SVG grupları) estetik haritalar.
# Metin kullanıcı tarafından Corel'de eklenir; yalnızca atıf otomatik gelir.
from matplotlib.figure import Figure
from matplotlib.colors import to_rgb, to_hex
from matplotlib.collections import LineCollection
import matplotlib as _mpl

_mpl.rcParams["svg.fonttype"] = "none"   # SVG'de yazı yazı olarak kalsın
_mpl.rcParams["pdf.fonttype"] = 42
_mpl.rcParams["hatch.linewidth"] = 0.35

FORMATLAR = {               # genişlik, yükseklik, birim
    "ig":    (1080, 1440, "px"),   # Instagram 3:4
    "kare":  (1080, 1080, "px"),
    "dikey": (1080, 1920, "px"),   # Reels / hikâye 9:16
    "A4":    (210, 297, "mm"),
    "A3":    (297, 420, "mm"),
    "A2":    (420, 594, "mm"),
}


def _karis(a, b, t):
    a, b = to_rgb(a), to_rgb(b)
    return to_hex([a[i] * (1 - t) + b[i] * t for i in range(3)])


def _tema(ad, renk):
    """Tema → (zemin, çizim sırası, atıf rengi, varsayılan ızgara, bina gerekir mi)."""
    if ad == "pafta":      # analitik pafta: sessiz gri, tarama desenleri, keskin hiyerarşi
        z = "#efeee9"
        c = [("tarim", "alan", dict(fc="#e6e4de", ec="#cbc8c0", hatch="////")),
             ("yesil", "alan", dict(fc="#e2e1da", ec="#aeaba3", hatch="...")),
             ("sanayi", "alan", dict(fc="#dbd9d2", ec="#b1aea6", hatch="xxx")),
             ("kapali", "alan", dict(fc="#dbd9d2", ec="#b1aea6", hatch="xxx")),
             ("su", "alan", dict(fc="#c6d1d4")), ("su", "cizgi", dict(color="#9fb0b5", lw=0.9)),
             ("bina", "alan", dict(fc="#c2bfb7")),
             ("yol:yaya", "cizgi", dict(color="#cfccc5", lw=0.12)),
             ("yol:servis", "cizgi", dict(color="#bcb8b0", lw=0.18)),
             ("yol:diger", "cizgi", dict(color="#bcb8b0", lw=0.18)),
             ("yol:sokak", "cizgi", dict(color="#8b8780", lw=0.3)),
             ("yol:cadde", "cizgi", dict(color="#3a3732", lw=0.55)),
             ("yol:arter", "cizgi", dict(color="#121110", lw=1.0)),
             ("demiryolu", "cizgi", dict(color="#121110", lw=0.5, ls=(0, (3, 2))))]
        return z, c, "#77746d", False, False
    if ad == "monokrom":   # tek renk zemin, ağ beyazla öne çıkar
        r = renk or "#e0592a"
        k = _karis(r, "#000", 0.26)
        c = [("tarim", "alan", dict(fc=_karis(r, "#000", 0.05))),
             ("yesil", "alan", dict(fc=_karis(r, "#000", 0.11))),
             ("sanayi", "alan", dict(fc=_karis(r, "#000", 0.08))),
             ("kapali", "alan", dict(fc=_karis(r, "#000", 0.08))),
             ("su", "alan", dict(fc=k)), ("su", "cizgi", dict(color=k, lw=0.8)),
             ("bina", "alan", dict(fc=_karis(r, "#000", 0.16))),
             ("yol:yaya", "cizgi", dict(color=k, lw=0.12)),
             ("yol:servis", "cizgi", dict(color=k, lw=0.16)),
             ("yol:diger", "cizgi", dict(color=k, lw=0.16)),
             ("yol:sokak", "cizgi", dict(color=k, lw=0.28)),
             ("yol:cadde", "cizgi", dict(color="#ffffff", lw=0.55)),
             ("yol:arter", "cizgi", dict(color="#ffffff", lw=1.15)),
             ("demiryolu", "cizgi", dict(color=k, lw=0.45, ls=(0, (3, 2))))]
        return r, c, "#ffffff", False, False
    if ad == "gece":       # koyu zemin, tek parlak renk, ızgara
        r = renk or "#ff5a2e"
        z = "#2a211f"
        c = [("su", "alan", dict(fc=_karis(z, r, 0.18))), ("su", "cizgi", dict(color=_karis(z, r, 0.45), lw=0.7)),
             ("bina", "alan", dict(fc=r)),
             ("yol:yaya", "cizgi", dict(color=_karis(z, r, 0.35), lw=0.1)),
             ("yol:servis", "cizgi", dict(color=_karis(z, r, 0.55), lw=0.15)),
             ("yol:diger", "cizgi", dict(color=_karis(z, r, 0.55), lw=0.15)),
             ("yol:sokak", "cizgi", dict(color=r, lw=0.25)),
             ("yol:cadde", "cizgi", dict(color=r, lw=0.5)),
             ("yol:arter", "cizgi", dict(color=r, lw=0.95)),
             ("demiryolu", "cizgi", dict(color=r, lw=0.4, ls=(0, (3, 2))))]
        return z, c, r, True, True
    if ad == "nolli":      # figür-zemin: binalar siyah, boşluk beyaz
        z = "#f3f1ec"
        c = [("su", "alan", dict(fc="#a9b6b9")), ("su", "cizgi", dict(color="#a9b6b9", lw=0.8)),
             ("bina", "alan", dict(fc="#121212"))]
        return z, c, "#6f6c66", False, True
    if ad == "topo":       # rölyef + eş yükselti eğrileri (raster gölge + vektör eğri)
        z = "#efe9dc"
        c = [("su", "alan", dict(fc="#9db7bf")), ("su", "cizgi", dict(color="#7f9ea8", lw=0.7)),
             ("yol:cadde", "cizgi", dict(color="#5b5148", lw=0.3)),
             ("yol:arter", "cizgi", dict(color="#3d342c", lw=0.6)),
             ("demiryolu", "cizgi", dict(color="#3d342c", lw=0.35, ls=(0, (3, 2))))]
        return z, c, "#5b5148", False, False
    if ad == "eskiz":      # kalem eskizi: titreşimli çift geçişli çizgiler, taramalı dokular
        z = "#f5f1e8"
        m = renk or "#2a2826"
        c = [("tarim", "alan", dict(fc="none", ec=_karis(m, z, 0.6), hatch="////")),
             ("yesil", "alan", dict(fc="none", ec=_karis(m, z, 0.45), hatch="...")),
             ("sanayi", "alan", dict(fc="none", ec=_karis(m, z, 0.5), hatch="xxx")),
             ("su", "alan", dict(fc="none", ec=_karis(m, z, 0.35), hatch="----")),
             ("su", "cizgi", dict(color=m, lw=0.45, titret=2.0, alpha=0.8)),
             ("bina", "kontur", dict(color=m, lw=0.22, titret=0.8, alpha=0.85)),
             ("bina", "alan", dict(fc="none", ec=_karis(m, z, 0.3), hatch="//////")),
             ("yol:sokak", "cizgi", dict(color=m, lw=0.2, titret=1.5, alpha=0.55)),
             ("yol:sokak", "cizgi", dict(color=m, lw=0.15, titret=1.5, alpha=0.45)),
             ("yol:cadde", "cizgi", dict(color=m, lw=0.35, titret=2.0, alpha=0.75)),
             ("yol:cadde", "cizgi", dict(color=m, lw=0.25, titret=2.0, alpha=0.6)),
             ("yol:arter", "cizgi", dict(color=m, lw=0.55, titret=2.5, alpha=0.85)),
             ("yol:arter", "cizgi", dict(color=m, lw=0.4, titret=2.5, alpha=0.7)),
             ("demiryolu", "cizgi", dict(color=m, lw=0.35, titret=1.0, ls=(0, (3, 2))))]
        return z, c, _karis(m, z, 0.35), False, False
    if ad == "zemin":      # TBDY ön zemin sınıfı (Vs30) zemin, kent ağı üstte
        z = "#f2efe8"
        pal = {"ZA": "#3d5a73", "ZB": "#6f8fa6", "ZC": "#a9bfa4", "ZD": "#e2c98f", "ZE": "#d08a5c"}
        if renk:   # tek renkten tonlanan palet
            pal = {k: _karis(renk, z, t) for k, t in zip(["ZA", "ZB", "ZC", "ZD", "ZE"], [0.0, 0.25, 0.5, 0.7, 0.85])}
        c = [(f"zemin:{k}", "alan", dict(fc=v)) for k, v in pal.items()]
        c += [("su", "alan", dict(fc="#7f9fb0")), ("su", "cizgi", dict(color="#6a8a9c", lw=0.6)),
              ("yol:sokak", "cizgi", dict(color="#3b3631", lw=0.15)),
              ("yol:cadde", "cizgi", dict(color="#2a2622", lw=0.35)),
              ("yol:arter", "cizgi", dict(color="#1a1714", lw=0.7))]
        return z, c, "#5d574f", False, False
    raise ValueError(f"Tema yok: {ad}. Seçenekler: pafta, monokrom, gece, nolli, topo, eskiz, zemin")


def _titret(g, sigma, adim=30.0):
    """Çizgileri sık noktalara böler ve küçük rastgele sapma ekler (kalem eli etkisi). Metre cinsinden."""
    import shapely
    rng = np.random.default_rng()
    geo = shapely.segmentize(g.geometry.values, adim)
    geo = shapely.transform(geo, lambda c: c + rng.normal(0, sigma, c.shape))
    return g.set_geometry(gpd.GeoSeries(geo, crs=g.crs, index=g.index))


def _ciz(ax, gdf, tur, stil, olcek, gid, z):
    if gdf is None or not len(gdf):
        return
    if tur == "kontur":
        g = gdf[gdf.geom_type.isin(["Polygon", "MultiPolygon"])]
        if not len(g):
            return
        gdf = g.set_geometry(g.geometry.boundary)
        tur = "cizgi"
    if tur == "cizgi" and stil.get("titret"):
        g = gdf[gdf.geom_type.isin(["LineString", "MultiLineString"])]
        if not len(g):
            return
        gdf = _titret(g, stil["titret"])
    if tur == "alan":
        g = gdf[gdf.geom_type.isin(["Polygon", "MultiPolygon"])]
        if not len(g):
            return
        h = stil.get("hatch")
        g.plot(ax=ax, facecolor=stil.get("fc", "none"), edgecolor=stil.get("ec", "none") if h else "none",
               hatch=h, linewidth=0, zorder=z)
    elif tur == "cizgi":
        g = gdf[gdf.geom_type.isin(["LineString", "MultiLineString"])]
        if not len(g):
            return
        g.plot(ax=ax, color=stil["color"], linewidth=stil["lw"] * olcek, linestyle=stil.get("ls", "-"),
               capstyle="round", joinstyle="round", alpha=stil.get("alpha", 1.0), zorder=z)
    else:  # nokta
        g = gdf.copy()
        g["geometry"] = g.geometry.representative_point()
        g.plot(ax=ax, color=stil["color"], markersize=(stil["ms"] * olcek) ** 2, linewidth=0, zorder=z)
    ax.collections[-1].set_gid(gid)


def _veri_katman(alan, yer, dist, kat):
    """getir() + 'aday' sözde katmanı (son adaylar() sonucu)."""
    if kat == "aday":
        f = f"{_ck(alan, 'qgis')}/{alan}_{dist}_adaylar.geojson"
        return gpd.read_file(f) if os.path.exists(f) else _bos()
    if kat == "zemin":
        f = f"{_ck(alan, 'qgis')}/{alan}_{dist}_zemin_sinifi.geojson"
        if not os.path.exists(f):
            import io as _i, contextlib as _c
            with _c.redirect_stdout(_i.StringIO()):
                vs30(alan, yer, dist)
        return gpd.read_file(f)
    return getir(alan, yer, dist, kat)


def _guzel_uzunluk(m):
    for v in (50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000):
        if v >= m:
            return v
    return 20000


def _panel(ax, alan, yer, dist, tema, renk, vurgu, vurgu_renk, bina, izgara, izgara_m, oran, olcek,
           olcek_cubugu=False, kuzey=False):
    """Tek harita panelini verilen eksene çizer → (zemin, atıf metni, atıf rengi)."""
    zemin, cizim, atif_renk, izg_vars, bina_vars = _tema(tema, renk)
    bina = bina_vars if bina is None else bina
    izgara = izg_vars if izgara is None else izgara
    vurgu = vurgu or []

    merkez = konum(yer)
    m = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326)
    utm = m.estimate_utm_crs()
    cx, cy = m.to_crs(utm).iloc[0].coords[0]
    H = 2 * dist if oran <= 1 else 2 * dist / oran
    W = H * oran
    cerceve = box(cx - W / 2, cy - H / 2, cx + W / 2, cy + H / 2)

    gerek = {kay.split(":")[0] for kay, _, _ in cizim} | set(vurgu)
    if not bina:
        gerek.discard("bina")
    veri = {}
    for kat in gerek:
        g = _veri_katman(alan, yer, dist, kat)
        veri[kat] = g.to_crs(utm).clip(cerceve) if len(g) else g

    ax.set_facecolor(zemin)
    ax.set_xlim(cx - W / 2, cx + W / 2)
    ax.set_ylim(cy - H / 2, cy + H / 2)
    ax.set_aspect("equal")
    ax.axis("off")

    atif = ATIF
    if tema == "topo":
        _topo_ciz(ax, alan, yer, dist, olcek, renk)
        atif = f"{ATIF} | {DEM_ATIF}"
    if tema == "zemin":
        atif = f"{ATIF} | {DEM_ATIF} | {VS30_ATIF} — ön tahmin"

    z = 1
    for kay, tur, stil in cizim:
        kat = kay.split(":")[0]
        if kat not in veri:
            continue
        g = veri[kat]
        if ":" in kay and len(g):
            g = g[g["sinif"] == kay.split(":")[1]]
        _ciz(ax, g, tur, stil, olcek, kay.replace(":", "_"), z)
        z += 1

    for kat in vurgu:
        g = veri.get(kat)
        _ciz(ax, g, "alan", dict(fc=vurgu_renk), olcek, f"vurgu_{kat}_alan", z)
        if g is not None and len(g):
            noktalar = g[g.geom_type.isin(["Point", "MultiPoint"])]
            _ciz(ax, noktalar, "nokta", dict(color=vurgu_renk, ms=3.0), olcek, f"vurgu_{kat}_nokta", z + 1)
        z += 2

    x0, x1, y0, y1 = cx - W / 2, cx + W / 2, cy - H / 2, cy + H / 2
    if izgara:
        xs = [x for x in range(int(x0 // izgara_m + 1) * izgara_m, int(x1), izgara_m)]
        ys = [y for y in range(int(y0 // izgara_m + 1) * izgara_m, int(y1), izgara_m)]
        segs = [[(x, y0), (x, y1)] for x in xs] + [[(x0, y), (x1, y)] for y in ys]
        lc = LineCollection(segs, colors=atif_renk, linewidths=0.25 * olcek, alpha=0.55, zorder=z)
        lc.set_gid("izgara")
        ax.add_collection(lc)
        z += 1

    if olcek_cubugu:
        L = _guzel_uzunluk(W / 5)
        bx, by = x0 + W * 0.05, y0 + H * 0.05
        segs = [[(bx, by), (bx + L, by)], [(bx, by - H * 0.006), (bx, by + H * 0.006)],
                [(bx + L, by - H * 0.006), (bx + L, by + H * 0.006)]]
        lc = LineCollection(segs, colors=atif_renk, linewidths=0.6 * olcek, zorder=z + 1)
        lc.set_gid("olcek_cubugu")
        ax.add_collection(lc)
        tx = ax.text(bx + L / 2, by + H * 0.012, f"{L/1000:g} km" if L >= 1000 else f"{L} m", ha="center",
                     va="bottom", fontsize=4 * olcek, color=atif_renk, zorder=z + 1)
        tx.set_gid("olcek_cubugu_yazi")
    if kuzey:
        from matplotlib.patches import Polygon as _P
        kx, ky, ku = x1 - W * 0.06, y0 + H * 0.05, H * 0.035
        ok = _P([(kx, ky + ku), (kx - ku * 0.35, ky), (kx, ky + ku * 0.25), (kx + ku * 0.35, ky)],
                closed=True, facecolor=atif_renk, edgecolor="none", zorder=z + 1)
        ok.set_gid("kuzey_oku")
        ax.add_patch(ok)
    return zemin, atif, atif_renk


def _kaydet(fig, ad, zemin, onizleme, gen=360):
    for uz in ("svg", "pdf"):
        fig.savefig(f"{ad}.{uz}", facecolor=zemin)
    fig.savefig(f"{ad}.png", dpi=300, facecolor=zemin)
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(f"{ad}.png", width=gen))
        except Exception:
            pass


def poster(alan, yer, dist, tema="pafta", format="ig", renk=None, vurgu=None, vurgu_renk="#d7263d",
           bina=None, izgara=None, izgara_m=1000, kenar=0.0, ust_bosluk=0.0, olcek_cubugu=False,
           kuzey=False, onizleme=True):
    """Yazısız, katmanlı estetik harita üretir; SVG + PDF + PNG olarak kaydeder.

    tema         : pafta | monokrom | gece | nolli | topo | eskiz | zemin
    format       : ig (3:4) | kare | dikey (9:16) | A4 | A3 | A2
    renk         : monokrom/gece/topo/eskiz ana rengi (ör. "#1d4e89")
    vurgu        : öne çıkarılacak katmanlar, ör. ["saglik", "okul", "aday"]
    bina         : bina katmanını çiz (nolli/gece için varsayılan açık; büyük alanda yavaş)
    izgara       : km ızgarası (gece için varsayılan açık)
    kenar        : her kenarda boşluk (format kısa kenarının oranı, ör. 0.06)
    ust_bosluk   : üstte tipografi için boş alan oranı (ör. 0.25)
    olcek_cubugu : sol altta ölçek çubuğu (analitik paftalar için)
    kuzey        : sağ altta kuzey oku
    """
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    k = kenar * min(win, hin)
    ax_w, ax_h = win - 2 * k, hin - 2 * k - ust_bosluk * hin

    zemin0 = _tema(tema, renk)[0]
    fig = Figure(figsize=(win, hin), facecolor=zemin0)
    ax = fig.add_axes([k / win, k / hin, ax_w / win, ax_h / hin])
    zemin, atif, atif_renk = _panel(ax, alan, yer, dist, tema, renk, vurgu, vurgu_renk, bina, izgara,
                                    izgara_m, ax_w / ax_h, olcek, olcek_cubugu, kuzey)
    t = fig.text(1 - (k / win) - 0.012, (k / hin) + 0.008, atif, ha="right", va="bottom",
                 fontsize=3.2 * olcek, color=atif_renk, alpha=0.85)
    t.set_gid("atif")

    ek = f"_{renk.lstrip('#')}" if renk else ""
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_{tema}_{format}{ek}"
    _kaydet(fig, ad, zemin, onizleme)
    print("Poster:", ad + ".svg | .pdf | .png")
    return ad


def seri(yerler, dist=1000, tema="nolli", format="ig", renk=None, sutun=None, bosluk=0.03, kenar=0.05,
         bina=None, ad="seri", onizleme=True):
    """Birden çok yerin aynı ölçekte yan yana harita dokusu (kent dokusu serisi).

    yerler : {"batman": (37.88, 41.13), "hasankeyf": "Hasankeyf, Batman", ...}
             her anahtar alan adı olarak kullanılır (veri o klasöre iner)
    dist   : tüm paneller için aynı yarıçap → dokular doğrudan karşılaştırılabilir
    sutun  : sütun sayısı (varsayılan: kareye yakın ızgara)
    Çıktı: cikti/seri/<ad>_<tema>_<format>.svg|pdf|png
    """
    n = len(yerler)
    sutun = sutun or math.ceil(math.sqrt(n))
    satir = math.ceil(n / sutun)
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6 / max(sutun, satir) * 1.6
    k = kenar * min(win, hin)
    b = bosluk * min(win, hin)
    pw = (win - 2 * k - (sutun - 1) * b) / sutun
    ph = (hin - 2 * k - (satir - 1) * b) / satir
    zemin0 = _tema(tema, renk)[0]
    fig = Figure(figsize=(win, hin), facecolor=zemin0)
    atif, atif_renk = ATIF, "#777777"
    for i, (alan, yer) in enumerate(yerler.items()):
        r, c = divmod(i, sutun)
        x = k + c * (pw + b)
        y = hin - k - (r + 1) * ph - r * b
        ax = fig.add_axes([x / win, y / hin, pw / win, ph / hin])
        ax.set_gid(f"panel_{alan}")
        _, atif, atif_renk = _panel(ax, alan, yer, dist, tema, renk, None, "#d7263d", bina, None, 1000,
                                    pw / ph, olcek)
    t = fig.text(1 - (k / win), (k / hin) * 0.35, atif, ha="right", va="bottom",
                 fontsize=3.2 * min(win, hin) / 3.6, color=atif_renk, alpha=0.85)
    t.set_gid("atif")
    d = f"{CIKTI}/seri"
    os.makedirs(d, exist_ok=True)
    yol = f"{d}/{ad}_{tema}_{format}"
    _kaydet(fig, yol, zemin0, onizleme)
    print("Seri:", yol + ".svg | .pdf | .png | sıra:", ", ".join(yerler))
    return yol


# ================================================================ TOPOGRAFYA
# Copernicus GLO-30 sayısal yüzey modeli (30 m). Bölge/mahalle ölçeği içindir;
# parsel/proje ölçeğinde halihazır harita veya yerinde ölçüm gerekir.
import numpy as np
from matplotlib.colors import LightSource, LinearSegmentedColormap, Normalize

DEM_ATIF = "Yükseklik: Copernicus DEM GLO-30 © DLR e.V., Airbus DS; AB ve ESA"
DEM_URL = "https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
DEM_NOT = ("Copernicus bir yüzey modelidir (DSM): bina, ağaç ve dolgu üstlerini de ölçer; kentte "
           "eğim ve kot yerel olarak sapabilir. 30 m çözünürlük: bölge ölçeği içindir, parsel/proje hesabında kullanılmaz.")
EGIM_SINIFLARI = [(0, 5, "düz (0–5°)"), (5, 15, "hafif (5–15°)"),
                  (15, 30, "dik (15–30°)"), (30, 90, "çok dik (>30°)")]


def _dem_karo(lat, lon):
    ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
    n = f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
    return DEM_URL.format(n=n)


def dem(alan, yer, dist):
    """Yükseklik modelini indirir (UTM, 30 m), önbelleğe alır → (z, transform, crs)."""
    import rasterio
    from rasterio.merge import merge
    from rasterio.warp import reproject, Resampling, calculate_default_transform
    yol = _vy(alan, dist, "dem", "tif")
    if not os.path.exists(yol):
        print("İndiriliyor: yükseklik modeli (Copernicus GLO-30)")
        w, s_, e, n = ox.utils_geo.bbox_from_point(konum(yer), dist * 1.15)
        karolar = [(la, lo) for la in range(math.floor(s_), math.floor(n) + 1)
                   for lo in range(math.floor(w), math.floor(e) + 1)]
        kaynaklar = [rasterio.open("/vsicurl/" + _dem_karo(la, lo)) for la, lo in karolar]
        mozaik, tr = merge(kaynaklar, bounds=(w, s_, e, n))
        kcrs = kaynaklar[0].crs
        for kk in kaynaklar:
            kk.close()
        merkez = konum(yer)
        utm = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326).estimate_utm_crs()
        dtr, W, H = calculate_default_transform(kcrs, utm, mozaik.shape[2], mozaik.shape[1],
                                                left=w, bottom=s_, right=e, top=n, resolution=30)
        out = np.full((H, W), np.nan, dtype="float32")
        reproject(mozaik[0].astype("float32"), out, src_transform=tr, src_crs=kcrs,
                  dst_transform=dtr, dst_crs=utm, resampling=Resampling.bilinear, dst_nodata=np.nan)
        with rasterio.open(yol, "w", driver="GTiff", height=H, width=W, count=1, dtype="float32",
                           crs=utm, transform=dtr, nodata=np.nan, compress="deflate") as d:
            d.write(out, 1)
    with rasterio.open(yol) as d:
        return d.read(1), d.transform, d.crs


def _dem_kare(alan, yer, dist):
    """DEM'i çalışma karesine kırpar → (z, x0, y0, çözünürlük)."""
    z, tr, crs = dem(alan, yer, dist)
    merkez = konum(yer)
    cx, cy = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326).to_crs(crs).iloc[0].coords[0]
    res = tr.a
    c0 = max(int((cx - dist - tr.c) / res), 0)
    c1 = min(int((cx + dist - tr.c) / res) + 1, z.shape[1])
    r0 = max(int((tr.f - (cy + dist)) / res), 0)
    r1 = min(int((tr.f - (cy - dist)) / res) + 1, z.shape[0])
    return z[r0:r1, c0:c1], tr.c + c0 * res, tr.f - r0 * res, res


def egim(z, res=30):
    gy, gx = np.gradient(z, res, res)
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def topografya(alan, yer, dist, harita_goster=True):
    """Yükseklik ve eğim istatistikleri; eğim sınıfı yüzdeleri. Tablo CSV olarak kaydedilir."""
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    e = egim(z, res)
    gecerli = ~np.isnan(z)
    print(f"Yükseklik: en düşük {np.nanmin(z):.0f} m | en yüksek {np.nanmax(z):.0f} m | "
          f"ortalama {np.nanmean(z):.0f} m | rölyef {np.nanmax(z) - np.nanmin(z):.0f} m")
    print(f"Eğim: ortalama {np.nanmean(e):.1f}° | en fazla {np.nanmax(e):.1f}°")
    print("⚠", DEM_NOT)
    satirlar = []
    for a, b, ad in EGIM_SINIFLARI:
        oran = ((e >= a) & (e < b) & gecerli).sum() / gecerli.sum()
        satirlar.append({"egim_sinifi": ad, "oran_%": round(oran * 100, 1),
                         "alan_ha": round(oran * gecerli.sum() * res * res / 1e4, 1)})
    tablo = pd.DataFrame(satirlar)
    tablo.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_egim.csv", index=False, encoding="utf-8-sig")
    if harita_goster:
        try:
            from IPython.display import display
            fig = Figure(figsize=(6, 6))
            ax = fig.add_axes([0, 0, 1, 1])
            ext = (x0, x0 + z.shape[1] * res, y0 - z.shape[0] * res, y0)
            ax.imshow(LightSource(315, 45).hillshade(np.nan_to_num(z, nan=np.nanmean(z)), dx=res, dy=res),
                      cmap="gray", extent=ext)
            ax.imshow(e, cmap="YlOrRd", vmin=0, vmax=30, alpha=0.55, extent=ext)
            ax.axis("off")
            display(fig)
        except Exception:
            pass
    return tablo


def _egri_araligi(rolyef, hedef=28):
    for a in (1, 2, 5, 10, 20, 25, 50, 100, 200):
        if rolyef / a <= hedef:
            return a
    return 500


def _topo_ciz(ax, alan, yer, dist, olcek, renk=None):
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    zd = np.nan_to_num(z, nan=float(np.nanmean(z)))
    H, W = z.shape
    ext = (x0, x0 + W * res, y0 - H * res, y0)
    alt, ust = np.nanpercentile(z, 1), np.nanpercentile(z, 99)
    rolyef = max(ust - alt, 1)
    r = renk or "#4f6f45"
    cmap = LinearSegmentedColormap.from_list(
        "topo", [_karis(r, "#f4f0e4", 0.92), _karis(r, "#f4f0e4", 0.65), _karis(r, "#f4f0e4", 0.35), r])
    rgb = cmap(Normalize(alt, ust, clip=True)(zd))[:, :, :3]
    ve = float(np.clip(250 / rolyef, 1, 6))          # düz arazide rölyefi abart
    golge = LightSource(315, 40).hillshade(zd, vert_exag=ve, dx=res, dy=res)
    karisim = np.clip(rgb * (0.6 + 0.4 * golge[:, :, None]), 0, 1)
    im = ax.imshow(karisim, extent=ext, origin="upper", interpolation="bilinear", zorder=0)
    im.set_gid("rolyef")
    aralik = _egri_araligi(np.nanmax(z) - np.nanmin(z))
    seviyeler = np.arange(np.floor(np.nanmin(z) / aralik) * aralik, np.nanmax(z) + aralik, aralik)
    X = x0 + (np.arange(W) + 0.5) * res
    Y = y0 - (np.arange(H) + 0.5) * res
    koyu = _karis(r, "#000", 0.45)
    ince = [v for v in seviyeler if round(v / aralik) % 5]
    ana = [v for v in seviyeler if not round(v / aralik) % 5]
    if ince:
        cs = ax.contour(X, Y, zd, levels=ince, colors=koyu, linewidths=0.22 * olcek, alpha=0.8, zorder=0.5)
        cs.set_gid("egri")
    if ana:
        cs2 = ax.contour(X, Y, zd, levels=ana, colors=koyu, linewidths=0.5 * olcek, zorder=0.6)
        cs2.set_gid("egri_ana")
    print(f"Eğri aralığı: {aralik} m (ana eğri {aralik*5} m) | rölyef abartması ×{ve:.1f}")


def dik_alanlar(alan, yer, dist, esik=15):
    """Eğimi eşikten büyük DEM hücrelerinin merkezleri (EPSG:4326 noktalar, eğim derecesiyle)."""
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    e = egim(z, res)
    r, c = np.where(e > esik)
    _, _, crs = dem(alan, yer, dist)
    g = gpd.GeoDataFrame({"egim_derece": np.round(e[r, c].astype(float), 1),
                          "kot_m": np.round(z[r, c].astype(float), 1)},
                         geometry=gpd.points_from_xy(x0 + (c + 0.5) * res, y0 - (r + 0.5) * res), crs=crs)
    return g.to_crs(4326)


def _birlesim(g):
    return g.union_all() if hasattr(g, "union_all") else g.unary_union


def adaylar(alan, yer, dist, esik=15, su_m=100, yapi_m=100, en_az_hucre=2, baglam_ekle=True):
    """Geoteknik inceleme adayı bölgeler: eğim > esik VE su yapısına ≤ su_m VE yapılaşmaya ≤ yapi_m.

    Yapılaşma: önbellekte bina katmanı varsa binalar, yoksa sokak/cadde ağı (vekil) kullanılır.
    Sonuç bir ön tespittir; nedeni (doğal yamaç, kazı şevi, dolgu) sahada belirlenir.
    """
    d = dik_alanlar(alan, yer, dist, esik)
    bos = gpd.GeoDataFrame(geometry=[], crs=4326)
    if not len(d):
        print(f"Eğimi {esik}°'yi aşan hücre yok.")
        return bos
    utm = d.estimate_utm_crs()
    dp = d.to_crs(utm)

    su = getir(alan, yer, dist, "su")
    if not len(su):
        print("Su katmanı boş; aday analizi yapılamadı.")
        return bos
    dp["su_m"] = dp.distance(_birlesim(su.to_crs(utm))).round(0)

    if os.path.exists(_vy(alan, dist, "bina")):
        yapi, kaynak = getir(alan, yer, dist, "bina"), "bina"
    else:
        y = getir(alan, yer, dist, "yol")
        yapi, kaynak = (y[y["sinif"].isin(["sokak", "cadde"])] if len(y) else y), "sokak/cadde (vekil)"
    if not len(yapi):
        print("Yapılaşma verisi yok; aday analizi yapılamadı.")
        return bos
    dp["yapi_m"] = dp.distance(_birlesim(yapi.to_crs(utm))).round(0)

    dp = dp[(dp["su_m"] <= su_m) & (dp["yapi_m"] <= yapi_m)]
    if not len(dp):
        print(f"Aday yok: eğim > {esik}° olan hücrelerin hiçbiri su yapısına ≤{su_m} m ve yapılaşmaya ≤{yapi_m} m değil.")
        return bos

    bolge = gpd.GeoDataFrame(geometry=[_birlesim(dp.buffer(22.5, cap_style=3))], crs=utm).explode(index_parts=False)
    bolge = bolge.reset_index(drop=True)
    bolge["bolge_no"] = range(1, len(bolge) + 1)
    j = gpd.sjoin(dp, bolge, predicate="within")
    st = j.groupby("bolge_no").agg(hucre=("egim_derece", "size"), ort_egim=("egim_derece", "mean"),
                                   max_egim=("egim_derece", "max"), ort_kot=("kot_m", "mean"),
                                   su_m=("su_m", "min"), yapi_m=("yapi_m", "min")).reset_index()
    bolge = bolge.merge(st, on="bolge_no")
    bolge = bolge[bolge["hucre"] >= en_az_hucre]          # tek hücrelik gürültüyü at
    if not len(bolge):
        print(f"Aday yok: koşulları sağlayan en az {en_az_hucre} hücrelik bölge bulunamadı.")
        return bos
    bolge["alan_ha"] = (bolge["hucre"] * 900 / 1e4).round(2)
    for c in ("ort_egim", "max_egim", "ort_kot"):
        bolge[c] = bolge[c].astype(float).round(1)
    bolge = bolge.sort_values("alan_ha", ascending=False).reset_index(drop=True)
    bolge["bolge_no"] = range(1, len(bolge) + 1)
    bolge = bolge.to_crs(4326)
    def _yorum(r):
        if r["su_m"] == 0:
            return "su yapısıyla kesişiyor: kanal/dere yatağı şevi olabilir"
        if r["yapi_m"] <= 10:
            return "yapılaşmaya bitişik: kazı/dolgu şevi veya doğal yamaç"
        return "doğal yamaç olabilir"
    bolge["olasi_neden"] = bolge.apply(_yorum, axis=1)
    if baglam_ekle:
        mrk = bolge.to_crs(utm).representative_point().to_crs(4326)
        bolge["litoloji_bolgesel"] = [_jeo_ozet(p.y, p.x) for p in mrk]
        bolge["nasa_duyarlilik"] = [_nasa_sinif(alan, yer, dist, p.x, p.y) for p in mrk]
        try:
            import io as _i, contextlib as _c
            with _c.redirect_stdout(_i.StringIO()):
                zs, _ = vs30(alan, yer, dist)
            j = gpd.sjoin(gpd.GeoDataFrame(geometry=mrk.values, crs=4326), zs[["sinif", "geometry"]],
                          predicate="within", how="left")
            bolge["tbdy_on"] = j.groupby(level=0)["sinif"].first().values
        except Exception:
            bolge["tbdy_on"] = "alınamadı"

    print(f"{len(bolge)} inceleme adayı bölge | eğim > {esik}°, su yapısına ≤{su_m} m, "
          f"yapılaşmaya ≤{yapi_m} m (yapılaşma: {kaynak})")
    print("⚠ Ön tespittir: nedeni (doğal yamaç, kazı şevi, dolgu) ve stabilitesi sahada belirlenir.")
    print("⚠", DEM_NOT)
    sutun = ["bolge_no", "alan_ha", "hucre", "ort_egim", "max_egim", "ort_kot", "su_m", "yapi_m", "olasi_neden"]
    if baglam_ekle:
        sutun += ["litoloji_bolgesel", "nasa_duyarlilik", "tbdy_on"]
        print("Bağlam:", JEO_ATIF, "|", NASA_ATIF, "— bölge ölçeği")
    bolge[sutun].to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_adaylar.csv", index=False, encoding="utf-8-sig")
    bolge.to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_adaylar.geojson", driver="GeoJSON")
    try:
        from IPython.display import display
        display(bolge[sutun])
    except Exception:
        print(bolge[sutun].to_string())
    return bolge[sutun + ["geometry"]]



# ================================================================ BÖLGESEL JEOLOJİK BAĞLAM
# Açık kaynaklar; bölge ölçeğidir (1/1M–1/5M ve 1 km). Ayrıntı için MTA 1/25.000 verisi gerekir.

MACROSTRAT_URL = "https://macrostrat.org/api/v2/geologic_units/map"
NASA_DUY_URL = "https://gpm.nasa.gov/sites/default/files/downloads/global-landslide-susceptibility-map-2-27-23.tif"
NASA_SINIF = {1: "çok düşük", 2: "düşük", 3: "orta", 4: "yüksek", 5: "çok yüksek"}
JEO_ATIF = "Jeoloji: Macrostrat (CC BY 4.0)"
NASA_ATIF = "Heyelan duyarlılığı: NASA GSFC, Stanley ve Kirschbaum (2017)"
_OLCEK_SIRA = {"large": 0, "medium": 1, "small": 2, "tiny": 3}
_jeo_bellek = {}


def jeoloji(yer):
    """Noktadaki jeolojik birimler (Macrostrat), ayrıntılıdan kabaya sıralı tablo."""
    import requests
    lat, lon = konum(yer)
    anahtar = (round(lat, 3), round(lon, 3))
    if anahtar not in _jeo_bellek:
        r = requests.get(MACROSTRAT_URL, params={"lat": lat, "lng": lon}, timeout=30)
        r.raise_for_status()
        _jeo_bellek[anahtar] = r.json().get("success", {}).get("data", [])
    satirlar = []
    for u in _jeo_bellek[anahtar]:
        satirlar.append({
            "olcek": u.get("scale"), "birim": u.get("name"), "litoloji": u.get("lith") or "",
            "yas": f"{u.get('b_int_name', '')}–{u.get('t_int_name', '')}",
            "kaynak": (u.get("ref") or {}).get("ref_title", "") if isinstance(u.get("ref"), dict) else "",
            "kaynak_no": u.get("source_id")})
    t = pd.DataFrame(satirlar)
    if len(t):
        t = t.sort_values("olcek", key=lambda c: c.map(_OLCEK_SIRA).fillna(9)).reset_index(drop=True)
    return t


def _jeo_ozet(lat, lon):
    try:
        t = jeoloji((lat, lon))
    except Exception:
        return "alınamadı"
    if not len(t):
        return "kayıt yok"
    r = t.iloc[0]
    return f"{r['birim']}" + (f" ({r['litoloji']})" if r["litoloji"] else "") + f" [{r['olcek']}]"


def duyarlilik(alan, yer, dist):
    """NASA küresel heyelan duyarlılığı (1 km), çalışma alanı penceresi → (dizi, transform)."""
    import rasterio
    from rasterio.windows import from_bounds
    yol = _vy(alan, dist, "nasa_duyarlilik", "tif")
    if not os.path.exists(yol):
        print("İndiriliyor: NASA heyelan duyarlılığı (yalnızca çalışma alanı penceresi)")
        w, s_, e, n = ox.utils_geo.bbox_from_point(konum(yer), max(dist * 1.5, 3000))
        with rasterio.open("/vsicurl/" + NASA_DUY_URL) as src:
            pen = from_bounds(w, s_, e, n, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=pen)
            tr = src.window_transform(pen)
            prof = dict(driver="GTiff", height=a.shape[0], width=a.shape[1], count=1, dtype=a.dtype,
                        crs=src.crs, transform=tr, nodata=src.nodata)
        with rasterio.open(yol, "w", **prof) as d:
            d.write(a, 1)
    with rasterio.open(yol) as d:
        return d.read(1), d.transform


def _nasa_sinif(alan, yer, dist, lon, lat):
    try:
        a, tr = duyarlilik(alan, yer, dist)
        c, r = ~tr * (lon, lat)
        v = int(a[int(r), int(c)])
        return NASA_SINIF.get(v, str(v))
    except Exception:
        return "alınamadı"


def baglam(alan, yer, dist):
    """Çalışma alanı merkezinin bölgesel jeolojik bağlamı: litoloji + NASA duyarlılık dağılımı."""
    lat, lon = konum(yer)
    print(f"Merkez ({lat:.4f}, {lon:.4f})")
    t = jeoloji(yer)
    try:
        a, _ = duyarlilik(alan, yer, dist)
        deg, say = np.unique(a[(a >= 1) & (a <= 5)], return_counts=True)
        if len(deg):
            print("NASA duyarlılık dağılımı (1 km hücre):",
                  ", ".join(f"{NASA_SINIF[int(d)]} %{100 * c / say.sum():.0f}" for d, c in zip(deg, say)))
    except Exception as ex:
        print("NASA duyarlılığı alınamadı:", type(ex).__name__)
    print("⚠ Bölge ölçeğidir (1/1M–1/5M, 1 km); ayrıntılı değerlendirme için MTA 1/25.000 verisi gerekir.")
    print("Atıf:", JEO_ATIF, "|", NASA_ATIF)
    return t



# ================================================================ PATLATILMIŞ KATMAN POSTERİ
# Katmanlar izometrik düzlemlerde üst üste (aksonometrik "exploded" diyagram).
KATMAN_STIL = {
    "su":     [("alan", dict(fc="#8fb4c4")), ("cizgi", dict(color="#6f9cb0", lw=0.9))],
    "yesil":  [("alan", dict(fc="#9cc29a"))],
    "tarim":  [("alan", dict(fc="#e2d6b0", ec="#c9b98a", hatch="////"))],
    "sanayi": [("alan", dict(fc="#c9c3d9", ec="#8f86a8", hatch="xxx"))],
    "kapali": [("alan", dict(fc="#c9c3d9", ec="#8f86a8", hatch="xxx"))],
    "bina":   [("alan", dict(fc="#1a1a1a"))],
    "yol":    [("cizgi:sokak", dict(color="#b8b2a6", lw=0.18)), ("cizgi:cadde", dict(color="#d98a3a", lw=0.45)),
               ("cizgi:arter", dict(color="#c2552b", lw=0.9))],
    "demiryolu": [("cizgi", dict(color="#1a1a1a", lw=0.5, ls=(0, (3, 2))))],
    "okul":   [("alan", dict(fc="#2b6cb0")), ("nokta", dict(color="#2b6cb0", ms=2.5))],
    "saglik": [("alan", dict(fc="#c53030")), ("nokta", dict(color="#c53030", ms=2.5))],
    "aday":   [("alan", dict(fc="#ff7a00"))],
}


def katmanli(alan, yer, dist, katmanlar=("su", "yesil", "yol", "aday"), format="dikey",
             zemin="#f4f3ef", duzlem="#ffffff", cerceve_renk="#1a1a1a", onizleme=True):
    """Patlatılmış katman posteri: her katman ayrı izometrik düzlemde (alttan üste).

    katmanlar: alttan üste sıra. "aday" → son adaylar() sonucu (cikti/<alan>/qgis).
    Kare çalışma alanı kullanılır; düzlemler arası mesafe formata göre ayarlanır.
    """
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6

    merkez = konum(yer)
    m = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326)
    utm = m.estimate_utm_crs()
    cx, cy = m.to_crs(utm).iloc[0].coords[0]
    d = dist
    kare = box(cx - d, cy - d, cx + d, cy + d)

    n = len(katmanlar)
    elmas_y = d * 2 ** 0.5          # izometrik elmasın yarı yüksekliği (0.5 basık)
    elmas_x = d * 2 ** 0.5          # yarı genişlik
    oran = win / hin
    gen = 2 * elmas_x * 1.12
    yuk = gen / oran
    bosluk = (yuk * 0.86 - 2 * elmas_y) / max(n - 1, 1)
    bosluk = float(np.clip(bosluk, 0.45 * 2 * elmas_y, 1.15 * 2 * elmas_y))
    toplam = 2 * elmas_y + bosluk * (n - 1)
    y_alt = cy - toplam / 2 + elmas_y

    def izo(g, k):
        return g.rotate(45, origin=(cx, cy)).scale(1, 0.5, origin=(cx, cy)).translate(0, y_alt - cy + k * bosluk)

    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor(zemin)
    ax.set_xlim(cx - gen / 2, cx + gen / 2)
    ax.set_ylim(cy - yuk / 2, cy + yuk / 2)
    ax.set_aspect("equal")
    ax.axis("off")

    kose = [izo(gpd.GeoSeries([pt], crs=utm), 0).iloc[0].coords[0] for pt in
            gpd.points_from_xy([cx - d, cx + d], [cy + d, cy - d])]   # sol ve sağ köşe (döndürme sonrası)
    z = 1
    for k, kat in enumerate(katmanlar):
        plaka = gpd.GeoDataFrame(geometry=izo(gpd.GeoSeries([kare], crs=utm), k), crs=utm)
        plaka.plot(ax=ax, facecolor=duzlem, edgecolor=cerceve_renk, linewidth=0.35 * olcek, alpha=0.92, zorder=z)
        ax.collections[-1].set_gid(f"duzlem_{kat}")
        z += 1
        if kat == "aday":
            f = f"{_ck(alan, 'qgis')}/{alan}_{dist}_adaylar.geojson"
            g = gpd.read_file(f) if os.path.exists(f) else _bos()
        else:
            g = getir(alan, yer, dist, kat)
        if len(g):
            g = g.to_crs(utm).clip(kare)
        if len(g):
            g = g.set_geometry(izo(g.geometry, k))
        for tur, stil in KATMAN_STIL.get(kat, [("alan", dict(fc="#888888"))]):
            gg = g
            if ":" in tur:
                tur, sinif = tur.split(":")
                gg = g[g["sinif"] == sinif] if len(g) and "sinif" in g.columns else _bos()
            _ciz(ax, gg, tur, stil, olcek, f"kat_{kat}_{tur}", z)
            z += 1
    # düzlemleri bağlayan kesikli kılavuzlar (sol ve sağ köşe)
    for (x, y) in kose:
        lc = LineCollection([[(x, y), (x, y + bosluk * (n - 1))]], colors=cerceve_renk,
                            linewidths=0.3 * olcek, linestyles=[(0, (2, 2))], zorder=0)
        lc.set_gid("kilavuz")
        ax.add_collection(lc)
    t = fig.text(0.985, 0.008, ATIF, ha="right", va="bottom", fontsize=3.2 * olcek, color="#77746d")
    t.set_gid("atif")

    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_katmanli_{format}"
    for uz in ("svg", "pdf"):
        fig.savefig(f"{ad}.{uz}", facecolor=zemin)
    fig.savefig(f"{ad}.png", dpi=300, facecolor=zemin)
    print("Katman posteri:", ad + ".svg | .pdf | .png")
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(f"{ad}.png", width=300))
        except Exception:
            pass
    return ad


# ================================================================ NÜFUS
# WorldPop (CC BY 4.0), ~100 m. Önce 2019 "constrained" (yalnız yapılı alanlara dağıtılmış),
# olmazsa 2020 BM uyarlamalı sürüm. Yalnızca çalışma alanı penceresi okunur.
NUFUS_KAYNAKLAR = [   # (ad, adres) — ilk çalışan kullanılır; ülke dosyası bir kez Drive'a indirilir
    ("WorldPop 2020 constrained (BSGM)",
     "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/TUR/tur_ppp_2020_constrained.tif"),
    ("WorldPop 2020 constrained (maxar)",
     "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/maxar_v1/TUR/tur_ppp_2020_constrained.tif"),
    ("WorldPop 2019 constrained",
     "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2019/TUR/tur_ppp_2019_constrained.tif"),
    ("WorldPop 2019 constrained (Southampton)",
     "https://worldpop-public-data.soton.ac.uk/GIS/Population/Global_2000_2020_Constrained/2019/TUR/tur_ppp_2019_constrained.tif"),
]
NUFUS_ATIF = "Nüfus: Meta/CIESIN HRSL veya WorldPop (CC BY 4.0)"
HRSL_URL = "https://dataforgood-fb-data.s3.amazonaws.com/hrsl-cogs/hrsl_general/hrsl_general-latest.vrt"
KURESEL = f"{VERI}/_kuresel"


def _ulke_nufus():
    """Türkiye nüfus dosyasını (constrained, ~25–60 MB) bir kez indirir → (yol, kaynak adı)."""
    import requests
    os.makedirs(KURESEL, exist_ok=True)
    for ad, url in NUFUS_KAYNAKLAR:
        hedef = f"{KURESEL}/{url.rsplit('/', 1)[1]}"
        if os.path.exists(hedef) and os.path.getsize(hedef) > 1e6:
            return hedef, ad
    for ad, url in NUFUS_KAYNAKLAR:
        hedef = f"{KURESEL}/{url.rsplit('/', 1)[1]}"
        try:
            print("İndiriliyor: nüfus —", ad)
            with requests.get(url, stream=True, timeout=120, headers={"User-Agent": "kentanalizi"}) as r:
                if r.status_code != 200:
                    print("  olmadı: HTTP", r.status_code)
                    continue
                with open(hedef + ".part", "wb") as fh:
                    for parca in r.iter_content(1 << 20):
                        fh.write(parca)
            if os.path.getsize(hedef + ".part") < 1e6:
                os.remove(hedef + ".part")
                print("  olmadı: dosya çok küçük")
                continue
            os.replace(hedef + ".part", hedef)
            print(f"  tamam: {os.path.getsize(hedef) / 1e6:.0f} MB → {hedef}")
            return hedef, ad
        except Exception as ex:
            print("  olmadı:", type(ex).__name__)
    raise RuntimeError("Nüfus verisi indirilemedi")


def nufus(alan, yer, dist):
    """Nüfus rasterı (kişi/hücre, ~100 m), çalışma alanı penceresi → (dizi, transform, kaynak adı)."""
    import rasterio
    from rasterio.windows import from_bounds
    yol = _vy(alan, dist, "nufus", "tif")
    w, s_, e, n = ox.utils_geo.bbox_from_point(konum(yer), dist * 1.05)
    if not os.path.exists(yol):
        # 1) Meta/CIESIN HRSL (~30 m, AWS üzerinde bulut-optimize; yalnız pencere okunur)
        try:
            print("İndiriliyor: nüfus — Meta/CIESIN HRSL (yalnız alan penceresi)")
            with rasterio.open("/vsicurl/" + HRSL_URL) as src:
                pen = from_bounds(w, s_, e, n, src.transform).round_offsets().round_lengths()
                a = src.read(1, window=pen, boundless=True, fill_value=0).astype("float32")
                if src.nodata is not None:
                    a[a == src.nodata] = 0
                a[~np.isfinite(a) | (a < 0)] = 0
                tr = src.window_transform(pen)
                kcrs = src.crs
            if a.sum() > 0:
                with rasterio.open(yol, "w", driver="GTiff", height=a.shape[0], width=a.shape[1], count=1,
                                   dtype="float32", crs=kcrs, transform=tr, compress="deflate") as d:
                    d.write(a, 1)
                    d.update_tags(kaynak="Meta/CIESIN HRSL")
            else:
                print("  HRSL bu alanı kapsamıyor")
        except Exception as ex:
            print("  olmadı:", type(ex).__name__)
    if not os.path.exists(yol):
        # 2) WorldPop ülke dosyası
        dosya, ad = _ulke_nufus()
        with rasterio.open(dosya) as src:
            pen = from_bounds(w, s_, e, n, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=pen, boundless=True, fill_value=0).astype("float32")
            if src.nodata is not None:
                a[a == src.nodata] = 0
            a[~np.isfinite(a) | (a < 0)] = 0
            tr = src.window_transform(pen)
            prof = dict(driver="GTiff", height=a.shape[0], width=a.shape[1], count=1,
                        dtype="float32", crs=src.crs, transform=tr, compress="deflate")
        with rasterio.open(yol, "w", **prof) as d:
            d.write(a, 1)
            d.update_tags(kaynak=ad)
    with rasterio.open(yol) as d:
        return d.read(1), d.transform, d.tags().get("kaynak", "WorldPop")


def _raster_noktalar(a, tr, crs, ad):
    r, c = np.nonzero(np.isfinite(a))
    xs, ys = tr * (c + 0.5, r + 0.5)
    return gpd.GeoDataFrame({ad: a[r, c].astype(float)}, geometry=gpd.points_from_xy(xs, ys), crs=crs)


# ================================================================ HEKZAGON ANALİZİ
def _hex_izgara(kare, boyut, crs):
    """Düz tepeli altıgen ızgara (UTM). boyut: altıgenin kenar uzunluğu ≈ merkez–köşe (m)."""
    from shapely.geometry import Polygon
    x0, y0, x1, y1 = kare.bounds
    w, h = 2 * boyut, 3 ** 0.5 * boyut
    hucreler = []
    i = 0
    x = x0
    while x < x1 + w:
        y = y0 + (h / 2 if i % 2 else 0)
        while y < y1 + h:
            hucreler.append(Polygon([(x + boyut * math.cos(math.radians(a)), y + boyut * math.sin(math.radians(a)))
                                     for a in range(0, 360, 60)]))
            y += h
        x += 1.5 * boyut
        i += 1
    g = gpd.GeoDataFrame(geometry=hucreler, crs=crs)
    g = g[g.intersects(kare)].clip(kare).reset_index(drop=True)
    g["hex_no"] = range(1, len(g) + 1)
    return g


def hekzagon(alan, yer, dist, boyut=250, nufus_ekle=True, egim_ekle=True):
    """Alanı altıgen hücrelere bölüp hücre başına göstergeler üretir.

    Sütunlar: nufus, okul, saglik, ibadet, toplanma (adet), yol_km (taşıt yolu), yesil_ha,
    ort_egim, aday_ha; türetilmiş: yesil_m2_kisi, okul_1000, saglik_1000 (1000 kişi başına).
    """
    merkez = konum(yer)
    utm = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326).estimate_utm_crs()
    kare = calisma_alani(yer, dist)
    kare_u = gpd.GeoSeries([kare], crs=4326).to_crs(utm).iloc[0]
    hx = _hex_izgara(kare_u, boyut, utm)

    def say(kat):
        g = getir(alan, yer, dist, kat)
        if not len(g):
            return pd.Series(0, index=hx.index)
        p = gpd.GeoDataFrame(geometry=g.to_crs(utm).geometry.representative_point(), crs=utm)
        j = gpd.sjoin(p, hx[["hex_no", "geometry"]], predicate="within")
        return hx["hex_no"].map(j.groupby("hex_no").size()).fillna(0).astype(int)

    for kat in ("okul", "saglik", "ibadet", "toplanma"):
        hx[kat] = say(kat)

    y = getir(alan, yer, dist, "yol")
    if len(y):
        yu = y[y["sinif"].isin(["arter", "cadde", "sokak"])].to_crs(utm)
        kes = gpd.overlay(yu[["geometry"]], hx[["hex_no", "geometry"]], how="intersection", keep_geom_type=True)
        hx["yol_km"] = hx["hex_no"].map(kes.assign(l=kes.length).groupby("hex_no")["l"].sum() / 1000).fillna(0).round(2)
    else:
        hx["yol_km"] = 0.0

    ye = getir(alan, yer, dist, "yesil")
    ye = ye[ye.geom_type.isin(["Polygon", "MultiPolygon"])] if len(ye) else ye
    if len(ye):
        kes = gpd.overlay(ye.to_crs(utm)[["geometry"]], hx[["hex_no", "geometry"]], how="intersection")
        hx["yesil_ha"] = hx["hex_no"].map(kes.assign(a=kes.area).groupby("hex_no")["a"].sum() / 1e4).fillna(0).round(2)
    else:
        hx["yesil_ha"] = 0.0

    if nufus_ekle:
        try:
            a, tr, kaynak = nufus(alan, yer, dist)
            import rasterio
            with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d:
                ncrs = d.crs
            pts = _raster_noktalar(a, tr, ncrs, "kisi").to_crs(utm)
            j = gpd.sjoin(pts, hx[["hex_no", "geometry"]], predicate="within")
            hx["nufus"] = hx["hex_no"].map(j.groupby("hex_no")["kisi"].sum()).fillna(0).round(0).astype(int)
            print(f"Nüfus kaynağı: {kaynak} | alan toplamı ≈ {hx['nufus'].sum():,} kişi")
        except Exception as ex:
            print("Nüfus eklenemedi:", type(ex).__name__)
            hx["nufus"] = np.nan

    if egim_ekle:
        try:
            z, x0, y0, res = _dem_kare(alan, yer, dist)
            _, _, dcrs = dem(alan, yer, dist)
            e = egim(z, res)
            tr_e = __import__("rasterio").transform.from_origin(x0, y0, res, res)
            pts = _raster_noktalar(e, tr_e, dcrs, "egim").to_crs(utm)
            j = gpd.sjoin(pts, hx[["hex_no", "geometry"]], predicate="within")
            hx["ort_egim"] = hx["hex_no"].map(j.groupby("hex_no")["egim"].mean()).round(1)
        except Exception as ex:
            print("Eğim eklenemedi:", type(ex).__name__)
            hx["ort_egim"] = np.nan

    f = f"{_ck(alan, 'qgis')}/{alan}_{dist}_adaylar.geojson"
    if os.path.exists(f):
        ad = gpd.read_file(f).to_crs(utm)
        kes = gpd.overlay(ad[["geometry"]], hx[["hex_no", "geometry"]], how="intersection")
        hx["aday_ha"] = hx["hex_no"].map(kes.assign(a=kes.area).groupby("hex_no")["a"].sum() / 1e4).fillna(0).round(2)
    else:
        hx["aday_ha"] = 0.0

    if "nufus" in hx and hx["nufus"].notna().any():
        n = hx["nufus"].replace(0, np.nan)
        hx["yesil_m2_kisi"] = (hx["yesil_ha"] * 1e4 / n).round(1)
        hx["okul_1000"] = (hx["okul"] * 1000 / n).round(2)
        hx["saglik_1000"] = (hx["saglik"] * 1000 / n).round(2)

    hx["alan_ha"] = (hx.area / 1e4).round(2)
    hx = hx.to_crs(4326)
    hx.to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_hex{boyut}.geojson", driver="GeoJSON")
    hx.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_hex{boyut}.csv",
                                       index=False, encoding="utf-8-sig")
    print(f"{len(hx)} altıgen (kenar {boyut} m) | kaydedildi: qgis/…_hex{boyut}.geojson, tablo/…_hex{boyut}.csv")
    return hx


def hex_harita(hx, sutun="nufus", renk="YlOrRd", yer=None):
    """Hekzagon göstergesinin etkileşimli haritası (ör. nufus, yesil_m2_kisi, ort_egim, aday_ha)."""
    if yer is None:
        c = hx.union_all().centroid if hasattr(hx, "union_all") else hx.unary_union.centroid
        yer = (c.y, c.x)
    m = folium.Map(location=konum(yer), zoom_start=13, tiles=None)
    for ad, url in ALTLIKLAR.items():
        folium.TileLayer(url, attr=f"Esri | {ATIF} | {NUFUS_ATIF}", name=ad, show=(ad == "Açık gri")).add_to(m)
    g = hx[hx[sutun].notna()] if sutun in hx.columns else hx.iloc[0:0]
    if not len(g) or g[sutun].nunique() < 2:
        print(f"'{sutun}' sütununda gösterilecek değişken değer yok.")
        hx.explore(m=m, color="#999999", style_kwds={"weight": 0.3, "fillOpacity": 0.2}, name="hücreler")
    else:
        g.explore(m=m, column=sutun, cmap=renk, style_kwds={"weight": 0.3, "fillOpacity": 0.7}, name=sutun)
    folium.LayerControl().add_to(m)
    return m


# ================================================================ OTOMATİK RAPOR
import io as _io
import base64 as _b64
import html as _html
import contextlib as _ctx
import datetime as _dt


def _yakala(fonk, *a, **k):
    tampon = _io.StringIO()
    try:
        with _ctx.redirect_stdout(tampon):
            sonuc = fonk(*a, **k)
        return sonuc, tampon.getvalue(), None
    except Exception as ex:
        return None, tampon.getvalue(), f"{type(ex).__name__}: {ex}"


def _tablo_html(df, n=None):
    if df is None or not len(df):
        return "<p class='bos'>Kayıt yok.</p>"
    d = df.drop(columns="geometry", errors="ignore")
    if n:
        d = d.head(n)
    return d.to_html(index=False, border=0, classes="t", na_rep="–", float_format=lambda v: f"{v:,.2f}")


def _metin_html(t):
    satirlar = [s for s in (t or "").splitlines() if s.strip()]
    if not satirlar:
        return ""
    return "<div class='not'>" + "<br>".join(_html.escape(s) for s in satirlar) + "</div>"


def _gorsel_html(yol, gen=900):
    from PIL import Image
    try:
        im = Image.open(yol).convert("RGB")
    except Exception:
        return ""
    im.thumbnail((gen, gen * 2))
    b = _io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return f"<img src='data:image/jpeg;base64,{_b64.b64encode(b.getvalue()).decode()}'>"


def rapor(alan, yer, dist, esik=15, su_m=250, yapi_m=100, hex_boyut=250, baslik=None,
          SDS=None, Mw=7.5, vs30_olcum=False):
    """Tüm analizleri tek, bağımsız HTML raporda toplar → cikti/<alan>/rapor/.

    Bölümler: alan özeti, veri uyarıları, topografya, bölgesel jeolojik bağlam,
    geoteknik inceleme adayları, zemin sınıfı, sondaj, sıvılaşma (SDS verilirse), şişme, çökme,
    hekzagon göstergeleri, posterler, atıflar ve sınırlar.
    vs30_olcum=True: Vs30 tahmini yayımlanmış ölçümlerle kıyaslanır (mahalle adları çevrimiçi aranır).
    """
    lat, lon = konum(yer)
    km2 = (2 * dist / 1000) ** 2
    baslik = baslik or f"{alan.capitalize()} — kent analizi"
    b = []

    oz, t, h = _yakala(ozet, alan, yer, dist)
    b.append(("1. Alan özeti", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(oz)))

    tp, t, h = _yakala(topografya, alan, yer, dist, harita_goster=False)
    b.append(("2. Topografya", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(tp)))

    bg, t, h = _yakala(baglam, alan, yer, dist)
    b.append(("3. Bölgesel jeolojik bağlam", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(bg)))

    def _aday_sessiz():
        import IPython.display as _d
        eski = _d.display
        _d.display = lambda *a, **k: None
        try:
            return adaylar(alan, yer, dist, esik=esik, su_m=su_m, yapi_m=yapi_m)
        finally:
            _d.display = eski
    try:
        import IPython.display  # noqa
        fonk = _aday_sessiz
    except Exception:
        fonk = lambda: adaylar(alan, yer, dist, esik=esik, su_m=su_m, yapi_m=yapi_m)
    ad, t, h = _yakala(fonk)
    b.append(("4. Geoteknik inceleme adayları",
              f"<p>Ölçüt: eğim &gt; {esik}°, su yapısına ≤ {su_m} m, yapılaşmaya ≤ {yapi_m} m.</p>"
              + _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(ad)))

    zv, t, h = _yakala(vs30, alan, yer, dist)
    b.append(("4b. Zemin sınıfı ön tahmini (Vs30, TBDY 2018)",
              _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(zv[1] if zv else None)))

    if vs30_olcum:
        vk, t, h = _yakala(vs30_kiyas, alan, yer, dist)
        cols = ["ad", "olculen_vs30", "olculen_sinif", "tahmin_vs30", "tahmin_sinif", "oran", "uyum", "kaynak", "guven"]
        b.append(("4b-2. Vs30 tahmininin ölçümle kıyası", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "")
                  + _tablo_html(vk[[c for c in cols if c in vk.columns]] if vk is not None else None)))

    if os.path.exists(f"{VERI}/{alan}/{alan}_sondaj.csv"):
        sk, t, h = _yakala(lambda: sondaj(alan, yer, dist, grafik=False))
        icerik = _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "") + _tablo_html(sk)
        try:
            _yakala(lambda: _spt_grafik(alan, sk.attrs["deneyler"], sk, onizleme=False))
            pr = f"{CIKTI}/{alan}/tablo/{alan}_spt_profil.png"
            if os.path.exists(pr):
                icerik += _gorsel_html(pr, 1200)
        except Exception:
            pass
        b.append(("4c. Sondaj verisi (SPT, TBDY 2018)", icerik))
        if SDS is not None:
            sv, t, h = _yakala(lambda: sivilasma(alan, SDS=SDS, Mw=Mw, grafik=False))
            icerik = _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "")
            if sv is not None:
                dn, ko = sv
                icerik += "<h3>Kuyular</h3>" + _tablo_html(ko.drop(columns=["enlem", "boylam"], errors="ignore"))
                cols = ["kuyu", "derinlik_m", "zemin", "N", "N1_60", "IDI", "N1_60f", "CRR75", "tau_R", "tau_deprem",
                        "FS", "sonuc", "degerlendirme"]
                icerik += "<h3>Deneyler</h3>" + _tablo_html(dn[[c for c in cols if c in dn.columns]])
                try:
                    _sivi_grafik(alan, dn, ko, onizleme=False)
                    icerik += _gorsel_html(f"{CIKTI}/{alan}/tablo/{alan}_sivilasma_profil.png", 1200)
                except Exception:
                    pass
            b.append((f"4c-2. Sıvılaşma (TBDY 2018 Ek 16B; SDS={SDS}, Mw={Mw})", icerik))

    if os.path.exists(f"{VERI}/{alan}/{alan}_lab.csv"):
        ss, t, h = _yakala(sisme, f"{VERI}/{alan}/{alan}_lab.csv")
        cols = ["kuyu", "derinlik_m", "w", "LL", "PI", "ampirik_aralik", "sinif_dagilimi", "uzlasi",
                "olculen_sisme_yuzde", "karar"]
        b.append(("4d. Şişme potansiyeli", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "")
                  + _tablo_html(ss[[c for c in cols if ss is not None and c in ss.columns]] if ss is not None else None)))

    if os.path.exists(f"{VERI}/{alan}/{alan}_obruk.csv"):
        ob, t, h = _yakala(obruk, alan, yer, dist)
        b.append(("4e. Çökme (obruk) inceleme önceliği", _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "")
                  + _tablo_html(ob)))

    hx, t, h = _yakala(hekzagon, alan, yer, dist, boyut=hex_boyut)
    icerik = _metin_html(t) + (f"<p class='hata'>{h}</p>" if h else "")
    if hx is not None and len(hx) and "nufus" in hx and hx["nufus"].notna().any():
        kalabalik = hx.sort_values("nufus", ascending=False)
        esik_n = kalabalik["nufus"].quantile(0.75)
        eksik = hx[(hx["nufus"] >= esik_n) & (hx["saglik"] == 0)]
        eksik_y = hx[(hx["nufus"] >= esik_n) & (hx["yesil_ha"] == 0)]
        icerik += (f"<p>En kalabalık %25'lik dilimdeki ({esik_n:,.0f}+ kişi) {int((hx['nufus'] >= esik_n).sum())} hücrenin "
                   f"<b>{len(eksik)}</b> tanesinde haritalanmış sağlık birimi, <b>{len(eksik_y)}</b> tanesinde "
                   f"haritalanmış yeşil alan yok (OSM doluluğuna bağlıdır).</p>")
        cols = [c for c in ["hex_no", "nufus", "okul", "saglik", "yesil_ha", "yesil_m2_kisi", "yol_km",
                            "ort_egim", "aday_ha"] if c in hx.columns]
        icerik += "<h3>En kalabalık 10 hücre</h3>" + _tablo_html(kalabalik[cols], 10)
    else:
        icerik += _tablo_html(hx, 10)
    b.append((f"5. Hekzagon göstergeleri (kenar {hex_boyut} m)", icerik))

    pk = f"{CIKTI}/{alan}/poster"
    gorseller = sorted(f for f in os.listdir(pk) if f.endswith(".png")) if os.path.isdir(pk) else []
    if gorseller:
        figurler = []
        for f in gorseller[:8]:
            g = _gorsel_html(f"{pk}/{f}")
            if g:
                figurler.append(f"<figure>{g}<figcaption>{_html.escape(f)}</figcaption></figure>")
        if figurler:
            b.append(("6. Görseller", "<div class='galeri'>" + "".join(figurler) + "</div>"))

    atiflar = [ATIF, DEM_ATIF, JEO_ATIF, NASA_ATIF, NUFUS_ATIF, VS30_ATIF, "Şişme yöntemleri: " + SISME_KAYNAK, "Sıvılaşma: " + SIVI_KAYNAK, "Çökme: " + OBRUK_KAYNAK, "Uydu altlığı (yalnız analizde): Esri"]
    siniri = [
        "OSM verisi gönüllü katkıyla oluşur; eksik katmanlar uyarılarda belirtilmiştir.",
        DEM_NOT,
        "Jeolojik bağlam ve heyelan duyarlılığı bölge ölçeğidir (1/1M–1/5M, 1 km); ayrıntı için MTA 1/25.000 verisi gerekir.",
        "Geoteknik inceleme adayları ön tespittir; neden ve stabilite sahada, gerekirse sondaj ve analizle belirlenir.",
        VS30_NOT,
        SONDAJ_NOT,
        SIVI_NOT,
        SISME_NOT,
        OBRUK_NOT,
        "Nüfus modellenmiş bir dağılımdır (Meta/CIESIN HRSL veya WorldPop); resmî kayıt (TÜİK ADNKS) yerine geçmez.",
    ]
    b.append(("Atıflar ve sınırlar", "<h3>Veri kaynakları</h3><ul>" + "".join(f"<li>{_html.escape(a)}</li>" for a in atiflar)
              + "</ul><h3>Sınırlar</h3><ul>" + "".join(f"<li>{_html.escape(s)}</li>" for s in siniri) + "</ul>"))

    css = """
    body{font-family:'Inter','Segoe UI',Helvetica,Arial,sans-serif;color:#1a1a1a;max-width:980px;margin:48px auto;padding:0 28px;line-height:1.55}
    header{border-bottom:3px solid #1a1a1a;padding-bottom:18px;margin-bottom:28px}
    h1{font-size:34px;margin:0 0 6px;letter-spacing:-.5px} .meta{color:#666;font-size:14px}
    h2{font-size:21px;margin:42px 0 12px;padding-top:12px;border-top:1px solid #ddd} h3{font-size:15px;margin:22px 0 8px}
    table.t{border-collapse:collapse;width:100%;font-size:13px;margin:10px 0} .t th{text-align:left;border-bottom:2px solid #1a1a1a;padding:6px 8px}
    .t td{border-bottom:1px solid #e5e5e5;padding:5px 8px} .t tr:hover td{background:#faf7f2}
    .not{background:#f6f4ef;border-left:3px solid #d7263d;padding:10px 14px;font-size:13px;margin:10px 0;white-space:normal}
    .hata{color:#b00} .bos{color:#888} .galeri{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:18px}
    figure{margin:0} figure img{width:100%;border:1px solid #ddd} figcaption{font-size:11px;color:#777;margin-top:4px}
    footer{margin-top:56px;font-size:12px;color:#888;border-top:1px solid #ddd;padding-top:12px}
    """
    govde = "".join(f"<section><h2>{_html.escape(ad)}</h2>{ic}</section>" for ad, ic in b)
    tarih = _dt.date.today().strftime("%d.%m.%Y")
    html_metin = (f"<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'><title>{_html.escape(baslik)}</title>"
                  f"<style>{css}</style></head><body><header><h1>{_html.escape(baslik)}</h1>"
                  f"<div class='meta'>Merkez {lat:.5f}, {lon:.5f} · çalışma alanı {km2:.1f} km² (kenar {2*dist/1000:.1f} km) · "
                  f"{tarih} · kentanalizi {SURUM}</div></header>{govde}"
                  f"<footer>kentanalizi — github.com/kedmuhendislik/kentanalizi</footer></body></html>")
    yol = f"{_ck(alan, 'rapor')}/{alan}_{dist}_rapor.html"
    with open(yol, "w", encoding="utf-8") as fh:
        fh.write(html_metin)
    print("Rapor:", yol)
    try:
        from IPython.display import HTML, display
        display(HTML(html_metin))
    except Exception:
        pass
    return yol



# ================================================================ 3D KÜTLE POSTERİ
# Binalar eğik izometrik prizmalar olarak 2D vektöre çizilir (3D program gerekmez).
# Yükseklik: OSM height > building:levels × kat yüksekliği > taban alanına göre tahmin.
from matplotlib.collections import PolyCollection


def _bina_yukseklik(g, kat_m=3.0):
    def sayi(v):
        try:
            return float(str(v).split(";")[0].replace("m", "").strip())
        except Exception:
            return np.nan
    h = g["height"].map(sayi) if "height" in g.columns else pd.Series(np.nan, index=g.index)
    k = g["building:levels"].map(sayi) * kat_m if "building:levels" in g.columns else pd.Series(np.nan, index=g.index)
    a = g.area
    tahmin = np.select([a < 80, a < 250, a < 700, a < 2000], [kat_m * 1, kat_m * 3, kat_m * 5, kat_m * 6], kat_m * 4)
    y = h.fillna(k).fillna(pd.Series(tahmin, index=g.index))
    kaynak = np.where(h.notna(), "osm_yukseklik", np.where(k.notna(), "osm_kat", "tahmin"))
    return y.clip(lower=2.5), kaynak


def kutle(alan, yer, dist, format="dikey", aci=30, egim=0.55, abart=1.6, kat_m=3.0,
          vurgu=None, vurgu_renk="#1f5f8b", zemin="#e9e8e4", onizleme=True):
    """3D bina kütlesi posteri (Paris/Soho tarzı beyaz kütleler).

    aci   : görüş açısı (derece, kuzeye göre döndürme)
    egim  : zemin basıklığı (1 = tepeden, küçüldükçe daha eğik)
    abart : yükseklik abartması (görsel)
    vurgu : renkle öne çıkarılacak bina adları listesi (OSM 'name' içinde arama)
    Not: Batman'da OSM'de kat bilgisi çoğu binada yoktur; yükseklikler taban alanından tahmin edilir.
    """
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    merkez = konum(yer)
    utm = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326).estimate_utm_crs()
    cx, cy = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326).to_crs(utm).iloc[0].coords[0]
    kare = box(cx - dist, cy - dist, cx + dist, cy + dist)

    b = getir(alan, yer, dist, "bina")
    b = b[b.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(utm).clip(kare)
    b = b.explode(index_parts=False)
    b = b[b.geom_type == "Polygon"]
    if not len(b):
        raise RuntimeError("Bina verisi yok")
    yuk, kaynak = _bina_yukseklik(b, kat_m)
    b = b.assign(yuk=yuk.values * abart, kaynak=kaynak)
    print(f"{len(b)} bina | yükseklik kaynağı: " + ", ".join(f"{k} %{v*100:.0f}" for k, v in
                                                          b["kaynak"].value_counts(normalize=True).items()))

    t = math.radians(aci)
    ct, st = math.cos(t), math.sin(t)
    zk = math.sqrt(max(1 - egim ** 2, 0.05))

    def ekran(x, y, z=0.0):
        xr = (x - cx) * ct - (y - cy) * st
        yr = (x - cx) * st + (y - cy) * ct
        return xr, yr * egim + z * zk, yr

    # sıralama: uzaktan yakına (yr büyükten küçüğe)
    b["derinlik"] = [ekran(*g.centroid.coords[0])[2] for g in b.geometry]
    b = b.sort_values("derinlik", ascending=False)

    ad_vurgu = [v.lower() for v in (vurgu or [])]
    yuzler, renkler = [], []
    for g, hh, ad in zip(b.geometry, b["yuk"], b.get("name", pd.Series([None] * len(b), index=b.index))):
        dis = list(g.exterior.coords)
        if g.exterior.is_ccw is False:
            dis = dis[::-1]
        vur = isinstance(ad, str) and any(v in ad.lower() for v in ad_vurgu)
        duvarlar = []
        for (x1, y1), (x2, y2) in zip(dis[:-1], dis[1:]):
            nx_, ny_ = (y2 - y1), -(x2 - x1)                     # dış normal
            nyr = nx_ * st + ny_ * ct
            if nyr >= 0:
                continue                                         # izleyiciye dönük değil
            nxr = nx_ * ct - ny_ * st
            p1, p2 = ekran(x1, y1), ekran(x2, y2)
            q2, q1 = ekran(x2, y2, hh), ekran(x1, y1, hh)
            isik = 0.5 + 0.5 * (-nxr / (math.hypot(nxr, nyr) or 1))
            duvarlar.append(([p1[:2], p2[:2], q2[:2], q1[:2]], isik))
        for poly, isik in duvarlar:
            yuzler.append(poly)
            renkler.append(_karis(vurgu_renk if vur else "#bdbcb7", "#ffffff" if not vur else "#9cc3dc", 0.15 + 0.55 * isik))
        yuzler.append([ekran(x, y, hh)[:2] for x, y in dis])
        renkler.append(_karis(vurgu_renk, "#ffffff", 0.35) if vur else "#fbfbfa")

    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor(zemin)
    ax.axis("off")

    y = getir(alan, yer, dist, "yol")
    if len(y):
        y = y[y["sinif"].isin(["arter", "cadde", "sokak"])].to_crs(utm).clip(kare)
        segs, lws = [], []
        gen = {"arter": 2.2, "cadde": 1.4, "sokak": 0.7}
        for geom, sinif in zip(y.geometry, y["sinif"]):
            for part in getattr(geom, "geoms", [geom]):
                segs.append([ekran(x, yy)[:2] for x, yy in part.coords])
                lws.append(gen[sinif] * olcek)
        lc = LineCollection(segs, colors="#9a9994", linewidths=lws, zorder=1, capstyle="round")
        lc.set_gid("zemin_yol")
        ax.add_collection(lc)

    pc = PolyCollection(yuzler, facecolors=renkler, edgecolors="#7d7c77", linewidths=0.12 * olcek, zorder=2)
    pc.set_gid("binalar")
    ax.add_collection(pc)

    kose = [ekran(x, yy) for x, yy in [(cx - dist, cy - dist), (cx + dist, cy - dist), (cx + dist, cy + dist), (cx - dist, cy + dist)]]
    xs, ys = [k[0] for k in kose], [k[1] for k in kose]
    gx, gy = (max(xs) - min(xs)), (max(ys) - min(ys)) + b["yuk"].max() * zk
    oran = win / hin
    if gx / gy > oran:      # formatı doldurmak için kırp
        gx = gy * oran
    else:
        gy = gx / oran
    mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    ax.set_xlim(mx - gx * 0.45, mx + gx * 0.45)
    ax.set_ylim(my - gy * 0.45, my + gy * 0.45)
    ax.set_aspect("equal")
    tt = fig.text(0.985, 0.008, ATIF + " | yükseklikler kısmen tahmindir", ha="right", va="bottom",
                  fontsize=3.0 * olcek, color="#77746d")
    tt.set_gid("atif")

    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_kutle_{format}"
    for uz in ("svg", "pdf"):
        fig.savefig(f"{ad}.{uz}", facecolor=zemin)
    fig.savefig(f"{ad}.png", dpi=300, facecolor=zemin)
    print("Kütle posteri:", ad + ".svg | .pdf | .png")
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(f"{ad}.png", width=300))
        except Exception:
            pass
    return ad



# ================================================================ VS30 VE TBDY 2018 ZEMİN SINIFI ÖN TAHMİNİ
# Wald ve Allen (2007) topoğrafik eğim yöntemi, aktif tektonik bölge eşikleri (USGS Global Vs30).
# Yöntem 30 yay-saniyelik (~1 km) eğimle kalibre edilmiştir; 30 m DEM bu ölçeğe yumuşatılarak kullanılır.
# TBDY 2018 Tablo 16.1: ZA > 1500, ZB 760–1500, ZC 360–760, ZD 180–360, ZE < 180 m/s (ZF sahaya özel).
VS30_EGIM = [0.000032, 0.0022, 0.0063, 0.018, 0.05, 0.1, 0.138]      # m/m
VS30_DEGER = [180, 240, 300, 360, 490, 620, 760]                     # m/s
TBDY_SINIF = [(1500, 1e9, "ZA"), (760, 1500, "ZB"), (360, 760, "ZC"), (180, 360, "ZD"), (0, 180, "ZE")]
TBDY_RENK = {"ZA": "#2b5c8a", "ZB": "#4f8fbf", "ZC": "#9cc4a2", "ZD": "#f0c66e", "ZE": "#d9603b"}
VS30_ATIF = "Vs30: Wald ve Allen (2007) topoğrafik eğim yöntemi (USGS)"
VS30_NOT = ("Vs30 topoğrafik eğimden türetilmiş birinci derece bir tahmindir; TBDY 2018 kapsamında zemin sınıfı "
            "yerinde ölçüm (sondaj, SPT, sismik yöntemler) ile belirlenir. Kentte yüzey modeli ve dolgular sapma yaratır; "
            "düz alüvyon ovalarında yöntem Vs30'u olduğundan düşük gösterebilir.")


def _vs30_egimden(egim_mm):
    """Eğim (m/m) → Vs30 (m/s); eşikler arasında log-eğim doğrusal ara değer."""
    e = np.clip(egim_mm, 1e-6, None)
    v = np.interp(np.log10(e), np.log10(VS30_EGIM), VS30_DEGER, left=np.nan, right=np.nan)
    v = np.where(e < VS30_EGIM[0], 170.0, v)
    v = np.where(e > VS30_EGIM[-1], 800.0, v)       # >760: kaya; yöntem üst sınırı belirlemez
    return v


def _tbdy(v):
    for a, b, ad in TBDY_SINIF:
        if a <= v < b:
            return ad
    return "?"


def _vs30_raster(alan, yer, dist, olcek_m=900):
    """Çalışma karesinde Vs30 tahmin ızgarası → (v, transform, crs, çözünürlük)."""
    from scipy.ndimage import uniform_filter
    import rasterio
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    _, _, crs = dem(alan, yer, dist)
    zd = np.nan_to_num(z, nan=float(np.nanmean(z)))
    n = max(int(round(olcek_m / res)), 1)
    zs = uniform_filter(zd, size=n, mode="nearest")
    gy, gx = np.gradient(zs, res, res)
    v = _vs30_egimden(np.hypot(gx, gy))
    return v, rasterio.transform.from_origin(x0, y0, res, res), crs, res


def vs30(alan, yer, dist, olcek_m=900, yeniden=False):
    """Vs30 ve TBDY 2018 ön zemin sınıfı. → (sınıf poligonları GeoDataFrame, özet tablo).

    olcek_m: eğimin hesaplandığı yumuşatma ölçeği (yöntemin kalibrasyonu ~900 m).
    Çıktılar: tablo/…_vs30.csv, qgis/…_zemin_sinifi.geojson
    """
    fz = f"{_ck(alan, 'qgis')}/{alan}_{dist}_zemin_sinifi.geojson"
    ft = f"{_ck(alan, 'tablo')}/{alan}_{dist}_vs30.csv"
    if not yeniden and os.path.exists(fz) and os.path.exists(ft):
        g, tablo = gpd.read_file(fz), pd.read_csv(ft)
        print(f"Vs30 önbellekten okundu ({len(tablo)} sınıf) — yeniden hesap için yeniden=True")
        print("⚠", VS30_NOT)
        return g, tablo
    import rasterio
    from rasterio import features
    v, tr, crs, res = _vs30_raster(alan, yer, dist, olcek_m)
    sinif = np.full(v.shape, 0, dtype="uint8")
    kodlar = {ad: i + 1 for i, (_, _, ad) in enumerate(TBDY_SINIF)}
    for a, b, ad in TBDY_SINIF:
        sinif[(v >= a) & (v < b)] = kodlar[ad]
    ters = {i: ad for ad, i in kodlar.items()}
    poli = [{"geometry": __import__("shapely").geometry.shape(g), "sinif": ters[int(d)]}
            for g, d in features.shapes(sinif, mask=sinif > 0, transform=tr)]
    g = gpd.GeoDataFrame(poli, geometry="geometry", crs=crs).dissolve("sinif").reset_index()
    toplam = (sinif > 0).sum()
    satirlar = []
    for _, _, ad in TBDY_SINIF:
        m = sinif == kodlar[ad]
        if m.any():
            satirlar.append({"tbdy_sinifi": ad, "oran_%": round(100 * m.sum() / toplam, 1),
                             "alan_ha": round(m.sum() * res * res / 1e4, 1),
                             "vs30_ort": round(float(np.nanmean(v[m])), 0)})
    tablo = pd.DataFrame(satirlar)
    g["vs30_ort"] = g["sinif"].map(dict(zip(tablo["tbdy_sinifi"], tablo["vs30_ort"])))
    g = g.to_crs(4326)
    g.to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_zemin_sinifi.geojson", driver="GeoJSON")
    tablo.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_vs30.csv", index=False, encoding="utf-8-sig")
    print(f"Vs30 (alan ortalaması) ≈ {np.nanmean(v):.0f} m/s | eğim ölçeği {olcek_m} m | aktif tektonik eşikler")
    print("⚠", VS30_NOT)
    print("Atıf:", VS30_ATIF)
    return g, tablo


def zemin_harita(alan, yer, dist, zemin=None):
    """TBDY ön zemin sınıfı haritası (vs30() sonucu ya da yeniden hesap)."""
    if zemin is None:
        zemin, _ = vs30(alan, yer, dist)
    m = folium.Map(location=konum(yer), zoom_start=13, tiles=None)
    for ad, url in ALTLIKLAR.items():
        folium.TileLayer(url, attr=f"Esri | {ATIF} | {DEM_ATIF}", name=ad, show=(ad == "Açık gri")).add_to(m)
    for sinif, grp in zemin.groupby("sinif"):
        grp.explore(m=m, color=TBDY_RENK.get(sinif, "#888"), style_kwds={"fillOpacity": 0.55, "weight": 0.5},
                    name=f"{sinif} (Vs30≈{grp['vs30_ort'].iloc[0]:.0f} m/s)" if pd.notna(grp['vs30_ort'].iloc[0]) else sinif)
    folium.LayerControl().add_to(m)
    return m


# ---------------------------------------------------------------- Vs30 tahmininin ölçümle kıyası
# Batman'da yayımlanmış MASW ölçümleri (mahalle düzeyi; ölçüm noktası koordinatları kaynakta yok).
#   Can (2021) YL tezi, Batman Üniv.: Gültepe, Tilmerç, Fatih
#   Şekho (2023) YL tezi, Dicle Üniv., Tablo 3.3: firma raporlarından derlenmiş, profiller 10–14 m derinliğe
#   kadar; Vs30 bu derinlikten uzatılmıştır, tabloda bazı tutarsızlıklar var → düşük güven.
VS30_OLCUM_BATMAN = [
    ("Gültepe", [300], "Can (2021)", "orta"),
    ("Tilmerç", [329.9], "Can (2021)", "orta"),
    ("Fatih", [359.9], "Can (2021)", "orta"),
    ("Çalıtepe", [451, 396], "Şekho (2023)", "düşük"),
    ("Gap", [333, 352, 285], "Şekho (2023)", "düşük"),
    ("Bayındır", [572, 334, 398, 509, 552, 516, 401, 484, 529, 329, 357], "Şekho (2023)", "düşük"),
    ("Bağlar", [276, 329], "Şekho (2023)", "düşük"),
    ("Hilal", [295, 284], "Şekho (2023)", "düşük"),
    ("Bahçelievler", [256, 257], "Şekho (2023)", "düşük"),
    ("Ziya Gökalp", [349, 338], "Şekho (2023)", "düşük"),
    ("Kültür", [251, 252, 264, 258], "Şekho (2023)", "düşük"),
    ("Pınarbaşı", [291, 350, 322], "Şekho (2023)", "düşük"),
    ("Kardelen", [765, 658], "Şekho (2023)", "düşük"),
    ("Yenişehir", [496, 334, 503, 650, 728, 613], "Şekho (2023)", "düşük"),
]
VS30_KIYAS_NOT = ("Kıyas mahalle düzeyindedir: ölçülen değer mahalledeki profillerin ortancası, tahmin mahalle "
                  "sınırı içindeki Vs30 ızgarasının ortancasıdır. Ölçüm noktaları bilinmediği için mahalle içi "
                  "değişim kıyası zayıflatır.")


def _mahalle_alani(ad, sehir):
    """Mahalle sınırı (OSM/Nominatim); bulunamazsa nokta + 400 m tampon → (geometri 4326, tür)."""
    for sorgu in (f"{ad} Mahallesi, {sehir}, Türkiye", f"{ad}, {sehir}, Türkiye"):
        try:
            g = ox.geocode_to_gdf(sorgu)
            geo = g.geometry.iloc[0]
            if geo.geom_type in ("Polygon", "MultiPolygon"):
                return geo, "sınır"
            p = gpd.GeoSeries([geo], crs=4326).to_crs(3857).buffer(400).to_crs(4326).iloc[0]
            return p, "nokta+400 m"
        except Exception:
            continue
    return None, "bulunamadı"


def vs30_kiyas(alan, yer, dist, olcum=None, sehir="Batman", olcek_m=900):
    """Vs30 topoğrafik tahminini yayımlanmış MASW ölçümleriyle kıyaslar (yöntemin bu kentteki sınırı).

    olcum: None → VS30_OLCUM_BATMAN; ya da DataFrame/CSV: ad, vs30 [, enlem, boylam, kaynak]
           (enlem/boylam varsa nokta çevresi 150 m, yoksa mahalle sınırı kullanılır)
    → GeoDataFrame: ölçülen ve tahmin Vs30, TBDY sınıfları, oran, uyum
    """
    from rasterio.features import geometry_mask
    if olcum is None:
        satir = [{"ad": a, "vs30": float(np.median(v)), "profil": len(v), "aralik": f"{min(v):.0f}–{max(v):.0f}",
                  "kaynak": k, "guven": gv} for a, v, k, gv in VS30_OLCUM_BATMAN]
        o = pd.DataFrame(satir)
    else:
        o = olcum.copy() if isinstance(olcum, pd.DataFrame) else _tablo_oku(olcum, ["vs30", "enlem", "boylam"])
        for c, v in (("profil", 1), ("aralik", ""), ("kaynak", "kullanıcı"), ("guven", "")):
            if c not in o.columns:
                o[c] = v
    with _ctx.redirect_stdout(_io.StringIO()):
        v, tr, crs, res = _vs30_raster(alan, yer, dist, olcek_m)
    lat, lon = konum(yer)
    kare = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(crs).buffer(dist, cap_style=3).iloc[0]
    sonuc = []
    for _, r in o.iterrows():
        if "enlem" in o.columns and pd.notna(r.get("enlem")) and pd.notna(r.get("boylam")):
            geo = gpd.GeoSeries(gpd.points_from_xy([r["boylam"]], [r["enlem"]]), crs=4326).to_crs(3857).buffer(150).to_crs(4326).iloc[0]
            tur = "nokta+150 m"
        else:
            geo, tur = _mahalle_alani(r["ad"], sehir)
        kayit = {"ad": r["ad"], "olculen_vs30": round(float(r["vs30"]), 0), "olculen_sinif": _tbdy(float(r["vs30"])),
                 "profil": r["profil"], "aralik": r["aralik"], "kaynak": r["kaynak"], "guven": r["guven"],
                 "konum": tur, "tahmin_vs30": np.nan, "tahmin_sinif": "?", "geometry": geo}
        if geo is not None:
            gp = gpd.GeoSeries([geo], crs=4326).to_crs(crs).intersection(kare).iloc[0]
            if not gp.is_empty:
                mask = ~geometry_mask([gp], out_shape=v.shape, transform=tr)
                if not mask.any():
                    c = gp.centroid
                    col, row = int((c.x - tr.c) / res), int((tr.f - c.y) / res)
                    if 0 <= row < v.shape[0] and 0 <= col < v.shape[1]:
                        mask[row, col] = True
                if mask.any():
                    t = float(np.nanmedian(v[mask]))
                    kayit["tahmin_vs30"], kayit["tahmin_sinif"] = round(t, 0), _tbdy(t)
            else:
                kayit["konum"] = tur + " (alan dışı)"
        sonuc.append(kayit)
    g = gpd.GeoDataFrame(sonuc, geometry="geometry", crs=4326)
    g["oran"] = (g["tahmin_vs30"] / g["olculen_vs30"]).round(2)
    g["uyum"] = np.where(g["tahmin_vs30"].isna(), "kıyas yok",
                         np.where(g["tahmin_sinif"] == g["olculen_sinif"], "aynı sınıf", "farklı sınıf"))
    k = g[g["tahmin_vs30"].notna()]
    print(f"Vs30 kıyası: {len(k)}/{len(g)} ölçüm alan içinde")
    if len(k):
        ayni = int((k["uyum"] == "aynı sınıf").sum())
        orta = float(k["oran"].median())
        dusuk = k[k["olculen_sinif"].isin(["ZC", "ZB", "ZA"]) & (k["tahmin_sinif"].isin(["ZD", "ZE"]))]
        print(f"Sınıf uyumu {ayni}/{len(k)} · tahmin/ölçüm ortanca oranı {orta:.2f}"
              + (" (tahmin düşük kalıyor)" if orta < 0.9 else " (tahmin yüksek)" if orta > 1.1 else ""))
        if len(dusuk):
            print("Ölçümde ZC olup tahminde ZD/ZE kalan:", ", ".join(dusuk["ad"]),
                  "— düz kent yüzeyinde eğim yöntemi sıkı/kaya zemini ayırt edemez.")
        yuksek = k[k["olculen_sinif"].isin(["ZD", "ZE"]) & (k["tahmin_sinif"].isin(["ZC", "ZB"]))]
        if len(yuksek):
            print("Ölçümde ZD/ZE olup tahminde ZC kalan:", ", ".join(yuksek["ad"]),
                  "— eğimli yüzeyde yumuşak zemin: tahmin güvensiz yanda.")
    bulunamayan = g.loc[g["konum"] == "bulunamadı", "ad"].tolist()
    if bulunamayan:
        print("Konumu bulunamayan:", ", ".join(bulunamayan), "— olcum tablosuna enlem/boylam ekleyin.")
    print("⚠", VS30_KIYAS_NOT)
    g.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_vs30_kiyas.csv", index=False, encoding="utf-8-sig")
    g[g.geometry.notna()].to_file(f"{_ck(alan, 'qgis')}/{alan}_vs30_kiyas.geojson", driver="GeoJSON")
    return g


def vs30_kiyas_harita(alan, yer, dist, kiyas=None):
    """Kıyas alanlarını ön zemin sınıfı haritası üstünde gösterir (kenar rengi: ölçülen sınıf)."""
    kiyas = kiyas if kiyas is not None else vs30_kiyas(alan, yer, dist)
    m = zemin_harita(alan, yer, dist)
    for _, r in kiyas[kiyas.geometry.notna()].iterrows():
        folium.GeoJson(r.geometry.__geo_interface__,
                       style_function=lambda _, s=r["olculen_sinif"], u=r["uyum"]: {
                           "color": TBDY_RENK.get(s, "#888"), "weight": 3, "fillOpacity": 0,
                           "dashArray": None if u == "aynı sınıf" else "6 4"},
                       tooltip=f"{r['ad']}: ölçülen {r['olculen_vs30']:.0f} ({r['olculen_sinif']}) · tahmin "
                               f"{r['tahmin_vs30']} ({r['tahmin_sinif']}) · {r['kaynak']}").add_to(m)
    return m



# ================================================================ SONDAJ VERİSİ
# Kullanıcının etüt raporlarından SPT verisi. TBDY 2018 Tablo 16.1: (N60)30 > 50 → ZC, 15–50 → ZD, < 15 → ZE.
# (N60)30 = Σh_i / Σ(h_i / N60,i)  (üst 30 m, harmonik ortalama). ZA/ZB kaya sınıfları SPT ile belirlenmez (Vs gerekir).
SONDAJ_SUTUN = ["kuyu", "enlem", "boylam", "derinlik_m", "N", "zemin", "yass_m", "CE", "CB", "CS", "CR"]
SONDAJ_EK = ["IDI", "PI", "kil_yuzde", "gamma", "Vs"]      # sıvılaşma için isteğe bağlı
SONDAJ_NOT = ("(N60)30 TBDY 2018 harmonik ortalamasıyla hesaplanır; 30 m'den sığ kuyularda son ölçüm 30 m'ye uzatılmış "
              "kabul edilir. Verilmeyen CE 0,75 (güvenli tokmak), diğer düzeltme katsayıları 1 alınır. Kaya sınıfları (ZA/ZB) ve ZF "
              "SPT ile belirlenemez; sınıflama raporun kendi değerlendirmesinin yerine geçmez.")


def sondaj_sablon(alan):
    """Doldurulacak sondaj şablonunu Drive'a yazar: veri/<alan>/<alan>_sondaj.csv (örnek satırlarla)."""
    yol = f"{VERI}/{alan}/{alan}_sondaj.csv"
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    if os.path.exists(yol):
        print("Şablon zaten var:", yol)
        return yol
    ornek = pd.DataFrame([
        ["SK-1", 37.88120, 41.13510, 1.5, 12, "CL", 6.0, 1.0, 1.0, 1.2, 0.75, 62, 18, 30, 18.5, None],
        ["SK-1", 37.88120, 41.13510, 3.0, 16, "CL", 6.0, 1.0, 1.0, 1.2, 0.85, 58, 16, 28, 18.5, None],
        ["SK-1", 37.88120, 41.13510, 7.5, 9, "SM", 6.0, 1.0, 1.0, 1.2, 0.95, 18, None, None, 19.0, 190],
    ], columns=SONDAJ_SUTUN + SONDAJ_EK)
    ornek.to_csv(yol, index=False, encoding="utf-8-sig")
    print("Şablon yazıldı:", yol)
    print("Her satır bir SPT deneyidir. N: arazideki ham darbe sayısı (son 30 cm). yass_m: kuyudaki yeraltı suyu derinliği.")
    print("CE/CB/CS/CR: raporda varsa düzeltme katsayıları; yoksa boş bırakın (CE 0,75, diğerleri 1 alınır). Örnek satırları silip kendi verinizi girin.")
    print("Sıvılaşma için (isteğe bağlı): IDI ince dane %, PI, kil_yuzde (<2 µm), gamma doğal birim hacim ağırlık kN/m³, "
          "Vs kayma dalgası hızı m/s (MASW/kuyu içi). Zemin sütununa USCS kodu (SM, SP, ML, CL…) yazın.")
    return yol


def _n6030(d):
    """Tek kuyunun derinlik–N60 tablosundan (N60)30 (TBDY harmonik ortalama, üst 30 m)."""
    d = d.sort_values("derinlik_m")
    z = d["derinlik_m"].to_numpy(float)
    n = np.clip(d["N60"].to_numpy(float), 1, None)
    sinirlar = np.concatenate([[0], (z[:-1] + z[1:]) / 2, [30.0]])     # her deney kendi orta noktasına kadar temsil
    sinirlar = np.clip(sinirlar, 0, 30)
    h = np.diff(sinirlar)
    gecerli = h > 0
    return float(h[gecerli].sum() / (h[gecerli] / n[gecerli]).sum()) if gecerli.any() else np.nan


def _tbdy_spt(n30):
    if np.isnan(n30):
        return "?"
    return "ZC" if n30 > 50 else ("ZD" if n30 >= 15 else "ZE")


def sondaj(alan, yer=None, dist=None, yol=None, grafik=True):
    """Sondaj tablosunu okur; kuyu başına (N60)30, TBDY sınıfı, YASS; Vs30 ön tahminiyle karşılaştırır.

    yol: CSV veya Excel (varsayılan veri/<alan>/<alan>_sondaj.csv). → kuyu GeoDataFrame
    """
    yol = yol or f"{VERI}/{alan}/{alan}_sondaj.csv"
    if not os.path.exists(yol):
        raise FileNotFoundError(f"Sondaj dosyası yok: {yol} — önce ka.sondaj_sablon('{alan}') ile şablon oluşturun.")
    t = _tablo_oku(yol, ["enlem", "boylam", "derinlik_m", "N", "yass_m", "CE", "CB", "CS", "CR"])
    eksik = [c for c in ["kuyu", "enlem", "boylam", "derinlik_m", "N"] if c not in t.columns]
    if eksik:
        raise ValueError(f"Eksik sütun: {eksik}. Beklenen: {SONDAJ_SUTUN}")
    for c in ["CE", "CB", "CS", "CR"]:
        t[c] = pd.to_numeric(t[c], errors="coerce") if c in t.columns else np.nan
    ce_yok = int(t["CE"].isna().sum())
    t["CE"] = t["CE"].fillna(0.75)                      # güvenli tokmak; sıvılaşma modülüyle aynı kabul
    for c in ["CB", "CS", "CR"]:
        t[c] = t[c].fillna(1.0)
    t["N"] = pd.to_numeric(t["N"], errors="coerce")
    t = t.dropna(subset=["N", "derinlik_m"])
    t["N60"] = (t["N"] * t["CE"] * t["CB"] * t["CS"] * t["CR"]).round(1)

    satirlar = []
    for kuyu, d in t.groupby("kuyu"):
        n30 = _n6030(d)
        satirlar.append({"kuyu": kuyu, "enlem": d["enlem"].iloc[0], "boylam": d["boylam"].iloc[0],
                         "deney": len(d), "son_derinlik_m": d["derinlik_m"].max(),
                         "yass_m": pd.to_numeric(d.get("yass_m", pd.Series([np.nan])), errors="coerce").min(),
                         "N60_min": d["N60"].min(), "N60_ort": round(d["N60"].mean(), 1),
                         "N60_30": round(n30, 1), "tbdy_spt": _tbdy_spt(n30),
                         "sinira_yakin": bool(any(abs(n30 - e) <= 0.1 * e for e in (15, 50))) if not np.isnan(n30) else False,
                         "zemin": ", ".join(sorted(set(map(str, d.get("zemin", pd.Series(["?"])).dropna()))))})
    k = gpd.GeoDataFrame(satirlar, geometry=gpd.points_from_xy([r["boylam"] for r in satirlar],
                                                               [r["enlem"] for r in satirlar]), crs=4326)
    if yer is not None and dist is not None:
        try:
            import io as _i, contextlib as _c
            with _c.redirect_stdout(_i.StringIO()):
                zs, _ = vs30(alan, yer, dist)
            j = gpd.sjoin(k, zs[["sinif", "vs30_ort", "geometry"]], predicate="within", how="left")
            k["tbdy_vs30_on"] = j.groupby(level=0)["sinif"].first().reindex(k.index).values
            k["uyum"] = np.where(k["tbdy_vs30_on"].isna(), "alan dışı",
                                 np.where(k["tbdy_vs30_on"] == k["tbdy_spt"], "uyumlu", "farklı"))
        except Exception as ex:
            print("Vs30 karşılaştırması yapılamadı:", type(ex).__name__)
    print(f"{len(k)} kuyu, {len(t)} SPT deneyi | {SONDAJ_NOT}")
    if ce_yok:
        print(f"⚠ {ce_yok} deneyde CE verilmedi: 0,75 alındı (güvenli tokmak, güvenli yanda). Raporunuzdaki enerji oranını girin.")
    if k["sinira_yakin"].any():
        print("⚠ Sınıf sınırına ±%10 yakın kuyular:", ", ".join(k.loc[k["sinira_yakin"], "kuyu"].astype(str)),
              "— sınıf Vs ölçümü (MASW, kuyu içi sismik) ile doğrulanmalı.")
    if "uyum" in k.columns:
        u = k["uyum"].value_counts().to_dict()
        print("Vs30 ön tahmini ile SPT sınıfı:", ", ".join(f"{a} {b}" for a, b in u.items()),
              "— farklılık, topoğrafik tahminin bu alandaki sınırını gösterir; SPT esas alınır.")
    k.attrs["deneyler"] = t
    k.to_file(f"{_ck(alan, 'qgis')}/{alan}_sondaj.geojson", driver="GeoJSON")
    k.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_sondaj_ozet.csv", index=False, encoding="utf-8-sig")
    if grafik:
        _spt_grafik(alan, t, k)
    return k


def _spt_grafik(alan, t, k, onizleme=True):
    """Kuyu başına derinlik–N60 profili (SVG/PNG): tasarım değil, mühendislik grafiği."""
    kuyular = list(k["kuyu"])
    n = len(kuyular)
    fig = Figure(figsize=(2.2 * n + 0.8, 5.2), facecolor="white")
    zmax = max(30, float(t["derinlik_m"].max()) + 1.5)
    for i, ku in enumerate(kuyular):
        ax = fig.add_axes([0.08 + i * (0.9 / n), 0.1, 0.9 / n - 0.03, 0.8])
        d = t[t["kuyu"] == ku].sort_values("derinlik_m")
        ax.plot(d["N60"], d["derinlik_m"], "-o", color="#1a1a1a", ms=3, lw=0.9)
        for esik, ad in ((15, "ZE|ZD"), (50, "ZD|ZC")):
            ax.axvline(esik, color="#d7263d", lw=0.6, ls="--")
            ax.text(esik, zmax * 0.99, ad, fontsize=6, color="#d7263d", ha="center", va="bottom")
        y = k.loc[k["kuyu"] == ku, "yass_m"].iloc[0]
        if pd.notna(y):
            ax.axhline(y, color="#3182ce", lw=0.8)
            ax.text(ax.get_xlim()[1] if ax.get_xlim()[1] > 0 else 1, y, " YASS", fontsize=6, color="#3182ce", va="bottom", ha="right")
        ax.axhspan(0, 30, color="#f3f1ec", zorder=-1)
        r = k[k["kuyu"] == ku].iloc[0]
        ax.set_title(f"{ku}\n(N60)30={r['N60_30']} → {r['tbdy_spt']}", fontsize=8)
        ax.set_ylim(zmax, 0)
        ax.set_xlim(0, max(60, float(d["N60"].max()) * 1.1))
        ax.set_xlabel("N60", fontsize=7)
        if i == 0:
            ax.set_ylabel("Derinlik (m)", fontsize=7)
        ax.tick_params(labelsize=6)
        ax.grid(True, lw=0.3, color="#ddd")
    ad = f"{_ck(alan, 'tablo')}/{alan}_spt_profil"
    fig.savefig(ad + ".svg")
    fig.savefig(ad + ".png", dpi=200)
    print("SPT profili:", ad + ".svg | .png")
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(ad + ".png", width=min(900, 200 * n + 100)))
        except Exception:
            pass


def sondaj_harita(alan, yer, dist, kuyular=None):
    """Kuyuları TBDY ön zemin sınıfı haritası üstünde gösterir."""
    kuyular = kuyular if kuyular is not None else sondaj(alan, yer, dist, grafik=False)
    m = zemin_harita(alan, yer, dist)
    renk = {"ZC": TBDY_RENK["ZC"], "ZD": TBDY_RENK["ZD"], "ZE": TBDY_RENK["ZE"]}
    for _, r in kuyular.iterrows():
        folium.CircleMarker((r.geometry.y, r.geometry.x), radius=7, color="#1a1a1a", weight=1.5,
                            fill=True, fill_color=renk.get(r["tbdy_spt"], "#888"), fill_opacity=1,
                            tooltip=f"{r['kuyu']}: (N60)30={r['N60_30']} → {r['tbdy_spt']} | YASS {r['yass_m']} m").add_to(m)
    return m



# ================================================================ SIVILAŞMA (ÖA-1.1)
# Yöntem: TBDY 2018 Madde 16.6 (eleme, güvenlik koşulu τR/τdeprem ≥ 1,10) ve Ek 16B (SPT, basitleştirilmiş yöntem).
# Vs yöntemi: Andrus ve Stokoe (2000), J. Geotech. Geoenviron. Eng. 126(11):1015–1025 — TBDY 16.6.8'in izin verdiği
# "genel kabul gören" yöntem; deprem yükü SPT ile aynı (amax = 0,4·SDS, rd TBDY 16B.6).
# Kuyu göstergesi: sıvılaşma potansiyeli indeksi LPI, Iwasaki ve diğ. (1982) — TBDY'de yok, haritalama göstergesidir.
# Andrus–Stokoe eğrisi pekişmemiş Holosen zeminler içindir; yaşlı/çimentolu zeminlerde direnci düşük gösterir.
# Kıyas vakası: E. Alpaslan (2025), YL tezi, Batman Üniv. — Batman kent merkezi alüvyonu, 4 sondaj (testler/kiyas_alpaslan2025.py).
SIVI_KAYNAK = "TBDY 2018 Madde 16.6 ve Ek 16B (SPT); Andrus ve Stokoe (2000) (Vs); LPI: Iwasaki ve diğ. (1982)"
SIVI_NOT = ("Sıvılaşma değerlendirmesi deney noktalarındaki tetiklenme kontrolüdür; her deney komşu deneylere kadar olan "
            "aralığı temsil eder. Sıvılaşma sonrası oturma, yanal yayılma ve taşıma gücü kaybı (TBDY 16.6.7, 16.6.9) "
            "hesaplanmaz. SDS AFAD TDTH'den, tasarım depremi büyüklüğü bölge sismisitesinden alınır. Sonuç etüt "
            "raporunun yerine geçmez.")
LPI_SINIF = [(0, 0, "çok düşük"), (0, 5, "düşük"), (5, 15, "yüksek"), (15, 1e9, "çok yüksek")]
_SIVI_OLASI = ("SW", "SP", "SM", "SC", "ML")          # TBDY 16.6.4: kum, çakıllı kum, siltli killi kum, plastik olmayan silt
_SIVI_DISI = ("CL", "CH", "MH", "OL", "OH", "PT")


def _cr_tbdy(z):
    """TBDY Tablo 16B.1 tij boyu katsayısı; tij boyu ≈ deney derinliği kabulüyle."""
    return 0.75 if z <= 4 else 0.85 if z <= 6 else 0.95 if z <= 10 else 1.0


def _rd_tbdy(z):
    """TBDY Denk. 16B.6 gerilme azaltma katsayısı."""
    if z <= 9.15:
        return 1.0 - 0.00765 * z
    if z <= 23:
        return 1.174 - 0.0267 * z
    if z <= 30:
        return 0.744 - 0.008 * z
    return 0.50


def _alfa_beta(idi):
    """TBDY Denk. 16B.3b ince dane düzeltmesi; IDI bilinmiyorsa temiz kum (α=0, β=1) — güvenli yanda."""
    if idi is None or np.isnan(idi) or idi <= 5:
        return 0.0, 1.0
    if idi < 35:
        return math.exp(1.76 - 190.0 / idi ** 2), 0.99 + idi ** 1.5 / 1000.0
    return 5.0, 1.2


def _crr_spt(n):
    """TBDY Denk. 16B.4b; N1,60f ≥ 30 sıkı zemin, eğri tanımsız → NaN (sıvılaşmaz)."""
    if np.isnan(n) or n >= 30:
        return np.nan
    return 1.0 / (34.0 - n) + n / 135.0 + 50.0 / (10.0 * n + 45.0) ** 2 - 1.0 / 200.0


def _cm(mw):
    """TBDY Denk. 16B.4c deprem büyüklüğü düzeltmesi (Mw = 7,5 → ≈1,0)."""
    return 10 ** 2.24 / mw ** 2.56


def _vs1_yildiz(idi):
    """Andrus ve Stokoe (2000) sınır Vs1*: IDI ≤ 5 → 215; 5–35 doğrusal; ≥ 35 → 200 m/s."""
    if idi is None or np.isnan(idi) or idi <= 5:
        return 215.0
    return 215.0 - 0.5 * (idi - 5) if idi < 35 else 200.0


def _crr_vs(vs1, idi):
    """Andrus ve Stokoe (2000) CRR7,5 (a=0,022, b=2,8); Vs1 ≥ Vs1* → NaN (sıvılaşmaz)."""
    y = _vs1_yildiz(idi)
    if np.isnan(vs1) or vs1 >= y:
        return np.nan
    return 0.022 * (vs1 / 100.0) ** 2 + 2.8 * (1.0 / (y - vs1) - 1.0 / y)


def _temsil_araliklari(z):
    """Sıralı deney derinliklerinin temsil ettiği aralıklar (komşu deneye yarı mesafe)."""
    z = np.asarray(z, float)
    if len(z) == 1:
        return np.array([z[0] - 0.75]), np.array([z[0] + 0.75])
    orta = (z[:-1] + z[1:]) / 2
    ust = np.concatenate([[z[0] - (orta[0] - z[0])], orta])
    alt = np.concatenate([orta, [z[-1] + (z[-1] - orta[-1])]])
    return np.clip(ust, 0, None), alt


def _gerilmeler(z, yass, gam, gam_d):
    """σvo ve σ'vo (kPa): katman katman birim hacim ağırlık; YASS altında doygun birim hacim ağırlık."""
    ust, alt = _temsil_araliklari(z)
    ust = ust.copy()
    ust[0] = 0.0                                   # ilk deneyin birim hacim ağırlığı yüzeye kadar geçerli
    alt[-1] = np.inf
    sig, sig_e = [], []
    for zi in z:
        s = 0.0
        for a, b, g, gd in zip(ust, alt, gam, gam_d):
            p = max(0.0, min(b, zi) - a)
            if p <= 0:
                continue
            kuru = max(0.0, min(min(b, zi), yass) - a) if not np.isnan(yass) else p
            s += g * kuru + gd * (p - kuru)
        u = 9.81 * max(0.0, zi - yass) if not np.isnan(yass) else 0.0
        sig.append(s)
        sig_e.append(s - u)
    return np.array(sig), np.array(sig_e)


def _sivi_eleme(z, yass, zemin, pi, kil, idi, n160, dts):
    """TBDY 16.6 eleme sırası → (değerlendirilir mi, gerekçe)."""
    if np.isnan(yass) or z <= yass:
        return False, "YASS üstü / su yok (16.6.2)"
    if z > 20:
        return False, "20 m altı (16.6.2)"
    if not np.isnan(pi) and pi >= 12:
        return False, f"PI={pi:.0f} ≥ 12 (16.6.2)"
    kod = str(zemin or "").upper().replace(" ", "")
    if kod and kod not in ("NAN", "?") and np.isnan(pi):
        if kod.startswith(_SIVI_DISI) and not kod.startswith("CL-ML"):
            return False, f"{kod}: kil/plastik zemin (16.6.4)"
    if not np.isnan(n160) and n160 >= 30:
        return False, f"N1,60={n160:.1f} ≥ 30 (16.6.5)"
    if dts == 4:
        if not np.isnan(kil) and not np.isnan(pi) and kil > 20 and pi > 10:
            return False, "DTS=4: kil > %20 ve PI > 10 (16.6.6a)"
        if not np.isnan(idi) and not np.isnan(n160) and idi > 35 and n160 > 20:
            return False, "DTS=4: IDI > %35 ve N1,60 > 20 (16.6.6b)"
    gerekce = "değerlendirilir"
    if kod.startswith("G"):
        gerekce += " (çakıl: SPT tabanlı yöntem sınırlı)"
    elif not kod or kod in ("NAN", "?"):
        gerekce += " (zemin tanımı yok)"
    elif not kod.startswith(_SIVI_OLASI) and not kod.startswith("CL-ML"):
        gerekce += f" ({kod}: TBDY 16.6.4 listesinde değil, kontrol edin)"
    return True, gerekce


def _lpi_sinif(v):
    if np.isnan(v):
        return "?"
    if v == 0:
        return "çok düşük"
    for a, b, ad in LPI_SINIF[1:]:
        if a < v <= b:
            return ad
    return "?"


def sivilasma(alan=None, SDS=None, Mw=7.5, veri=None, yass_m=None, gamma=18.5, gamma_doygun=None,
              dts=None, pga_g=None, vs_profil=None, grafik=True):
    """Zemin sıvılaşması tetiklenme değerlendirmesi — TBDY 2018 16.6 ve Ek 16B (SPT) + Andrus ve Stokoe (Vs).

    alan: veri/<alan>/<alan>_sondaj.csv okunur (sondaj şablonu + isteğe bağlı IDI, PI, kil_yuzde, gamma, Vs)
    veri: alan yerine DataFrame ya da CSV/Excel yolu
    SDS: kısa periyot tasarım spektral ivme katsayısı (AFAD TDTH, DD-2) — zorunlu
    Mw: tasarım depremi moment büyüklüğü (varsayılan 7,5: CM ≈ 1, güvenli yanda)
    yass_m: CSV'de yass_m yoksa kullanılacak yeraltı suyu derinliği
    gamma / gamma_doygun: birim hacim ağırlık kN/m³ (satırda gamma varsa o kullanılır; doygun verilmezse gamma)
    dts: Deprem Tasarım Sınıfı (4 ise 16.6.6 muafiyetleri uygulanır)
    pga_g: amax'ı elle vermek için (varsayılan TBDY: 0,4·SDS)
    vs_profil: MASW profili [(üst_m, alt_m, Vs), ...] — satırda Vs yoksa derinliğe göre atanır
    → (deneyler, kuyular) DataFrame'leri; alan verilirse tablo/ klasörüne CSV ve FS–derinlik grafiği yazılır.
    """
    if SDS is None:
        raise ValueError("SDS gerekli: AFAD TDTH (tdth.afad.gov.tr) → koordinat, DD-2, zemin sınıfı → SDS. "
                         "Örnek: ka.sivilasma('batman', SDS=0.485, Mw=7.5)")
    if veri is None:
        if alan is None:
            raise ValueError("alan ya da veri verin.")
        veri = f"{VERI}/{alan}/{alan}_sondaj.csv"
        if not os.path.exists(veri):
            raise FileNotFoundError(f"Sondaj dosyası yok: {veri} — önce ka.sondaj_sablon('{alan}').")
    sayisal = ["derinlik_m", "N", "yass_m", "CE", "CB", "CS", "CR", "IDI", "PI", "kil_yuzde", "gamma", "Vs",
               "enlem", "boylam"]
    t = veri.copy() if isinstance(veri, pd.DataFrame) else _tablo_oku(veri, sayisal)
    for c in sayisal:
        t[c] = pd.to_numeric(t[c], errors="coerce") if c in t.columns else np.nan
    if "kuyu" not in t.columns:
        t["kuyu"] = "K-1"
    if "zemin" not in t.columns:
        t["zemin"] = None
    t = t.dropna(subset=["derinlik_m"]).reset_index(drop=True)
    if yass_m is not None:
        t["yass_m"] = t["yass_m"].fillna(yass_m)
    uyarilar = []
    if t["CE"].isna().any():
        uyarilar.append("CE verilmeyen deneylerde 0,75 alındı (güvenli tokmak; TBDY aralığı 0,60–1,17).")
    t["CE"] = t["CE"].fillna(0.75)
    t["CB"] = t["CB"].fillna(1.0)
    t["CS"] = t["CS"].fillna(1.0)
    if t["CR"].isna().any():
        uyarilar.append("CR verilmeyen deneylerde TBDY Tablo 16B.1'den tij boyu ≈ derinlik kabulüyle alındı.")
    t["CR"] = [c if not np.isnan(c) else _cr_tbdy(z) for c, z in zip(t["CR"], t["derinlik_m"])]
    if t["IDI"].isna().any():
        uyarilar.append("İnce dane oranı (IDI) olmayan deneylerde düzeltme yapılmadı (temiz kum kabulü, güvenli yanda).")
    if vs_profil is not None:
        for i, z in t["derinlik_m"].items():
            if np.isnan(t.at[i, "Vs"]):
                for a, b, v in vs_profil:
                    if a <= z < b:
                        t.at[i, "Vs"] = v
    amax = pga_g if pga_g is not None else 0.4 * SDS
    cm = _cm(Mw)

    parcalar = []
    for kuyu, d in t.groupby("kuyu", sort=False):
        d = d.sort_values("derinlik_m").copy()
        z = d["derinlik_m"].to_numpy(float)
        yass = float(d["yass_m"].min()) if d["yass_m"].notna().any() else np.nan
        gam = d["gamma"].fillna(gamma).to_numpy(float)
        gam_d = np.full_like(gam, np.nan) if gamma_doygun is None else np.full_like(gam, gamma_doygun)
        gam_d = np.where(np.isnan(gam_d), gam, gam_d)
        s, se = _gerilmeler(z, yass, gam, gam_d)
        d["yass_m"] = yass
        d["sigma_vo"], d["sigma_vo_e"] = s.round(2), se.round(2)
        cn = np.minimum(9.78 * np.sqrt(1.0 / np.maximum(se, 1e-6)), 1.70)
        d["CN"] = cn.round(3)
        d["N1_60"] = (d["N"] * cn * d["CR"] * d["CS"] * d["CB"] * d["CE"]).round(2)
        ab = [_alfa_beta(v) for v in d["IDI"]]
        d["alfa"], d["beta"] = [round(a, 3) for a, _ in ab], [round(b, 3) for _, b in ab]
        d["N1_60f"] = (d["alfa"] + d["beta"] * d["N1_60"]).round(2)
        d["rd"] = [round(_rd_tbdy(v), 3) for v in z]
        d["tau_deprem"] = (0.65 * d["sigma_vo"] * amax * d["rd"]).round(2)
        ust, alt = _temsil_araliklari(z)
        d["ust_m"], d["alt_m"] = ust.round(2), alt.round(2)
        elm = [_sivi_eleme(zz, yass, zm, pi, kl, idi, n, dts) for zz, zm, pi, kl, idi, n in
               zip(z, d["zemin"], d["PI"], d["kil_yuzde"], d["IDI"], d["N1_60"])]
        d["degerlendirme"] = [e[1] for e in elm]
        ok = np.array([e[0] for e in elm])
        crr = np.array([_crr_spt(v) if o else np.nan for v, o in zip(d["N1_60f"], ok)])
        d["CRR75"] = np.round(crr, 4)
        d["CM"] = round(cm, 3)
        d["tau_R"] = np.round(crr * cm * d["sigma_vo_e"], 2)
        fs = d["tau_R"] / d["tau_deprem"]
        d["FS"] = fs.round(2)
        d["sonuc"] = np.where(~ok, "gerekmez", np.where(np.isnan(crr), "sıvılaşmaz (N1,60f ≥ 30)",
                              np.where(fs < 1.10, "sıvılaşma bekleniyor", "yeterli")))
        if d["Vs"].notna().any():
            pa = 100.0
            d["Vs1"] = (d["Vs"] * (pa / np.maximum(d["sigma_vo_e"], 1e-6)) ** 0.25).round(1)
            d["Vs1_yildiz"] = [round(_vs1_yildiz(v), 2) for v in d["IDI"]]
            crr_v = np.array([_crr_vs(v, i) if o and not np.isnan(v) else np.nan
                              for v, i, o in zip(d["Vs1"], d["IDI"], ok)])
            d["CRR75_vs"] = np.round(crr_v, 4)
            d["FS_vs"] = np.round(crr_v * cm * d["sigma_vo_e"] / d["tau_deprem"], 2)
            d["sonuc_vs"] = np.where(~ok | d["Vs"].isna(), "gerekmez/veri yok",
                                     np.where(np.isnan(crr_v), "sıvılaşmaz (Vs1 ≥ Vs1*)",
                                              np.where(d["FS_vs"] < 1.10, "sıvılaşma bekleniyor", "yeterli")))
        parcalar.append(d)
    dn = pd.concat(parcalar)

    kuyular = []
    for kuyu, d in dn.groupby("kuyu", sort=False):
        a = d[d["sonuc"] != "gerekmez"]
        sv = d[d["sonuc"] == "sıvılaşma bekleniyor"]
        lpi = 0.0
        for _, r in d.iterrows():
            if r["sonuc"] != "sıvılaşma bekleniyor" or r["FS"] >= 1.0:
                continue
            ust_ = max(r["ust_m"], r["yass_m"]) if not np.isnan(r["yass_m"]) else r["ust_m"]
            alt_ = min(r["alt_m"], 20.0)
            if alt_ > ust_:
                lpi += (1 - r["FS"]) * (10 * (alt_ - ust_) - 0.25 * (alt_ ** 2 - ust_ ** 2))
        kal = float(sum(min(r["alt_m"], 20) - max(r["ust_m"], r["yass_m"]) for _, r in sv.iterrows()
                        if min(r["alt_m"], 20) > max(r["ust_m"], r["yass_m"])))
        ks = {"kuyu": kuyu, "enlem": d["enlem"].iloc[0], "boylam": d["boylam"].iloc[0],
              "yass_m": d["yass_m"].iloc[0], "deney": len(d), "degerlendirilen": len(a),
              "FS_min": a["FS"].min() if len(a) else np.nan,
              "FS_min_derinlik_m": a.loc[a["FS"].idxmin(), "derinlik_m"] if len(a) and a["FS"].notna().any() else np.nan,
              "sivilasan_kalinlik_m": round(kal, 2), "LPI": round(lpi, 2), "LPI_sinifi": _lpi_sinif(round(lpi, 2))}
        if "FS_vs" in d.columns:
            ks["FS_vs_min"] = d["FS_vs"].min()
        ks["sonuc"] = ("sıvılaşma bekleniyor — ÖA-1.1 ön göstergesi" if len(sv)
                       else "değerlendirilen deneylerde güvenlik koşulu sağlanıyor" if len(a)
                       else "değerlendirme gerektiren deney yok")
        kuyular.append(ks)
    ko = pd.DataFrame(kuyular)

    print(f"Sıvılaşma (TBDY 2018 Ek 16B): {len(ko)} kuyu, {len(dn)} deney | SDS={SDS}, amax={amax:.3f} g"
          f"{' (elle)' if pga_g is not None else ' (0,4·SDS)'}, Mw={Mw} → CM={cm:.2f}")
    for u in uyarilar:
        print("⚠", u)
    if "FS_vs" in dn.columns:
        iki = dn[dn["FS"].notna() & dn["FS_vs"].notna()]
        farkli = iki[(iki["FS"] < 1.10) != (iki["FS_vs"] < 1.10)]
        if len(farkli):
            print(f"⚠ SPT ve Vs kararları {len(farkli)}/{len(iki)} deneyde farklı. TBDY Ek 16B (SPT) esastır; Vs yöntemi "
                  "Vs1, Vs1* sınırına yaklaştıkça çok duyarlıdır ve MASW katman ortalaması deney noktasını temsil etmeyebilir.")
    n_sv = int((ko["sonuc"].str.startswith("sıvılaşma")).sum())
    print(f"Sıvılaşma beklenen kuyu: {n_sv}/{len(ko)}" + (f" (en düşük FS {ko['FS_min'].min():.2f})" if ko["FS_min"].notna().any() else ""))
    print("Not:", SIVI_NOT)
    print("Kaynak:", SIVI_KAYNAK)
    if alan is not None:
        dn.to_csv(f"{_ck(alan, 'tablo')}/{alan}_sivilasma_deneyler.csv", index=False, encoding="utf-8-sig")
        ko.to_csv(f"{_ck(alan, 'tablo')}/{alan}_sivilasma_kuyular.csv", index=False, encoding="utf-8-sig")
        if grafik:
            _sivi_grafik(alan, dn, ko)
    return dn, ko


def _sivi_grafik(alan, dn, ko, onizleme=True):
    """Kuyu başına FS–derinlik profili (1,10 sınırı, YASS, 20 m sınırı)."""
    kuyular = list(ko["kuyu"])
    n = len(kuyular)
    fig = Figure(figsize=(2.3 * n + 0.8, 5.2), facecolor="white")
    zmax = max(20.5, float(dn["derinlik_m"].max()) + 1.0)
    for i, ku in enumerate(kuyular):
        ax = fig.add_axes([0.08 + i * (0.9 / n), 0.14, 0.9 / n - 0.03, 0.76])
        d = dn[dn["kuyu"] == ku].sort_values("derinlik_m")
        a = d[d["FS"].notna()]
        for _, r in a[a["FS"] < 1.10].iterrows():
            u = max(r["ust_m"], r["yass_m"]) if pd.notna(r["yass_m"]) else r["ust_m"]
            if min(r["alt_m"], 20) > u:
                ax.axhspan(u, min(r["alt_m"], 20), color="#d7263d", alpha=0.08, lw=0)
        renk = ["#d7263d" if v < 1.10 else "#1a1a1a" for v in a["FS"]]
        ax.plot(a["FS"].clip(upper=2.5), a["derinlik_m"], color="#999", lw=0.7)
        ax.scatter(a["FS"].clip(upper=2.5), a["derinlik_m"], c=renk, s=14, zorder=3)
        if "FS_vs" in d.columns:
            b = d[d["FS_vs"].notna()]
            ax.scatter(b["FS_vs"].clip(upper=2.5), b["derinlik_m"], marker="^", facecolors="none",
                       edgecolors="#3182ce", s=16, zorder=3, label="Vs")
        g = d[d["FS"].isna()]
        ax.scatter([2.4] * len(g), g["derinlik_m"], marker="x", color="#aaa", s=14, lw=0.8)
        ax.axvline(1.10, color="#d7263d", lw=0.7, ls="--")
        ax.text(1.12, zmax - 0.3, "FS = 1,10", fontsize=5.5, color="#d7263d", ha="left", va="bottom")
        y = d["yass_m"].iloc[0]
        if pd.notna(y):
            ax.axhline(y, color="#3182ce", lw=0.8)
            ax.text(2.45, y, "YASS ", fontsize=6, color="#3182ce", va="bottom", ha="right")
        ax.axhline(20, color="#888", lw=0.5, ls=":")
        r = ko[ko["kuyu"] == ku].iloc[0]
        fsm = f"{r['FS_min']:.2f}" if pd.notna(r["FS_min"]) else "–"
        ax.set_title(f"{ku}\nFSmin={fsm} · LPI={r['LPI']:.1f} ({r['LPI_sinifi']})", fontsize=8)
        ax.set_ylim(zmax, 0)
        ax.set_xlim(0, 2.5)
        ax.set_xlabel("FS = τR / τdeprem", fontsize=7)
        if i == 0:
            ax.set_ylabel("Derinlik (m)", fontsize=7)
        ax.tick_params(labelsize=6)
        ax.grid(True, lw=0.3, color="#ddd")
    from matplotlib.lines import Line2D
    isaret = [Line2D([], [], marker="o", ls="", color="#d7263d", ms=4, label="SPT FS < 1,10"),
              Line2D([], [], marker="o", ls="", color="#1a1a1a", ms=4, label="SPT FS ≥ 1,10"),
              Line2D([], [], marker="x", ls="", color="#aaa", ms=4, label="değerlendirme gerekmez (16.6)")]
    if "FS_vs" in dn.columns:
        isaret.insert(2, Line2D([], [], marker="^", ls="", mfc="none", mec="#3182ce", ms=4, label="Vs (Andrus–Stokoe)"))
    fig.legend(handles=isaret, loc="lower center", ncol=len(isaret), fontsize=6.5, frameon=False)
    ad = f"{_ck(alan, 'tablo')}/{alan}_sivilasma_profil"
    fig.savefig(ad + ".svg")
    fig.savefig(ad + ".png", dpi=200)
    print("Sıvılaşma profili:", ad + ".svg | .png")
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(ad + ".png", width=min(900, 210 * n + 100)))
        except Exception:
            pass


def sivilasma_ornek():
    """Kıyas vakasının girdileri: E. Alpaslan (2025), Batman kent merkezi alüvyonu, SK-1…SK-4, siltli kum (SM).

    Tezdeki kabuller: SDS = 0,485, Mw = 6,5 ve 7,5, γ = 18,3 kN/m³, CE = 0,75; Vs: MASW-1.
    Kullanım: ka.sivilasma("ornek", veri=ka.sivilasma_ornek(), SDS=0.485, Mw=6.5, gamma=18.3)
    """
    veri = {"SK-1": (5, [(6.5, 9, 7.1, 180), (8.0, 13, 8.3, 182), (9.5, 12, 6.4, 194), (11.0, 11, 5.2, 185)]),
            "SK-2": (3, [(6.5, 12, 6.1, 186), (8.0, 17, 7.3, 192), (9.5, 10, 5.7, 190), (11.0, 11, 5.6, 184)]),
            "SK-3": (5, [(6.5, 10, 7.6, 185), (8.0, 11, 6.1, 190), (9.5, 12, 5.8, 189), (11.0, 10, 7.2, 182)]),
            "SK-4": (3, [(6.5, 10, 7.8, 191), (8.0, 12, 6.5, 186), (9.5, 13, 5.2, 183), (11.0, 16, 6.7, 193)])}
    return pd.DataFrame([{"kuyu": k, "derinlik_m": z, "N": n, "zemin": "SM", "IDI": idi, "Vs": vs, "CE": 0.75,
                          "yass_m": y} for k, (y, s) in veri.items() for z, n, idi, vs in s])


LPI_RENK = {"çok düşük": "#9cc4a2", "düşük": "#f0c66e", "yüksek": "#d9603b", "çok yüksek": "#8b1e2d", "?": "#888"}


def sivilasma_harita(alan, yer, dist, SDS, Mw=7.5, kuyular=None, **k):
    """Kuyuları LPI sınıfına göre TBDY ön zemin sınıfı haritası üstünde gösterir."""
    if kuyular is None:
        _, kuyular = sivilasma(alan, SDS=SDS, Mw=Mw, grafik=False, **k)
    m = zemin_harita(alan, yer, dist)
    for _, r in kuyular.dropna(subset=["enlem", "boylam"]).iterrows():
        folium.CircleMarker((r["enlem"], r["boylam"]), radius=8, color="#1a1a1a", weight=1.5, fill=True,
                            fill_color=LPI_RENK.get(r["LPI_sinifi"], "#888"), fill_opacity=1,
                            tooltip=f"{r['kuyu']}: FSmin={r['FS_min']} | LPI={r['LPI']} ({r['LPI_sinifi']}) | "
                                    f"{r['sonuc']}").add_to(m)
    return m



# ================================================================ ŞİŞME POTANSİYELİ
# Kaynak: Tutuş, Akgül ve Alpaslan (2021), "Batman ilindeki şişen zeminlerin jeoteknik özelliklerinin nicel ve
# nitel yöntemlerle değerlendirilmesi", Konya Müh. Bil. Derg. 9(1), 216–231, doi:10.36306/konjes.754959
# ve orada derlenen yöntemler. Laboratuvar verisinden çok yöntemli değerlendirme; ödometre ölçümü varsa esas alınır.
LAB_SUTUN = ["kuyu", "derinlik_m", "w", "LL", "PL", "PI", "kil_yuzde", "aktivite", "gecen200", "SPT",
             "olculen_sisme_yuzde", "sisme_basinci_kgcm2"]
SISME_KAYNAK = "Tutuş, Akgül ve Alpaslan (2021), Konya Müh. Bil. Derg. 9(1):216–231"
SISME_NOT = ("Ampirik bağıntılar kil yüzdesine (<2 µm) çok duyarlıdır. Niteliksel sınıflamalar ve ampirik bağıntılar birbirinden farklı sonuç verebilir; ödometre (şişme yüzdesi ve "
             "basıncı) deneyi esastır. Nayak ve Christensen bağıntısı özgün biçimiyle (0,00229·PI^1,45·C/w + 6,38) "
             "kullanılmıştır; kaynak makaledeki dizgi farklıdır.")
_DERECE = ["düşük", "orta", "yüksek", "çok yüksek"]


def _aralik_sinif(v, araliklar):
    """Örtüşen aralıklarda değeri içeren en yüksek sınıf."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    son = None
    for (a, b), ad in araliklar:
        if a <= v <= b:
            son = ad
    return son


def _sisme_yuzde_sinif(sv):
    """Şişme yüzdesine göre derece (Seed ve diğ. 1962; Carter ve Bentley 1991)."""
    if sv is None or np.isnan(sv):
        return None
    return "düşük" if sv < 1.5 else "orta" if sv < 5 else "yüksek" if sv < 25 else "çok yüksek"


def sisme(veri):
    """Kil numunelerinin şişme potansiyeli: niteliksel sınıflamalar + ampirik bağıntılar + uzlaşı.

    veri: DataFrame ya da CSV/Excel yolu; sütunlar LAB_SUTUN (zorunlu: w, LL; PI yoksa LL−PL;
          kil_yuzde yoksa PI/aktivite). → numune başına tablo
    """
    t = veri if isinstance(veri, pd.DataFrame) else _tablo_oku(veri, LAB_SUTUN[1:])
    t = t.copy()
    for c in LAB_SUTUN[2:]:
        t[c] = pd.to_numeric(t[c], errors="coerce") if c in t.columns else np.nan
    t["PI"] = t["PI"].fillna(t["LL"] - t["PL"])
    turetildi = t["kil_yuzde"].isna() & t["aktivite"].notna()
    t["kil_yuzde"] = t["kil_yuzde"].fillna(t["PI"] / t["aktivite"])
    supheli = turetildi & t["gecen200"].notna() & (t["kil_yuzde"] > 0.85 * t["gecen200"])
    if supheli.any():
        print(f"⚠ {int(supheli.sum())} numunede aktiviteden türetilen kil yüzdesi #200'den geçen orana çok yakın "
              f"(ör. %{t.loc[supheli, 'kil_yuzde'].iloc[0]:.0f} / %{t.loc[supheli, 'gecen200'].iloc[0]:.0f}): aktivite "
              f"<2 µm kil yüzdesi yerine #200 ile hesaplanmış olabilir. Kil yüzdesine duyarlı bağıntılar (Nayak, Sabtan, "
              f"Şekercioğlu) şişirilmiş çıkar; hidrometreyle ölçülen kil yüzdesini girin.")
    t["aktivite"] = t["aktivite"].fillna(t["PI"] / t["kil_yuzde"])
    w, LL, PI, C, A = t["w"], t["LL"], t["PI"], t["kil_yuzde"], t["aktivite"]

    # ampirik bağıntılar (şişme yüzdesi, %)
    t["S_vijayvergiya"] = (2.27 + 0.131 * LL - 0.274 * w).round(2)
    t["S_nayak"] = (0.00229 * PI ** 1.45 * C / w + 6.38).round(2)
    t["S_acar"] = (0.63 * A ** 1.05 * C ** 0.58).round(2)
    t["S_sekercioglu"] = (3.6e-5 * A ** 2.44 * C ** 3.44).round(2)
    t["S_sabtan"] = (1.0 + 0.06 * (C + PI - w)).round(2)
    amp = ["S_vijayvergiya", "S_nayak", "S_acar", "S_sekercioglu", "S_sabtan"]

    # niteliksel sınıflamalar
    t["seed_PI"] = PI.map(lambda v: _aralik_sinif(v, [((0, 15), "düşük"), ((10, 30), "orta"), ((20, 55), "yüksek"), ((40, 1e9), "çok yüksek")]))
    t["krebs_PI"] = PI.map(lambda v: _aralik_sinif(v, [((0, 15), "düşük"), ((15, 24), "orta"), ((24, 46), "yüksek"), ((46, 1e9), "çok yüksek")]))
    t["holtz_PI"] = PI.map(lambda v: _aralik_sinif(v, [((0, 20), "düşük"), ((12, 34), "orta"), ((23, 45), "yüksek"), ((32, 1e9), "çok yüksek")]))
    t["yildirim_PI"] = PI.map(lambda v: _aralik_sinif(v, [((0, 15), "düşük"), ((15, 20), "orta"), ((20, 35), "yüksek"), ((35, 1e9), "çok yüksek")]))
    t["mollamahmutoglu_LL"] = LL.map(lambda v: _aralik_sinif(v, [((0, 30), "düşük"), ((30, 40), "orta"), ((40, 60), "yüksek"), ((60, 1e9), "çok yüksek")]))
    t["mollamahmutoglu_SPT"] = t["SPT"].map(lambda v: _aralik_sinif(v, [((0, 10), "düşük"), ((10, 20), "orta"), ((20, 30), "yüksek"), ((30, 1e9), "çok yüksek")]))
    t["chen_w"] = w.map(lambda v: None if np.isnan(v) else ("yüksek" if v < 15 else "düşük"))
    nit = ["seed_PI", "krebs_PI", "holtz_PI", "yildirim_PI", "mollamahmutoglu_LL", "mollamahmutoglu_SPT", "chen_w"]

    def uzlasi(r):
        siniflar = [r[c] for c in nit if isinstance(r[c], str)] + \
                   [_sisme_yuzde_sinif(r[c]) for c in amp if pd.notna(r[c])]
        siniflar = [x for x in siniflar if x]
        if not siniflar:
            return pd.Series({"sinif_dagilimi": "", "uzlasi": "veri yok", "ampirik_aralik": ""})
        say = {d: siniflar.count(d) for d in _DERECE if d in siniflar}
        enc = max(say, key=lambda d: (say[d], _DERECE.index(d)))
        vals = [r[c] for c in amp if pd.notna(r[c])]
        return pd.Series({"sinif_dagilimi": ", ".join(f"{d} {n}" for d, n in say.items()),
                          "uzlasi": enc, "ampirik_aralik": f"%{min(vals):.1f}–{max(vals):.1f}" if vals else ""})
    t = pd.concat([t, t.apply(uzlasi, axis=1)], axis=1)
    t["olculen_sinif"] = t["olculen_sisme_yuzde"].map(_sisme_yuzde_sinif)
    t["karar"] = np.where(t["olculen_sinif"].notna(), "ödometre: " + t["olculen_sinif"].astype(str),
                          "uzlaşı: " + t["uzlasi"].astype(str))
    print(f"{len(t)} numune | {SISME_NOT}")
    print("Kaynak:", SISME_KAYNAK)
    if t["olculen_sisme_yuzde"].notna().any():
        print(f"Ödometre ortalaması: %{t['olculen_sisme_yuzde'].mean():.2f} | "
              f"ampirik ortalama: %{t[amp].mean(axis=1).mean():.2f}")
    return t


def lab_sablon(alan):
    """Laboratuvar (şişme) şablonu: veri/<alan>/<alan>_lab.csv — Batman makalesinin 6 kuyusu örnek olarak."""
    yol = f"{VERI}/{alan}/{alan}_lab.csv"
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    if os.path.exists(yol):
        print("Şablon zaten var:", yol)
        return yol
    ornek = pd.DataFrame({
        "kuyu": ["SK-1", "SK-2", "SK-3", "SK-4", "SK-5", "SK-6"], "derinlik_m": [3.0] * 6,
        "w": [20.47, 20.74, 20.55, 19.80, 19.68, 18.94], "LL": [42.7, 49.7, 37.0, 51.8, 47.2, 32.2],
        "PL": [24.5, 27.3, 23.1, 22.0, 24.3, 17.3], "PI": [18.2, 22.4, 13.9, 29.8, 22.9, 14.9],
        "kil_yuzde": [np.nan] * 6, "aktivite": [0.191, 0.245, 0.152, 0.306, 0.244, 0.155],
        "gecen200": [95.05, 91.24, 91.27, 97.22, 93.49, 96.01], "SPT": [np.nan] * 6,
        "olculen_sisme_yuzde": [1.40, 1.30, 2.50, 2.75, 1.00, 1.05],
        "sisme_basinci_kgcm2": [0.10, 0.075, 0.25, 0.399, 0.15, 0.125]})
    ornek.to_csv(yol, index=False, encoding="utf-8-sig")
    print("Şablon yazıldı (örnek: Batman kent merkezi, Tutuş ve diğ. 2021):", yol)
    return yol



# ================================================================ ÇÖKME / OBRUK İNCELEME ÖNCELİĞİ
# Kaynaklar: Eren ve diğ. (2012) Batman Üniv. Yaşam Bil. Derg. 1(2); Törk, Kürçer ve Akgöz (2012) 65. Türkiye
# Jeoloji Kurultayı; Alpaslan ve diğ. (2017) European Journal of Technic 7(1):8–20.
# Bulgular: Esentepe (Gültepe) çukuru fay zonu + litolojik dokanak üzerinde; çökmeler KB (≈K40–50B) doğrultulu
# dizilir; mekanizma: fay zonunda ezilmiş kayaçtaki jips/kaliş/karbonat merceklerinin yeraltı suyuyla erimesi.
# Obruk ağızları 1–1,5 m'dir; 30 m DEM ile tespit edilemez → yöntem tespit değil, inceleme önceliğidir.
OBRUK_SUTUN = ["ad", "enlem", "boylam", "kaynak", "kesinlik_m", "not"]
OBRUK_KAYNAK = ("Eren ve diğ. (2012); Törk, Kürçer ve Akgöz (2012, MTA); Alpaslan ve diğ. (2017, Eur. J. Technic 7(1))")
OBRUK_NOT = ("Çökme inceleme önceliği bir tehlike haritası değildir: bilinen çökme noktalarından geçen KB doğrultulu "
             "koridor, su yapılarına yakınlık ve (varsa) çözünür birim bilgisiyle yapılan ön değerlendirmedir. "
             "Kesin değerlendirme için jeofizik (ERT/VES), sondaj ve jeolojik haritalama gerekir.")


def obruk_sablon(alan):
    """Bilinen çökme noktaları şablonu: veri/<alan>/<alan>_obruk.csv (koordinatlar kullanıcıdan)."""
    yol = f"{VERI}/{alan}/{alan}_obruk.csv"
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    if os.path.exists(yol):
        print("Şablon zaten var:", yol)
        return yol
    pd.DataFrame(columns=OBRUK_SUTUN).to_csv(yol, index=False, encoding="utf-8-sig")
    print("Şablon yazıldı:", yol)
    print("Her satır bir çökme noktası: ad, enlem, boylam, kaynak (gözlem/makale/haber), kesinlik_m (konum belirsizliği), not.")
    return yol


def _cokme_noktalari(alan, yer, dist):
    parcalar = []
    f = f"{VERI}/{alan}/{alan}_obruk.csv"
    if os.path.exists(f):
        t = _tablo_oku(f, ["enlem", "boylam", "kesinlik_m"]).dropna(subset=["enlem", "boylam"])
        if len(t):
            parcalar.append(gpd.GeoDataFrame(t, geometry=gpd.points_from_xy(t["boylam"], t["enlem"]), crs=4326))
    try:
        o = getir(alan, yer, dist, "obruk")
        if len(o):
            o = o.copy()
            o["geometry"] = o.geometry.representative_point()
            o["ad"] = o.get("name", "OSM obruk")
            o["kaynak"] = "OSM natural=sinkhole"
            parcalar.append(o[["ad", "kaynak", "geometry"]])
    except Exception:
        pass
    if not parcalar:
        return _bos()
    return gpd.GeoDataFrame(pd.concat(parcalar, ignore_index=True), crs=4326)


def obruk(alan, yer, dist, dogrultu=315, koridor_m=150, uzunluk_m=1500, su_m=250):
    """Çökme inceleme önceliği bölgeleri → GeoDataFrame (öncelik: yüksek/orta).

    dogrultu  : çökme dizilimi azimutu (derece; KB ≈ 315, kaynaklarda K40–50B)
    koridor_m : hattın iki yanındaki tampon; uzunluk_m: her noktadan iki yöne hat uzunluğu
    su_m      : su yapısına bu mesafedeki koridor kesimleri 'yüksek' öncelik
    """
    from shapely.geometry import LineString
    n = _cokme_noktalari(alan, yer, dist)
    if not len(n):
        print("Bilinen çökme noktası yok. ka.obruk_sablon(alan) ile şablonu oluşturup koordinatları girin.")
        return _bos()
    utm = n.estimate_utm_crs()
    nu = n.to_crs(utm)
    a = math.radians(dogrultu)
    dx, dy = math.sin(a) * uzunluk_m, math.cos(a) * uzunluk_m
    hatlar = [LineString([(p.x - dx, p.y - dy), (p.x + dx, p.y + dy)]) for p in nu.geometry]
    koridor = gpd.GeoSeries(hatlar, crs=utm).buffer(koridor_m).union_all() if hasattr(gpd.GeoSeries, "union_all") \
        else gpd.GeoSeries(hatlar, crs=utm).buffer(koridor_m).unary_union
    parcalar = [{"oncelik": "orta", "geometry": koridor}]
    su = getir(alan, yer, dist, "su")
    if len(su):
        yakin = _birlesim(su.to_crs(utm).buffer(su_m)).intersection(koridor)
        if not yakin.is_empty:
            parcalar = [{"oncelik": "yüksek", "geometry": yakin},
                        {"oncelik": "orta", "geometry": koridor.difference(yakin)}]
    z = gpd.GeoDataFrame(parcalar, crs=utm)
    z["alan_ha"] = (z.area / 1e4).round(1)
    z = z.to_crs(4326)
    z.to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_obruk_oncelik.geojson", driver="GeoJSON")
    n.to_file(f"{_ck(alan, 'qgis')}/{alan}_obruk_noktalari.geojson", driver="GeoJSON")
    print(f"{len(n)} bilinen çökme noktası | doğrultu {dogrultu}° | koridor ±{koridor_m} m | "
          + ", ".join(f"{r.oncelik} {r.alan_ha} ha" for r in z.itertuples()))
    print("⚠", OBRUK_NOT)
    print("Kaynak:", OBRUK_KAYNAK)
    z.attrs["noktalar"] = n
    return z


def obruk_harita(alan, yer, dist, oncelik=None):
    """Çökme inceleme önceliği ve bilinen noktalar (uydu altlığı önerilir)."""
    oncelik = oncelik if oncelik is not None else obruk(alan, yer, dist)
    m = folium.Map(location=konum(yer), zoom_start=14, tiles=None)
    for ad, url in ALTLIKLAR.items():
        folium.TileLayer(url, attr=f"Esri | {ATIF}", name=ad, show=(ad == "Uydu")).add_to(m)
    renk = {"yüksek": "#b2182b", "orta": "#f4a582"}
    for o, g in oncelik.groupby("oncelik"):
        g.explore(m=m, color=renk.get(o, "#999"), style_kwds={"fillOpacity": 0.35, "weight": 1}, name=f"öncelik: {o}")
    n = oncelik.attrs.get("noktalar")
    if n is not None and len(n):
        n.explore(m=m, color="#6b2c91", marker_kwds={"radius": 6}, name="bilinen çökmeler")
    folium.LayerControl().add_to(m)
    return m
