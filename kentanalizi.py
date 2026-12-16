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

SURUM = "0.5.1"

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
}
RENK = {"bina": "#b08d57", "okul": "#2b6cb0", "saglik": "#c53030", "yesil": "#2f855a",
        "su": "#3182ce", "toplanma": "#d69e2e", "demiryolu": "#1a202c", "sanayi": "#805ad5",
        "tarim": "#b7791f", "ibadet": "#319795", "kapali": "#4a5568"}
VARSAYILAN = ["yol"] + [k for k in KATMANLAR if k != "bina"]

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
        _konumlar[yer] = ox.geocode(yer)
        print(f"{yer} → {_konumlar[yer]}")
    return _konumlar[yer]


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
    yol = f"{VERI}/{alan}_{dist}_{katman}.geojson"
    if os.path.exists(yol):
        gdf = gpd.read_file(yol)
    else:
        gdf = _indir_katman(yer, dist, katman, yol)
    if katman == "yol" and len(gdf) and "highway" in gdf.columns:
        gdf["sinif"] = gdf["highway"].map(yol_sinifi)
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
    """Önbellekteki katmanları siler; sonraki çağrıda güncel veri iner."""
    for k in katmanlar:
        for uz in (".geojson", ".graphml"):
            f = f"{VERI}/{alan}_{dist}_{k}{uz}"
            if os.path.exists(f):
                os.remove(f)
                print("silindi:", f)


def durum():
    dosyalar = sorted(f for f in os.listdir(VERI) if f.endswith(".geojson"))
    print(f"kentanalizi {SURUM} | önbellek: {len(dosyalar)} katman | {VERI}")
    for f in dosyalar:
        print("  ", f)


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
    return pd.DataFrame(satirlar)


# ---------------------------------------------------------------- çıktılar
def harita(alan, yer, dist, katmanlar=None):
    """Katmanlı etkileşimli harita (altlık: açık gri / uydu)."""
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
    folium.LayerControl().add_to(m)
    return m


def disa_aktar(alan, yer, dist, katmanlar=None):
    """Tüm katmanları QGIS için tek GeoPackage dosyasına yazar."""
    katmanlar = katmanlar or VARSAYILAN
    yol = f"{CIKTI}/{alan}_{dist}.gpkg"
    if os.path.exists(yol):
        os.remove(yol)
    for k in katmanlar:
        gdf = getir(alan, yer, dist, k)
        if len(gdf):
            gdf.to_file(yol, layer=k, driver="GPKG")
    print("QGIS dosyası:", yol)
    print("Atıf:", ATIF)
