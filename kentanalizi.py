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

SURUM = "0.6"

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
             ("yol:cadde", "cizgi", dict(color="#3a3732", lw=0.65)),
             ("yol:arter", "cizgi", dict(color="#121110", lw=1.2)),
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
    raise ValueError(f"Tema yok: {ad}. Seçenekler: pafta, monokrom, gece, nolli")


def _ciz(ax, gdf, tur, stil, olcek, gid, z):
    if gdf is None or not len(gdf):
        return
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
               capstyle="round", joinstyle="round", zorder=z)
    else:  # nokta
        g = gdf.copy()
        g["geometry"] = g.geometry.representative_point()
        g.plot(ax=ax, color=stil["color"], markersize=(stil["ms"] * olcek) ** 2, linewidth=0, zorder=z)
    ax.collections[-1].set_gid(gid)


def poster(alan, yer, dist, tema="pafta", format="ig", renk=None, vurgu=None, vurgu_renk="#d7263d",
           bina=None, izgara=None, izgara_m=1000, kenar=0.0, ust_bosluk=0.0, onizleme=True):
    """Yazısız, katmanlı estetik harita üretir; SVG + PDF + PNG olarak kaydeder.

    tema       : pafta | monokrom | gece | nolli
    format     : ig (3:4) | kare | dikey (9:16) | A4 | A3 | A2
    renk       : monokrom/gece ana rengi (ör. "#1d4e89")
    vurgu      : öne çıkarılacak katmanlar, ör. ["saglik", "okul"]
    bina       : bina katmanını çiz (nolli/gece için varsayılan açık; büyük alanda yavaş)
    izgara     : km ızgarası (gece için varsayılan açık)
    kenar      : her kenarda boşluk (format kısa kenarının oranı, ör. 0.06)
    ust_bosluk : üstte tipografi için boş alan oranı (ör. 0.25)
    """
    zemin, cizim, atif_renk, izg_vars, bina_vars = _tema(tema, renk)
    bina = bina_vars if bina is None else bina
    izgara = izg_vars if izgara is None else izgara
    vurgu = vurgu or []

    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6

    # eksen kutusu (inç) → harita oranı
    k = kenar * min(win, hin)
    ax_w, ax_h = win - 2 * k, hin - 2 * k - ust_bosluk * hin
    oran = ax_w / ax_h

    merkez = konum(yer)
    m = gpd.GeoSeries(gpd.points_from_xy([merkez[1]], [merkez[0]]), crs=4326)
    utm = m.estimate_utm_crs()
    cx, cy = m.to_crs(utm).iloc[0].coords[0]
    H = 2 * dist if oran <= 1 else 2 * dist / oran
    W = H * oran
    cerceve = box(cx - W / 2, cy - H / 2, cx + W / 2, cy + H / 2)

    # gereken katmanlar
    gerek = {kay.split(":")[0] for kay, _, _ in cizim} | set(vurgu)
    if not bina:
        gerek.discard("bina")
    veri = {}
    for kat in gerek:
        g = getir(alan, yer, dist, kat)
        veri[kat] = g.to_crs(utm).clip(cerceve) if len(g) else g

    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([k / win, k / hin, ax_w / win, ax_h / hin])
    ax.set_facecolor(zemin)
    ax.set_xlim(cx - W / 2, cx + W / 2)
    ax.set_ylim(cy - H / 2, cy + H / 2)
    ax.set_aspect("equal")
    ax.axis("off")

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
            _ciz(ax, noktalar, "nokta", dict(color=vurgu_renk, ms=2.2), olcek, f"vurgu_{kat}_nokta", z + 1)
        z += 2

    if izgara:
        x0, x1, y0, y1 = cx - W / 2, cx + W / 2, cy - H / 2, cy + H / 2
        xs = [x for x in range(int(x0 // izgara_m + 1) * izgara_m, int(x1), izgara_m)]
        ys = [y for y in range(int(y0 // izgara_m + 1) * izgara_m, int(y1), izgara_m)]
        segs = [[(x, y0), (x, y1)] for x in xs] + [[(x0, y), (x1, y)] for y in ys]
        lc = LineCollection(segs, colors=atif_renk, linewidths=0.25 * olcek, alpha=0.55, zorder=z)
        lc.set_gid("izgara")
        ax.add_collection(lc)

    t = fig.text(1 - (k / win) - 0.012, (k / hin) + 0.008, ATIF, ha="right", va="bottom",
                 fontsize=3.2 * olcek, color=atif_renk, alpha=0.85)
    t.set_gid("atif")

    klasor = f"{CIKTI}/poster"
    os.makedirs(klasor, exist_ok=True)
    ad = f"{klasor}/{alan}_{dist}_{tema}_{format}"
    for uz in ("svg", "pdf"):
        fig.savefig(f"{ad}.{uz}", facecolor=zemin)
    fig.savefig(f"{ad}.png", dpi=300, facecolor=zemin)
    print("Poster:", ad + ".svg | .pdf | .png")
    if onizleme:
        try:
            from IPython.display import Image, display
            display(Image(f"{ad}.png", width=360))
        except Exception:
            pass
    return ad
