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

SURUM = "0.41.0"

if int(ox.__version__.split(".")[0]) < 2:
    raise ImportError(f"kentanalizi OSMnx 2.x gerektirir (yüklü: {ox.__version__}). Başlat hücresinde: !pip install -U osmnx")
ox.settings.log_console = False
ox.settings.requests_timeout = 60
ox.settings.overpass_rate_limit = False


# ---------------------------------------------------------------- metrik koordinat sistemi
# Türkiye içinde ölçümler ulusal sistemde yapılır: TUREF (ITRF96) / 3° TM dilimleri, EPSG:5253–5259
# (Büyük Ölçekli Harita ve Harita Bilgileri Üretim Yönetmeliği). Dışında UTM. Görselleştirme EPSG:4326.
def _metrik_crs(lat, lon):
    from pyproj import CRS
    if 35.5 <= lat <= 42.5 and 25.5 <= lon <= 45.0:
        dilim = int(min(max(round(lon / 3) * 3, 27), 45))
        return CRS.from_epsg(5253 + (dilim - 27) // 3)
    zon = int((lon + 180) // 6) + 1
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zon)


def _crs_g(g):
    """GeoDataFrame/GeoSeries'in merkezine göre metrik CRS."""
    x0, y0, x1, y1 = (g.to_crs(4326) if g.crs and g.crs.to_epsg() != 4326 else g).total_bounds
    return _metrik_crs((y0 + y1) / 2, (x0 + x1) / 2)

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
    "akarsu":    {"waterway": ["river", "stream"]},
}
RENK = {"bina": "#b08d57", "okul": "#2b6cb0", "saglik": "#c53030", "yesil": "#2f855a",
        "su": "#3182ce", "toplanma": "#d69e2e", "demiryolu": "#1a202c", "sanayi": "#805ad5",
        "tarim": "#b7791f", "ibadet": "#319795", "kapali": "#4a5568", "obruk": "#6b2c91", "akarsu": "#3182ce"}
VARSAYILAN = ["yol"] + [k for k in KATMANLAR if k not in ("bina", "obruk", "akarsu")]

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
ALTLIK_ZOOM = {"Açık gri": 16, "Uydu": 18}          # servisin karo ürettiği en yakın düzey; ötesinde son karo büyütülür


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


class VeriYok(RuntimeError):
    """Sunucu yanıt verdi ama bu alanda kayıt yok (indirme hatası değil)."""


class _KisaBekleme:
    """osmnx meşgul sunucuda 55 sn'lik aralarla sonsuza dek bekler; burada ilk meşgul yanıtta sonraki sunucuya geçilir."""
    def __init__(self, asil):
        self._asil = asil

    def __getattr__(self, ad):
        return getattr(self._asil, ad)

    def sleep(self, sn):
        if sn > 20:
            raise TimeoutError("sunucu meşgul")
        self._asil.sleep(sn)


def _indir(fonk, tur=2):
    """Overpass sunucularını sırayla dener (tur kez). Kayıt yoksa VeriYok, hiçbiri yanıt vermezse RuntimeError."""
    import time as _t
    from osmnx import _overpass as _op
    asil = _op.time
    _op.time = _KisaBekleme(asil) if not isinstance(asil, _KisaBekleme) else asil
    try:
        for t in range(tur):
            for url in SUNUCULAR:
                try:
                    ox.settings.overpass_url = url
                    return fonk()
                except Exception as e:
                    if type(e).__name__ == "InsufficientResponseError" and "remark" not in str(e).lower() and "dict" not in str(e).lower():
                        raise VeriYok(str(e)[:120]) from e
                    print("  olmadı:", url.split("/")[2], type(e).__name__)
            if t + 1 < tur:
                _t.sleep(8)
    finally:
        _op.time = asil
    raise RuntimeError("Overpass sunucuları yanıt vermedi")


def _guvenli_yaz(yol, yazici):
    """Önce geçici dosyaya yazar, sonra yerine koyar: yarıda kesilen indirme bozuk önbellek bırakmaz."""
    kok, uz = os.path.splitext(yol)
    gec = f"{kok}.yaziliyor{uz}"
    try:
        yazici(gec)
        os.replace(gec, yol)
    finally:
        if os.path.exists(gec):
            os.remove(gec)


def _saglam(yol):
    """Önbellek dosyası okunabiliyor mu? Okunamıyorsa .bozuk uzantısıyla kenara alınır (silinmez) ve yeniden indirilir."""
    try:
        if yol.endswith(".tif"):
            import rasterio
            with rasterio.open(yol) as d:
                d.read(1, window=((0, min(8, d.height)), (0, min(8, d.width))))
                d.read(1, window=((max(d.height - 8, 0), d.height), (0, d.width)))
        else:
            gpd.read_file(yol, rows=1)
        return True
    except Exception:
        os.replace(yol, yol + ".bozuk")
        print(f"⚠ Bozuk önbellek kenara alındı, yeniden indiriliyor: {os.path.basename(yol)}")
        return False


def _bos():
    return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


# ---------------------------------------------------------------- çıktı niteliği ve bellek
KALITE = {"kat": 2, "pdf": False}                        # kat: posterde ekran çözünürlüğünün katı · pdf: analiz haritasının PDF'i de yazılsın mı


def kalite(duzey="yuksek"):
    """Çıktı niteliği: "ekran" (hızlı, 1080 px) | "yuksek" (2160 px, varsayılan) | "baski" (3240 px + analiz haritalarının PDF'i)."""
    if duzey not in ("ekran", "yuksek", "baski"):
        raise ValueError("duzey: ekran | yuksek | baski")
    KALITE.update({"ekran": {"kat": 1, "pdf": False}, "yuksek": {"kat": 2, "pdf": False}, "baski": {"kat": 3, "pdf": True}}[duzey])


def _dpi(fig, taban=300):
    """Çözünürlük: ekran ölçülü tuvaller katlanır; A4 ve üstü zaten baskı çözünürlüğündedir (belleği taşırmasın)."""
    uzun = max(fig.get_size_inches()) * taban
    return taban * (KALITE["kat"] if uzun * KALITE["kat"] <= 6000 else 1)


_SAGLAM = set()                                          # bu oturumda sağlamlığı denetlenen dosyalar
_BELLEK, _BELLEK_SINIR = {}, 600e6                       # oturum belleği: aynı dosya her çağrıda yeniden okunmaz


def _bellekten(tur, yol, oku, *ek):
    """Dosya değişmedikçe okunan veriyi bellekte tutar; toplam boyut sınırı aşılınca en eski kullanılan atılır."""
    b = os.stat(yol)
    a = (tur, yol, b.st_mtime_ns, b.st_size) + ek
    if a in _BELLEK:
        _BELLEK[a] = _BELLEK.pop(a)                      # en son kullanılan sona
        return _BELLEK[a][0]
    v = oku()
    boy = v.memory_usage(deep=False).sum() + 400 * len(v) if hasattr(v, "memory_usage") else sum(getattr(q, "nbytes", 0) for q in v)
    if boy < _BELLEK_SINIR / 3:
        _BELLEK[a] = (v, float(boy))
        while sum(q[1] for q in _BELLEK.values()) > _BELLEK_SINIR:
            _BELLEK.pop(next(iter(_BELLEK)))
    return v


def bellek_temizle():
    """Oturum belleğini boşaltır (dosyalara dokunmaz)."""
    _BELLEK.clear()


# ---------------------------------------------------------------- veri
def _buyukten(alan, yer, dist, katman):
    """Aynı yerin daha geniş önbelleği varsa katmanı ondan keser (indirme yapmaz) → GeoDataFrame ya da None.

    Aynı alan adı başka bir merkezle kullanılmış olabilir: geniş alanın DEM'i küçük kareyi içermiyorsa kullanılmaz.
    """
    import rasterio
    if not os.path.isdir(f"{VERI}/{alan}"):
        return None
    aday = sorted(int(m.group(1)) for f in os.listdir(f"{VERI}/{alan}") if (m := _re.match(rf"{_re.escape(alan)}_(\d+)_{katman}\.geojson$", f)))
    for D in (q for q in aday if q > dist):
        dy = _vy(alan, D, "dem", "tif")
        if not os.path.exists(dy):
            continue
        with rasterio.open(dy) as h:
            b_, c_ = h.bounds, h.crs
        x, y = gpd.GeoSeries(gpd.points_from_xy(*zip(konum(yer)[::-1])), crs=4326).to_crs(c_).iloc[0].coords[0]
        if abs((b_.left + b_.right) / 2 - x) + dist > D or abs((b_.bottom + b_.top) / 2 - y) + dist > D:
            continue
        g = gpd.read_file(_vy(alan, D, katman))
        g = g[g.intersects(calisma_alani(yer, dist))].reset_index(drop=True)
        if len(g):
            _guvenli_yaz(_vy(alan, dist, katman), lambda f, g_=g: g_.to_file(f, driver="GeoJSON"))
            print(f"{katman}: {D} m'lik önbellekten kesildi")
            return g
    return None


def getir(alan, yer, dist, katman):
    """Katmanı Drive önbelleğinden okur; yoksa indirip kaydeder."""
    yol = _vy(alan, dist, katman)

    def hazirla(gdf):
        if len(gdf):
            gdf = _onar(gdf)
        if katman == "yol" and len(gdf) and "highway" in gdf.columns:
            gdf["sinif"] = gdf["highway"].map(yol_sinifi)
        return gdf
    if os.path.exists(yol) and ("katman", yol) not in _SAGLAM and _saglam(yol):
        _SAGLAM.add(("katman", yol))
    if not os.path.exists(yol):
        if os.path.exists(yol + ".yok"):                 # sunucu daha önce "kayıt yok" dedi: yeniden sorulmaz
            return _bos()
        gdf = _buyukten(alan, yer, dist, katman)
        if gdf is None:
            gdf = _indir_katman(yer, dist, katman, yol)
        if not os.path.exists(yol):                      # veri yok ya da sunucu yanıt vermedi: belleğe alınmaz
            return hazirla(gdf)
    return _bellekten("katman", yol, lambda: hazirla(gpd.read_file(yol)), katman).copy()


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
            _guvenli_yaz(yol.replace(".geojson", ".graphml"), lambda g: ox.save_graphml(G, g))
            gdf = ox.graph_to_gdfs(ox.convert.to_undirected(G), nodes=False).reset_index()
            sutunlar = ["geometry", "highway", "name", "length"]
        else:
            gdf = _indir(lambda: ox.features_from_point(merkez, tags=KATMANLAR[katman], dist=dist)).reset_index()
            sutunlar = ["geometry", "name"] + list(KATMANLAR[katman])
            if katman == "bina":
                sutunlar += ["building:levels", "height", "amenity"]
    except VeriYok:
        print(f"  bu alanda kayıt yok: {katman}")
        with open(yol + ".yok", "w", encoding="utf-8") as fh:
            fh.write(f"{pd.Timestamp.now():%Y-%m-%d}")
        return _bos()
    except RuntimeError:
        print(f"⚠ {katman} indirilemedi: sunucular yanıt vermedi. Sonuçlar bu katman olmadan eksik kalır; ka.veri_hazirla ile yeniden deneyin.")
        return _bos()
    gdf = gdf[[c for c in sutunlar if c in gdf.columns]].copy()
    for c in gdf.columns:
        if c != "geometry":
            gdf[c] = gdf[c].apply(lambda v: ", ".join(map(str, v)) if isinstance(v, list) else v)
    _guvenli_yaz(yol, lambda g: gdf.to_file(g, driver="GeoJSON"))
    return gdf


def yenile(alan, dist, katmanlar):
    """Önbellekteki katmanları siler; sonraki çağrıda güncel veri iner. 'dem' verilirse Vs30 türevleri de silinir."""
    if "dem" in katmanlar:
        for f in (f"{CIKTI}/{alan}/qgis/{alan}_{dist}_zemin_sinifi.geojson", f"{CIKTI}/{alan}/tablo/{alan}_{dist}_vs30.csv"):
            if os.path.exists(f):
                os.remove(f)
                print("silindi:", f)
    for k in katmanlar:
        for uz in ("geojson", "graphml", "tif", "geojson.yok"):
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
        p = gdf.to_crs(_crs_g(gdf))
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
        p = gdf.to_crs(_crs_g(gdf))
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
        folium.TileLayer(url, attr=f"Esri | {ATIF}", name=ad, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[ad], show=(ad == "Açık gri")).add_to(m)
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
import matplotlib.cm, matplotlib.lines, matplotlib.patches  # noqa: E401
import matplotlib.patheffects as _pe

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
    "24x36": (609.6, 914.4, "mm"),  # satış ölçüleri (inç)
    "18x24": (457.2, 609.6, "mm"),
    "16x20": (406.4, 508.0, "mm"),
    "11x14": (279.4, 355.6, "mm"),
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
    if ad in ("isi", "bitki", "su", "gunes"):   # uydu/hidroloji/güneş raster zemini + ince kent ağı
        z = {"isi": "#1f2430", "bitki": "#efe7d4", "su": "#f2efe8", "gunes": "#1c1830"}[ad]
        cizgi = "#f2ede4" if ad in ("isi", "gunes") else "#2b2723"
        c = [("yol:sokak", "cizgi", dict(color=cizgi, lw=0.14, alpha=0.55)),
             ("yol:cadde", "cizgi", dict(color=cizgi, lw=0.32, alpha=0.75)),
             ("yol:arter", "cizgi", dict(color=cizgi, lw=0.65, alpha=0.9))]
        if ad == "gunes":
            c = [("su", "alan", dict(fc="#121020"))] + [(k_, t_, {**s_, "alpha": s_["alpha"] * 0.5}) for k_, t_, s_ in c]
        elif ad != "su":
            c = [("su", "alan", dict(fc="#3c78b4" if ad == "bitki" else "#2b3a4f"))] + c
        return z, c, {"isi": "#d9d2c5", "gunes": "#2b2350"}.get(ad, "#5d574f"), False, False
    raise ValueError(f"Tema yok: {ad}. Seçenekler: pafta, monokrom, gece, nolli, topo, eskiz, zemin, isi, bitki, su")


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
    utm = _metrik_crs(*merkez)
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
    if tema in ("isi", "bitki", "su", "gunes"):
        atif = f"{ATIF} | " + _raster_tema_ciz(ax, alan, yer, dist, tema, renk, olcek)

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
    fig.savefig(f"{ad}.png", dpi=_dpi(fig), facecolor=zemin)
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

    tema         : pafta | monokrom | gece | nolli | topo | eskiz | zemin | isi (yüzey sıcaklığı) |
                   bitki (NDVI) | su (HAND, drenaja göre yükseklik) | gunes (21 Mart güneşlenme saati) |
                   golge (→ golge_poster, renk = palet adı) |
                   sirt (→ sirt_cizgileri, renk = palet adı)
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
    if tema == "golge":
        return golge_poster(alan, yer, dist, palet=renk or "maket", format=format, kenar=kenar, onizleme=onizleme)
    if tema == "sirt":
        return sirt_cizgileri(alan, yer, dist, palet=renk or "gece", format=format, onizleme=onizleme)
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
    """Yükseklik modelini indirir (Türkiye'de TUREF/TM3, dışında UTM; 30 m), önbelleğe alır → (z, transform, crs)."""
    import rasterio
    from rasterio.merge import merge
    from rasterio.warp import reproject, Resampling, calculate_default_transform
    yol = _vy(alan, dist, "dem", "tif")
    if os.path.exists(yol) and ("dem", yol) not in _SAGLAM and _saglam(yol):
        _SAGLAM.add(("dem", yol))
    if os.path.exists(yol):
        with rasterio.open(yol) as d:
            eski = d.crs
        if eski is None or eski.to_epsg() != _metrik_crs(*konum(yer)).to_epsg():
            os.remove(yol)
            for f in os.listdir(f"{VERI}/{alan}"):       # DEM'den türeyen önbellekler
                if f.startswith(f"{alan}_{dist}_") and any(k in f for k in ("hand", "drenaj", "svf_arazi")):
                    os.remove(f"{VERI}/{alan}/{f}")
            print("Yükseklik modeli ulusal metrik sisteme (TUREF/TM) göre yeniden hazırlanıyor.")
    if not os.path.exists(yol):
        _dem_buyukten(alan, yer, dist, yol)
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
        utm = _metrik_crs(*merkez)
        dtr, W, H = calculate_default_transform(kcrs, utm, mozaik.shape[2], mozaik.shape[1],
                                                left=w, bottom=s_, right=e, top=n, resolution=30)
        out = np.full((H, W), np.nan, dtype="float32")
        reproject(mozaik[0].astype("float32"), out, src_transform=tr, src_crs=kcrs,
                  dst_transform=dtr, dst_crs=utm, resampling=Resampling.bilinear, dst_nodata=np.nan)
        if np.isfinite(out).mean() < 0.5:
            raise RuntimeError("Yükseklik modeli eksik indi; bağlantıyı denetleyip yeniden deneyin.")
        _raster_yaz(yol, out, dtr, utm, kaynak=DEM_ATIF)
    return _raster_oku(yol)[:3]


def _dem_buyukten(alan, yer, dist, yol):
    """Aynı merkezli daha geniş yükseklik modeli varsa pencereyi ondan keser."""
    import rasterio
    from rasterio.windows import Window
    if not os.path.isdir(f"{VERI}/{alan}"):
        return
    crs = _metrik_crs(*konum(yer))
    x, y = gpd.GeoSeries(gpd.points_from_xy(*zip(konum(yer)[::-1])), crs=4326).to_crs(crs).iloc[0].coords[0]
    aday = sorted(int(m.group(1)) for f in os.listdir(f"{VERI}/{alan}") if (m := _re.match(rf"{_re.escape(alan)}_(\d+)_dem\.tif$", f)))
    for D in (q for q in aday if q > dist):
        try:
            with rasterio.open(_vy(alan, D, "dem", "tif")) as d:
                b_, t, g = d.bounds, d.transform, dist * 1.12
                if d.crs is None or d.crs.to_epsg() != crs.to_epsg() or x - g < b_.left or x + g > b_.right or y - g < b_.bottom or y + g > b_.top:
                    continue
                c0, r0 = int((x - g - t.c) / t.a), int((t.f - y - g) / t.a)
                p = Window(c0, r0, min(int(2 * g / t.a) + 2, d.width - c0), min(int(2 * g / t.a) + 2, d.height - r0))
                a, pt = d.read(1, window=p), d.window_transform(p)
        except Exception:
            continue
        if np.isfinite(a).mean() > 0.95:
            _raster_yaz(yol, a, pt, crs, kaynak=DEM_ATIF)
            print(f"yükseklik modeli: {D} m'lik önbellekten kesildi")
            return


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
    utm = _crs_g(d)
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
    utm = _metrik_crs(*merkez)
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
    fig.savefig(f"{ad}.png", dpi=_dpi(fig), facecolor=zemin)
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
    utm = _metrik_crs(*merkez)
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
        folium.TileLayer(url, attr=f"Esri | {ATIF} | {NUFUS_ATIF}", name=ad, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[ad], show=(ad == "Açık gri")).add_to(m)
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


def rapor(alan, yer, dist, esik=15, su_m=250, yapi_m=100, hex_boyut=250, baslik=None, hazirlayan=None,
          SDS=None, Mw=7.5, vs30_olcum=False, kapsam="temel", uydu=True, senaryo_m=2.0, Ss=None, S1=None,
          zemin_sinifi=None, pdf=True, goster=True):
    """Teknik rapor (A4 PDF + HTML) → cikti/<alan>/rapor/ ; ham hesap çıktıları *_hesap_gunlugu.txt dosyasındadır.

    kapsam="temel": çalışma alanı, arazi, zemin (varsa sondaj, sıvılaşma, şişme, çökme)
    kapsam="tam"  : + deprem, su, bitki/sıcaklık/güneş, yapılaşma, donatı erişimi, birleşik değerlendirme ve öneriler
    hazirlayan: kapakta görünen ad · Ss, S1, zemin_sinifi: AFAD TDTH değerleri (TBDY spektrumu ve SDS)
    vs30_olcum=True: Vs30 kestirimi yayımlanmış ölçümlerle karşılaştırılır.
    """
    import importlib
    import sys
    import rapor_sunum
    importlib.reload(rapor_sunum)
    yol = rapor_sunum.uret(sys.modules[__name__], alan, yer, dist, kapsam=kapsam, uydu=uydu, baslik=baslik, hazirlayan=hazirlayan,
                           esik=esik, su_m=su_m, yapi_m=yapi_m, boyut=hex_boyut, SDS=SDS, Mw=Mw, Ss=Ss, S1=S1,
                           zemin_sinifi=zemin_sinifi, vs30_olcum=vs30_olcum, senaryo_m=senaryo_m, pdf=pdf)
    if goster:
        try:
            from IPython.display import HTML, display
            with open(yol, encoding="utf-8") as f:
                display(HTML(f'<iframe srcdoc="{_html_kac(f.read())}" style="width:100%;height:760px;border:1px solid #ccc"></iframe>'))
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


KUTLE_DONEM = {1: "#7a2e24", 2: "#c25a35", 3: "#e2a35c", 4: "#8fb0a2", 5: "#3f7f8c"}
KUTLE_TASKIN = {3: "#1b3f8b", 2: "#6fa3d8", 1: "#e3b566"}


def kutle(alan, yer, dist, format="dikey", aci=30, egim=0.55, abart=1.6, kat_m=3.0,
          vurgu=None, vurgu_renk="#1f5f8b", zemin="#e9e8e4", gunes=None, veri=None, utc_fark=3, onizleme=True):
    """3D bina kütlesi posteri (Paris/Soho tarzı beyaz kütleler).

    aci   : görüş açısı (derece, kuzeye göre döndürme)
    egim  : zemin basıklığı (1 = tepeden, küçüldükçe daha eğik)
    abart : yükseklik abartması (görsel)
    vurgu : renkle öne çıkarılacak bina adları listesi (OSM 'name' içinde arama)
    gunes : ('YYYY-AA-GG', 'SS:DD') yerel saat ya da True (21 Aralık 10:00) → zemine düşen gölgeler ve güneşe
            göre aydınlatılmış cepheler
    veri  : "donem" (yerleşim yılı) | "taskin" (taskin_guven sınıfı) → kütleler veriye göre renklenir, verisizler beyaz kalır
    Not: Batman'da OSM'de kat bilgisi çoğu binada yoktur; yükseklikler taban alanından tahmin edilir.
    """
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    merkez = konum(yer)
    utm = _metrik_crs(*merkez)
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
    g_yk = g_az = None
    if gunes:
        tarih_, saat_ = (pd.Timestamp(year=pd.Timestamp.now().year, month=12, day=21), "10:00") if gunes is True else gunes
        yk_, az_, _ = gunes_konumu(*merkez, [_yerel_saat_utc(tarih_, saat_, utc_fark)])
        g_yk, g_az = float(yk_[0]), float(az_[0])
        if g_yk <= 0:
            raise ValueError(f"Güneş ufkun altında ({g_yk:.1f}°).")
        sx_, sy_ = math.sin(math.radians(g_az)), math.cos(math.radians(g_az))   # güneşe doğru yatay birim

    def ekran(x, y, z=0.0):
        xr = (x - cx) * ct - (y - cy) * st
        yr = (x - cx) * st + (y - cy) * ct
        return xr, yr * egim + z * zk, yr

    # sıralama: uzaktan yakına (yr büyükten küçüğe)
    b["derinlik"] = [ekran(*g.centroid.coords[0])[2] for g in b.geometry]
    b["veri_renk"] = None
    if veri == "donem":
        kod = _donem(_yil_nokta(yerlesim_yili(alan, yer, dist), b.geometry.centroid.x, b.geometry.centroid.y))
        b["veri_renk"] = [KUTLE_DONEM.get(int(q)) for q in kod]
    elif veri == "taskin":
        gy_ = _vy(alan, dist, "taskinguven_500doygun", "tif")
        if not os.path.exists(gy_):
            raise FileNotFoundError("Önce ka.taskin_guven(alan, yer, dist) çalıştırın.")
        a_, t_, c_, _ = _raster_oku(gy_)
        kod = np.nan_to_num(_ornekle(Katman("g", a_, t_, c_), b.geometry.centroid.x, b.geometry.centroid.y, "nearest"))
        b["veri_renk"] = [KUTLE_TASKIN.get(int(q)) for q in kod]
    elif veri:
        raise ValueError("veri: 'donem' ya da 'taskin'")
    b = b.sort_values("derinlik", ascending=False)

    ad_vurgu = [v.lower() for v in (vurgu or [])]
    yuzler, renkler = [], []
    for g, hh, ad, vr in zip(b.geometry, b["yuk"], b.get("name", pd.Series([None] * len(b), index=b.index)), b["veri_renk"]):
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
            if g_yk is not None:                                 # güneşe bakan cephe aydınlık
                isik = 0.25 + 0.75 * max(0.0, (nx_ * sx_ + ny_ * sy_) / (math.hypot(nx_, ny_) or 1))
            else:
                isik = 0.5 + 0.5 * (-nxr / (math.hypot(nxr, nyr) or 1))
            duvarlar.append(([p1[:2], p2[:2], q2[:2], q1[:2]], isik))
        for poly, isik in duvarlar:
            yuzler.append(poly)
            renkler.append(_karis(vurgu_renk if vur else "#bdbcb7", "#ffffff" if not vur else "#9cc3dc", 0.15 + 0.55 * isik)
                           if pd.isna(vr) or vur else _karis("#1c1a18", vr, 0.55 + 0.45 * isik))
        yuzler.append([ekran(x, y, hh)[:2] for x, y in dis])
        renkler.append(_karis(vurgu_renk, "#ffffff", 0.35) if vur else "#fbfbfa" if pd.isna(vr) else _karis(vr, "#ffffff", 0.22))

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
        lc = LineCollection(segs, colors="#9a9994" if not gunes else _karis(zemin, "#9a9994", 0.4), linewidths=lws,
                            zorder=1, capstyle="round")
        lc.set_gid("zemin_yol")
        ax.add_collection(lc)

    if g_yk is not None:
        gb = b[["geometry"]].assign(yukseklik_m=b["yuk"].to_numpy())
        gol = [[ekran(x, yy)[:2] for x, yy in q.exterior.coords] for q in _golge_poligonlari(gb, g_yk, g_az)
               if q is not None and q.geom_type == "Polygon"]
        pg = PolyCollection(gol, facecolors=_karis(zemin, "#2f2c28", 0.4), edgecolors="none", zorder=1.5)
        pg.set_gid("golgeler")
        ax.add_collection(pg)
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

    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_kutle_{format}" + (f"_{veri}" if veri else "") + ("_gunes" if g_yk is not None else "")
    for uz in ("svg", "pdf"):
        fig.savefig(f"{ad}.{uz}", facecolor=zemin)
    fig.savefig(f"{ad}.png", dpi=_dpi(fig), facecolor=zemin)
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
        folium.TileLayer(url, attr=f"Esri | {ATIF} | {DEM_ATIF}", name=ad, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[ad], show=(ad == "Açık gri")).add_to(m)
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
            gs = gpd.GeoSeries([geo], crs=4326)
            p = gs.to_crs(_crs_g(gs)).buffer(400).to_crs(4326).iloc[0]      # Web Mercator değil: metrik tampon
            return p, "nokta+400 m"
        except Exception:
            continue
    return None, "bulunamadı"


def vs30_kiyas(alan, yer, dist, olcum=None, sehir=None, olcek_m=900, sistem=None):
    """Vs30 topoğrafik tahminini yayımlanmış MASW ölçümleriyle kıyaslar (yöntemin bu kentteki sınırı).

    olcum: None → alanın vaka paketindeki ölçümler (Batman: 14 mahalle); ya da DataFrame/CSV:
           ad, vs30 [, enlem, boylam | x, y + sistem, kaynak]
           (enlem/boylam varsa nokta çevresi 150 m, yoksa mahalle sınırı kullanılır)
    → GeoDataFrame: ölçülen ve tahmin Vs30, TBDY sınıfları, oran, uyum
    """
    from rasterio.features import geometry_mask
    if olcum is None:
        p = vaka(yer)
        if not p or not p.get("vs30_olcum"):
            print("Bu konum için yayımlanmış Vs30 ölçüm paketi yok. Kendi ölçümlerinizi olcum= ile verin "
                  "(sütunlar: ad, vs30 ve varsa enlem/boylam ya da x/y + sistem).")
            return gpd.GeoDataFrame(columns=["ad", "olculen_vs30", "tahmin_vs30", "uyum"], geometry=[], crs=4326)
        sehir = sehir or p["sehir"]
        satir = [{"ad": a, "vs30": float(np.median(v)), "profil": len(v), "aralik": f"{min(v):.0f}–{max(v):.0f}",
                  "kaynak": k, "guven": gv} for a, v, k, gv in p["vs30_olcum"]]
        o = pd.DataFrame(satir)
    else:
        o = olcum.copy() if isinstance(olcum, pd.DataFrame) else _tablo_oku(olcum, ["vs30", "enlem", "boylam", "x", "y"])
        o = _konum_tamamla(o, sistem)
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
            gs = gpd.GeoSeries(gpd.points_from_xy([r["boylam"]], [r["enlem"]]), crs=4326)
            geo = gs.to_crs(_crs_g(gs)).buffer(150).to_crs(4326).iloc[0]
            tur = "nokta+150 m"
        else:
            geo, tur = _mahalle_alani(r["ad"], sehir or "Türkiye")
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


def sondaj(alan, yer=None, dist=None, yol=None, grafik=True, sistem=None):
    """Sondaj tablosunu okur; kuyu başına (N60)30, TBDY sınıfı, YASS; Vs30 ön tahminiyle karşılaştırır.

    yol   : CSV veya Excel (varsayılan veri/<alan>/<alan>_sondaj.csv). → kuyu GeoDataFrame
    sistem: konum enlem/boylam yerine x/y (raporlardaki projeksiyonlu koordinat) ise, ör. "ED50/TM42"
    """
    yol = yol or f"{VERI}/{alan}/{alan}_sondaj.csv"
    if not os.path.exists(yol):
        raise FileNotFoundError(f"Sondaj dosyası yok: {yol} — önce ka.sondaj_sablon('{alan}') ile şablon oluşturun.")
    t = _tablo_oku(yol, ["enlem", "boylam", "x", "y", "derinlik_m", "N", "yass_m", "CE", "CB", "CS", "CR"])
    t = _konum_tamamla(t, sistem)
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
              dts=None, pga_g=None, vs_profil=None, grafik=True, sistem=None, Ss=None, zemin_sinifi=None):
    """Zemin sıvılaşması tetiklenme değerlendirmesi — TBDY 2018 16.6 ve Ek 16B (SPT) + Andrus ve Stokoe (Vs).

    alan: veri/<alan>/<alan>_sondaj.csv okunur (sondaj şablonu + isteğe bağlı IDI, PI, kil_yuzde, gamma, Vs)
    veri: alan yerine DataFrame ya da CSV/Excel yolu
    SDS: kısa periyot tasarım spektral ivme katsayısı (AFAD TDTH, DD-2) — ya da Ss + zemin_sinifi verin:
         SDS = Ss·Fs (TBDY Tablo 2.1, doğrusal enterpolasyon)
    Mw: tasarım depremi moment büyüklüğü (varsayılan 7,5: CM ≈ 1, güvenli yanda)
    yass_m: CSV'de yass_m yoksa kullanılacak yeraltı suyu derinliği
    gamma / gamma_doygun: birim hacim ağırlık kN/m³ (satırda gamma varsa o kullanılır; doygun verilmezse gamma)
    dts: Deprem Tasarım Sınıfı (4 ise 16.6.6 muafiyetleri uygulanır)
    pga_g: amax'ı elle vermek için (varsayılan TBDY: 0,4·SDS)
    vs_profil: MASW profili [(üst_m, alt_m, Vs), ...] — satırda Vs yoksa derinliğe göre atanır
    → (deneyler, kuyular) DataFrame'leri; alan verilirse tablo/ klasörüne CSV ve FS–derinlik grafiği yazılır.
    """
    if SDS is None and Ss is not None:
        if zemin_sinifi is None:
            raise ValueError("Ss ile birlikte zemin_sinifi (ZA–ZE) verin: SDS = Ss·Fs (TBDY 2018 Tablo 2.1).")
        fs_, _ = zemin_katsayilari(Ss, None, zemin_sinifi)
        SDS = Ss * fs_
        print(f"SDS = Ss·Fs = {Ss}·{fs_:.3f} = {SDS:.3f} (TBDY 2018 Tablo 2.1, {str(zemin_sinifi).upper()})")
    if SDS is None:
        raise ValueError("SDS gerekli: AFAD TDTH (tdth.afad.gov.tr) → koordinat, DD-2, zemin sınıfı → SDS; "
                         "ya da Ss ve zemin_sinifi. Örnek: ka.sivilasma('batman', Ss=0.868, zemin_sinifi='ZD')")
    if veri is None:
        if alan is None:
            raise ValueError("alan ya da veri verin.")
        veri = f"{VERI}/{alan}/{alan}_sondaj.csv"
        if not os.path.exists(veri):
            raise FileNotFoundError(f"Sondaj dosyası yok: {veri} — önce ka.sondaj_sablon('{alan}').")
    sayisal = ["derinlik_m", "N", "yass_m", "CE", "CB", "CS", "CR", "IDI", "PI", "kil_yuzde", "gamma", "Vs",
               "enlem", "boylam"]
    t = veri.copy() if isinstance(veri, pd.DataFrame) else _tablo_oku(veri, sayisal + ["x", "y"])
    t = _konum_tamamla(t, sistem)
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


def obruk(alan, yer, dist, dogrultu=None, koridor_m=150, uzunluk_m=1500, su_m=250):
    """Çökme inceleme önceliği bölgeleri → GeoDataFrame (öncelik: yüksek/orta).

    dogrultu  : çökme dizilimi azimutu (derece). Verilmezse alanın vaka paketinden alınır (Batman: 315°,
                K40–50B); paket yoksa doğrultusuz, noktaların çevresinde 2×koridor_m yarıçaplı alan kullanılır
    koridor_m : hattın iki yanındaki tampon; uzunluk_m: her noktadan iki yöne hat uzunluğu
    su_m      : su yapısına bu mesafedeki koridor kesimleri 'yüksek' öncelik
    """
    from shapely.geometry import LineString
    n = _cokme_noktalari(alan, yer, dist)
    if not len(n):
        print("Bilinen çökme noktası yok. ka.obruk_sablon(alan) ile şablonu oluşturup koordinatları girin.")
        return _bos()
    utm = _crs_g(n)
    nu = n.to_crs(utm)
    if dogrultu is None:
        p = vaka(yer)
        dogrultu = p.get("obruk_dogrultu") if p else None
        if dogrultu is not None:
            print(f"Doğrultu vaka paketinden: {p['ad']} → {dogrultu}°")
    if dogrultu is None:
        print("Bu bölge için çökme doğrultusu bilinmiyor: noktaların çevresi kullanıldı (dogrultu= ile verin).")
        geo = nu.buffer(2 * koridor_m)
    else:
        a = math.radians(dogrultu)
        dx, dy = math.sin(a) * uzunluk_m, math.cos(a) * uzunluk_m
        geo = gpd.GeoSeries([LineString([(p.x - dx, p.y - dy), (p.x + dx, p.y + dy)]) for p in nu.geometry],
                            crs=utm).buffer(koridor_m)
    koridor = geo.union_all() if hasattr(geo, "union_all") else geo.unary_union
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
    print(f"{len(n)} bilinen çökme noktası | doğrultu {dogrultu if dogrultu is not None else '—'}° | koridor ±{koridor_m} m | "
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
        folium.TileLayer(url, attr=f"Esri | {ATIF}", name=ad, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[ad], show=(ad == "Uydu")).add_to(m)
    renk = {"yüksek": "#b2182b", "orta": "#f4a582"}
    for o, g in oncelik.groupby("oncelik"):
        g.explore(m=m, color=renk.get(o, "#999"), style_kwds={"fillOpacity": 0.35, "weight": 1}, name=f"öncelik: {o}")
    n = oncelik.attrs.get("noktalar")
    if n is not None and len(n):
        n.explore(m=m, color="#6b2c91", marker_kwds={"radius": 6}, name="bilinen çökmeler")
    folium.LayerControl().add_to(m)
    return m


# ================================================================ ALTYAPI: KOORDİNAT, VAKA PAKETİ, UYDU VERİSİ
# ---------------------------------------------------------------- koordinat dönüştürme
# Etüt raporlarındaki projeksiyonlu koordinatlar (ED50 veya ITRF96, 3° TM ya da UTM) enlem/boylama çevrilir.
# Türk ölçme geleneğinde X = yukarı (kuzey), Y = sağa (doğu) değerdir; sütun büyüklüğünden otomatik tanınır.
KOORD_SISTEM = {**{f"ITRF96/TM{d}": 5253 + (d - 27) // 3 for d in range(27, 46, 3)},
                **{f"TUREF/TM{d}": 5253 + (d - 27) // 3 for d in range(27, 46, 3)},
                **{f"ED50/TM{d}": 2319 + (d - 27) // 3 for d in range(27, 46, 3)},
                **{f"ED50/UTM{z}": 23000 + z for z in range(35, 39)},
                **{f"WGS84/UTM{z}": 32600 + z for z in range(35, 39)}}


def koordinat_cevir(veri, sistem, x="x", y="y"):
    """Projeksiyonlu koordinatları enlem/boylama çevirir → enlem, boylam sütunları eklenmiş tablo.

    sistem: "ED50/TM42", "ITRF96/TM42", "ED50/UTM37", "WGS84/UTM37" … ya da EPSG numarası.
    x, y  : koordinat sütunları. Kuzey (~4 000 000) ve doğu (~500 000) değerleri büyüklüğünden tanınır.
    """
    from pyproj import Transformer
    t = veri.copy() if isinstance(veri, pd.DataFrame) else _tablo_oku(veri, [x, y])
    epsg = sistem if isinstance(sistem, int) else KOORD_SISTEM.get(str(sistem).upper().replace(" ", ""))
    if epsg is None:
        raise ValueError(f"Sistem tanınmadı: {sistem}. Seçenekler: {', '.join(sorted(KOORD_SISTEM))} ya da EPSG numarası.")
    a, b = pd.to_numeric(t[x], errors="coerce"), pd.to_numeric(t[y], errors="coerce")
    # doğu değeri (TM/UTM) her zaman < 1 000 000, Türkiye'de kuzey değeri > 3 500 000: büyük olan kuzeydir
    x_kuzey = a > b
    kuzey, dogu = a.where(x_kuzey, b), b.where(x_kuzey, a)
    if x_kuzey.all():
        print(f"'{x}' kuzey (yukarı), '{y}' doğu (sağa) değeri olarak okundu (Türk ölçme geleneği).")
    elif (~x_kuzey).all():
        print(f"'{x}' doğu (sağa), '{y}' kuzey (yukarı) değeri olarak okundu.")
    else:
        print(f"⚠ Satırların bir kısmında x/y sırası farklı ({int(x_kuzey.sum())}/{len(t)} satırda x kuzey); "
              "her satır değer büyüklüğüne göre okundu — kaynağı kontrol edin.")
    lon, lat = Transformer.from_crs(epsg, 4326, always_xy=True).transform(dogu.to_numpy(), kuzey.to_numpy())
    t["enlem"], t["boylam"] = np.round(lat, 7), np.round(lon, 7)
    return t


def _konum_tamamla(t, sistem=None):
    """Tabloda enlem/boylam yoksa x/y + sistem ile tamamlar."""
    if {"enlem", "boylam"} <= set(t.columns) and t["enlem"].notna().any():
        return t
    if {"x", "y"} <= set(t.columns):
        if sistem is None:
            raise ValueError("Tabloda x/y var ama enlem/boylam yok: sistem='ED50/TM42' gibi koordinat sistemini verin.")
        return koordinat_cevir(t, sistem)
    return t


# ---------------------------------------------------------------- vaka paketleri
# Kodda şehre özgü sabit tutulmaz. Bir şehre ait yayımlanmış ölçümler ve bölgesel parametreler bir pakette
# durur; çalışma alanının merkezi paketin sınırındaysa kullanılır. Yeni şehir = yeni paket (kod değişmez).
# Gülsever (2024) YL tezi, Dicle Üniv., Tablo 3.7, 3.9, 3.12 (Batman Belediyesi zemin etüdü, Ocak–Şubat 2022; İluh Deresi boyu).
# Koordinat: ITRF96 / 3° DOM 42 (EPSG:5258). Kaynakta "SK-9" iki kez yazılı; sıradan ve şekilden ilki SK-8 kabul edildi.
# SPT yalnız 3,5–6,5 m'de var (kuyular 20 m); SK-5 ve SK-8'de SPT verilmemiş. Kuyularda yeraltı suyuna rastlanmamış, ama aynı tezin
# jeoloji bölümü suyun yüzeye çok yakın olduğunu yazıyor: çelişki nedeniyle yass_m boş bırakıldı.
KUYU_GULSEVER = {"SK-1": (423995.34, 4193037.94), "SK-2": (424000.57, 4193049.52), "SK-3": (423786.14, 4193086.17),
                 "SK-4": (423772.88, 4193091.68), "SK-5": (423564.17, 4193253.52), "SK-6": (423559.30, 4193240.41),
                 "SK-7": (423109.32, 4193540.73), "SK-8": (423102.97, 4193529.61), "SK-9": (422613.43, 4193962.31),
                 "SK-10": (422605.07, 4193950.10)}
# kuyu, derinlik, N30, CR, USCS, No.200 geçen %, PI
SPT_GULSEVER = [("SK-1", 3.5, 19, .75, "CL", 85.98, 13.3), ("SK-1", 5.0, 21, .85, "CL", 98.27, 13.6), ("SK-1", 6.5, 56, .95, "CL", 95.67, 15.6),
                ("SK-2", 4.0, 26, .85, "GM", 35.37, None), ("SK-3", 3.5, 20, .75, "CL", 58.06, 19.3), ("SK-3", 5.0, 15, .85, "CL", 76.06, 16.3),
                ("SK-3", 6.5, 50, .95, "CL", None, None), ("SK-4", 3.5, 23, .75, "CL", 95.55, 16.0), ("SK-4", 5.0, 5, .85, "CL", 96.06, 15.0),
                ("SK-6", 3.5, 18, .75, "CL", 96.80, 13.5), ("SK-6", 5.0, 11, .85, "CL", 87.37, 15.6), ("SK-7", 4.0, 13, .85, "GM", 36.21, None),
                ("SK-7", 6.5, 9, .95, "CL", 98.72, 14.6), ("SK-9", 4.5, 13, .85, "CL", 52.35, 14.3), ("SK-10", 4.5, 13, .85, "GM", 23.65, None)]
# kuyu, derinlik, su içeriği, LL, PL, PI, No.200 geçen %  (kıvam limiti olan numuneler)
LAB_GULSEVER = [("SK-1", 3.0, 23.29, 36.8, 21.1, 15.7, 81.84), ("SK-1", 5.0, 21.25, 35.9, 22.3, 13.6, 98.27), ("SK-1", 6.0, 20.13, 38.5, 22.3, 16.3, 96.83),
                ("SK-2", 3.0, 17.24, 36.8, 20.6, 16.3, 95.54), ("SK-3", 3.0, 23.82, 34.5, 21.2, 13.3, 51.91), ("SK-3", 5.0, 21.74, 37.5, 21.3, 16.3, 76.06),
                ("SK-4", 3.0, 19.15, 36.2, 21.2, 15.0, 79.46), ("SK-4", 5.0, 22.56, 37.5, 22.5, 15.0, 96.06), ("SK-6", 5.0, 23.91, 36.9, 21.3, 15.6, 87.37),
                ("SK-7", 3.0, 21.04, 35.7, 21.9, 13.8, 94.26), ("SK-7", 5.5, 28.80, 36.9, 21.6, 15.3, 97.80), ("SK-9", 5.5, 20.95, 37.5, 23.2, 14.3, 64.29),
                ("SK-10", 3.0, 22.94, 38.8, 23.6, 15.2, 97.57)]
# 2006 seli, resmî hasarlı yapı sayıları (Bayındırlık İl Müd.; Gülsever 2024, Tablo 3.1): (ağır, orta), konut + sundurma + iş yeri
HASAR_2006 = {"19 Mayıs": (225, 29), "Akyürek": (80, 12), "Bayındır": (5, 0), "Beşevler": (12, 8), "Çamlıca": (8, 0), "Çamlıtepe": (4, 0),
              "Çarşı": (36, 1), "Çay": (25, 5), "Hilal": (1, 0), "Huzur": (25, 0), "Hürriyet": (59, 3), "İluh": (112, 7), "Karşıyaka": (209, 29),
              "Kısmet": (46, 1), "Kültür": (0, 2), "Petrol": (25, 6), "Petrolkent": (77, 50), "Pınarbaşı": (0, 1), "Seyitler": (1, 0),
              "Şirinevler": (0, 1), "Yavuzselim": (1, 0), "Yeşiltepe": (124, 9)}

VAKALAR = {
    "batman": {
        "ad": "Batman kent merkezi",
        "sinir": (40.95, 37.78, 41.32, 37.98),            # boylam_min, enlem_min, boylam_max, enlem_max
        "sehir": "Batman",
        "vs30_olcum": VS30_OLCUM_BATMAN,
        "obruk_dogrultu": 315,      # çökme dizilimi KB (K40–50B): Eren ve diğ. (2012); Törk, Kürçer ve Akgöz (2012)
        "yeraltisuyu_not": ("Kent merkezinde yeraltı suyu sınırlı hacimli, mevsimsel askıda kum akiferlerinde "
                            "görülebilir; Aralık–Nisan beslenir, yazın çekilir (Eren 2019, Tılmerç). Batman Çayı "
                            "alüvyonunda YASS 9–10 m, Lahti formasyonu alanlarında 25–30 m (Aydın 2019, DSİ verisine dayalı)."),
        # AFAD değeri girilene kadar: yayımlanmış tek nokta SDS = 0,485 (E. Alpaslan 2025); zemin sınıfı ZC ya da ZD kabulüyle Ss
        "Ss_kestirim": (0.313, 0.373),
        "yagis_kayit": {"mm": 69.5, "ilk": 1952, "son": 2025, "kaynak": "MGM Batman, günlük en yüksek yağış (20.11.2023)"},
        "kanal": {"kapasite": 151.0, "havza_km2": 150.0, "ad": "İluh Deresi kanalı (proje debisi 151 m³/s; dergipark 70302, BLBIP 2001)"},
        "taskin_olay": {"ad": "İluh Deresi, 31 Ekim–1 Kasım 2006", "debi": 450.0, "havza_km2": 316.0, "alan_ha": 150,
                        "bina": 4000, "nufus": 40000, "kaynak": "NWSA 4A (2010), İluh Deresi taşkın riski; HEC-RAS sonucu"},
        "sondaj": {"kuyu": KUYU_GULSEVER, "spt": SPT_GULSEVER, "lab": LAB_GULSEVER, "epsg": 5258, "kaynak": "Gülsever (2024) YL tezi, Dicle Üniv."},
        "mahalle_hasar": {"ad": "2006 seli, resmî hasar kaydı", "veri": HASAR_2006, "kaynak": "Gülsever (2024), Tablo 3.1"},
        # merkez ilçe toplamı (köyler dahil): kent içi eksik bundan küçüktür, sınama bu yüzden temkinlidir
        "resmi_tesis": {"okul": {"sayi": 174, "kaynak": "İl Milli Eğitim Müdürü açıklaması, Batman Gazetesi (2025): merkezde 97 ilkokul, 77 ortaokul (köyler dahil)"}},
        # nüfus: 1990 ve 2000 için yayınlar farklı sayı veriyor (147.347/168.779; 246.678/272.787); Tablo 1'deki sayım değerleri alındı
        "kent_gelisim": {"dist": 7000, "alan_ha": {1985: 1033, 2016: 2763},
                         "nufus": {1985: 110036, 1990: 147347, 2000: 246678, 2010: 325020},
                         "mahalle": [["İluh", "Çarşı", "Kısmet", "Aydınlıkevler", "19 Mayıs", "Petrol"], ["Sağlık", "Bağlar", "Gap"],
                                     ["Petrolkent", "Seyitler", "Güneykent"]],
                         "kaynak": "dergipark 556266 (Landsat 1985/2016 alanları); Sunkar ve Tonbul (2010), kuruluş dönemleri"},
        "kaynaklar": ["Can (2021) ve Şekho (2023) YL tezleri — MASW Vs30",
                      "E. Alpaslan (2025) YL tezi — sıvılaşma kıyas vakası",
                      "Tutuş, Akgül ve Alpaslan (2021) — şişme",
                      "Eren (2019) YL tezi — Tılmerç sondajları ve yeraltı suyu",
                      "Aydın (2019) YYÜ Tar. Bil. Derg. 29(1) — il su kaynakları"],
    },
}


def vaka(yer):
    """Çalışma alanının merkezini içeren vaka paketi (yoksa None)."""
    lat, lon = konum(yer)
    for ad, p in VAKALAR.items():
        x0, y0, x1, y1 = p["sinir"]
        if x0 <= lon <= x1 and y0 <= lat <= y1:
            return {"kod": ad, **p}
    return None


def vaka_verisi_yukle(alan, yer):
    """Vaka paketindeki yayımlanmış sondaj ve laboratuvar verisini veri/<alan>/ klasörüne yazar; var olan dosyaya dokunmaz."""
    from pyproj import Transformer
    s_ = (vaka(yer) or {}).get("sondaj")
    if not s_:
        print("Bu konum için yayımlanmış sondaj verisi paketi yok.")
        return []
    don = Transformer.from_crs(s_["epsg"], 4326, always_xy=True)
    kn = {k: don.transform(*v) for k, v in s_["kuyu"].items()}
    spt = pd.DataFrame([{"kuyu": k, "enlem": round(kn[k][1], 6), "boylam": round(kn[k][0], 6), "derinlik_m": z, "N": n, "zemin": u, "yass_m": None,
                         "CE": 1.1, "CB": 1.0, "CS": 1.0, "CR": cr, "IDI": f, "PI": pi} for k, z, n, cr, u, f, pi in s_["spt"]])
    lab = pd.DataFrame(s_["lab"], columns=["kuyu", "derinlik_m", "w", "LL", "PL", "PI", "gecen200"])
    os.makedirs(f"{VERI}/{alan}", exist_ok=True)
    yazilan = []
    for ad, t in (("sondaj", spt), ("lab", lab)):
        yol = f"{VERI}/{alan}/{alan}_{ad}.csv"
        if os.path.exists(yol):
            print(f"{alan}_{ad}.csv zaten var; dokunulmadı.")
        else:
            t.to_csv(yol, index=False, encoding="utf-8-sig")
            yazilan.append(yol)
    if yazilan:
        print(f"Yazıldı: {', '.join(os.path.basename(y) for y in yazilan)} · {spt['kuyu'].nunique()} kuyuda {len(spt)} SPT, {len(lab)} kıvam limiti · {s_['kaynak']}")
        print("⚠ SPT yalnız 3,5–6,5 m derinliktedir; üst 30 m ortalamasına dayanan zemin sınıfı bu veriyle kesinleşmez. Yeraltı suyu derinliği kaynakta çelişkili, boş bırakıldı.")
    return yazilan


# ---------------------------------------------------------------- ortak ızgara ve raster yardımcıları
from dataclasses import dataclass as _dataclass


@_dataclass
class Katman:
    """Çalışma karesine oturtulmuş raster katman (metrik CRS)."""
    ad: str
    dizi: object
    transform: object
    crs: object
    birim: str = ""
    kaynak: str = ""
    tablo: object = None

    @property
    def kapsam(self):
        H, W = self.dizi.shape
        t = self.transform
        return (t.c, t.c + W * t.a, t.f + H * t.e, t.f)


def _izgara(yer, dist, res):
    """Çalışma karesi için hedef ızgara → (transform, (satır, sütun), crs, (cx, cy))."""
    from rasterio.transform import from_origin
    from pyproj import Transformer
    lat, lon = konum(yer)
    crs = _metrik_crs(lat, lon)
    cx, cy = Transformer.from_crs(4326, crs, always_xy=True).transform(lon, lat)
    n = int(math.ceil(2 * dist / res))
    return from_origin(cx - dist, cy + dist, res, res), (n, n), crs, (cx, cy)


def _raster_yaz(yol, a, tr, crs, **etiket):
    _guvenli_yaz(yol, lambda g: _raster_yaz_(g, a, tr, crs, etiket))


def _raster_yaz_(yol, a, tr, crs, etiket):
    import rasterio
    with rasterio.open(yol, "w", driver="GTiff", height=a.shape[0], width=a.shape[1], count=1, dtype=a.dtype,
                       crs=crs, transform=tr, compress="deflate",
                       nodata=np.nan if np.issubdtype(a.dtype, np.floating) else 0) as d:
        d.write(a, 1)
        if etiket:
            d.update_tags(**{k: str(v) for k, v in etiket.items()})


def _raster_oku(yol):
    import rasterio

    def oku():
        with rasterio.open(yol) as d:
            return d.read(1), d.transform, d.crs, d.tags()
    a, tr, crs, et = _bellekten("raster", yol, oku)
    return a.copy(), tr, crs, dict(et)


def _rasterle(g, deger, tr, shape, varsayilan=0, dtype="float32", tumu=False):
    """GeoDataFrame geometrilerini ızgaraya yakar."""
    from rasterio.features import rasterize
    if not len(g):
        return np.full(shape, varsayilan, dtype=dtype)
    ciftler = list(zip(g.geometry, g[deger] if isinstance(deger, str) else [deger] * len(g)))
    return rasterize(ciftler, out_shape=shape, transform=tr, fill=varsayilan, dtype=dtype, all_touched=tumu)


def _onizle(yol, gen=520):
    try:
        from IPython.display import Image, display
        display(Image(yol, width=gen))
    except Exception:
        pass


PAFTA = {"kagit": "#fbfaf7", "murekkep": "#23262b", "ikincil": "#6d7076", "cizgi": "#cfccc4", "yol": "#ffffff", "bina": "#2b2e33", "su": "#a9c8d8"}
PAFTA_AD = {"uygunluk": "Yerleşime uygunluk ön sınıflaması", "bina_yasi": "Yerin yerleşime açıldığı dönem", "deprem_hasar": "Beklenen ağır hasar",
            "taskin_guven": "Taşkında güven düzeyi", "buyume": "Kent nereye büyüdü?", "hizmet_buyume": "Yürüme mesafesindeki hizmet",
            "sondaj_onerisi": "Sondaj yeri önerisi", "oncelik": "Öncelik düzeyi", "hand": "Dereye göre yükseklik", "yass": "Yeraltı suyu derinliği",
            "lcz": "Yerel iklim bölgeleri", "ndvi": "Bitki örtüsü", "lst": "Yaz yüzey sıcaklığı", "svf": "Gökyüzü görünürlüğü", "gunes": "Güneşlenme süresi",
            "gorunurluk": "Görünürlük", "yer_sekli": "Yer şekilleri", "z0": "Yüzey pürüzlülüğü"}


def _altlik_ciz(ax, alan, dist, crs, kapsam, bina=True, golge=True, sade=False):
    """Analiz haritasının altlığı: kabartma, su, yol, bina. Yalnız önbellekteki veriyi kullanır, indirme yapmaz.

    Kabartma, geniş alan ortalamasından arındırılır: lejant rengini kaydırmaz, yalnız dokuyu gösterir. sade: sürekli değer haritasında silik yol.
    """
    from scipy.ndimage import gaussian_filter
    from matplotlib.collections import PolyCollection
    x0, x1, y0, y1 = kapsam
    genis = x1 - x0
    dy = _vy(alan, dist, "dem", "tif")
    if golge and os.path.exists(dy):
        z, tr, zc, _ = _raster_oku(dy)
        if zc == crs:
            z = np.nan_to_num(z, nan=float(np.nanmean(z)))
            c0, c1 = max(int((x0 - tr.c) / tr.a), 0), int((x1 - tr.c) / tr.a) + 1
            r0, r1 = max(int((y1 - tr.f) / tr.e), 0), int((y0 - tr.f) / tr.e) + 1
            z = z[r0:r1, c0:c1]
            if min(z.shape) > 4:
                ve = float(np.clip(0.06 * genis / max(np.ptp(z), 1), 1, 8))
                h = 0.6 * LightSource(315, 45).hillshade(z, vert_exag=ve, dx=tr.a, dy=tr.a) + 0.4 * LightSource(225, 60).hillshade(z, vert_exag=ve, dx=tr.a, dy=tr.a)
                golge_ = np.zeros(h.shape + (4,))
                golge_[..., 3] = np.clip((gaussian_filter(h, max(z.shape) / 14) - h) * 1.1, 0, 0.24)
                ax.imshow(golge_, extent=(tr.c + c0 * tr.a, tr.c + (c0 + z.shape[1]) * tr.a, tr.f + (r0 + z.shape[0]) * tr.e, tr.f + r0 * tr.e), interpolation="bilinear", zorder=1.5)

    def oku(k):
        return getir(alan, None, dist, k).to_crs(crs) if os.path.exists(_vy(alan, dist, k)) else _bos()
    su = oku("su")
    if len(su):
        p = [np.asarray(q.exterior.coords) for g in su.geometry for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]
        ax.add_collection(PolyCollection(p, facecolors=PAFTA["su"], edgecolors="none", zorder=2))
    y = oku("yol")
    if len(y) and "sinif" in y:
        gen = {"arter": 1.5, "cadde": 0.95, "sokak": 0.45 if genis < 9000 else 0.22}
        y = y[y["sinif"].isin(list(gen) if genis < 16000 else ["arter", "cadde"])]
        kes = [(np.asarray(q.coords), gen[c]) for g, c in zip(y.geometry, y["sinif"]) for q in getattr(g, "geoms", [g]) if q.geom_type == "LineString"]
        kat = min(1.25, 6000 / genis) * (0.6 if sade else 1.0)
        if kes:
            ax.add_collection(LineCollection([a for a, _ in kes], colors=PAFTA["ikincil"], linewidths=[w * kat + 0.35 for _, w in kes], alpha=0.0 if sade else 0.3, zorder=3, capstyle="round"))
            ax.add_collection(LineCollection([a for a, _ in kes], colors=PAFTA["yol"], linewidths=[w * kat for _, w in kes], alpha=0.42 if sade else 0.88, zorder=3.1, capstyle="round"))
    if bina and genis <= 16000:
        b = oku("bina")
        p = [np.asarray(q.exterior.coords) for g in b.geometry for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]
        if p:
            ax.add_collection(PolyCollection(p, facecolors=PAFTA["bina"], edgecolors="none", alpha=0.42 if genis < 9000 else 0.3, zorder=4))


def _olcek_boyu(m):
    """Ölçek çubuğu için 1, 2, 5 katlı yuvarlak uzunluk."""
    t = 10 ** math.floor(math.log10(m))
    return max(t * q for q in (1, 2, 5) if t * q <= m)


def analiz_paftasi(alan, dist, crs, kapsam, ciz, ad, lejant=(), skala=None, baslik=None, kaynak="", bina=True, surekli=False, onizleme=True):
    """Bütün analiz haritalarının ortak paftası: kabartma altlık, analiz katmanı, yol, bina, lejant, ölçek, kuzey → PNG yolu.

    ciz(ax) analiz katmanını zorder 1–1.4 ya da 5+ ile çizer · lejant: [(tür, renk, metin)], tür: alan | çizgi | nokta
    skala: (cmap, en az, en çok, birim) sürekli değer için
    """
    from matplotlib.patches import Rectangle
    x0, x1, y0, y1 = kapsam
    W, H, sag = 8.6, 6.9, 1.95
    fig = Figure(figsize=(W, H), facecolor=PAFTA["kagit"])
    k = min((W - sag - 0.35) / (x1 - x0), (H - 0.5) / (y1 - y0))
    gw, gh = k * (x1 - x0), k * (y1 - y0)
    ax = fig.add_axes([0.2 / W, (H - gh) / 2 / H, gw / W, gh / H])
    ax.set_facecolor("#f1efe9")
    ax.set_xlim(x0, x1), ax.set_ylim(y0, y1)
    ax.set_xticks([]), ax.set_yticks([])
    for q in ax.spines.values():
        q.set(color=PAFTA["cizgi"], linewidth=0.6)
    try:
        _altlik_ciz(ax, alan, dist, crs, kapsam, bina, golge=not surekli, sade=surekli)
    except Exception as ex:                              # altlık analizin önüne geçmez
        print(f"⚠ Harita altlığı eksik ({type(ex).__name__}).")
    ciz(ax)
    ax.set_xlabel(""), ax.set_ylabel(""), ax.set_xticks([]), ax.set_yticks([])
    ax.set_xlim(x0, x1), ax.set_ylim(y0, y1)
    sx = (0.2 + gw + 0.22) / W                           # sağ sütun
    ust = ((H - gh) / 2 + gh) / H
    import textwrap
    yaz = "\n".join(textwrap.wrap(baslik or next((PAFTA_AD[q] for q in sorted(PAFTA_AD, key=len, reverse=True) if q in ad), ad), 19))
    fig.text(sx, ust, yaz, ha="left", va="top", fontsize=11, fontweight="bold", color=PAFTA["murekkep"], linespacing=1.15)
    y = ust - (0.19 * (yaz.count("\n") + 1) + 0.22) / H
    for tur, renk, metin in lejant:
        sat = textwrap.wrap(str(metin), 23) or [""]
        if tur == "alan":
            fig.add_artist(Rectangle((sx, y - 0.125 / H), 0.2 / W, 0.135 / H, facecolor=renk, edgecolor=PAFTA["cizgi"], linewidth=0.4, transform=fig.transFigure))
        elif tur == "nokta":
            fig.add_artist(_mpl.lines.Line2D([sx + 0.1 / W], [y - 0.058 / H], marker="o", ms=5.5, color=renk, mec="white", mew=0.5, ls="", transform=fig.transFigure))
        else:
            fig.add_artist(_mpl.lines.Line2D([sx, sx + 0.2 / W], [y - 0.058 / H] * 2, color=renk, lw=1.5, transform=fig.transFigure))
        fig.text(sx + 0.28 / W, y, "\n".join(sat), ha="left", va="top", fontsize=7.2, color=PAFTA["murekkep"], linespacing=1.2)
        y -= (0.125 * len(sat) + 0.085) / H
    if skala:
        cm, a, b, birim = skala
        bs = textwrap.wrap(birim, 24)
        fig.text(sx, y, "\n".join(bs), ha="left", va="top", fontsize=7.2, color=PAFTA["ikincil"], linespacing=1.2)
        y -= (0.125 * len(bs) + 0.1) / H
        cax = fig.add_axes([sx, y - 1.6 / H, 0.13 / W, 1.6 / H])
        cb = fig.colorbar(_mpl.cm.ScalarMappable(Normalize(a, b), cm), cax=cax)
        cb.outline.set_visible(False)
        cax.tick_params(labelsize=7, length=0, colors=PAFTA["murekkep"], pad=3)
    alt = (H - gh) / 2 / H
    km = "\n".join(textwrap.wrap(kaynak or ATIF, 36))
    fig.text(sx, alt, km, ha="left", va="bottom", fontsize=4.8, color=PAFTA["ikincil"], linespacing=1.25).set_gid("atif")
    alt += (0.085 * (km.count("\n") + 1) + 0.16) / H
    L = _olcek_boyu((x1 - x0) * 0.24)
    lw = L * k / W
    fig.add_artist(_mpl.lines.Line2D([sx, sx, sx + lw, sx + lw], [alt + 0.05 / H, alt, alt, alt + 0.05 / H], color=PAFTA["murekkep"], lw=0.9, transform=fig.transFigure))
    fig.text(sx, alt + 0.08 / H, f"{L / 1000:g} km" if L >= 1000 else f"{L:.0f} m", ha="left", va="bottom", fontsize=6.8, color=PAFTA["murekkep"])
    kx, ky = (W - 0.32) / W, alt
    fig.add_artist(_mpl.patches.Polygon([[kx, ky + 0.3 / H], [kx - 0.075 / W, ky], [kx, ky + 0.07 / H], [kx + 0.075 / W, ky]], closed=True, facecolor=PAFTA["murekkep"],
                                        edgecolor="none", transform=fig.transFigure))
    fig.text(kx, ky + 0.32 / H, "K", ha="center", va="bottom", fontsize=6.8, color=PAFTA["murekkep"])
    hedef = f"{_ck(alan or 'genel', 'raster')}/{ad}.png"
    fig.savefig(hedef, dpi=110 * (1 + KALITE["kat"]), facecolor=PAFTA["kagit"])
    if KALITE["pdf"]:
        fig.savefig(hedef[:-4] + ".pdf", dpi=300, facecolor=PAFTA["kagit"])
    if onizleme:
        _onizle(hedef, 820)
    return hedef


def _alan_dist(ad, alan):
    """Dosya adındaki çalışma yarıçapı ("batman_3000_ndvi" → 3000)."""
    m = _re.match(rf"{_re.escape(str(alan))}_(\d+)_", ad)
    return int(m.group(1)) if m else 0


def _kutu(g):
    """Çizilecek geometrilerin kareye tamamlanmış sınırı (x0, x1, y0, y1)."""
    a, b, c, d = g.total_bounds
    m, o, y = (a + c) / 2, (b + d) / 2, max(c - a, d - b) / 2
    return m - y, m + y, o - y, o + y


def _hizli_harita(katman, cmap, ad, vmin=None, vmax=None, kategorik=None, alan=None, onizleme=True, lejant=None, bina=None):
    """Raster katmanın analiz paftası (PNG) → yol."""
    a, bina = katman.dizi, (not kategorik) if bina is None else bina
    if kategorik:
        from matplotlib.colors import ListedColormap, BoundaryNorm
        kod = sorted(kategorik)
        cm = ListedColormap([kategorik[k] for k in kod])
        sn = [kod[0] - 0.5] + [(kod[i] + kod[i + 1]) / 2 for i in range(len(kod) - 1)] + [kod[-1] + 0.5]
        ciz = lambda ax: ax.imshow(np.where(np.isin(a, kod), a, np.nan), extent=katman.kapsam, cmap=cm, norm=BoundaryNorm(sn, cm.N), interpolation="nearest", zorder=1, alpha=0.86)
        ek = {"lejant": lejant or []}
    else:
        vmin = float(np.nanmin(a)) if vmin is None else vmin
        vmax = float(np.nanmax(a)) if vmax is None else vmax
        ciz = lambda ax: ax.imshow(a, extent=katman.kapsam, cmap=cmap, vmin=vmin, vmax=vmax, interpolation="bilinear" if np.isfinite(a).all() else "nearest", zorder=1, alpha=0.9)
        ek = {"skala": (cmap, vmin, vmax, katman.birim), "lejant": lejant or []}
    return analiz_paftasi(alan or "genel", _alan_dist(ad, alan), katman.crs, katman.kapsam, ciz, ad, kaynak=" · ".join(q for q in (katman.kaynak, ATIF) if q),
                          bina=bina, surekli=not kategorik, onizleme=onizleme, **ek)


def _hucre_harita(hx, renk, ad, alan, dist, lejant=(), skala=None, kaynak="", ust=None, onizleme=True, saydam=0.82):
    """Altıgen (ya da poligon) sonucun analiz paftası; renk: hücre başına renk dizisi · ust(ax): üstüne çizilecek ek katman."""
    def ciz(ax):
        hx.plot(ax=ax, color=list(renk), edgecolor=PAFTA["kagit"], linewidth=0.45, alpha=saydam, zorder=1.2, aspect=None)
        if ust:
            ust(ax)
    return analiz_paftasi(alan, dist, hx.crs, _kutu(hx), ciz, ad, lejant, skala, kaynak=" · ".join(q for q in (kaynak, ATIF) if q), onizleme=onizleme)


def _zonal(hx, katman, ad, istatistik="ort"):
    """Altıgen (ya da poligon) başına raster istatistiği → hx[ad]."""
    g = hx.to_crs(katman.crs)
    kim = _rasterle(g.assign(_i=np.arange(1, len(g) + 1)), "_i", katman.transform, katman.dizi.shape,
                    0, "int32", tumu=False)
    a = katman.dizi.astype("float64")
    ok = (kim > 0) & np.isfinite(a)
    n = np.bincount(kim[ok], minlength=len(g) + 1)
    if istatistik == "ort":
        t = np.bincount(kim[ok], weights=a[ok], minlength=len(g) + 1)
        v = np.where(n > 0, t / np.maximum(n, 1), np.nan)
    elif istatistik == "pay":          # 0/1 dizinin oranı
        t = np.bincount(kim[ok], weights=(a[ok] > 0).astype(float), minlength=len(g) + 1)
        v = np.where(n > 0, t / np.maximum(n, 1), np.nan)
    else:                               # min / maks
        v = np.full(len(g) + 1, np.nan)
        fonk = np.fmin if istatistik == "min" else np.fmax
        fonk.at(v, kim[ok], a[ok])
    hx[ad] = v[1:]
    return hx


# ---------------------------------------------------------------- uydu verisi (Microsoft Planetary Computer)
# Ücretsiz STAC kataloğu; hesap gerekmez (planetary-computer paketi geçici imza ekler).
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
UYDU_ATIF = {
    "s2": "Sentinel-2 L2A © Copernicus (ESA), Microsoft Planetary Computer",
    "landsat": "Landsat 8/9 C2 L2 yüzey sıcaklığı: USGS, Microsoft Planetary Computer",
    "worldcover": "ESA WorldCover 2021 v200 (CC BY 4.0), Zanaga ve diğ. (2022)",
    "jrc": "JRC Global Surface Water 1984–2020, Pekel ve diğ. (2016) Nature 540:418–422",
}


def _stac_ara(koleksiyon, bbox, tarih=None, sorgu=None, n=200):
    """STAC araması (imzalı) → öğe listesi."""
    try:
        import pystac_client
        import planetary_computer
    except ImportError:
        raise ImportError("Uydu katmanları için: !pip install pystac-client planetary-computer")
    kat = pystac_client.Client.open(PC_STAC, modifier=planetary_computer.sign_inplace)
    return list(kat.search(collections=[koleksiyon], bbox=bbox, datetime=tarih, query=sorgu,
                           max_items=n).items())


def _stac_oku(href, tr, shape, crs, yontem="nearest", kayip=None):
    """Bulut-optimize GeoTIFF'ten yalnız çalışma karesini hedef ızgaraya yeniden örnekleyerek okur."""
    import rasterio
    from rasterio.vrt import WarpedVRT
    from rasterio.enums import Resampling
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4",
                      GDAL_HTTP_RETRY_DELAY="2", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF,.tiff"):
        with rasterio.open(href) as src:
            nd = src.nodata if kayip is None else kayip
            with WarpedVRT(src, crs=crs, transform=tr, width=shape[1], height=shape[0],
                           resampling=getattr(Resampling, yontem), src_nodata=nd, nodata=nd) as v:
                a = v.read(1)
    a = a.astype("float32")
    if nd is not None:
        a[a == nd] = np.nan
    return a


def _bbox4326(yer, dist, pay=1.1):
    w, s_, e, n = ox.utils_geo.bbox_from_point(konum(yer), dist * pay)
    return [w, s_, e, n]


def _ay_araligi(yil, aylar):
    import calendar
    a0, a1 = aylar
    return f"{yil}-{a0:02d}-01/{yil}-{a1:02d}-{calendar.monthrange(yil, a1)[1]:02d}"


def _worldcover(alan, yer, dist, res=10):
    """ESA WorldCover 2021 sınıf ızgarası (10 m) → Katman (önbellekli)."""
    yol = _vy(alan, dist, f"worldcover_{res}", "tif")
    if os.path.exists(yol):
        a, tr, crs, _ = _raster_oku(yol)
        return Katman("worldcover", a, tr, crs, "sınıf", UYDU_ATIF["worldcover"])
    tr, shape, crs, _ = _izgara(yer, dist, res)
    print("İndiriliyor: ESA WorldCover 2021 (10 m)")
    ogeler = _stac_ara("esa-worldcover", _bbox4326(yer, dist))
    ogeler = sorted(ogeler, key=lambda o: o.properties.get("esa_worldcover:product_version", ""), reverse=True)
    surum = ogeler[0].properties.get("esa_worldcover:product_version") if ogeler else None
    a = np.zeros(shape, "uint8")
    for o in ogeler:
        if o.properties.get("esa_worldcover:product_version") != surum:
            continue
        b = _stac_oku(o.assets["map"].href, tr, shape, crs, "nearest", kayip=0)
        bos = a == 0
        a[bos] = np.nan_to_num(b[bos], nan=0).astype("uint8")
    _raster_yaz(yol, a, tr, crs, kaynak=UYDU_ATIF["worldcover"], surum=surum)
    return Katman("worldcover", a, tr, crs, "sınıf", UYDU_ATIF["worldcover"])


WORLDCOVER = {10: ("ağaç örtüsü", "#2f6b3a"), 20: ("çalılık", "#9a8a3a"), 30: ("çayır", "#c9d27a"),
              40: ("tarım", "#e8c56a"), 50: ("yapılaşmış", "#c0392b"), 60: ("çıplak/seyrek", "#d8cfc0"),
              70: ("kar/buz", "#f2f2f2"), 80: ("kalıcı su", "#3c78b4"), 90: ("otsu sulak alan", "#53a6a0"),
              95: ("mangrov", "#2b8a6e"), 100: ("yosun/liken", "#e3e0b6")}


# ================================================================ ARAZİ: EĞRİLER, YER ŞEKLİ, PROFİL
EGRI_NOT = ("Eğriler 30 m çözünürlüklü yüzey modelinden (DSM) üretilir: bina ve ağaç üstleri yüzeye dahildir; "
            "1/25.000 ölçeğinden ince ayrıntı vermez. Proje ölçeğinde halihazır harita kullanılır.")


def egriler(alan, yer, dist, aralik=None, ana_kat=5, yumusat=1.0, dxf=True, etiket=True):
    """Eş yükselti eğrileri → GeoDataFrame (kot, tür); GeoPackage + CAD için DXF (ulusal koordinatlarda).

    aralik : eğri aralığı (m); verilmezse rölyefe göre seçilir (30 m modelde en az 5 m önerilir)
    ana_kat: her kaçıncı eğri ana eğri (kalın, etiketli)
    yumusat: Gauss yumuşatma (hücre); kartografik eğriler için 1, ham için 0
    """
    import contourpy
    from scipy.ndimage import gaussian_filter
    from shapely.geometry import LineString
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    _, _, crs = dem(alan, yer, dist)
    zd = np.where(np.isfinite(z), z, np.nanmean(z))
    if yumusat:
        zd = gaussian_filter(zd, yumusat)
    rolyef = float(np.nanmax(zd) - np.nanmin(zd))
    if aralik is None:
        aralik = max(_egri_araligi(rolyef), 5)
    elif aralik < 5:
        print(f"⚠ {aralik} m aralık 30 m yüzey modelinde gürültü üretir; sonuç yalnız görsel amaçlıdır.")
    H, W = zd.shape
    X = x0 + (np.arange(W) + 0.5) * res
    Y = y0 - (np.arange(H) + 0.5) * res
    gen = contourpy.contour_generator(X, Y, zd, line_type=contourpy.LineType.Separate)
    seviyeler = np.arange(math.ceil(np.nanmin(zd) / aralik) * aralik, np.nanmax(zd), aralik)
    kayit = []
    for lv in seviyeler:
        ana = round(lv / aralik) % ana_kat == 0
        for c in gen.lines(lv):
            if len(c) >= 2:
                kayit.append({"kot": float(lv), "tur": "ana" if ana else "ara", "geometry": LineString(c)})
    g = gpd.GeoDataFrame(kayit, geometry="geometry", crs=crs)
    g["uzunluk_m"] = g.length.round(1)
    gpkg = f"{_ck(alan, 'qgis')}/{alan}_{dist}_egriler.gpkg"
    g.to_file(gpkg, driver="GPKG")
    epsg = crs.to_epsg()
    from pyproj import CRS as _P
    print(f"{len(g)} eğri | aralık {aralik} m, ana eğri {aralik * ana_kat} m | kot {np.nanmin(zd):.0f}–{np.nanmax(zd):.0f} m"
          f" | koordinat EPSG:{epsg} ({_P.from_user_input(crs).name})")
    print("QGIS:", gpkg)
    if dxf:
        try:
            import ezdxf
            doc = ezdxf.new("R2010")
            doc.layers.add("EGRI_ANA", color=30)
            doc.layers.add("EGRI_ARA", color=31)
            doc.layers.add("EGRI_KOT", color=30)
            msp = doc.modelspace()
            yaz_h = max(1.5, round(dist / 600, 1))
            for r in g.itertuples():
                pts = list(r.geometry.coords)
                msp.add_lwpolyline(pts, dxfattribs={"layer": "EGRI_ANA" if r.tur == "ana" else "EGRI_ARA",
                                                    "elevation": r.kot})
                if etiket and r.tur == "ana" and r.uzunluk_m > 40 * yaz_h:
                    p = r.geometry.interpolate(0.5, normalized=True)
                    msp.add_text(f"{r.kot:.0f}", dxfattribs={"layer": "EGRI_KOT", "height": yaz_h}).set_placement(
                        (p.x, p.y))
            hedef = f"{_ck(alan, 'cad')}/{alan}_{dist}_egriler_EPSG{epsg}.dxf"
            doc.saveas(hedef)
            print("CAD (DXF):", hedef, "— katmanlar EGRI_ANA, EGRI_ARA, EGRI_KOT; çoklu çizgilerin kotu 'elevation'da")
        except ImportError:
            print("DXF için: !pip install ezdxf")
    print("⚠", EGRI_NOT)
    return g


YER_SEKLI = {1: ("vadi", "#2c5f8a"), 2: ("alt yamaç", "#7fa6c4"), 3: ("düzlük", "#e8e2cf"),
             4: ("orta yamaç", "#c9b48a"), 5: ("üst yamaç", "#a8794a"), 6: ("sırt", "#6b3f22")}


TPI_TABAN_M = 2.0      # sınıf eşiği olarak kullanılan en küçük TPI sapması (30 m DSM düşey belirsizliği düzeyi)


def arazi(alan, yer, dist, tpi_m=300, onizleme=True):
    """Yer şekli (Weiss 2001, TPI eğim konumu 6 sınıf), bakı dağılımı → (Katman, sınıf tablosu, bakı tablosu).

    tpi_m: topoğrafik konum indeksinin komşuluk yarıçapı (m). TPI = kot − komşuluk ortalaması;
    sınıflar TPI'nin standart sapmasına göre: >+1 sırt, +0,5…+1 üst yamaç, ±0,5 ve eğim ≤5° düzlük,
    ±0,5 ve eğim >5° orta yamaç, −1…−0,5 alt yamaç, <−1 vadi.
    """
    from scipy.ndimage import uniform_filter
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    _, _, crs = dem(alan, yer, dist)
    from rasterio.transform import from_origin
    tr = from_origin(x0, y0, res, res)
    from scipy.ndimage import grey_opening, gaussian_filter
    zd = np.where(np.isfinite(z), z, np.nanmean(z))
    # yüzey modelindeki bina ve ağaç tümsekleri sırt sanılmasın: 150 m gri açılım + yumuşatma (Zhang ve diğ. 2003)
    zd = gaussian_filter(grey_opening(zd, size=(5, 5)), 1.0)
    n = max(3, int(2 * tpi_m / res) | 1)
    tpi = zd - uniform_filter(zd, size=n, mode="nearest")
    sd = max(float(np.nanstd(tpi)), TPI_TABAN_M)      # neredeyse düz arazide gürültü sınıfa dönüşmesin
    e = egim(zd, res)
    s = np.full(zd.shape, 3, "uint8")
    s[(tpi > -0.5 * sd) & (tpi < 0.5 * sd) & (e > 5)] = 4
    s[(tpi >= 0.5 * sd) & (tpi <= sd)] = 5
    s[tpi > sd] = 6
    s[(tpi >= -sd) & (tpi <= -0.5 * sd)] = 2
    s[tpi < -sd] = 1
    s[~np.isfinite(z)] = 0
    gy, gx = np.gradient(zd, res, res)
    baki = (np.degrees(np.arctan2(-gx, gy)) + 360) % 360          # kuzeyden saat yönünde, yamacın baktığı yön
    yonler = ["K", "KD", "D", "GD", "G", "GB", "B", "KB"]
    yi = ((baki + 22.5) // 45).astype(int) % 8
    egimli = e > 2
    bt = pd.DataFrame({"yon": yonler, "pay_%": [round(100 * float(((yi == i) & egimli).sum()) / max(egimli.sum(), 1), 1)
                                                 for i in range(8)]})
    st = pd.DataFrame([{"sinif": ad, "pay_%": round(100 * float((s == k).mean()), 1)} for k, (ad, _) in YER_SEKLI.items()])
    k = Katman("yer_sekli", s, tr, crs, "sınıf", f"{DEM_ATIF}; Weiss (2001) TPI", st)
    print(f"Yer şekli (TPI {tpi_m} m, σ={sd:.1f} m): " + ", ".join(f"{r.sinif} %{r._2}" for r in st.itertuples()))
    print("Bakı (eğim >2°): " + ", ".join(f"{r.yon} %{r._2}" for r in bt.itertuples()))
    _hizli_harita(k, None, f"{alan}_{dist}_yer_sekli", kategorik={i: c for i, (_, c) in YER_SEKLI.items()},
                  alan=alan, onizleme=onizleme, lejant=[("alan", c, a_) for a_, c in YER_SEKLI.values()])
    return k, st, bt


def _ornekle(katman, xs, ys, yontem="bilinear"):
    """Raster değerlerini noktalarda örnekler (metrik koordinat)."""
    a, t = katman.dizi.astype("float64"), katman.transform
    c = (np.asarray(xs) - t.c) / t.a - 0.5
    r = (np.asarray(ys) - t.f) / t.e - 0.5
    if yontem == "nearest":
        ri, ci = np.round(r).astype(int), np.round(c).astype(int)
        ok = (ri >= 0) & (ri < a.shape[0]) & (ci >= 0) & (ci < a.shape[1])
        v = np.full(len(ri), np.nan)
        v[ok] = a[ri[ok], ci[ok]]
        return v
    from scipy.ndimage import map_coordinates
    return map_coordinates(a, [r, c], order=1, mode="nearest", cval=np.nan)


def _dem_katman(alan, yer, dist):
    from rasterio.transform import from_origin
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    _, _, crs = dem(alan, yer, dist)
    return Katman("kot", z, from_origin(x0, y0, res, res), crs, "m", DEM_ATIF)


def _hat(yer, dist, a=None, b=None, aci=None, uzunluk=None):
    """Kesit hattı (metrik): a,b (enlem, boylam) ya da merkezden geçen azimut → (x0, y0, x1, y1, crs)."""
    from pyproj import Transformer
    lat, lon = konum(yer)
    crs = _metrik_crs(lat, lon)
    tf = Transformer.from_crs(4326, crs, always_xy=True)
    if a is not None and b is not None:
        xa, ya = tf.transform(a[1], a[0])
        xb, yb = tf.transform(b[1], b[0])
        return xa, ya, xb, yb, crs
    cx, cy = tf.transform(lon, lat)
    t = math.radians(90 if aci is None else aci)
    L = (uzunluk or 1.8 * dist) / 2
    return cx - L * math.sin(t), cy - L * math.cos(t), cx + L * math.sin(t), cy + L * math.cos(t), crs


def profil(alan, yer, dist, a=None, b=None, aci=None, uzunluk=None, adim=10):
    """Yükseklik profili → DataFrame (mesafe_m, x, y, kot). a/b: (enlem, boylam); yoksa merkezden aci (derece)."""
    x0, y0, x1, y1, crs = _hat(yer, dist, a, b, aci, uzunluk)
    L = math.hypot(x1 - x0, y1 - y0)
    s = np.arange(0, L + adim, adim)
    xs, ys = x0 + (x1 - x0) * s / L, y0 + (y1 - y0) * s / L
    k = _dem_katman(alan, yer, dist)
    p = pd.DataFrame({"mesafe_m": s.round(1), "x": xs.round(2), "y": ys.round(2), "kot": _ornekle(k, xs, ys).round(2)})
    p.attrs["crs"] = crs
    return p


# ================================================================ HİDROLOJİ: DRENAJ, HAND, TAŞKIN SENARYOSU
# Depresyon doldurma: Priority-Flood+ε (Barnes, Lehman ve Mulla 2014, Computers & Geosciences 62:117–127).
# Akış yönü: D8 (O'Callaghan ve Mark 1984). HAND: Rennó ve diğ. (2008), Nobre ve diğ. (2011).
# Taşkın senaryosu: HAND ≤ h — "HAND kontur" yaklaşımı (Nobre ve diğ. 2016, Hydrol. Process. 30:320–333):
# kanal seviyesinin h m yükselmesiyle hidrolojik olarak bağlı ıslanacak alan. Debi/yağış hesabı değildir.
_KOMSU = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
SU_NOT = ("HAND ve taşkın senaryoları 30 m yüzey modelinden üretilir: binalar ve köprüler akışı engelleyebilir, "
          "kanal içi ayrıntı yoktur. Senaryo, kanal seviyesinin h m yükseldiği varsayımıdır; debi, tekerrür ve "
          "taşkın derinliği hesabı değildir. Resmî değerlendirme için DSİ taşkın etütleri esastır. Sulama kanalları "
          "(OSM canal/ditch) doğal drenaj sayılmaz ve yüzeye yakılmaz.")


_DERLI = {}


def _cekirdek():
    """numba varsa havza hesabının derlenmiş döngüleri; yoksa boş sözlük (aynı sonucu veren Python yolu kullanılır)."""
    if _DERLI:
        return _DERLI
    try:
        import heapq
        from numba import njit
    except Exception:
        _DERLI["yok"] = True
        return _DERLI

    @njit(cache=False)
    def doldur(zf, kapali, kr, kc, eps):
        H, W = zf.shape
        pq = [(zf[kr[i], kc[i]], kr[i], kc[i]) for i in range(len(kr))]
        heapq.heapify(pq)
        while len(pq):
            e, r, c = heapq.heappop(pq)
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < H and 0 <= cc < W and not kapali[rr, cc]:
                        kapali[rr, cc] = True
                        if zf[rr, cc] <= e:
                            zf[rr, cc] = e + eps
                        heapq.heappush(pq, (zf[rr, cc], rr, cc))
        return zf

    @njit(cache=False)
    def biriktir(sira, hedef, acc):
        for i in sira:
            h = hedef[i]
            if h >= 0:
                acc[h] += acc[i]
        return acc

    @njit(cache=False)
    def yay(sira, hedef, dr, tb, dz):
        for i in sira:
            if dr[i]:
                dz[i] = tb[i]
            elif hedef[i] >= 0:
                dz[i] = dz[hedef[i]]
        return dz

    @njit(cache=False)
    def bos_yay(sira, hedef, ait):
        for i in sira:
            if ait[i] < 0 and hedef[i] >= 0:
                ait[i] = ait[hedef[i]]
        return ait

    @njit(cache=False)
    def ozellik(sira, hedef, W, res, cnt, kn, uzy, bas):
        for i in sira:
            h = hedef[i]
            if h >= 0:
                cnt[h] += cnt[i]
                kn[h] += kn[i]
                u = uzy[i] + res * (1.41421356 if (h // W != i // W) and (h % W != i % W) else 1.0)
                if u > uzy[h]:
                    uzy[h] = u
                    bas[h] = bas[i]
    _DERLI.update(doldur=doldur, biriktir=biriktir, yay=yay, bos_yay=bos_yay, ozellik=ozellik)
    return _DERLI


def _sira(zf, azalan=False):
    """Kot sırası (kararlı): azalan → yüksekten alçağa."""
    a = np.asarray(zf).ravel()
    return np.argsort(-np.nan_to_num(a, nan=-1e18), kind="stable") if azalan else np.argsort(np.nan_to_num(a, nan=1e18), kind="stable")


def _priority_flood(z, eps=1e-4):
    import heapq
    from scipy.ndimage import binary_dilation
    H, W = z.shape
    kapali = ~np.isfinite(z)
    zf = np.where(kapali, np.nan, z).astype("float64")
    kenar = np.zeros((H, W), bool)
    kenar[0, :] = kenar[-1, :] = kenar[:, 0] = kenar[:, -1] = True
    if kapali.any():
        kenar |= binary_dilation(kapali, structure=np.ones((3, 3), bool))
    kenar &= ~kapali
    kapali = kapali | kenar
    cek = _cekirdek() if z.size > 40000 else {}
    if "doldur" in cek and kenar.any():
        kr, kc = np.nonzero(kenar)
        return cek["doldur"](zf, kapali.copy(), kr.astype(np.int64), kc.astype(np.int64), float(eps))
    pq = [(zf[r, c], r, c) for r, c in zip(*np.nonzero(kenar))]
    heapq.heapify(pq)
    while pq:
        e, r, c = heapq.heappop(pq)
        for dr, dc in _KOMSU:
            rr, cc = r + dr, c + dc
            if 0 <= rr < H and 0 <= cc < W and not kapali[rr, cc]:
                kapali[rr, cc] = True
                if zf[rr, cc] <= e:
                    zf[rr, cc] = e + eps
                heapq.heappush(pq, (zf[rr, cc], rr, cc))
    return zf


def _d8(zf, res):
    H, W = zf.shape
    p = np.pad(np.where(np.isfinite(zf), zf, np.inf), 1, constant_values=np.inf)
    en = np.zeros((H, W))
    yon = np.full((H, W), -1, "int8")
    for k, (dr, dc) in enumerate(_KOMSU):
        nb = p[1 + dr:1 + dr + H, 1 + dc:1 + dc + W]
        with np.errstate(invalid="ignore"):
            e = (zf - nb) / (res * math.hypot(dr, dc))
        m = e > en
        en[m] = e[m]
        yon[m] = k
    yon[~np.isfinite(zf)] = -1
    return yon


def _akis(zf, yon):
    """Akış birikimi (hücre sayısı) ve aşağı akım hücre indisi."""
    H, W = zf.shape
    N = H * W
    dr = np.array([d[0] for d in _KOMSU])
    dc = np.array([d[1] for d in _KOMSU])
    y = yon.ravel()
    r, c = np.divmod(np.arange(N), W)
    hedef = np.full(N, -1, np.int64)
    ok = y >= 0
    hedef[ok] = (r[ok] + dr[y[ok]]) * W + (c[ok] + dc[y[ok]])
    acc = np.where(np.isfinite(zf.ravel()), 1.0, 0.0)
    cek = _cekirdek() if N > 40000 else {}
    if "biriktir" in cek:
        return cek["biriktir"](_sira(zf, True), hedef, acc).reshape(H, W), hedef
    for i in _sira(zf, True):
        h = hedef[i]
        if h >= 0:
            acc[h] += acc[i]
    return acc.reshape(H, W), hedef


def _hand(z0, zf, hedef, drenaj, taban=None):
    """Her hücrenin akış yolu boyunca ulaştığı ilk drenaj hücresine göre yüksekliği (m)."""
    zr = z0.ravel().astype("float64")
    tb = zr if taban is None else taban.ravel()          # taban: drenaj hücrelerinin başvuru kotu (ör. kanal şevi üstü)
    dz = np.full(zr.size, np.nan)
    dr_ = drenaj.ravel()
    cek = _cekirdek() if zr.size > 40000 else {}
    if "yay" in cek:
        dz = cek["yay"](_sira(zf), hedef, np.ascontiguousarray(dr_), np.ascontiguousarray(tb, dtype="float64"), dz)
        return np.clip(zr - dz, 0, None).reshape(z0.shape)
    for i in _sira(zf):
        if dr_[i]:
            dz[i] = tb[i]
        else:
            h = hedef[i]
            if h >= 0:
                dz[i] = dz[h]
    return np.clip(zr - dz, 0, None).reshape(z0.shape)


def _esik_yuksekligi(z0, zf, hedef, drenaj, taban):
    """Hücreden dereye inen akış yolundaki en yüksek kotun dereye göre yüksekliği: su bunu aşmadan hücreye giremez."""
    zr, tb, dr_ = z0.ravel(), taban.ravel(), drenaj.ravel()
    e = np.full(zr.size, np.nan)                         # dereye göre yol üzerindeki en yüksek nokta
    d0 = np.full(zr.size, np.nan)
    for i in np.argsort(np.nan_to_num(zf.ravel(), nan=1e18), kind="stable"):
        h = hedef[i]
        if dr_[i]:
            e[i], d0[i] = 0.0, tb[i]
        elif h >= 0 and np.isfinite(d0[h]):
            d0[i] = d0[h]
            e[i] = max(e[h], zr[i] - d0[i]) if np.isfinite(zr[i]) else e[h]
    return e.reshape(z0.shape)


def _drenaj_cizgi(drenaj, hedef, acc, tr, crs, res):
    from shapely.geometry import LineString, MultiLineString
    from shapely.ops import linemerge
    H, W = drenaj.shape
    dz = drenaj.ravel()
    seg = []
    for i in np.nonzero(dz)[0]:
        h = hedef[i]
        if h >= 0 and dz[h]:
            r0, c0 = divmod(i, W)
            r1, c1 = divmod(h, W)
            seg.append(((tr.c + (c0 + 0.5) * res, tr.f - (r0 + 0.5) * res), (tr.c + (c1 + 0.5) * res, tr.f - (r1 + 0.5) * res)))
    if not seg:
        return gpd.GeoDataFrame(columns=["havza_km2"], geometry=[], crs=crs)
    m = linemerge(MultiLineString(seg))
    hatlar = list(m.geoms) if hasattr(m, "geoms") else [m]
    g = gpd.GeoDataFrame(geometry=hatlar, crs=crs)
    a = acc * res * res / 1e6
    son = [l.coords[-1] for l in hatlar]
    rr = np.clip(((tr.f - np.array([p[1] for p in son])) / res).astype(int), 0, H - 1)
    cc = np.clip(((np.array([p[0] for p in son]) - tr.c) / res).astype(int), 0, W - 1)
    g["havza_km2"] = a[rr, cc].round(2)
    return g


def su(alan, yer, dist, drenaj_km2=1.0, senaryolar=(1, 2, 3, 5), yak_m=5.0, uydu=True, onizleme=True):
    """Yüzey suyu ve taşkın senaryoları → (HAND Katman, senaryo tablosu, drenaj ağı GeoDataFrame).

    drenaj_km2 : drenaj kabul edilen en küçük yukarı havza alanı (km²)
    senaryolar : kanal seviyesi yükselmesi h (m); HAND ≤ h alanlar ve maruz bina/nüfus sayılır
    yak_m      : OSM dere/ırmak çizgileri yüzeye bu kadar gömülür (akışın gerçek yatağa oturması için)
    uydu       : JRC Global Surface Water (1984–2020) kalıcı/mevsimsel su sınıfları eklenir
    """
    from rasterio.transform import from_origin
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    _, _, crs = dem(alan, yer, dist)
    tr = from_origin(x0, y0, res, res)
    zb = z.astype("float64").copy()
    s = getir(alan, yer, dist, "su")
    yakilan = 0
    if len(s) and "waterway" in s.columns:
        d = s[s["waterway"].astype(str).isin(["river", "stream"])].to_crs(crs)
        if len(d):
            m = _rasterle(d, 1, tr, z.shape, 0, "uint8", tumu=True) > 0
            zb[m] -= yak_m
            yakilan = int(m.sum())
    zf = _priority_flood(zb)
    yon = _d8(zf, res)
    acc, hedef = _akis(zf, yon)
    drenaj = acc * res * res / 1e6 >= drenaj_km2
    hand = _hand(np.where(np.isfinite(z), z, np.nan), zf, hedef, drenaj)
    hk = Katman("hand", hand.astype("float32"), tr, crs, "m (drenaja göre yükseklik)",
                f"{DEM_ATIF}; HAND (Nobre ve diğ. 2011)")
    _raster_yaz(_vy(alan, dist, "hand", "tif"), hk.dizi, tr, crs, drenaj_km2=drenaj_km2)
    ag = _drenaj_cizgi(drenaj, hedef, acc, tr, crs, res)
    if len(ag):
        ag.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_drenaj.geojson", driver="GeoJSON")
    # maruziyet: bina ve nüfus
    b = getir(alan, yer, dist, "bina")
    b = b[b.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs) if len(b) else b
    bh = _ornekle(hk, b.geometry.centroid.x, b.geometry.centroid.y, "nearest") if len(b) else np.array([])
    try:
        na, ntr, nk = nufus(alan, yer, dist)
        import rasterio
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        np_ = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
        nh = _ornekle(hk, np_.geometry.x, np_.geometry.y, "nearest")
        nk_ = np_["kisi"].to_numpy()
    except Exception:
        nh, nk_ = np.array([]), np.array([])
    hucre_ha = res * res / 1e4
    satir = []
    for h in senaryolar:
        mm = hand <= h
        satir.append({"senaryo_h_m": h, "alan_ha": round(float(mm.sum()) * hucre_ha, 1),
                      "bina": int((bh <= h).sum()), "bina_taban_ha": round(float(b.area[bh <= h].sum()) / 1e4, 2) if len(b) else 0,
                      "nufus": int(round(float(nk_[nh <= h].sum()))) if len(nk_) else None})
    t = pd.DataFrame(satir)
    hk.tablo = t
    if uydu:
        try:
            jt, jo = _jrc(alan, yer, dist, res)
            sayi = {k: round(float((jt.dizi == k).sum()) * hucre_ha, 1) for k in range(1, 11)}
            print(f"JRC yüzey suyu (1984–2020): kalıcı {sayi[1] + sayi[2]:.1f} ha, mevsimsel {sayi[4] + sayi[5]:.1f} ha, "
                  f"kaybolan kalıcı {sayi[3]:.1f} ha, kaybolan mevsimsel {sayi[6]:.1f} ha")
            hk.tablo.attrs["jrc"] = sayi
        except Exception as ex:
            print("JRC yüzey suyu alınamadı:", type(ex).__name__, ex)
    print(f"Drenaj: eşik {drenaj_km2} km², {len(ag)} hat, {yakilan} hücre OSM dere/ırmak çizgisiyle yakıldı")
    print("Taşkın senaryoları (HAND ≤ h):")
    print(t.to_string(index=False))
    print("⚠", SU_NOT)
    _su_harita(alan, dist, hk, ag, onizleme)
    return hk, t, ag


def _su_harita(alan, dist, hk, ag, onizleme=True):
    def ciz(ax):
        ax.imshow(np.clip(hk.dizi, 0, 30), extent=hk.kapsam, cmap="Blues_r", vmin=0, vmax=30, interpolation="bilinear", zorder=1, alpha=0.9)
        for geo, a in zip(ag.geometry, ag["havza_km2"]) if len(ag) else ():
            x, y = geo.xy
            ax.plot(x, y, color="#08306b", lw=0.6 + 0.8 * math.log10(max(a, 1)), zorder=5, solid_capstyle="round")
    analiz_paftasi(alan, dist, hk.crs, hk.kapsam, ciz, f"{alan}_{dist}_hand", [("çizgi", "#08306b", "drenaj ağı (kalınlık: havza)")], ("Blues_r", 0, 30, "dereye göre yükseklik (m)"), surekli=True,
                   kaynak=DEM_ATIF + " · " + ATIF, onizleme=onizleme)


JRC_GECIS = {1: "kalıcı", 2: "yeni kalıcı", 3: "kaybolan kalıcı", 4: "mevsimsel", 5: "yeni mevsimsel",
             6: "kaybolan mevsimsel", 7: "mevsimselden kalıcıya", 8: "kalıcıdan mevsimsele",
             9: "geçici kalıcı", 10: "geçici mevsimsel"}


def _jrc(alan, yer, dist, res=30):
    """JRC Global Surface Water: geçiş sınıfları ve su bulunma sıklığı (%) → (Katman, Katman)."""
    yol_t, yol_o = _vy(alan, dist, f"jrc_gecis_{res}", "tif"), _vy(alan, dist, f"jrc_siklik_{res}", "tif")
    if os.path.exists(yol_t) and os.path.exists(yol_o):
        a, tr, crs, _ = _raster_oku(yol_t)
        o, _, _, _ = _raster_oku(yol_o)
    else:
        tr, shape, crs, _ = _izgara(yer, dist, res)
        print("İndiriliyor: JRC Global Surface Water")
        a = np.zeros(shape, "uint8")
        o = np.full(shape, np.nan, "float32")
        for it in _stac_ara("jrc-gsw", _bbox4326(yer, dist)):
            t_ = _stac_oku(it.assets["transitions"].href, tr, shape, crs, "nearest", kayip=0)
            o_ = _stac_oku(it.assets["occurrence"].href, tr, shape, crs, "nearest", kayip=255)
            bos = a == 0
            a[bos] = np.nan_to_num(t_[bos], nan=0).astype("uint8")
            o = np.where(np.isnan(o), o_, o)
        _raster_yaz(yol_t, a, tr, crs, kaynak=UYDU_ATIF["jrc"])
        _raster_yaz(yol_o, o.astype("float32"), tr, crs, kaynak=UYDU_ATIF["jrc"])
    return (Katman("jrc_gecis", a, tr, crs, "sınıf", UYDU_ATIF["jrc"]),
            Katman("jrc_siklik", o, tr, crs, "%", UYDU_ATIF["jrc"]))


# ================================================================ BİTKİ ÖRTÜSÜ (NDVI, ESA WORLDCOVER)
# NDVI = (NIR − Kırmızı)/(NIR + Kırmızı), Sentinel-2 L2A B08/B04, 10 m. İşlem temeli 04.00'dan (25.01.2022)
# itibaren yansıma = (DN + BOA_ADD_OFFSET)/10000, ofset −1000 (ESA); bulut/gölge maskesi SCL.
_SCL_GECERLI = (4, 5, 6, 7, 11)     # bitki, bitkisiz, su, sınıflanmamış, kar; bulut/gölge/doygun hariç
BITKI_NOT = ("NDVI mevsime bağlıdır: Mart–Haziran aylık medyanlarının en büyüğü (tepe yeşillik) kullanılır. "
             "Sulanan tarım alanları yaz aylarında da yüksek görünür. WorldCover sınıfları 2021 durumudur.")


def _s2_ofset(o):
    b = o.properties.get("s2:processing_baseline")
    try:
        return 1000.0 if float(b) >= 4.0 else 0.0
    except (TypeError, ValueError):
        return 1000.0 if str(o.datetime.date()) >= "2022-01-25" else 0.0


def bitki(alan, yer, dist, yil=None, aylar=(3, 6), bulut=30, sahne=3, res=10, yeniden=False, onizleme=True):
    """Bitki örtüsü → (NDVI Katman, sınıf tablosu). Sentinel-2 tepe NDVI + ESA WorldCover 2021 sınıfları.

    Her aydan en az bulutlu `sahne` görüntü alınır, ay içinde medyan, aylar arasında en büyük değer kullanılır.
    Böylece erken hasat edilen tahıl ile geç yeşeren sulu tarım aynı haritada görünür."""
    import datetime as _dt
    yil = yil or (_dt.date.today().year - 1)
    yol = _vy(alan, dist, f"ndvi{'tepe' if tuple(aylar) == (3, 6) else 'donem'}_{yil}_{aylar[0]:02d}{aylar[1]:02d}_{res}", "tif")
    if os.path.exists(yol) and not yeniden:
        a, tr, crs, et = _raster_oku(yol)
        nsahne = et.get("sahne", "?")
    else:
        tr, shape, crs, _ = _izgara(yer, dist, res)
        ogeler = _stac_ara("sentinel-2-l2a", _bbox4326(yer, dist), _ay_araligi(yil, aylar),
                           {"eo:cloud_cover": {"lt": bulut}})
        aylik = {}
        for o in sorted(ogeler, key=lambda o: o.properties.get("eo:cloud_cover", 100)):
            if len(aylik.setdefault(o.datetime.month, [])) < sahne:
                aylik[o.datetime.month].append(o)
        ogeler = [o for ay in sorted(aylik) for o in aylik[ay]]
        if not ogeler:
            raise RuntimeError(f"{yil} {aylar} için bulutu <%{bulut} Sentinel-2 sahnesi yok; bulut= ya da aylar= değiştirin.")
        print(f"İndiriliyor: Sentinel-2 L2A, {len(ogeler)} sahne ({yil}, ay {aylar[0]}–{aylar[1]})")
        yigin = []
        yigin_ay = []
        for o in ogeler:
            try:
                k = _stac_oku(o.assets["B04"].href, tr, shape, crs, "bilinear", kayip=0)
                n = _stac_oku(o.assets["B08"].href, tr, shape, crs, "bilinear", kayip=0)
                scl = _stac_oku(o.assets["SCL"].href, tr, shape, crs, "nearest", kayip=0)
            except Exception as ex:
                print("  sahne atlandı:", o.id, type(ex).__name__)
                continue
            of = _s2_ofset(o)
            r_, n_ = (k - of) / 1e4, (n - of) / 1e4
            ok = np.isin(scl, _SCL_GECERLI) & (r_ + n_ > 0)
            with np.errstate(invalid="ignore", divide="ignore"):
                yigin.append(np.where(ok, np.clip((n_ - r_) / (n_ + r_), -1, 1), np.nan).astype("float32"))
            yigin_ay.append(o.datetime.month)
        if not yigin:
            raise RuntimeError("Sentinel-2 sahnelerinin hiçbiri okunamadı.")
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            aylik_m = {ay: np.nanmedian(np.stack([y for y, m in zip(yigin, yigin_ay) if m == ay]), axis=0)
                       for ay in sorted(set(yigin_ay))}
            a = np.nanmax(np.stack(list(aylik_m.values())), axis=0).astype("float32")
        nsahne = len(yigin)
        ozet_ay = "; ".join(f"{ay}. ay {yigin_ay.count(ay)} sahne medyan {float(np.nanmedian(v)):.2f}" for ay, v in aylik_m.items())
        _raster_yaz(yol, a, tr, crs, kaynak=UYDU_ATIF["s2"], sahne=nsahne, yil=yil, aylar=aylar, aylik=ozet_ay)
        print("Aylık NDVI:", ozet_ay)
    k = Katman("ndvi", a, tr, crs, "NDVI", UYDU_ATIF["s2"])
    wc = _worldcover(alan, yer, dist, res)
    satir = []
    for kod, (ad, _) in WORLDCOVER.items():
        m = wc.dizi == kod
        if m.any():
            satir.append({"sinif": ad, "kod": kod, "pay_%": round(100 * float(m.mean()), 1),
                          "ndvi_medyan": round(float(np.nanmedian(a[m])), 2) if np.isfinite(a[m]).any() else None})
    t = pd.DataFrame(satir).sort_values("pay_%", ascending=False)
    k.tablo = t
    yesil = float(np.isin(wc.dizi, [10, 20, 30, 40, 90]).mean() * 100)
    print(f"NDVI medyanı {np.nanmedian(a):.2f} ({nsahne} sahne) | bitkili sınıflar %{yesil:.0f} | "
          f"yapılaşmış %{float((wc.dizi == 50).mean() * 100):.0f}")
    print(t.to_string(index=False))
    print("⚠", BITKI_NOT)
    print("Kaynak:", UYDU_ATIF["s2"], "|", UYDU_ATIF["worldcover"])
    _hizli_harita(k, "YlGn", f"{alan}_{dist}_ndvi" + ("" if tuple(aylar) == (3, 6) else f"_{aylar[0]:02d}{aylar[1]:02d}"), -0.1, 0.8, alan=alan, onizleme=onizleme)
    return k, t


# ================================================================ YÜZEY SICAKLIĞI (LANDSAT 8/9)
# Landsat C2 L2 yüzey sıcaklığı (ST_B10 = lwir11): K = DN·0,00341802 + 149,0 (USGS; yayımcı belirtir).
# Yayınlanan ürün yayınım (emissivity) düzeltmelidir. Termal bant özgün çözünürlüğü 100 m, 30 m'ye örneklenmiş.
# QA_PIXEL bitleri: 0 dolgu, 1 genişletilmiş bulut, 2 sirrus, 3 bulut, 4 bulut gölgesi, 5 kar (USGS).
_QA_MASKE = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)
ISI_NOT = ("Uydu yüzey sıcaklığıdır (çatı, asfalt, toprak yüzeyi), hava sıcaklığı değildir. Geçiş saati ~10:30 "
           "(yerel); termal bandın özgün çözünürlüğü 100 m'dir. Kentsel ısı adası farkı, çalışma karesi içindeki "
           "yapılaşmış (WorldCover) ve yapılaşmamış-su dışı yüzeyler arasındadır.")


def sicaklik(alan, yer, dist, yillar=None, aylar=(6, 8), bulut=30, sahne=12, yeniden=False, onizleme=True):
    """Yaz yüzey sıcaklığı → (LST Katman °C, özet tablosu). Landsat 8/9 açık piksellerin medyanı."""
    import datetime as _dt
    import warnings
    son = _dt.date.today().year - 1
    yillar = yillar or (son - 2, son)
    yol = _vy(alan, dist, f"lst_{yillar[0]}-{yillar[1]}_{aylar[0]:02d}{aylar[1]:02d}", "tif")
    if os.path.exists(yol) and not yeniden:
        a, tr, crs, et = _raster_oku(yol)
        nsahne = et.get("sahne", "?")
    else:
        tr, shape, crs, _ = _izgara(yer, dist, 30)
        ogeler = []
        for y in range(yillar[0], yillar[1] + 1):
            ogeler += _stac_ara("landsat-c2-l2", _bbox4326(yer, dist), _ay_araligi(y, aylar),
                                {"eo:cloud_cover": {"lt": bulut}, "platform": {"in": ["landsat-8", "landsat-9"]}})
        ogeler = sorted(ogeler, key=lambda o: o.properties.get("eo:cloud_cover", 100))[:sahne]
        if not ogeler:
            raise RuntimeError("Uygun Landsat sahnesi yok; bulut= ya da yillar= değiştirin.")
        print(f"İndiriliyor: Landsat 8/9 yüzey sıcaklığı, {len(ogeler)} sahne ({yillar[0]}–{yillar[1]}, ay {aylar[0]}–{aylar[1]})")
        yigin = []
        for o in ogeler:
            try:
                st = _stac_oku(o.assets["lwir11"].href, tr, shape, crs, "bilinear", kayip=0)
                qa = _stac_oku(o.assets["qa_pixel"].href, tr, shape, crs, "nearest", kayip=1)
            except Exception as ex:
                print("  sahne atlandı:", o.id, type(ex).__name__)
                continue
            q = np.nan_to_num(qa, nan=1).astype("uint16")
            ok = ((q & _QA_MASKE) == 0) & np.isfinite(st)
            yigin.append(np.where(ok, st * 0.00341802 + 149.0 - 273.15, np.nan))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            a = np.nanmedian(np.stack(yigin), axis=0).astype("float32")
        nsahne = len(yigin)
        _raster_yaz(yol, a, tr, crs, kaynak=UYDU_ATIF["landsat"], sahne=nsahne)
    k = Katman("lst", a, tr, crs, "°C", UYDU_ATIF["landsat"])
    satir = [{"gosterge": "yüzey sıcaklığı medyanı (°C)", "deger": round(float(np.nanmedian(a)), 1)},
             {"gosterge": "en sıcak %5 eşiği (°C)", "deger": round(float(np.nanpercentile(a, 95)), 1)},
             {"gosterge": "kullanılan sahne", "deger": nsahne}]
    try:
        wc = _worldcover(alan, yer, dist, 10)
        from rasterio.warp import reproject, Resampling
        w30 = np.zeros(a.shape, "uint8")
        reproject(wc.dizi, w30, src_transform=wc.transform, src_crs=wc.crs, dst_transform=tr, dst_crs=crs,
                  resampling=Resampling.mode)
        kent = np.nanmean(np.where(w30 == 50, a, np.nan))
        kir = np.nanmean(np.where(np.isin(w30, [10, 20, 30, 40, 60]), a, np.nan))
        satir += [{"gosterge": "yapılaşmış alan ortalaması (°C)", "deger": round(float(kent), 1)},
                  {"gosterge": "yapılaşmamış (su hariç) ortalaması (°C)", "deger": round(float(kir), 1)},
                  {"gosterge": "yüzey ısı adası farkı (K)", "deger": round(float(kent - kir), 1)}]
        for kod in (10, 30, 40, 50, 60, 80):
            m = w30 == kod
            if m.sum() > 20:
                satir.append({"gosterge": f"{WORLDCOVER[kod][0]} ortalaması (°C)", "deger": round(float(np.nanmean(a[m])), 1)})
    except Exception as ex:
        print("WorldCover karşılaştırması yapılamadı:", type(ex).__name__)
    t = pd.DataFrame(satir)
    k.tablo = t
    print(t.to_string(index=False))
    print("⚠", ISI_NOT)
    print("Kaynak:", UYDU_ATIF["landsat"])
    _hizli_harita(k, "inferno", f"{alan}_{dist}_lst", float(np.nanpercentile(a, 2)), float(np.nanpercentile(a, 98)),
                  alan=alan, onizleme=onizleme)
    return k, t


# ================================================================ YERALTI SUYU DERİNLİĞİ (KRİGİNG)
# Yöntemler: ters mesafe ağırlıklı (IDW, p=2) | sıradan kriging (OK; küresel/üstel/Gauss variogram) |
# regresyon kriging (RK: YASS ~ HAND doğrusal eğilim + artıkların OK'si; Hengl ve diğ. 2007).
# Seçim birini-dışarıda-bırak çapraz doğrulama (LOOCV) RMSE'siyle yapılır; her katlamada variogram yeniden kurulur.
YASS_NOT = ("Sondaj raporlarındaki YASS ölçüm tarihine ve mevsime bağlıdır; farklı yıllardan değerler birlikte "
           "kullanılırsa harita mevsimsel değişimi gizler. Kuruda kalan (su görülmeyen) kuyular dışarıda bırakılır. "
           "Variogram için en az ~15 kuyu önerilir; daha azında harita ancak göstergedir.")


def _idw(xs, ys, v, gx, gy, p=2):
    d = np.hypot(gx[..., None] - xs, gy[..., None] - ys)
    d = np.maximum(d, 1e-6)
    w = 1 / d ** p
    return (w * v).sum(-1) / w.sum(-1)


def _ok(xs, ys, v, model):
    from pykrige.ok import OrdinaryKriging
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return OrdinaryKriging(xs, ys, v, variogram_model=model, nlags=max(4, min(8, len(v) // 2)),
                               enable_plotting=False, verbose=False)


def _loocv(xs, ys, v, yontem, model=None, cov=None):
    tahmin = np.full(len(v), np.nan)
    for i in range(len(v)):
        m = np.arange(len(v)) != i
        try:
            if yontem == "IDW":
                tahmin[i] = _idw(xs[m], ys[m], v[m], np.array([xs[i]]), np.array([ys[i]]))[0]
            elif yontem == "OK":
                tahmin[i] = float(_ok(xs[m], ys[m], v[m], model).execute("points", [xs[i]], [ys[i]])[0][0])
            else:
                b = np.polyfit(cov[m], v[m], 1)
                art = v[m] - np.polyval(b, cov[m])
                tahmin[i] = np.polyval(b, cov[i]) + float(_ok(xs[m], ys[m], art, model).execute("points", [xs[i]], [ys[i]])[0][0])
        except Exception:
            pass
    e = tahmin - v
    ok = np.isfinite(e)
    return {"RMSE_m": float(np.sqrt(np.mean(e[ok] ** 2))) if ok.any() else np.inf,
            "MAE_m": float(np.mean(np.abs(e[ok]))) if ok.any() else np.inf,
            "yanlilik_m": float(np.mean(e[ok])) if ok.any() else np.nan, "basarili": int(ok.sum())}


def yeraltisuyu(alan, yer, dist, veri=None, sistem=None, res=30, hand=True, onizleme=True):
    """Yeraltı suyu derinliği haritası (YASS, m) → (Katman, standart sapma Katman, çapraz doğrulama tablosu).

    veri: None → veri/<alan>/<alan>_sondaj.csv (kuyu başına en sığ yass_m); ya da tablo
          (kuyu, enlem, boylam | x, y + sistem, yass_m [, tarih])
    hand: HAND'i ortak değişken olarak dener (regresyon kriging)
    """
    from rasterio.transform import from_origin
    if veri is None:
        veri = f"{VERI}/{alan}/{alan}_sondaj.csv"
    t = veri.copy() if isinstance(veri, pd.DataFrame) else _tablo_oku(veri, ["enlem", "boylam", "x", "y", "yass_m"])
    t = _konum_tamamla(t, sistem)
    t["yass_m"] = pd.to_numeric(t.get("yass_m"), errors="coerce")
    if "kuyu" not in t.columns:
        t["kuyu"] = [f"K{i + 1}" for i in range(len(t))]
    k = t.groupby("kuyu").agg(enlem=("enlem", "first"), boylam=("boylam", "first"), yass_m=("yass_m", "min")).reset_index()
    kuru = int(k["yass_m"].isna().sum())
    k = k.dropna(subset=["yass_m", "enlem", "boylam"])
    tr, shape, crs, (cx, cy) = _izgara(yer, dist, res)
    p = gpd.GeoDataFrame(k, geometry=gpd.points_from_xy(k["boylam"], k["enlem"]), crs=4326).to_crs(crs)
    xs, ys, v = p.geometry.x.to_numpy(), p.geometry.y.to_numpy(), p["yass_m"].to_numpy(float)
    n = len(v)
    if n < 3:
        raise ValueError(f"Haritalama için en az 3 kuyu gerekir (YASS'lı kuyu: {n}).")
    gx, gy = np.meshgrid(tr.c + (np.arange(shape[1]) + 0.5) * res, tr.f - (np.arange(shape[0]) + 0.5) * res)
    hk = None
    if hand:
        yol_h = _vy(alan, dist, "hand", "tif")
        if not os.path.exists(yol_h):
            with _ctx.redirect_stdout(_io.StringIO()):
                su(alan, yer, dist, uydu=False, onizleme=False)
        ha, htr, hcrs, _ = _raster_oku(yol_h)
        hk = Katman("hand", ha, htr, hcrs)
    adaylar = [("IDW", None)]
    cov = None
    if n >= 6:
        adaylar += [("OK", m) for m in ("spherical", "exponential", "gaussian")]
        if hk is not None:
            cov = _ornekle(hk, xs, ys)
            if np.isfinite(cov).all() and np.std(cov) > 0:
                adaylar += [("RK-HAND", m) for m in ("spherical", "exponential")]
    cv = []
    for yt, model in adaylar:
        r = _loocv(xs, ys, v, yt if yt != "RK-HAND" else "RK", model, cov if yt == "RK-HAND" else None)
        cv.append({"yontem": yt, "variogram": model or "—", **{a: round(b, 2) if isinstance(b, float) else b for a, b in r.items()}})
    cvt = pd.DataFrame(cv).sort_values("RMSE_m")
    en = cvt.iloc[0]
    std = np.full(shape, np.nan, "float32")
    if en["yontem"] == "IDW":
        tahmin = _idw(xs, ys, v, gx, gy).astype("float32")
    elif en["yontem"] == "OK":
        okm = _ok(xs, ys, v, en["variogram"])
        zz, ss = okm.execute("points", gx.ravel(), gy.ravel())
        tahmin = np.asarray(zz).reshape(shape).astype("float32")
        std = np.sqrt(np.maximum(np.asarray(ss), 0)).reshape(shape).astype("float32")
    else:
        b = np.polyfit(cov, v, 1)
        okm = _ok(xs, ys, v - np.polyval(b, cov), en["variogram"])
        zz, ss = okm.execute("points", gx.ravel(), gy.ravel())
        hg = _ornekle(hk, gx.ravel(), gy.ravel()).reshape(shape)
        tahmin = (np.polyval(b, hg) + np.asarray(zz).reshape(shape)).astype("float32")
        std = np.sqrt(np.maximum(np.asarray(ss), 0)).reshape(shape).astype("float32")
        print(f"Eğilim: YASS = {b[0]:.2f}·HAND + {b[1]:.2f}")
    tahmin = np.clip(tahmin, 0, None)
    # güven: en yakın kuyuya mesafe
    from scipy.spatial import cKDTree
    dmin, _ = cKDTree(np.c_[xs, ys]).query(np.c_[gx.ravel(), gy.ravel()])
    nn = cKDTree(np.c_[xs, ys]).query(np.c_[xs, ys], k=2)[0][:, 1]
    esik = max(3 * float(np.median(nn)), 500.0)
    guven = (dmin.reshape(shape) <= esik)
    K = Katman("yass", tahmin, tr, crs, "m (yeraltı suyu derinliği)", "sondaj raporları", cvt)
    S = Katman("yass_std", std, tr, crs, "m (kriging std)")
    _raster_yaz(_vy(alan, dist, "yass", "tif"), tahmin, tr, crs, yontem=en["yontem"], variogram=en["variogram"])
    K.tablo.attrs["guven"] = guven
    print(f"YASS haritası: {n} kuyu ({kuru} kuru kuyu dışarıda) | seçilen yöntem {en['yontem']} "
          f"({en['variogram']}), LOOCV RMSE {en['RMSE_m']} m")
    print(cvt.to_string(index=False))
    print(f"Güvenilir bölge (kuyuya ≤ {esik:.0f} m): alanın %{100 * guven.mean():.0f}'i")
    if n < 15:
        print(f"⚠ {n} kuyu: variogram ve harita gösterge niteliğinde.")
    p_ = vaka(yer)
    if p_ and p_.get("yeraltisuyu_not"):
        print("Bölge notu:", p_["yeraltisuyu_not"])
    print("⚠", YASS_NOT)
    en_ = float(np.nanpercentile(tahmin, 98))

    def ciz(ax):
        ax.imshow(np.where(guven, np.nan, tahmin), extent=K.kapsam, cmap="Greys", alpha=0.3, zorder=1)
        ax.imshow(np.where(guven, tahmin, np.nan), extent=K.kapsam, cmap="YlGnBu_r", vmin=0, vmax=en_, alpha=0.9, zorder=1.1)
        ax.scatter(xs, ys, s=26, c="#d7263d", edgecolors="white", linewidths=0.8, zorder=6)
    analiz_paftasi(alan, dist, K.crs, K.kapsam, ciz, f"{alan}_{dist}_yass", [("nokta", "#d7263d", "kuyu"), ("alan", "#c9c9c9", "veriden uzak: güvenilmez")],
                   ("YlGnBu_r", 0, en_, "yeraltı suyu derinliği (m)"), surekli=True, kaynak=" · ".join(q for q in (K.kaynak, ATIF) if q), onizleme=onizleme)
    return K, S, cvt


# ================================================================ KENTSEL MORFOMETRİ
# Ölçüler Fleischmann ve diğ. (2020, EPB: Urban Analytics and City Science 47(5)) kentsel biçim karakterleri
# sınıflamasına göre gruplanır: boyut, biçim, dağılım, yoğunluk, bağlantı, çeşitlilik. Hesap: momepy 1.x.
# Sokak profili (genişlik, H/W, açıklık): momepy.street_profile. Sokak yönelim düzeni φ: Boeing (2019),
# Applied Network Science 4:67 — φ = 1 − ((H₀ − H_g)/(H_max − H_g))², H_g = ln 4, H_max = ln 36.
# Kanyon gök görüş faktörü (sonsuz simetrik kanyon ortası): SVF = cos(arctan(2H/W)) (Oke 1981).
MORF_NOT = ("Bina yüksekliği OSM 'height' ya da 'building:levels' etiketinden, yoksa taban alanından tahmin edilir; "
            "tahmin oranı yüksekse yükseklik, emsal, H/W ve SVF göstergedir. Ölçüler OSM bina doluluğu kadar doğrudur.")


def _kare_m(yer, dist):
    lat, lon = konum(yer)
    crs = _metrik_crs(lat, lon)
    cx, cy = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(crs).iloc[0].coords[0]
    return box(cx - dist, cy - dist, cx + dist, cy + dist), crs


def _binalar_m(alan, yer, dist, kat_m=3.0):
    kare, crs = _kare_m(yer, dist)
    yol = _vy(alan, dist, "bina")
    if os.path.exists(yol):
        return _bellekten("bina_m", yol, lambda: _binalar_hazirla(getir(alan, yer, dist, "bina"), kare, crs, kat_m), str(konum(yer)), kat_m).copy(), kare, crs
    return _binalar_hazirla(getir(alan, yer, dist, "bina"), kare, crs, kat_m), kare, crs


def _binalar_hazirla(b, kare, crs, kat_m):
    if not len(b):
        return gpd.GeoDataFrame(columns=["yukseklik_m"], geometry=[], crs=crs)
    b = b[b.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs)
    b = b[b.intersects(kare)].reset_index(drop=True)
    h, kaynak = _bina_yukseklik(b, kat_m)
    b["yukseklik_m"] = h.to_numpy()
    b["yukseklik_kaynak"] = kaynak
    return b


def _shannon(x, sinirlar):
    p = np.histogram(x, bins=sinirlar)[0].astype(float)
    p = p[p > 0] / p.sum() if p.sum() else p
    return float(-(p * np.log(p)).sum()) if len(p) else np.nan


def _gini(x):
    x = np.sort(np.asarray(x, float))
    n = len(x)
    if n < 2 or x.sum() == 0:
        return np.nan
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def _ag(alan, yer, dist, crs):
    """Yönsüz yürüme ağı (metrik) → (Graph, düğüm listesi, xy dizisi). OSMnx grafı yoksa yol çizgilerinden kurulur."""
    gml = _vy(alan, dist, "yol", "graphml")
    if os.path.exists(gml):
        G = ox.project_graph(ox.load_graphml(gml), to_crs=crs)
        G = ox.convert.to_undirected(G) if G.is_directed() else G      # yaya: tek yön kısıtı yok
        ids = list(G.nodes)
        xy = np.array([(G.nodes[n]["x"], G.nodes[n]["y"]) for n in ids])
        return G, ids, xy
    import momepy
    import shapely
    y = getir(alan, yer, dist, "yol").to_crs(crs).explode(index_parts=False)
    y = y[y.geom_type == "LineString"]
    # kesişimlerde düğümle (birleşim çizgileri kesişim noktalarından böler): düğümsüz çizgi verisinde ağ kopuk kalmasın
    parca = shapely.get_parts(shapely.union_all(y.geometry.to_numpy()))
    y = gpd.GeoDataFrame(geometry=parca[shapely.get_type_id(parca) == 1], crs=crs).reset_index(drop=True)
    y["length"] = y.length
    G = momepy.gdf_to_nx(y[["length", "geometry"]], approach="primal", length="length", multigraph=False,
                         directed=False)
    ids = list(G.nodes)
    return G, ids, np.array(ids, dtype=float)


def _yonelim(cizgiler, kutu=36):
    """Sokak yönelim entropisi H₀ ve düzen φ (Boeing 2019): kenar uç noktaları arası kerteriz, karşılıklı yönlerle."""
    k = []
    for g_ in cizgiler.geometry:
        for p in (getattr(g_, "geoms", None) or [g_]):
            (x0, y0), (x1, y1) = p.coords[0], p.coords[-1]
            if (x0, y0) != (x1, y1):
                b_ = math.degrees(math.atan2(x1 - x0, y1 - y0)) % 360
                k += [b_, (b_ + 180) % 360]
    if not k:
        return np.nan, np.nan
    w = 360 / kutu
    say = np.bincount((((np.array(k) + w / 2) % 360) // w).astype(int), minlength=kutu)[:kutu]
    p = say[say > 0] / say.sum()
    H0 = float(-(p * np.log(p)).sum())
    return H0, 1 - ((H0 - math.log(4)) / (math.log(kutu) - math.log(4))) ** 2


def morfoloji(alan, yer, dist, boyut=250, kat_m=3.0, profil=True, onizleme=True):
    """Kentsel biçim ölçüleri → (binalar, sokaklar, altıgenler) metrik CRS'de; GeoPackage'a yazılır."""
    import momepy
    b, kare, crs = _binalar_m(alan, yer, dist, kat_m)
    if not len(b):
        raise ValueError("Bina verisi yok: OSM'de bu alanda bina çizilmemiş olabilir.")
    b["taban_m2"] = b.area
    b["cevre_m"] = b.length
    b["kat"] = np.maximum(1, np.round(b["yukseklik_m"] / kat_m))
    b["kat_alani_m2"] = b["taban_m2"] * b["kat"]
    b["hacim_m3"] = b["taban_m2"] * b["yukseklik_m"]
    b["uzama"] = momepy.elongation(b).to_numpy()
    b["dairesellik"] = momepy.circular_compactness(b).to_numpy()
    b["yon"] = momepy.orientation(b).to_numpy()
    try:
        b["paylasilan_duvar"] = (momepy.shared_walls(b) / b["cevre_m"]).to_numpy()
    except Exception:
        b["paylasilan_duvar"] = np.nan
    y = getir(alan, yer, dist, "yol")
    if len(y):
        y = y[y["sinif"].isin(["arter", "cadde", "sokak", "servis"])].to_crs(crs)
        y = y[y.intersects(kare)].explode(index_parts=False).reset_index(drop=True)
        y = y[y.geom_type == "LineString"].reset_index(drop=True)
    if profil and len(y):
        try:
            sp = momepy.street_profile(y, b, distance=10, tick_length=50, height=b["yukseklik_m"].reset_index(drop=True))
            for c in sp.columns:
                y[c] = sp[c].to_numpy()
        except Exception as ex:
            print("Sokak profili hesaplanamadı:", type(ex).__name__)
    if len(y) and "hw_ratio" in y.columns:
        hw = y["hw_ratio"].fillna(0).to_numpy()
        ac = y["openness"].fillna(1).clip(0, 1).to_numpy()
        y["svf_kanyon"] = (ac + (1 - ac) / np.sqrt(1 + (2 * hw) ** 2)).round(3)
    # kavşaklar ve yönelim düzeni (Boeing 2019)
    kavsak = gpd.GeoDataFrame(geometry=[], crs=crs)
    phi = H0 = np.nan
    try:
        G, ids, xy = _ag(alan, yer, dist, crs)
        derece = np.array([G.degree(n) for n in ids])
        kavsak = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xy[derece >= 3, 0], xy[derece >= 3, 1]), crs=crs)
        kavsak = kavsak[kavsak.within(kare)]
        H0, phi = _yonelim(y)
    except Exception as ex:
        print("Ağ ölçüleri hesaplanamadı:", type(ex).__name__)
    # altıgen toplama
    hx = _hex_izgara(kare, boyut, crs)
    hx["alan_ha"] = hx.area / 1e4
    kes = gpd.overlay(b[["taban_m2", "kat", "yukseklik_m", "geometry"]].assign(_bi=np.arange(len(b))),
                      hx[["hex_no", "geometry"]], how="intersection", keep_geom_type=True)
    kes["parca_m2"] = kes.area
    kes["parca_kat_m2"] = kes["parca_m2"] * kes["kat"]
    tt = kes.groupby("hex_no").agg(taban=("parca_m2", "sum"), katalan=("parca_kat_m2", "sum"))
    hx = hx.merge(tt, on="hex_no", how="left").fillna({"taban": 0, "katalan": 0})
    hx["yogunluk_bsf_%"] = (100 * hx["taban"] / hx.area).round(1)
    hx["yogunluk_emsal"] = (hx["katalan"] / hx.area).round(2)
    m = gpd.sjoin(gpd.GeoDataFrame(b.drop(columns="geometry"), geometry=b.representative_point(), crs=crs),
                  hx[["hex_no", "geometry"]], predicate="within", how="inner")
    ag = m.groupby("hex_no").apply(lambda d: pd.Series({
        "bina": len(d),
        "boyut_taban_ort_m2": d["taban_m2"].mean(),
        "boyut_yukseklik_ort_m": np.average(d["yukseklik_m"], weights=d["taban_m2"]),
        "boyut_yukseklik_geo_m": float(np.exp(np.log(d["yukseklik_m"]).mean())),
        "bicim_uzama_ort": d["uzama"].mean(),
        "bicim_dairesellik_ort": d["dairesellik"].mean(),
        "dagilim_yon_sapma": d["yon"].std(),
        "cesitlilik_taban_shannon": _shannon(d["taban_m2"], [0, 50, 100, 200, 500, 1000, 5000, 1e9]),
        "cesitlilik_yukseklik_gini": _gini(d["yukseklik_m"]),
        "tahmin_yukseklik_%": 100 * (d["yukseklik_kaynak"] == "tahmin").mean(),
    }), include_groups=False)
    hx = hx.merge(ag, on="hex_no", how="left")
    hx["yogunluk_bina_ha"] = (hx["bina"].fillna(0) / hx["alan_ha"]).round(2)
    if len(kavsak):
        kk = gpd.sjoin(kavsak[["geometry"]], hx[["hex_no", "geometry"]], predicate="within").groupby("hex_no").size()
        hx["baglanti_kavsak_km2"] = (hx["hex_no"].map(kk).fillna(0) / (hx["alan_ha"] / 100)).round(1)
    if len(y):
        ys_ = gpd.overlay(y[[c for c in ("hw_ratio", "svf_kanyon", "width") if c in y.columns] + ["geometry"]],
                          hx[["hex_no", "geometry"]], how="intersection", keep_geom_type=True)
        ys_["L"] = ys_.length
        hx["baglanti_yol_km_km2"] = (hx["hex_no"].map(ys_.groupby("hex_no")["L"].sum()).fillna(0) / 1000
                                     / (hx["alan_ha"] / 100)).round(2)
        for c, ad in (("hw_ratio", "baglanti_hw_ort"), ("svf_kanyon", "baglanti_svf_kanyon_ort"), ("width", "boyut_sokak_genislik_m")):
            if c in ys_.columns:
                d_ = ys_.dropna(subset=[c])
                hx[ad] = hx["hex_no"].map(d_.groupby("hex_no").apply(lambda q: np.average(q[c], weights=q["L"]),
                                                                       include_groups=False)).round(3)
    hx = hx.drop(columns=["taban", "katalan"]).round(3)
    tahmin = float((b["yukseklik_kaynak"] == "tahmin").mean() * 100)
    ozet = pd.DataFrame([
        {"karakter": "boyut", "olcu": "bina sayısı", "deger": len(b)},
        {"karakter": "boyut", "olcu": "ortalama taban alanı (m²)", "deger": round(b["taban_m2"].mean(), 1)},
        {"karakter": "boyut", "olcu": "taban alanı ağırlıklı ortalama yükseklik (m)",
         "deger": round(np.average(b["yukseklik_m"], weights=b["taban_m2"]), 1)},
        {"karakter": "yoğunluk", "olcu": "bina taban oranı BSF (%)", "deger": round(100 * b["taban_m2"].sum() / kare.area, 1)},
        {"karakter": "yoğunluk", "olcu": "brüt emsal (Σ kat alanı / alan)", "deger": round(b["kat_alani_m2"].sum() / kare.area, 2)},
        {"karakter": "biçim", "olcu": "ortalama uzama", "deger": round(b["uzama"].mean(), 2)},
        {"karakter": "bağlantı", "olcu": "kavşak yoğunluğu (adet/km²)", "deger": round(len(kavsak) / (kare.area / 1e6), 1)},
        {"karakter": "bağlantı", "olcu": "sokak yönelim düzeni φ (0 düzensiz – 1 ızgara)", "deger": round(phi, 3) if np.isfinite(phi) else None},
        {"karakter": "bağlantı", "olcu": "ortalama sokak H/W", "deger": round(float(y["hw_ratio"].mean()), 2) if len(y) and "hw_ratio" in y else None},
        {"karakter": "çeşitlilik", "olcu": "taban alanı Shannon", "deger": round(_shannon(b["taban_m2"], [0, 50, 100, 200, 500, 1000, 5000, 1e9]), 2)},
        {"karakter": "çeşitlilik", "olcu": "yükseklik Gini", "deger": round(_gini(b["yukseklik_m"]), 3)},
        {"karakter": "veri", "olcu": "yüksekliği tahmin edilen bina (%)", "deger": round(tahmin, 0)},
    ])
    hx.attrs["ozet"] = ozet
    print(ozet.to_string(index=False))
    if tahmin > 50:
        print(f"⚠ Binaların %{tahmin:.0f}'inin yüksekliği tahmin: yükseklik, emsal, H/W ve SVF göstergedir.")
    print("⚠", MORF_NOT)
    gpkg = f"{_ck(alan, 'qgis')}/{alan}_{dist}_morfoloji.gpkg"
    b.to_file(gpkg, layer="binalar", driver="GPKG")
    if len(y):
        y.to_file(gpkg, layer="sokaklar", driver="GPKG")
    hx.to_file(gpkg, layer="altigen", driver="GPKG")
    print("QGIS:", gpkg, "(katmanlar: binalar, sokaklar, altigen)")
    return b, y, hx


# ---------------------------------------------------------------- gök görüş faktörü (raster)
# Ufuk açısı yöntemi (Zakšek, Oštir ve Kokalj 2011, Remote Sensing 3(2):398–415) n yönde R yarıçapında;
# çıktı, kosinüs ağırlıklı görüş faktörüdür: SVF = 1 − (1/n) Σ sin²γᵢ. Bu tanım sonsuz kanyon ortasında
# Oke'nin cos(arctan(2H/W)) bağıntısına analitik olarak eşittir (testlerde doğrulanır).
def _svf(h, res, yaricap=100, yon=16):
    H, W = h.shape
    top = np.zeros((H, W), "float32")
    p = np.pad(h.astype("float32"), int(math.ceil(yaricap / res)) + 1, constant_values=0)
    o = int(math.ceil(yaricap / res)) + 1
    for k in range(yon):
        az = 2 * math.pi * k / yon
        en = np.zeros((H, W), "float32")
        onceki = None
        for adim in range(1, int(yaricap / res) + 1):
            dx, dy = round(adim * math.sin(az)), round(-adim * math.cos(az))
            if (dx, dy) == onceki or (dx, dy) == (0, 0):
                continue
            onceki = (dx, dy)
            d = res * math.hypot(dx, dy)
            np.maximum(en, (p[o + dy:o + dy + H, o + dx:o + dx + W] - h) / d, out=en)
        top += np.sin(np.arctan(np.maximum(en, 0))) ** 2
    return 1 - top / yon


def gok_gorus(alan, yer, dist, res=4, yaricap=100, yon=16, kat_m=3.0, onizleme=True):
    """Sokak düzeyinde gök görüş faktörü (bina yüksekliklerinden) → Katman (0–1; bina içleri boş)."""
    yol = _vy(alan, dist, f"svf_{res}", "tif")
    tr, shape, crs, _ = _izgara(yer, dist, res)
    if os.path.exists(yol):
        a, tr, crs, _ = _raster_oku(yol)
    else:
        b, _, _ = _binalar_m(alan, yer, dist, kat_m)
        hg = _rasterle(b, "yukseklik_m", tr, shape, 0.0, "float32")
        a = _svf(hg, res, yaricap, yon).astype("float32")
        a[hg > 0] = np.nan
        _raster_yaz(yol, a, tr, crs, yaricap=yaricap, yon=yon)
    k = Katman("svf", a, tr, crs, "SVF", "OSM bina yükseklikleri; Zakšek ve diğ. (2011)")
    print(f"Gök görüş faktörü (zemin, {res} m, R={yaricap} m, {yon} yön): medyan {np.nanmedian(a):.2f}, "
          f"%{100 * np.nanmean(a < 0.5):.0f}'i 0,5'in altında (kapalı sokak dokusu)")
    _hizli_harita(k, "cividis", f"{alan}_{dist}_svf", 0.2, 1.0, alan=alan, onizleme=onizleme)
    return k


# ---------------------------------------------------------------- yerel iklim bölgeleri (LCZ)
# Stewart ve Oke (2012), BAMS 93(12):1879–1900, Tablo 3: SVF, H/W, bina (BSF), geçirimsiz (ISF), geçirimli (PSF)
# yüzey oranları (%) ve pürüz elemanı yüksekliği (m). Altıgen başına her LCZ aralığına uzaklık puanlanır, en iyi
# uyan seçilir. LCZ 7 (hafif yapı) malzemeye dayandığı için atanmaz; LCZ 10 (ağır sanayi) OSM sanayi payıyla.
_INF = float("inf")
LCZ = {
    "1": ("kompakt yüksek", "#8c0000", (0.2, 0.4), (2, _INF), (40, 60), (40, 60), (0, 10), (25, _INF)),
    "2": ("kompakt orta", "#d10000", (0.3, 0.6), (0.75, 2), (40, 70), (30, 50), (0, 20), (10, 25)),
    "3": ("kompakt alçak", "#ff0000", (0.2, 0.6), (0.75, 1.5), (40, 70), (20, 50), (0, 30), (3, 10)),
    "4": ("açık yüksek", "#bf4d00", (0.5, 0.7), (0.75, 1.25), (20, 40), (30, 40), (30, 40), (25, _INF)),
    "5": ("açık orta", "#ff6600", (0.5, 0.8), (0.3, 0.75), (20, 40), (30, 50), (20, 40), (10, 25)),
    "6": ("açık alçak", "#ff9955", (0.6, 0.9), (0.3, 0.75), (20, 40), (20, 50), (30, 60), (3, 10)),
    "8": ("geniş alçak", "#bcbcbc", (0.7, 1.0), (0.1, 0.3), (30, 50), (40, 50), (0, 20), (3, 10)),
    "9": ("seyrek yapılı", "#ffccaa", (0.8, 1.0), (0.1, 0.25), (10, 20), (0, 20), (60, 80), (3, 10)),
    "10": ("ağır sanayi", "#555555", (0.6, 0.9), (0.2, 0.5), (20, 30), (20, 40), (40, 50), (5, 15)),
}
LCZ_DOGAL = {"A": ("sık ağaç", "#006a00"), "B": ("seyrek ağaç", "#00aa00"), "C": ("çalı", "#648525"),
             "D": ("alçak bitki", "#b9db79"), "E": ("çıplak kaya/kaplama", "#000000"),
             "F": ("çıplak toprak/kum", "#fbf7ae"), "G": ("su", "#6a6aff")}
LCZ_NOT = ("LCZ ataması OSM bina geometrisi/yükseklikleri ve ESA WorldCover 2021 örtüsüyle yapılan kural tabanlı "
           "ön sınıflamadır; Stewart ve Oke (2012) aralıklarına uzaklık puanı kullanılır. Güven = ikinci en iyi "
           "sınıfla puan farkı (küçükse sınıf sınırdadır).")


def _ceza(v, aralik):
    lo, hi = aralik
    if not np.isfinite(v):
        return np.nan
    if lo <= v <= hi:
        return 0.0
    olcek = (hi - lo) if np.isfinite(hi) and hi > lo else max(lo, 1.0)
    return (lo - v) / olcek if v < lo else (v - hi) / olcek


def _lcz_sinifla(svf, hw, bsf, isf, psf, h, sanayi=0.0):
    puan = {}
    for kod, (_, _, *araliklar) in LCZ.items():
        c = [_ceza(v, a) for v, a in zip((svf, hw, bsf, isf, psf, h), araliklar)]
        c = [x for x in c if np.isfinite(x)]
        if not c:
            continue
        p = float(np.mean(c))
        if kod == "10":
            p += -0.5 if sanayi >= 0.5 else 1.0
        puan[kod] = p
    sira = sorted(puan.items(), key=lambda kv: kv[1])
    if not sira:
        return None, np.nan
    guven = (sira[1][1] - sira[0][1]) if len(sira) > 1 else np.nan
    return sira[0][0], guven


def lcz(alan, yer, dist, boyut=250, hx=None, svf=None, onizleme=True):
    """Yerel iklim bölgeleri → altıgen GeoDataFrame (lcz, ad, renk, güven) ve pay tablosu.

    hx : morfoloji() altıgenleri (yoksa hesaplanır); svf: gok_gorus() Katmanı (yoksa sokak kanyon SVF'si)
    """
    if hx is None:
        with _ctx.redirect_stdout(_io.StringIO()):
            _, _, hx = morfoloji(alan, yer, dist, boyut)
    hx = hx.copy()
    wc = _worldcover(alan, yer, dist, 10)
    for kod, ad in ((50, "wc_yapi"), (10, "wc_agac"), (20, "wc_cali"), (30, "wc_cayir"), (40, "wc_tarim"),
                    (60, "wc_ciplak"), (80, "wc_su"), (90, "wc_sulak")):
        hx = _zonal(hx, Katman(ad, (wc.dizi == kod).astype("float32"), wc.transform, wc.crs), ad, "ort")
    if svf is not None:
        hx = _zonal(hx, svf, "svf_ort", "ort")
    else:
        hx["svf_ort"] = hx.get("baglanti_svf_kanyon_ort", np.nan)
    try:
        s = getir(alan, yer, dist, "sanayi")
        s = s[s.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(hx.crs)
        kes = gpd.overlay(s[["geometry"]], hx[["hex_no", "geometry"]], how="intersection")
        hx["sanayi_pay"] = hx["hex_no"].map(kes.assign(a=kes.area).groupby("hex_no")["a"].sum()).fillna(0) / hx.area
    except Exception:
        hx["sanayi_pay"] = 0.0
    kodlar, adlar, renkler, guvenler = [], [], [], []
    for r in hx.itertuples():
        bsf = float(np.nan_to_num(hx.at[r.Index, "yogunluk_bsf_%"]))
        yapi = 100 * float(r.wc_yapi) if np.isfinite(r.wc_yapi) else 0.0
        if bsf < 10 and yapi < 30:
            pay = {"G": r.wc_su + r.wc_sulak, "A": r.wc_agac, "C": r.wc_cali, "D": r.wc_cayir + r.wc_tarim,
                   "F": r.wc_ciplak, "E": r.wc_yapi}
            pay = {k: (0 if not np.isfinite(v) else v) for k, v in pay.items()}
            kod = max(pay, key=pay.get)
            if kod == "A" and pay["A"] < 0.5:
                kod = "B"
            kodlar.append(kod), adlar.append(LCZ_DOGAL[kod][0]), renkler.append(LCZ_DOGAL[kod][1]), guvenler.append(np.nan)
            continue
        isf = max(yapi - bsf, 0.0)
        psf = max(100 - bsf - isf, 0.0)
        hw = hx.at[r.Index, "baglanti_hw_ort"] if "baglanti_hw_ort" in hx.columns else np.nan
        h = hx.at[r.Index, "boyut_yukseklik_geo_m"] if "boyut_yukseklik_geo_m" in hx.columns else np.nan
        kod, g = _lcz_sinifla(float(r.svf_ort) if np.isfinite(r.svf_ort) else np.nan,
                              float(hw) if pd.notna(hw) else np.nan, bsf, isf, psf,
                              float(h) if pd.notna(h) else np.nan, float(r.sanayi_pay))
        kodlar.append(kod), adlar.append(LCZ[kod][0] if kod else None), renkler.append(LCZ[kod][1] if kod else "#999")
        guvenler.append(round(g, 2) if np.isfinite(g) else np.nan)
    hx["lcz"], hx["lcz_ad"], hx["lcz_renk"], hx["lcz_guven"] = kodlar, adlar, renkler, guvenler
    pay = hx.groupby(["lcz", "lcz_ad"]).size().rename("altigen").reset_index()
    pay["pay_%"] = (100 * pay["altigen"] / pay["altigen"].sum()).round(1)
    pay = pay.sort_values("pay_%", ascending=False)
    hx.attrs["pay"] = pay
    print("Yerel iklim bölgeleri (Stewart ve Oke 2012):")
    print(pay.to_string(index=False))
    print("⚠", LCZ_NOT)
    lj_ = hx.dropna(subset=["lcz_renk"]).drop_duplicates("lcz_renk")
    ad_ = next((c for c in ("lcz_ad", "lcz") if c in hx), None)
    _hucre_harita(hx, hx["lcz_renk"].fillna("#f1efe9"), f"{alan}_{dist}_lcz", alan, dist, [("alan", q["lcz_renk"], q[ad_]) for _, q in lj_.iterrows()] if ad_ else [], onizleme=onizleme)
    hx.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_lcz.geojson", driver="GeoJSON")
    return hx, pay


# ================================================================ ERİŞİLEBİLİRLİK (MPYY + UNA)
# Yürüme mesafeleri: Mekânsal Planlar Yapım Yönetmeliği (RG 14.06.2014/29030) Madde 12(2)–(3).
# 12(4): brüt yoğunluk ≤ 100 kişi/ha, dağınık kırsal yerleşme ya da engel varsa mesafeler artırılabilir.
# Erişilebilirlik indeksleri: Sevtsuk ve Mekonnen (2012), Revue Int. de Géomatique 22(2):287–305 —
# Reach[i] = Σ W[j] (d[i,j] ≤ r);  Gravity[i] = Σ W[j]·e^(−β·d[i,j]) (d ≤ r), β = 0,00217 /m (yürüme;
# Handy ve Niemeier 1997, 0,18136 /dk karşılığı). Mesafeler ağ üzerinde (yaya dahil tüm yollar, yönsüz).
MPYY_MESAFE = {"kres_anaokulu": 500, "ilkokul": 500, "ortaokul": 1000, "lise": 2500,
               "aile_sagligi": 500, "oyun_alani": 500, "spor_alani": 500, "cami": 400}
MPYY_KAYNAK = "Mekânsal Planlar Yapım Yönetmeliği (14.06.2014, RG 29030) Madde 12"
YESIL_STANDART = 10.0       # m²/kişi aktif yeşil alan (MPYY Ek-2; ikincil kaynaklarda bildirilen değer)
ERISIM_NOT = ("Okul türü OSM adından çıkarılır (İlkokulu, Ortaokulu, Lisesi, İlköğretim); adı olmayan okullar "
              "'okul (tür bilinmiyor)' sayılır. Aile sağlığı merkezleri ad ile tanınır. Kapsam nüfusu Meta HRSL "
              "(yoksa WorldPop) rasterından; noktalar en yakın ağ düğümüne düz çizgiyle bağlanır.")


def _tr_kucuk(s):
    return str(s).replace("I", "ı").replace("İ", "i").lower()


def donatilar(alan, yer, dist):
    """MPYY Madde 12 kapsamındaki donatılar → nokta GeoDataFrame (tur, ad)."""
    kayit = []

    def ekle(g, tur, ad):
        if len(g):
            p = g.to_crs(_crs_g(g)).representative_point().to_crs(4326)
            for geo, a in zip(p, ad):
                kayit.append({"tur": tur, "ad": a, "geometry": geo})

    o = getir(alan, yer, dist, "okul")
    if len(o):
        ad = o["name"].fillna("") if "name" in o.columns else pd.Series("", index=o.index)
        am = o["amenity"].fillna("") if "amenity" in o.columns else pd.Series("", index=o.index)
        k = ad.map(_tr_kucuk)
        ekle(o[(am == "kindergarten") | k.str.contains("anaokul|kreş|kres")], "kres_anaokulu", ad[(am == "kindergarten") | k.str.contains("anaokul|kreş|kres")])
        m_ilk = k.str.contains("ilkokul|ilköğretim|ilkogretim")
        m_orta = k.str.contains("ortaokul|ilköğretim|ilkogretim")
        m_lise = k.str.contains("lise")
        ekle(o[m_ilk], "ilkokul", ad[m_ilk])
        ekle(o[m_orta], "ortaokul", ad[m_orta])
        ekle(o[m_lise], "lise", ad[m_lise])
        bilinmez = (am == "school") & ~(m_ilk | m_orta | m_lise) & ~k.str.contains("üniversite|universite|fakülte|anaokul")
        ekle(o[bilinmez], "okul_turu_bilinmiyor", ad[bilinmez])
    s = getir(alan, yer, dist, "saglik")
    if len(s):
        ad = s["name"].fillna("") if "name" in s.columns else pd.Series("", index=s.index)
        k = ad.map(_tr_kucuk)
        m = k.str.contains("aile sağlığı|aile sagligi|\\basm\\b")
        ekle(s[m], "aile_sagligi", ad[m])
    y = getir(alan, yer, dist, "yesil")
    if len(y) and "leisure" in y.columns:
        m = y["leisure"].astype(str) == "playground"
        ekle(y[m], "oyun_alani", y["name"].fillna("")[m] if "name" in y.columns else [""] * int(m.sum()))
    i = getir(alan, yer, dist, "ibadet")
    if len(i):
        ad = i["name"].fillna("") if "name" in i.columns else pd.Series("", index=i.index)
        din = i["religion"].astype(str) if "religion" in i.columns else pd.Series("", index=i.index)
        m = (din == "muslim") | ad.map(_tr_kucuk).str.contains("cami|mescit")
        ekle(i[m], "cami", ad[m])
    g = gpd.GeoDataFrame(kayit, geometry="geometry", crs=4326) if kayit else gpd.GeoDataFrame(
        columns=["tur", "ad"], geometry=[], crs=4326)
    return g


def erisim(alan, yer, dist, turler=None, beta=0.00217, boyut=250, onizleme=True):
    """MPYY yürüme mesafesine göre donatı erişimi ve UNA Reach/Gravity → (özet tablo, binalar, altıgenler)."""
    import networkx as nx
    from scipy.spatial import cKDTree
    kare, crs = _kare_m(yer, dist)
    Gp, ids, xy = _ag(alan, yer, dist, crs)
    agac = cKDTree(xy)
    dugum = np.empty(len(ids), dtype=object)
    dugum[:] = ids

    def bagla(pts):
        d, i = agac.query(np.c_[pts.x, pts.y])
        return dugum[i], d

    b, _, _ = _binalar_m(alan, yer, dist)
    bp = b.representative_point()
    b_n, b_o = bagla(bp)
    try:
        na, ntr, _ = nufus(alan, yer, dist)
        import rasterio
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        npt = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
        npt = npt[npt.within(kare)]
        n_n, n_o = bagla(npt.geometry)
        kisi = npt["kisi"].to_numpy()
    except Exception:
        npt, n_n, n_o, kisi = None, None, None, None
    d = donatilar(alan, yer, dist)
    d = d.to_crs(crs) if len(d) else d
    turler = turler or [t for t in MPYY_MESAFE if len(d) and (d["tur"] == t).any()]
    satir = []
    hx = _hex_izgara(kare, boyut, crs)
    for tur in turler:
        r = MPYY_MESAFE.get(tur, 500)
        hd = d[d["tur"] == tur]
        if not len(hd):
            satir.append({"donati": tur, "tesis": 0, "mpyy_m": r, "nufus_kapsam_%": 0.0})
            continue
        h_n, h_o = bagla(hd.geometry)
        en_yakin = nx.multi_source_dijkstra_path_length(Gp, set(h_n), cutoff=r * 2, weight="length")
        bd = np.array([en_yakin.get(n, np.inf) for n in b_n]) + b_o
        b[f"d_{tur}_m"] = np.round(bd, 0)
        b[f"kapsam_{tur}"] = bd <= r
        reach = dict.fromkeys(ids, 0.0)
        grav = dict.fromkeys(ids, 0.0)
        for hn, ho in zip(h_n, h_o):
            for n, dd in nx.single_source_dijkstra_path_length(Gp, hn, cutoff=r, weight="length").items():
                reach[n] += 1.0
                grav[n] += math.exp(-beta * (dd + ho))
        b[f"reach_{tur}"] = [reach[n] for n in b_n]
        b[f"gravity_{tur}"] = np.round([grav[n] * math.exp(-beta * o) for n, o in zip(b_n, b_o)], 4)
        kayit = {"donati": tur, "tesis": len(hd), "mpyy_m": r,
                 "bina_kapsam_%": round(100 * float((bd <= r).mean()), 1),
                 "medyan_mesafe_m": round(float(np.median(bd[np.isfinite(bd)])), 0) if np.isfinite(bd).any() else None}
        if kisi is not None:
            nd = np.array([en_yakin.get(n, np.inf) for n in n_n]) + n_o
            kayit["nufus_kapsam_%"] = round(100 * float(kisi[nd <= r].sum() / max(kisi.sum(), 1)), 1)
            kayit["kapsam_disi_nufus"] = int(round(float(kisi[nd > r].sum())))
            np_ = npt.assign(_k=(nd <= r) * kisi)
            j = gpd.sjoin(np_[["kisi", "_k", "geometry"]], hx[["hex_no", "geometry"]], predicate="within")
            gg = j.groupby("hex_no")[["kisi", "_k"]].sum()
            hx[f"kapsam_{tur}_%"] = hx["hex_no"].map((100 * gg["_k"] / gg["kisi"].where(gg["kisi"] > 0)).round(1))
        satir.append(kayit)
    t = pd.DataFrame(satir)
    if kisi is not None:
        j = gpd.sjoin(npt[["kisi", "geometry"]], hx[["hex_no", "geometry"]], predicate="within").groupby("hex_no")["kisi"].sum()
        hx["nufus"] = hx["hex_no"].map(j).fillna(0).round(0)
        hx["brut_yogunluk_kisi_ha"] = (hx["nufus"] / (hx.area / 1e4)).round(1)
        dusuk = float((hx["brut_yogunluk_kisi_ha"] <= 100).mean() * 100)
        print(f"Brüt yoğunluk ≤ 100 kişi/ha olan altıgenler %{dusuk:.0f}: MPYY 12(4) gereği bu bölgelerde mesafeler artırılabilir.")
    print("Donatı erişimi —", MPYY_KAYNAK)
    print(t.to_string(index=False))
    print("Erişilebilirlik indeksleri: Reach ve Gravity (Sevtsuk ve Mekonnen 2012), β =", beta, "/m")
    print("⚠", ERISIM_NOT)
    b.drop(columns=[c for c in b.columns if c.startswith("kapsam_")]).to_file(
        f"{_ck(alan, 'qgis')}/{alan}_{dist}_erisim.gpkg", layer="binalar", driver="GPKG")
    hx.to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_erisim.gpkg", layer="altigen", driver="GPKG")
    t.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_erisim.csv", index=False, encoding="utf-8-sig")
    return t, b, hx


# ================================================================ MEKÂNSAL İSTATİSTİK
# Küresel Moran's I, yerel Moran (LISA, Anselin 1995) ve Getis-Ord Gi* (Getis ve Ord 1992; Ord ve Getis 1995).
# Komşuluk: kraliçe (queen) bitişikliği, satır standardize; anlamlılık 999 koşullu permütasyonla (PySAL/esda).
LISA_AD = {1: "yüksek-yüksek", 2: "düşük-yüksek", 3: "düşük-düşük", 4: "yüksek-düşük"}


def mekansal_istatistik(hx, sutun, izin=999, alfa=0.05, tohum=1, alan=None, onizleme=True):
    """Bir göstergenin kümelenmesi → hx'e LISA ve Gi* sütunları eklenir; (hx, özet sözlük)."""
    from libpysal.weights import Queen, KNN
    import esda
    import warnings
    g = hx[hx[sutun].notna()].copy()
    idx = g.index
    g = g.reset_index(drop=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        w = Queen.from_dataframe(g, use_index=False, silence_warnings=True)
        if w.islands:
            w = KNN.from_dataframe(g, k=min(6, len(g) - 1))
        w.transform = "r"
        y = g[sutun].astype(float).to_numpy()
        mi = esda.Moran(y, w, permutations=izin)
        ml = esda.Moran_Local(y, w, permutations=izin, seed=tohum)
        gi = esda.G_Local(y, w, transform="B", permutations=izin, star=True, seed=tohum)
    lisa = np.where(ml.p_sim < alfa, pd.Series(ml.q).map(LISA_AD).to_numpy(), "anlamsız")
    sicak = np.where(gi.p_sim < alfa, np.where(gi.Zs > 0, "sıcak nokta", "soğuk nokta"), "anlamsız")
    hx.loc[idx, f"{sutun}_lisa"] = lisa
    hx.loc[idx, f"{sutun}_gi_z"] = np.round(gi.Zs, 2)
    hx.loc[idx, f"{sutun}_kume"] = sicak
    oz = {"gosterge": sutun, "moran_I": round(float(mi.I), 3), "p": round(float(mi.p_sim), 4),
          "sicak": int((sicak == "sıcak nokta").sum()), "soguk": int((sicak == "soğuk nokta").sum()), "n": len(g)}
    yorum = "anlamlı kümelenme" if mi.p_sim < alfa and mi.I > 0 else (
        "anlamlı dağılma" if mi.p_sim < alfa else "rastgele dağılımdan ayırt edilemiyor")
    print(f"{sutun}: Moran's I = {mi.I:.3f} (p = {mi.p_sim:.4f}, {izin} permütasyon) → {yorum} | "
          f"Gi*: {oz['sicak']} sıcak, {oz['soguk']} soğuk nokta (p < {alfa})")
    if alan:
        kr_ = {"sıcak nokta": "#c0392b", "soğuk nokta": "#2c7fb8"}
        _hucre_harita(hx, hx[f"{sutun}_kume"].map(kr_).fillna("#e6e2d8"), f"{alan}_{sutun}_gi", alan, 0,
                      [("alan", "#c0392b", "yüksek değer kümesi"), ("alan", "#2c7fb8", "düşük değer kümesi"), ("alan", "#e6e2d8", "anlamlı küme yok")], onizleme=onizleme)
    return hx, oz


def iliski(hx, sutunlar=None, alan=None, en_az=10, onizleme=True):
    """Göstergeler arası Spearman sıra korelasyonu → (ρ tablosu, p tablosu); güçlü ilişkiler yazdırılır."""
    from scipy.stats import spearmanr
    sayisal = [c for c in (sutunlar or hx.columns) if c in hx.columns and pd.api.types.is_numeric_dtype(hx[c])
               and hx[c].notna().sum() >= en_az and hx[c].nunique() > 2 and c != "hex_no"]
    d = hx[sayisal].astype(float)
    rho = pd.DataFrame(np.nan, index=sayisal, columns=sayisal)
    p = rho.copy()
    for i, a in enumerate(sayisal):
        rho.loc[a, a] = 1.0
        for b_ in sayisal[i + 1:]:
            m = d[[a, b_]].dropna()
            if len(m) >= en_az:
                r, pv = spearmanr(m[a], m[b_])
                rho.loc[a, b_] = rho.loc[b_, a] = round(float(r), 3)
                p.loc[a, b_] = p.loc[b_, a] = float(pv)
    ciftler = [(a, b_, rho.loc[a, b_], p.loc[a, b_]) for i, a in enumerate(sayisal) for b_ in sayisal[i + 1:]
               if np.isfinite(rho.loc[a, b_]) and p.loc[a, b_] < 0.05]
    ciftler.sort(key=lambda t: -abs(t[2]))
    print("En güçlü anlamlı ilişkiler (Spearman ρ, p < 0,05):")
    for a, b_, r, pv in ciftler[:10]:
        print(f"  {a} ↔ {b_}: ρ = {r:+.2f} (p = {pv:.3g})")
    if alan and len(sayisal) > 1:
        fig = Figure(figsize=(1.0 + 0.42 * len(sayisal), 0.8 + 0.42 * len(sayisal)), facecolor="white")
        ax = fig.add_axes([0.42, 0.42, 0.55, 0.55])
        ax.imshow(rho.to_numpy(float), cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(len(sayisal)), sayisal, rotation=90, fontsize=6)
        ax.set_yticks(range(len(sayisal)), sayisal, fontsize=6)
        hedef = f"{_ck(alan, 'tablo')}/{alan}_iliski.png"
        fig.savefig(hedef, dpi=160)
        if onizleme:
            _onizle(hedef, 600)
    return rho, p


# ================================================================ SENTEZ: ÖN UYGUNLUK, TEHLİKE × MARUZİYET, KENTSEL REHBER
# Tehlike göstergeleri ÇŞB "İmar Planına Esas Jeolojik-Jeoteknik ve Mikrobölgeleme Etüt Raporlarında
# Uygulamalara İlişkin Esaslar" (30.01.2015) ÖA/UOA sınıflarına ön gösterge olarak eşlenir; kesin sınıf etütle belirlenir.
# Maruziyet: nüfus (HRSL/WorldPop) yoksa bina kat alanı; alan içi üçte birlik dilimler.
# Öncelik = tehlike düzeyi (0–3) × maruziyet (1–3) matrisi.
SENTEZ_NOT = ("Sentez bir ön değerlendirmedir: her gösterge kendi yönteminin sınırını taşır (30 m DSM, topoğrafik "
              "Vs30, HAND senaryosu, OSM doluluğu). ÖA/UOA etiketleri 'inceleme gerektirir' anlamındadır; yerleşime "
              "uygunluk sınıfı ancak imar planına esas jeolojik-jeoteknik etütle kesinleşir.")
ONCELIK = {0: {1: "düşük", 2: "düşük", 3: "düşük"}, 1: {1: "düşük", 2: "düşük", 3: "orta"},
           2: {1: "orta", 2: "orta", 3: "yüksek"}, 3: {1: "orta", 2: "yüksek", 3: "çok yüksek"}}
ONCELIK_RENK = {"düşük": "#b7c6cb", "orta": "#f0c66e", "yüksek": "#d9603b", "çok yüksek": "#8b1e2d", "boş": "#f4f2ec"}
REHBER = {
    "R1": ("Ayrıntılı etüt şartı", "Tehlike düzeyi 3: yoğunluk artışı ve yeni yapılaşma öncesi imar planına esas "
           "jeolojik-jeoteknik etütle ÖA/UOA sınıfı kesinleştirilmeli.", "MPYY Madde 21(6)–(7); Etüt Esasları (30.01.2015)"),
    "R2": ("Zemin iyileştirme önceliği", "Sıvılaşma ya da yumuşak zemin göstergesi ile yüksek maruziyet bir arada: "
           "mevcut yapı stokunda zemin–yapı incelemesi ve iyileştirme programı.", "TBDY 2018 16.6; Tablo 16.1"),
    "R3": ("Taşkın önlemi", "Taşkın senaryosunda bina var: DSİ ile dere yatağı ıslahı koordinasyonu; yeni yapılarda "
           "zemin kat kotu senaryo seviyesinin üzerinde, bodrum kullanımı sınırlı.", "HAND senaryosu (Nobre ve diğ. 2016)"),
    "R4": ("Yeşil koridor / serinletme", "Isı kümelenmesi (Gi* sıcak nokta), düşük bitki örtüsü ve kişi başı yeşil "
           "alan < 10 m²: ağaçlandırma, geçirimli yüzey, yeşil koridor bağlantısı.", "Getis-Ord Gi*; MPYY yeşil alan standardı"),
    "R5": ("Donatı açığı", "Brüt yoğunluk > 100 kişi/ha ve nüfusun yarıdan fazlası ilkokul, aile sağlığı merkezi ve "
           "oyun alanından en az ikisine yürüme mesafesinin dışında: yeni donatı alanı ya da yaya bağlantısı.",
           "MPYY Madde 12(2)–(4)"),
    "R6": ("Sokak kanyonu ısıl stresi", "Ortalama H/W ≥ 1 ve ısı kümelenmesi: gölgeleme, açık renkli yüzey, "
           "havalandırma koridoru.", "Oke (1988) kanyon geometrisi; Gi*"),
    "R7": ("Yamaç yapılaşması", "Eğim ≥ 15° alanda yapı var: şev duraylılığı, yüzey drenajı ve kazı-dolgu denetimi.",
           "Etüt Esasları (30.01.2015) ÖA-2.1"),
    "R8": ("Aktif fay yakını", "Aktif fay izine 1 km'den yakın ve yerleşik: fay zonu (hendek/jeofizik) etüdü; fay "
           "konumu kesinleşmeden yoğunluk artışı ve kritik yapı kararı verilmemeli.", "GEM GAF-DB (Styron ve Pagani 2020)"),
    "R9": ("Güneşlenme yetersizliği", "21 Mart'ta açık zeminin yarısından azı ≥ 2 saat güneş alıyor: yeni yapılarda "
           "yükseklik/aralık denetimi, oyun alanı ve yeşil alanın güneşli kesime alınması.", "BRE 209 (2022) açık alan ölçütü"),
}
FAY_ESIK_KM = 1.0


def _kat_sinif(kat):
    return pd.cut(kat, [0, 2, 5, 9, 1e9], labels=["1–2 kat", "3–5 kat", "6–9 kat", "10+ kat"])


# ================================================================ YERLEŞİME UYGUNLUK ÖN SINIFLAMASI
# Sınıf kodları ve başlıkları: "İmar Planına Esas Jeolojik-Jeoteknik ve Mikrobölgeleme Etüt Raporlarında Uygulamalara
# İlişkin Esaslar" (30.01.2015; 19.08.2008 tarih ve 10337 sayılı Genelge ile birlikte uygulanır; ÇŞB Antalya İl Müdürlüğü
# yayını). Zorunluluk: Mekânsal Planlar Yapım Yönetmeliği Madde 21(6)–(7) (RG 07.06.2024, 32569 değişikliği).
# Resmî metin SAYISAL EŞİK VERMEZ; sınıfı etüdü yapan mühendisler belirler. UYG_ESIK aracın eleme ölçütleridir.
UYG_SINIF = {
    "UA-1": "Uygun alan: zemin ortamlar", "UA-2": "Uygun alan: kaya ortamlar",
    "ÖA-1.1": "Sıvılaşma tehlikesi", "ÖA-1.2": "Diri fayların tetiklediği ikincil yüzey deformasyonu",
    "ÖA-2.1": "Önlem alınabilir stabilite sorunlu alan", "ÖA-2.2": "Önlem alınabilir kaya düşmesi",
    "ÖA-2.3": "Önlem alınabilir heyelan ve kaya düşmesi (kompleks)", "ÖA-2.4": "Önlem alınabilir erime boşlukları",
    "ÖA-3": "Su baskını", "ÖA-4": "Çığ düşmesi", "ÖA-5.1": "Şişme, oturma, taşıma gücü sorunları",
    "ÖA-5.2": "Dolgu alanlar", "ÖA-5.3": "Yüksek yeraltı suyu",
    "AJE": "Ayrıntılı jeoteknik etüt gerektiren alan",
    "UOA-1.1": "Diri fay yüzey faylanması tehlike bölgesi", "UOA-1.2": "Yanal yayılma",
    "UOA-2.1": "Heyelan", "UOA-2.2": "Kaya düşmesi", "UOA-2.3": "Heyelan ve kaya düşmesi (kompleks)",
    "UOA-2.4": "Çökme (karstik boşluk, tasman)", "UOA-3": "Taşkın alanı", "UOA-4": "Çığ düşmesi"}
UYG_DISI = ("ÖA-1.2", "ÖA-2.2", "ÖA-2.3", "ÖA-4", "ÖA-5.2", "UOA-1.2", "UOA-2.1", "UOA-2.2", "UOA-2.3", "UOA-4")
UYG_ESIK = {"egim_oa": 15.0, "egim_aje": 30.0, "lpi_oa": 5.0, "yass_m": 3.0, "taskin_pay": 0.25, "dsi_uoa": 0.25,
            "fay_km": 1.0}
UYG_DURUM = {"uygun değil": "#7a1f16", "ayrıntılı etüt": "#c4573a", "önlemli": "#e8c078", "veri yetersiz": "#c9cdd0",
             "uygun": "#7fa98a"}
UYG_NOT = ("Bu bir ön sınıflamadır; resmî yerleşime uygunluk sınıfı değildir. Resmî esaslar sınıfları tanımlar, sayısal eşik "
           "vermez; eşikler aracın eleme ölçütleridir. Sınıf yalnız onaylı imar planına esas etütle kesinleşir (MPYY 21/6–7).")


def _uygunluk_ata(hx, alan, crs, durum=None):
    """Sentez göstergelerinden hücre bazında yerleşime uygunluk ön sınıfı, gerekçe ve eksik veri listesi."""
    durum = {} if durum is None else durum
    E = UYG_ESIK

    def sut(c, v=np.nan):
        return hx[c] if c in hx.columns else pd.Series(v, index=hx.index)

    kuyu = pd.Series(0, index=hx.index)
    sisme_max = pd.Series(None, index=hx.index, dtype=object)
    sd, lb = f"{VERI}/{alan}/{alan}_sondaj.csv", f"{VERI}/{alan}/{alan}_lab.csv"
    if os.path.exists(sd):
        try:
            t = _tablo_oku(sd, ["enlem", "boylam"]).dropna(subset=["enlem", "boylam"]).drop_duplicates("kuyu")
            g = gpd.GeoDataFrame(t[["kuyu"]], geometry=gpd.points_from_xy(t["boylam"], t["enlem"]), crs=4326).to_crs(crs)
            j = gpd.sjoin(g, hx[["hex_no", "geometry"]], predicate="within")
            kuyu = hx["hex_no"].map(j.groupby("hex_no").size()).fillna(0).astype(int)
            if os.path.exists(lb):
                with _ctx.redirect_stdout(_io.StringIO()):
                    ss = sisme(lb)
                ss["_d"] = ss["olculen_sinif"].where(ss["olculen_sinif"].notna(), ss["uzlasi"])
                ss["_s"] = ss["_d"].map(lambda v: _DERECE.index(v) if v in _DERECE else -1)
                m = j.merge(ss[["kuyu", "_s"]], on="kuyu").groupby("hex_no")["_s"].max()
                sisme_max = hx["hex_no"].map(m)
        except Exception as ex:
            durum["uygunluk/sondaj"] = f"okunamadı ({type(ex).__name__})"
    hx["kuyu_sayisi"] = kuyu
    # onaylı etüt haritası: resmî sınıf her şeyin önündedir
    resmi = pd.Series(None, index=hx.index, dtype=object)
    et = f"{VERI}/{alan}/{alan}_etut.geojson"
    if os.path.exists(et):
        g = gpd.read_file(et).to_crs(crs)
        if "sinif" not in g:
            raise ValueError(f"{et}: 'sinif' sütunu gerekir (ör. ÖA-5.1).")
        kes = gpd.overlay(g[["sinif", "geometry"]], hx[["hex_no", "geometry"]], how="intersection")
        kes["a"] = kes.area
        pay = kes.groupby(["hex_no", "sinif"])["a"].sum().reset_index()
        top = pay.sort_values("a", ascending=False).drop_duplicates("hex_no").set_index("hex_no")
        ha = dict(zip(hx["hex_no"], hx.area))
        resmi = hx["hex_no"].map({h: r["sinif"] for h, r in top.iterrows() if r["a"] >= 0.5 * ha[h]})
        durum["onaylı etüt"] = "var"
    hx["etut_sinifi"] = resmi
    dsi_var = "dsi_taskin_pay" in hx.columns
    dr, kd, gr, ek = [], [], [], []
    em, tp, dp, lpi, ya, fk, ck = (sut(c) for c in ("egim_maks", "taskin_pay", "dsi_taskin_pay", "lpi_maks", "yass_ort", "fay_km", "cokme"))
    zs, dk = sut("zemin_sinifi", None), sut("dik_pay")
    tk = sut("taskin_kaynak", "dere yükselme senaryosu")
    tg, to_ = (sut(c) for c in ("taskin_guclu", "taskin_olasi"))

    def dik(i):
        if pd.isna(dk[i]):
            return ""
        return f", hücrenin %{100 * dk[i]:.0f}'i ≥ {E['egim_oa']:g}°" + ("; dar bir şerit, yol dolgusu ya da yarma olabilir, yerinde bakılmalı"
                                                                         if dk[i] < 0.05 else "")
    for i in hx.index:
        b, n = [], []                                    # b: (kod, düzey, gerekçe); n: eksik veri
        if dp[i] >= E["dsi_uoa"]:
            b.append(("UOA-3", "uygun değil", f"hücrenin %{100 * dp[i]:.0f}'i DSİ taşkın sınırında"))
        elif dp[i] > 0:
            b.append(("ÖA-3", "önlemli", f"hücrenin %{100 * dp[i]:.0f}'i DSİ taşkın sınırında"))
        elif tp[i] >= E["taskin_pay"]:
            b.append(("ÖA-3", "önlemli", f"{tk[i]}: su altındaki pay %{100 * tp[i]:.0f}" + (
                "" if pd.isna(tg[i]) else " (güçlü)" if tg[i] >= E["taskin_pay"] else " (olası)" if to_[i] >= E["taskin_pay"] else " (zayıf: yan dere ya da yükselme senaryosu)") +
                "; UOA-3 olup olmadığı DSİ verisiyle"))
        if em[i] >= E["egim_aje"]:
            b.append(("AJE", "ayrıntılı etüt", f"en çok eğim {em[i]:.0f}°{dik(i)}; ÖA-2.1 / UOA-2.1 ayrımı şev analiziyle"))
        elif em[i] >= E["egim_oa"]:
            b.append(("ÖA-2.1", "önlemli", f"en çok eğim {em[i]:.0f}°{dik(i)}"))
        if em[i] >= E["egim_oa"]:
            n.append("şev duraylılık analizi")
        if lpi[i] > E["lpi_oa"]:
            b.append(("ÖA-1.1", "önlemli", f"LPI {lpi[i]:.1f} (SPT)"))
        elif pd.isna(lpi[i]) and zs[i] not in ("ZA", "ZB", "ZC") and not ya[i] > 20:      # YASS bilinmiyorsa soru açık kalır
            n.append("sıvılaşma için SPT ve yeraltı suyu ölçümü")
        if ck[i] in ("orta", "yüksek"):
            b.append(("AJE" if ck[i] == "yüksek" else "ÖA-2.4", "ayrıntılı etüt" if ck[i] == "yüksek" else "önlemli",
                      f"çökme inceleme önceliği {ck[i]}; ÖA-2.4 / UOA-2.4 ayrımı jeofizik ve sondajla"))
            n.append("jeofizik (ERT)")
        if sisme_max[i] is not None and pd.notna(sisme_max[i]) and sisme_max[i] >= _DERECE.index("yüksek"):
            b.append(("ÖA-5.1", "önlemli", f"şişme derecesi {_DERECE[int(sisme_max[i])]} (laboratuvar)"))
        elif zs[i] == "ZE":
            b.append(("ÖA-5.1", "önlemli", "yumuşak zemin göstergesi (eğimden kestirilen ZE)"))
        if ya[i] <= E["yass_m"]:
            b.append(("ÖA-5.3", "önlemli", f"yeraltı suyu derinliği {ya[i]:.1f} m"))
        if fk[i] <= E["fay_km"]:
            b.append(("AJE", "ayrıntılı etüt", f"aktif fay izi {fk[i]:.1f} km; UOA-1.1 olup olmadığı fay zonu etüdüyle"))
            n.append("fay zonu etüdü")
        if pd.isna(fk[i]):
            n.append("diri fay verisi")
        if pd.isna(em[i]):
            n.append("eğim verisi")
        if not dsi_var:
            n.append("DSİ taşkın görüşü")
        if not kuyu[i]:
            n.append("sondaj ve laboratuvar")
        if isinstance(resmi[i], str):
            k0 = resmi[i].strip().upper().replace("OA-", "ÖA-").replace("UÖA", "UOA")
            d = "uygun değil" if k0.startswith("UOA") else "ayrıntılı etüt" if k0.startswith("AJE") else \
                "önlemli" if k0.startswith("ÖA") else "uygun"
            fark = sorted({x[0] for x in b if x[0] != k0})
            dr.append(d), kd.append(k0), ek.append("")
            gr.append("onaylı etüt haritası" + (f"; araç ayrıca {', '.join(fark)} göstergesi buldu" if fark else ""))
            continue
        sira = ["uygun değil", "ayrıntılı etüt", "önlemli"]
        d = next((x for x in sira if any(y[1] == x for y in b)), None)
        if d is None:                                    # gösterge yok: yalnız veri tamsa "uygun"
            d = "veri yetersiz" if n else "uygun"
        dr.append(d)
        kd.append(", ".join(dict.fromkeys(x[0] for x in b)) or ("UA" if d == "uygun" else "–"))
        gr.append("; ".join(x[2] for x in b) or ("gösterge yok, gereken veriler var" if d == "uygun" else
                                                 "gösterge yok, ama uygun demek için veri eksik"))
        ek.append(", ".join(dict.fromkeys(n)))
    hx["uygunluk"], hx["uygunluk_kod"], hx["uygunluk_gerekce"], hx["uygunluk_eksik"] = dr, kd, gr, ek
    hx["on_uygunluk"] = [f"{a}: {b_}" if b_ != "–" else a for a, b_ in zip(dr, kd)]
    return hx


def uygunluk(alan, yer, dist, boyut=250, hx=None, onizleme=True, **sentez_ayar):
    """Yerleşime uygunluk ön sınıflaması → (altıgenler, sınıf özeti, veri ihtiyacı listesi).

    Durumlar: uygun değil (UOA) | ayrıntılı etüt (AJE) | önlemli (ÖA) | uygun (UA) | veri yetersiz.
    Araç, sondaj ve DSİ verisi olmayan hücreye hiçbir zaman "uygun" demez.
    hx: ka.sentez çıktısı (verilmezse çalıştırılır). İsteğe bağlı resmî veriler (veri/<alan>/ klasörü):
      <alan>_etut.geojson        onaylı etüdün yerleşime uygunluk poligonları, 'sinif' sütunu (ör. ÖA-5.1); önceliklidir
      <alan>_dsi_taskin.geojson  DSİ taşkın yayılım sınırı
      <alan>_sondaj.csv, <alan>_lab.csv  sondaj/SPT ve kıvam limitleri
    """
    if hx is None:
        with _ctx.redirect_stdout(_io.StringIO()):
            hx, _, _ = sentez(alan, yer, dist, boyut, onizleme=False, **sentez_ayar)
    ha, nuf = hx.area / 1e4, hx["nufus"] if "nufus" in hx else pd.Series(np.nan, index=hx.index)
    d = pd.DataFrame({"durum": hx["uygunluk"], "ha": ha, "nufus": nuf})
    oz = d.groupby("durum").agg(hucre=("ha", "size"), alan_ha=("ha", "sum"), nufus=("nufus", "sum"))
    oz = oz.reindex([k for k in UYG_DURUM if k in oz.index]).round(0).reset_index()
    kod = hx.assign(kod=hx["uygunluk_kod"].str.split(", ")).explode("kod")
    kt = kod[kod["kod"] != "–"].groupby("kod").size().rename("hucre").reset_index()
    kt["tanim"] = kt["kod"].map({**UYG_SINIF, "UA": "Uygun alan (UA-1/UA-2 ayrımı sondajla)"})
    ek = hx.assign(v=hx["uygunluk_eksik"].str.split(", ")).explode("v")
    ek = ek[ek["v"].fillna("") != ""]
    ih = ek.groupby("v").agg(hucre=("hex_no", "nunique"), nufus=("nufus", "sum") if "nufus" in ek else ("hex_no", "size"))
    ih = ih.sort_values("hucre", ascending=False).round(0).reset_index().rename(columns={"v": "gereken_veri"})
    kok = f"{_ck(alan, 'tablo')}/{alan}_{dist}_uygunluk"
    sut = [c for c in ("hex_no", "uygunluk", "uygunluk_kod", "uygunluk_gerekce", "uygunluk_eksik", "etut_sinifi", "kuyu_sayisi", "nufus") if c in hx]
    hx[sut].to_csv(kok + ".csv", index=False, encoding="utf-8-sig")
    ih.to_csv(kok + "_veri_ihtiyaci.csv", index=False, encoding="utf-8-sig")
    hx[sut + ["geometry"]].to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_uygunluk.geojson", driver="GeoJSON")
    print("Yerleşime uygunluk ön sınıfı:")
    print(oz.to_string(index=False))
    if len(kt):
        print("\nGösterge bulunan sınıflar (bir hücrede birden çok olabilir):")
        print(kt.to_string(index=False))
    if len(ih):
        print("\nSınıfın kesinleşmesi için gereken veri:")
        print(ih.to_string(index=False))
    print("\nAçık veriyle değerlendirilemeyen sınıflar:", ", ".join(UYG_DISI))
    print("Eleme ölçütleri:", f"eğim ≥ {UYG_ESIK['egim_oa']:g}° ÖA-2.1, ≥ {UYG_ESIK['egim_aje']:g}° AJE; LPI > {UYG_ESIK['lpi_oa']:g} ÖA-1.1;",
          f"yeraltı suyu ≤ {UYG_ESIK['yass_m']:g} m ÖA-5.3; taşkın senaryosu payı ≥ %{100 * UYG_ESIK['taskin_pay']:.0f} ÖA-3; fay ≤ {UYG_ESIK['fay_km']:g} km AJE")
    print("⚠", UYG_NOT)
    _hucre_harita(hx, hx["uygunluk"].map(UYG_DURUM), f"{alan}_{dist}_uygunluk", alan, dist,
                  [("alan", UYG_DURUM[q.durum], f"{q.durum} ({q.hucre:.0f})") for q in oz.itertuples()], kaynak=DEM_ATIF, onizleme=onizleme)
    return hx, oz, ih


def uygunluk_harita(hx):
    """Uygunluk hücreleri etkileşimli harita: üstüne gelince sınıf, gerekçe ve gereken veri görünür."""
    g = hx.to_crs(4326)
    x0, y0, x1, y1 = g.total_bounds
    m = folium.Map(location=[(y0 + y1) / 2, (x0 + x1) / 2], zoom_start=14, tiles=None)
    folium.TileLayer(ALTLIKLAR["Açık gri"], attr="Esri | " + ATIF, name="Açık gri", max_zoom=20, max_native_zoom=ALTLIK_ZOOM["Açık gri"]).add_to(m)
    ad = {"hex_no": "Hücre", "uygunluk": "Durum", "uygunluk_kod": "Sınıf", "uygunluk_gerekce": "Gerekçe", "uygunluk_eksik": "Gereken veri"}
    folium.GeoJson(g[list(ad) + ["geometry"]].to_json(),
                   style_function=lambda f: {"fillColor": UYG_DURUM.get(f["properties"]["uygunluk"], "#ccc"), "color": "#fff",
                                             "weight": 0.5, "fillOpacity": 0.7},
                   tooltip=folium.GeoJsonTooltip(fields=list(ad), aliases=list(ad.values()))).add_to(m)
    return m


# ================================================================ YERLEŞİM YILI VE BİNA YÜKSEKLİĞİ
# WSF Evolution (DLR, Marconcini ve diğ. 2021): Landsat 5/7'den 1985–2015 arası yıl yıl yerleşim yayılımı, 30 m, CC BY 4.0.
# Hücre değeri yerin yerleşime dönüştüğü yıldır; binanın yapım yılı değildir. 1985 değeri "1985 ve öncesi" demektir.
# GHS-BUILT-H R2023A (ANBH): 100 m hücrede ortalama net bina yüksekliği, CC BY 4.0.
# GHS-AGE R2025A 0.34.0'da denendi, Batman'da nüfus geçmişiyle bağdaşmadığı için bırakıldı (binaların %73'ünü 1980 öncesi gösteriyordu).
WSF_URL = "https://download.geoservice.dlr.de/WSF_EVO/files"
WSF_ATIF = "WSF Evolution © DLR (CC BY 4.0)"
GHSL_S3 = "https://jrc-ghsl.s3.eu-central-1.amazonaws.com"
GHSL_ATIF = "GHSL: GHS-BUILT-H R2023A (JRC, CC BY 4.0)"
YAS_DONEM = {1: "1985 ve öncesi", 2: "1986–1990", 3: "1991–2000", 4: "2001–2010", 5: "2011–2015"}
YAS_SINIR = (1985, 1990, 2000, 2010, 2015)
YAS_RENK = {1: "#5b1a18", 2: "#a63d2f", 3: "#dd8a4b", 4: "#e9cf8e", 5: "#6fa8a0"}
YAS_NOT = ("Yıl, yerin uydu görüntüsünde yerleşime dönüştüğü yıldır (30 m); binanın yapım yılı değildir. Yıkılıp yeniden yapılan bina eski "
           "yılda görünür. 1985 öncesi ayrılamaz, 2015 sonrası bu veride yoktur.")
# Sınama ölçütleri sonuç görülmeden konmuştur (23 Aralık 2026)
YAS_OLCUT = {"alan_orani_kat": 1.5, "sira_uyumu": 0.75}


def _wsf_karo(lon, lat):
    """Noktayı içeren 2° × 2° WSF Evolution karosu (yerel yol). Ad köşesi yayında yazılı olmadığı için dosyanın sınırı denetlenir."""
    import requests, rasterio
    kl = f"{VERI}/_wsf_evo"
    os.makedirs(kl, exist_ok=True)
    lo, la = 2 * math.floor(lon / 2), 2 * math.floor(lat / 2)
    hata = None
    for a, b in ((lo, la), (lo, la + 2), (lo + 2, la), (lo + 2, la + 2)):
        ad = f"WSFevolution_v1_{a}_{b}"
        yol = f"{kl}/{ad}.tif"
        if not os.path.exists(yol):
            try:
                q = requests.get(f"{WSF_URL}/{ad}/{ad}.tif", timeout=180)
                q.raise_for_status()
                if q.content[:2] not in (b"II", b"MM"):  # bakım sayfası vb. dosya diye saklanmasın
                    raise IOError("sunucu GeoTIFF döndürmedi")
            except Exception as ex:
                hata = ex
                continue
            with open(yol + ".tmp", "wb") as fh:
                fh.write(q.content)
            os.replace(yol + ".tmp", yol)
        with rasterio.open(yol) as d:
            if d.bounds.left <= lon <= d.bounds.right and d.bounds.bottom <= lat <= d.bounds.top:
                return yol
    raise RuntimeError(f"WSF Evolution karosu alınamadı ({type(hata).__name__ if hata else 'kapsayan karo yok'}).")


def yerlesim_yili(alan, yer, dist):
    """Yerin yerleşime dönüştüğü yıl (1985–2015), 30 m → Katman; yerleşim olmayan ya da 2015 sonrası hücre NaN."""
    yol = _vy(alan, dist, "yerlesim_yili", "tif")
    if os.path.exists(yol):
        a, tr, crs, _ = _raster_oku(yol)
        return Katman("yerlesim_yili", a, tr, crs, "yıl", WSF_ATIF)
    tr, shape, crs, _ = _izgara(yer, dist, 30)
    w, g_, e, k = _bbox4326(yer, dist, 1.5)              # karonun köşeleri: kare iki karoya taşabilir
    print("İndiriliyor: yerleşim yılı (WSF Evolution, 30 m)")
    a = np.full(shape, np.nan, "float32")
    karo, hata = [], None
    for x_, y_ in ((x_, y_) for x_ in (w, e) for y_ in (g_, k)):
        try:
            karo.append(_wsf_karo(x_, y_))
        except RuntimeError as ex:                       # deniz karosu yayımlanmamış olabilir
            hata = ex
    if not karo:
        raise hata
    for y in dict.fromkeys(karo):
        p = _stac_oku(y, tr, shape, crs, "nearest", kayip=0)
        a = np.where(np.isfinite(a), a, np.where((p >= 1985) & (p <= 2015), p, np.nan))
    if not np.isfinite(a).any():
        raise RuntimeError("Bu alanda WSF Evolution yerleşim hücresi yok.")
    _raster_yaz(yol, a.astype("float32"), tr, crs, kaynak=WSF_ATIF)
    return Katman("yerlesim_yili", a.astype("float32"), tr, crs, "yıl", WSF_ATIF)


def _yil_nokta(k, x, y, en_cok=45):
    """Noktadaki yıl; hücre boşsa en_cok metre içindeki en yakın yerleşim hücresi (kayma payı)."""
    from scipy.ndimage import distance_transform_edt
    bos = ~np.isfinite(k.dizi)
    if bos.all():
        return np.full(len(x), np.nan)
    d, (i, j) = distance_transform_edt(bos, sampling=abs(k.transform.a), return_indices=True)
    dolu = np.where(d <= en_cok, k.dizi[i, j], np.nan).astype("float32")
    return _ornekle(Katman("y", dolu, k.transform, k.crs), x, y, "nearest")


def _donem(yil):
    """Yıl → dönem kodu 1–5; bilinmeyen 0."""
    yil = np.asarray(yil, float)
    return np.where(np.isfinite(yil), np.searchsorted(YAS_SINIR, np.nan_to_num(yil, nan=1985), side="left") + 1, 0).astype(int)


def _ghsl_bul(onek, parcalar):
    """GHSL açık S3 listesinden ada göre dosya bulur → /vsicurl adresi ya da None."""
    import requests
    devam, bulunan = None, []
    for _ in range(40):
        p = {"list-type": "2", "prefix": onek, "max-keys": "1000"}
        if devam:
            p["continuation-token"] = devam
        r_ = requests.get(GHSL_S3 + "/", params=p, timeout=60)
        r_.raise_for_status()
        for k, b in _re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", r_.text, _re.S):
            if k.lower().endswith((".tif", ".tiff")) and all(q in k for q in parcalar):
                bulunan.append((int(b), k))
        m = _re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", r_.text)
        if not m:
            break
        devam = m.group(1).replace("&amp;", "&")
    return f"/vsicurl/{GHSL_S3}/{max(bulunan)[1]}" if bulunan else None      # en büyük dosya: küresel mozaik


def _ghsl_yukseklik(alan, yer, dist):
    """Ortalama net bina yüksekliği (m), 100 m → Katman, önbellekli."""
    yol = _vy(alan, dist, "ghsl_yukseklik", "tif")
    if os.path.exists(yol):
        a, tr, crs, _ = _raster_oku(yol)
        return Katman("ghsl_yukseklik", a, tr, crs, "m", GHSL_ATIF)
    tr, shape, crs, _ = _izgara(yer, dist, 50)
    href = _ghsl_bul("ghs-built-h-anbh", ("ANBH", "54009_100_"))
    if href is None:
        raise RuntimeError("GHS-BUILT-H dosyası listede bulunamadı")
    print("İndiriliyor: GHSL bina yüksekliği (100 m)")
    a = _stac_oku(href, tr, shape, crs, "nearest")
    a = np.where(np.isfinite(a) & (a > 0) & (a < 300), a, np.nan).astype("float32")
    _raster_yaz(yol, a, tr, crs, kaynak=GHSL_ATIF)
    return Katman("ghsl_yukseklik", a, tr, crs, "m", GHSL_ATIF)


def yas_sinama(alan, yer, dist=None, kayit=None):
    """Yerleşim yılını bağımsız kent kaydıyla sınar → (geçti mi, ölçüt tablosu).

    kayit (yoksa vaka paketinden): {"alan_ha": {yıl: ha}, "nufus": {yıl: kişi}, "mahalle": [[en eski …], […], [en yeni …]], "dist", "kaynak"}
    Ölçütler: ilk ve son yıl alan oranı yayının YAS_OLCUT katı içinde mi; mahallelerin kuruluş sırası tutuyor mu?
    """
    ky = kayit or (vaka(yer) or {}).get("kent_gelisim")
    if not ky:
        print("Bu konum için kent gelişim kaydı yok; yerleşim yılı sınanmadı.")
        return None, None
    dist = dist or ky["dist"]
    k = yerlesim_yili(alan, yer, dist)
    ha = lambda y: float((k.dizi <= y).sum()) * k.transform.a ** 2 / 1e4
    sat, gecti = [], []
    y0, y1 = min(ky["alan_ha"]), max(ky["alan_ha"])
    o_v, o_y = ha(max(y0, 1985)) / max(ha(min(y1, 2015)), 1e-9), ky["alan_ha"][y0] / ky["alan_ha"][y1]
    kat_ = max(o_v / o_y, o_y / max(o_v, 1e-9))
    gecti.append(kat_ <= YAS_OLCUT["alan_orani_kat"])
    sat.append({"olcut": f"{y0} alanının {y1} alanına oranı", "veri": round(o_v, 2), "kayit": round(o_y, 2), "esik": f"≤ {YAS_OLCUT['alan_orani_kat']:g} kat", "gecti": gecti[-1]})
    if ky.get("mahalle"):
        yol = f"{VERI}/{alan}/{alan}_mahalle_gelisim.geojson"
        if os.path.exists(yol):
            g = gpd.read_file(yol)
        else:
            q = []
            for i, gr in enumerate(ky["mahalle"]):
                for ad in gr:
                    geo, tur = _mahalle_alani(ad, vaka(yer)["sehir"])
                    if tur == "sınır":
                        q.append({"mahalle": ad, "sira": i, "geometry": geo})
            g = gpd.GeoDataFrame(q, crs=4326) if q else gpd.GeoDataFrame({"mahalle": [], "sira": []}, geometry=[], crs=4326)
            if len(g):
                os.makedirs(os.path.dirname(yol), exist_ok=True)
                g.to_file(yol, driver="GeoJSON")
        if len(g):
            from rasterio.features import geometry_mask
            gm = g.to_crs(k.crs)
            ort = []
            for x in gm.geometry:
                d = k.dizi[geometry_mask([x], k.dizi.shape, k.transform, invert=True)]
                d = d[np.isfinite(d)]
                ort.append(float(d.mean()) if len(d) >= 20 else np.nan)
            g["ort_yil"] = ort
            g = g[g["ort_yil"].notna()]
            cift = [1.0 if a_ < b_ - 0.5 else 0.0 if a_ > b_ + 0.5 else 0.5
                    for s1, a_ in zip(g["sira"], g["ort_yil"]) for s2, b_ in zip(g["sira"], g["ort_yil"]) if s1 < s2]
            if len(cift) >= 6:
                u = float(np.mean(cift))
                gecti.append(u >= YAS_OLCUT["sira_uyumu"])
                sat.append({"olcut": f"mahalle kuruluş sırası ({len(g)} mahalle, {len(cift)} çift)", "veri": round(u, 2), "kayit": 1.0,
                            "esik": f"≥ {YAS_OLCUT['sira_uyumu']:g}", "gecti": gecti[-1]})
            print("Mahallelerin ortalama yerleşim yılı (grup: yayındaki kuruluş sırası, 0 en eski):")
            print(g[["mahalle", "sira", "ort_yil"]].sort_values(["sira", "ort_yil"]).round(1).to_string(index=False))
    if len(gecti) < 2:
        print("⚠ Mahalle ölçütü hesaplanamadı; sınama eksik.")
    t = pd.DataFrame(sat)
    if ky.get("nufus"):
        print("Nüfus ve yerleşim alanı: " + ", ".join(f"{y}: {n / max(ha(y), 1e-9):.0f} kişi/ha" for y, n in ky["nufus"].items() if 1985 <= y <= 2015))
    print(f"Alan (ha): {y0} veri {ha(max(y0, 1985)):.0f} / yayın {ky['alan_ha'][y0]}; {y1} veri {ha(min(y1, 2015)):.0f} (2015) / yayın {ky['alan_ha'][y1]}")
    print(t.to_string(index=False))
    ok = len(gecti) == 2 and all(gecti)
    print(f"SONUÇ: {'geçti' if ok else 'GEÇMEDİ' if not all(gecti) else 'eksik'} · kaynak: {ky['kaynak']}")
    print("  Yayının sınır çizgisi verilmediği için alan kıyası, merkezli eşit büyüklükte karede yapılır (kabul); bu yüzden mutlak alan değil oran ölçüttür.")
    return ok, t


def bina_yasi(alan, yer, dist, onizleme=True):
    """Binanın bulunduğu yerin yerleşim yılı (WSF Evolution) ve GHSL yüksekliği → (binalar GeoDataFrame, dönem tablosu).

    Sütunlar: yil, donem (1–5), donem_ad, ghs_yukseklik. OSM'de katı yazılı binalarda iki yükseklik kaynağının hatası kıyaslanır.
    """
    b, _, crs = _binalar_m(alan, yer, dist)
    if not len(b):
        raise RuntimeError("Bina verisi yok.")
    p = b.geometry.centroid
    b["yil"] = _yil_nokta(yerlesim_yili(alan, yer, dist), p.x, p.y)
    b["donem"] = pd.Series(_donem(b["yil"]), index=b.index).replace(0, np.nan)
    b["donem_ad"] = b["donem"].map(YAS_DONEM)
    try:
        b["ghs_yukseklik"] = _ornekle(_ghsl_yukseklik(alan, yer, dist), p.x, p.y, "nearest")
    except Exception as ex:
        print(f"⚠ GHSL yükseklik alınamadı ({type(ex).__name__}: {str(ex)[:100]}).")
        b["ghs_yukseklik"] = np.nan
    alan_ = b.area
    t = pd.DataFrame({"donem": list(YAS_DONEM.values()), "bina": [int((b["donem"] == k).sum()) for k in YAS_DONEM],
                      "taban_alani_ha": [round(float(alan_[b["donem"] == k].sum()) / 1e4, 1) for k in YAS_DONEM]})
    t["bina_%"] = (100 * t["bina"] / max(t["bina"].sum(), 1)).round(1)
    bilinen = b["yukseklik_kaynak"].isin(["osm_kat", "osm_yukseklik"]) & b["ghs_yukseklik"].notna()
    print(t.to_string(index=False))
    print(f"Dönemi bilinmeyen: {int(b['donem'].isna().sum())} bina (2015 sonrası ya da uyduda ayırt edilememiş)")
    if bilinen.sum() >= 30:                              # hangi yükseklik kaynağı daha iyi? katı yazılı binalarda sınanır
        gercek = b.loc[bilinen, "yukseklik_m"]
        a_ = alan_[bilinen]
        taban = np.select([a_ < 80, a_ < 250, a_ < 700, a_ < 2000], [3.0, 9.0, 15.0, 18.0], 12.0)
        h1, h2 = np.abs(taban - gercek).mean(), np.abs(b.loc[bilinen, "ghs_yukseklik"] - gercek).mean()
        print(f"Yükseklik sınaması ({int(bilinen.sum())} binada kat yazılı): taban alanından tahminin ortalama hatası {h1:.1f} m, GHSL'nin {h2:.1f} m")
        b.attrs["yukseklik_hatasi"] = {"taban_alani": float(h1), "ghsl": float(h2)}
    print("⚠", YAS_NOT)
    kok = f"{alan}_{dist}_bina_yasi"
    t.to_csv(f"{_ck(alan, 'tablo')}/{kok}.csv", index=False, encoding="utf-8-sig")
    b[["yil", "donem", "donem_ad", "ghs_yukseklik", "yukseklik_m", "geometry"]].to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{kok}.geojson", driver="GeoJSON")
    kare_ = _kare_m(yer, dist)[0].bounds
    analiz_paftasi(alan, dist, crs, (kare_[0], kare_[2], kare_[1], kare_[3]),
                   lambda ax: b.plot(ax=ax, color=b["donem"].map(YAS_RENK).fillna("#c9c9c9"), linewidth=0, zorder=5, aspect=None), kok,
                   [("alan", YAS_RENK[k], v) for k, v in YAS_DONEM.items()] + [("alan", "#c9c9c9", "bilinmiyor")], kaynak=WSF_ATIF + " · " + ATIF, bina=False, onizleme=onizleme)
    return b, t


# ================================================================ DEPREM HASAR ÖN TAHMİNİ (makrosismik yöntem)
# μD = 2,5·[1 + tanh((I + 6,25·V − 13,1)/2,3)]  Lagomarsino ve Giovinazzi (2006) Bull. Earthq. Eng. 4:415–443
# Hasar dağılımı: [0, 5] üzerinde beta, t = 8 (Bernardini, Lagomarsino, Mannella ve diğ. 2008, 14WCEE 09-01-0156).
# İvme → şiddet: Bilal ve Askan (2014, Türkiye) ile Wald ve diğ. (1999, Kaliforniya) aynı ivmede ~2 derece ayrılır;
# 1999 ve 1992 kayıtlarında gözlem ikisinin arasındadır. Bu yüzden ikisi belirsizlik aralığının uçları olarak alınır.
HASAR_V = {"deprem tasarımsız": (0.30, 1.02), "orta düzey": (0.14, 0.86), "yüksek düzey": (-0.02, 0.70)}    # betonarme çerçeve
# Dönemden ortalama hasar görebilirlik (KABUL): 2000 öncesi deprem tasarımsız betonarme çerçeve (0,66), 2010 sonrası orta düzey (0,50),
# arası ikisinin ortası. 1998 ve 2007 yönetmelikleri ile yapı denetiminin (2001 sonrası) uygulamaya geçişini kabaca yansıtır.
HASAR_V_DONEM = {1: 0.66, 2: 0.66, 3: 0.66, 4: 0.58, 5: 0.50}      # YAS_DONEM kodları; bilinmeyen 0,58
HASAR_NOT = ("Stok düzeyinde ön tahmindir; tek bina için hüküm vermez ve riskli yapı tespitinin yerine geçmez. Taşıyıcı sistem "
             "verisi yoktur: bütün binalar betonarme çerçeve sayılır; bina yaşı varsa yerin yerleşime dönüştüğü yıldan gelir, yenilenen binaları eski sayar. Kat sayısının "
             "etkisi hesaba girmez. Düşük şiddette (V–VII) ağır hasarı az gösterdiği iki gözlemle bilinir (Bolu 1999, Batman 2023). DD-2, 475 yıllık yer hareketinin her yerde aynı anda olduğunu varsayar; tek bir deprem senaryosu değildir.")


def _siddet(pga_g, u):
    """PGA (g) → şiddet; u = 0 Wald ve diğ. (1999), u = 1 Bilal ve Askan (2014)."""
    x = np.log10(np.maximum(np.asarray(pga_g, float) * 980.665, 1e-3))
    return np.clip((1 - u) * (3.66 * x - 1.66) + u * (0.132 + 3.884 * x), 1, 12)


def _hasar_dagilimi(I, V, V_sapma=0.12, Q=2.3):
    """Stok hasar dağılımı → (..., 6) D0–D5 payları. V: stok ortalaması; V_sapma: binadan binaya değişim."""
    from scipy.stats import beta
    dug, ag = np.polynomial.hermite_e.hermegauss(7)
    I = np.atleast_1d(np.asarray(I, float))
    V = np.broadcast_to(np.asarray(V, float), I.shape)
    top = np.zeros((len(I), 6))
    for x, w in zip(dug, ag / ag.sum()):
        m = np.clip(2.5 * (1 + np.tanh((I + 6.25 * (V + V_sapma * x) - 13.1) / Q)), 1e-3, 5 - 1e-3)
        r_ = 8 * m / 5
        c = np.stack([np.zeros_like(m)] + [beta.cdf((k + 0.5) / 5, r_, 8 - r_) for k in range(5)] + [np.ones_like(m)])
        top += w * np.diff(c, axis=0).T
    return top


def deprem_hasar(alan, yer, dist, Ss=None, stok=None, pga_g=None, boyut=250, yas=True, onizleme=True):
    """Deprem hasar ön tahmini → (altıgenler, özet tablo). Sonuç %10–%90 aralığıyla verilir.

    Ss    : AFAD Deprem Tehlike Haritası'ndan DD-2 kısa periyot katsayısı (tdth.afad.gov.tr). Verilmezse vaka paketindeki kestirim.
    pga_g : Ss yerine tek yer ivmesi (g), ör. senaryo ya da kayıt; zemin büyütmesi içerdiği kabul edilir.
    yas   : True ise yerleşim yılı (WSF Evolution) hasar görebilirliği belirler; veri alınamazsa bütün stok için tek aralık kullanılır
    stok  : ortalama hasar görebilirlik aralığını elle verir (yaşı devre dışı bırakır); 0,50 orta düzey tasarım, 0,66 deprem tasarımsız betonarme çerçeve.
    """
    kestirim = False
    if pga_g is None and Ss is None and "Ss" in resmi_deger(alan):
        rd = resmi_deger(alan)["Ss"]
        Ss = rd["deger"]
        print(f"Ss = {Ss:g} ({rd['kaynak']}, kayıt {rd['tarih']})")
    if pga_g is None and Ss is None:
        a = (vaka(yer) or {}).get("Ss_kestirim")
        if not a:
            raise ValueError("Ss gerekir: tdth.afad.gov.tr → DD-2 → Ss. Örnek: ka.deprem_hasar(alan, yer, dist, Ss=0.34)")
        Ss, kestirim = a, True
    b, kare, crs = _binalar_m(alan, yer, dist)
    if not len(b):
        raise RuntimeError("Bina verisi yok.")
    v, tr, vcrs, _ = _vs30_raster(alan, yer, dist)
    p = b.geometry.centroid
    vs = _ornekle(Katman("v", np.nan_to_num(v, nan=float(np.nanmedian(v))), tr, vcrs), p.x, p.y, "nearest")
    b["zemin"] = [_tbdy(x) for x in vs]
    b["dn"] = 0
    yas_var = False
    if yas and stok is None:
        try:
            b["dn"] = _donem(_yil_nokta(yerlesim_yili(alan, yer, dist), p.x, p.y))
            yas_var = bool((b["dn"] > 0).any())
        except Exception as ex:
            print(f"⚠ Bina yaşı alınamadı ({type(ex).__name__}); bütün stok için tek aralık kullanıldı.")
    b["zemin"] = b["zemin"] + "|" + b["dn"].astype(str)
    b["kat"] = np.maximum((b["yukseklik_m"] / 3).round(), 1)
    b["hacim"] = b.area * b["kat"]
    hx = _hex_izgara(kare, boyut, crs).reset_index(drop=True)
    j = gpd.sjoin(gpd.GeoDataFrame(b[["zemin", "kat", "hacim"]], geometry=p, crs=crs), hx[["hex_no", "geometry"]], predicate="within")
    n = j.pivot_table(index="hex_no", columns="zemin", values="kat", aggfunc="size", fill_value=0)
    n = n.reindex(hx["hex_no"], fill_value=0)
    vol = j.pivot_table(index="hex_no", columns="zemin", values="hacim", aggfunc="sum", fill_value=0).reindex(hx["hex_no"], fill_value=0)
    try:
        import rasterio
        na, ntr, _ = nufus(alan, yer, dist)
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        q = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
        hx["nufus"] = hx["hex_no"].map(gpd.sjoin(q, hx[["hex_no", "geometry"]], predicate="within").groupby("hex_no")["kisi"].sum()).fillna(0)
    except Exception:
        hx["nufus"] = np.nan
    siniflar = list(n.columns)
    N, pay = n.to_numpy(float), vol.div(vol.sum(axis=1).replace(0, np.nan), axis=0).fillna(0).to_numpy()
    nuf = hx["nufus"].fillna(0).to_numpy(float)
    zem = [c.split("|")[0] for c in siniflar]
    v0 = np.array([HASAR_V_DONEM.get(int(c.split("|")[1]), 0.58) for c in siniflar])
    if stok is not None:
        v0, kayma = np.full(len(siniflar), float(np.mean(stok))), np.linspace(-0.5, 0.5, 5) * (stok[1] - stok[0])
    else:
        kayma = np.linspace(-0.08, 0.08, 5)              # ortalama hasar görebilirliğin ortak belirsizliği
    ss_ = [None] if pga_g is not None else np.linspace(*Ss, 3) if np.ndim(Ss) else [float(Ss)]
    agir, orta, kisi, dag, pg = [], [], [], [], []
    for s_ in ss_:                                       # belirsizlikler bütün kentte ortaktır: her bileşim bir "olası gerçek"
        ivme = np.array([pga_g if s_ is None else 0.4 * s_ * zemin_katsayilari(s_, None, z)[0] for z in zem], float)
        pg.append(ivme)
        for u in (0.1, 0.3, 0.5, 0.7, 0.9):
            for kx in kayma:
                D = _hasar_dagilimi(_siddet(ivme, u), v0 + kx)
                a_ = D[:, 4:].sum(axis=1)
                agir.append(N @ a_), orta.append(N @ D[:, 3]), kisi.append(nuf * (pay @ a_))
                dag.append(N.sum(axis=0) @ D / N.sum())
    agir, orta, kisi, dag = map(np.array, (agir, orta, kisi, dag))
    hx["bina"] = N.sum(axis=1).astype(int)
    hx["agir_yikik"] = np.median(agir, axis=0)
    hx["agir_dusuk"], hx["agir_yuksek"] = np.percentile(agir, [10, 90], axis=0)
    hx["orta_hasar"] = np.median(orta, axis=0)
    hx["agir_payi"] = hx["agir_yikik"] / hx["bina"].replace(0, np.nan)
    hx["etkilenen_kisi"] = np.median(kisi, axis=0)
    # sıralama kararlılığı: hücre her bileşimde ilk %20'de mi?
    k = max(int(0.2 * (hx["bina"] > 0).sum()), 1)
    hx["ilk20_payi"] = np.mean([(x >= np.sort(x)[-k] * (1 - 1e-9)) & (x > 0) for x in agir], axis=0)      # eşitler birlikte sayılır
    ad = ["hasarsız", "hafif (D1–D2)", "orta (D3)", "ağır ve yıkık (D4–D5)"]
    gr = np.c_[dag[:, 0], dag[:, 1:3].sum(axis=1), dag[:, 3], dag[:, 4:].sum(axis=1)] * N.sum()
    oz = pd.DataFrame({"hasar": ad, "ortanca_bina": np.median(gr, axis=0).round(-1).astype(int),
                       "dusuk_%10": np.percentile(gr, 10, axis=0).round(-1).astype(int), "yuksek_%90": np.percentile(gr, 90, axis=0).round(-1).astype(int)})
    kok = f"{alan}_{dist}_deprem_hasar"
    oz.to_csv(f"{_ck(alan, 'tablo')}/{kok}.csv", index=False, encoding="utf-8-sig")
    hx.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{kok}.geojson", driver="GeoJSON")
    iv = np.array(pg)
    zi = {z: zem.index(z) for z in dict.fromkeys(zem)}
    print("Yer ivmesi (0,4·SDS): " + ", ".join(f"{z} {iv[:, i].min():.2f}" + (f"–{iv[:, i].max():.2f}" if len(iv) > 1 else "") + " g"
                                               for z, i in zi.items()))
    if kestirim:
        print("⚠ AFAD değeri girilmedi: Ss yayımlanmış tek bir SDS değerinden kestirildi "
              f"({Ss[0]:g}–{Ss[1]:g}). tdth.afad.gov.tr → DD-2 → Ss değerini Ss= ile verin.")
    print(f"{int(N.sum())} bina · zemin payı: " + ", ".join(
        f"{z} %{100 * sum(N[:, i].sum() for i, q in enumerate(zem) if q == z) / N.sum():.0f}" for z in zi))
    if yas_var:
        dd = {k: sum(N[:, i].sum() for i, c in enumerate(siniflar) if c.endswith(f"|{k}")) / N.sum() for k in [0] + list(YAS_DONEM)}
        print("Bina dönemi: " + ", ".join(f"{YAS_DONEM.get(k, 'bilinmiyor')} %{100 * v:.0f}" for k, v in dd.items() if v > 0))
    print(oz.to_string(index=False))
    if nuf.sum():
        t = kisi.sum(axis=1)
        print(f"Ağır hasarlı ve yıkık binalarda yaşayan: ortanca {np.median(t):.0f} kişi (%10–%90: {np.percentile(t, 10):.0f}–{np.percentile(t, 90):.0f}); barınma ihtiyacı ölçüsüdür, can kaybı değildir.")
    dolu = hx[hx["bina"] >= 20]
    if len(dolu):
        en, ek = dolu["agir_payi"].max(), max(dolu["agir_payi"].min(), 1e-9)
        print(f"\nHücreler arasında ağır hasar payı en çok {en / ek:.1f} kat değişiyor" +
              (": sıralama yeni bilgi taşımıyor, yalnız bina sayısını izliyor." if en / ek < 1.3 else "."))
        esit = int((dolu["agir_payi"] >= en * 0.99).sum())
        if esit > 0.2 * len(dolu):
            print(f"⚠ En yüksek değerde {esit}/{len(dolu)} hücre eşit: bunlar arasında sıralama yapılamaz (aynı zemin sınıfı, aynı dönem).")
        il = dolu.sort_values(["agir_payi", "bina"], ascending=False).head(8)
        print("Ağır hasar payı en yüksek hücreler (en az 20 bina):")
        print(il.assign(pay_binde=1000 * il["agir_payi"])[["hex_no", "bina", "pay_binde", "agir_yikik", "agir_dusuk", "agir_yuksek"]].round(1).to_string(index=False))
    print("⚠", HASAR_NOT)
    from matplotlib import colormaps
    en_ = max(float(hx["agir_payi"].max()) * 1000, 1e-6)
    _hucre_harita(hx, [colormaps["OrRd"](0.08 + 0.9 * v * 1000 / en_) if np.isfinite(v) and n_ >= 20 else "#ebe8e1" for v, n_ in zip(hx["agir_payi"], hx["bina"])], kok, alan, dist,
                  [("alan", "#ebe8e1", "20 binadan az")], ("OrRd", 0, en_, "1.000 binada ağır hasarlı ve yıkık (ortanca)"), onizleme=onizleme)
    return hx, oz


# ================================================================ DERE TAŞKIN HESABI (yağış → debi → derinlik)
# Yağış: yıllık en büyük günlük yağışlara lognormal dağılım; süreye dağıtım MGM'nin şiddetli yağış eşiklerinin oranlarıyla;
#   alansal azaltma ABD Hava Bürosu TP-29 eğrisinin Leclerc ve Schaake (1972) denklemi.
# Akış: SCS eğri numarası (TR-55, Ia = 0,2S); tepe debi Mockus üçgen birim hidrografı qp = 0,208·A/Tp, Tp = D/2 + 0,6·Tc,
#   D = 2√Tc; toplanma süresi Kirpich.
# Derinlik: HAND'den kol ortalaması kesit + Manning = sentetik anahtar eğrisi (Zheng ve diğ. 2018, JAWRA 54(4)).
MGM_ESIK = {5: 5.0, 10: 7.1, 15: 8.6, 30: 12.2, 60: 17.1, 120: 24.0, 180: 29.0, 240: 33.2, 300: 36.7, 360: 39.7,
            480: 44.7, 720: 52.0, 1080: 58.1, 1440: 60.0}        # mm; MGM "Maksimum Yağışlar" sayfası
GUNLUK_24S = 1.13                                                # sabit gözlem gününden kayan 24 saate (Hershfield 1961; WMO-168)
CN_TABLO = {10: (36, 60, 73, 79), 20: (35, 56, 70, 77), 30: (49, 69, 79, 84), 40: (65, 76, 84, 88), 50: (77, 85, 90, 92),
            60: (77, 86, 91, 94), 80: (100,) * 4, 90: (78,) * 4, 95: (78,) * 4, 100: (49, 69, 79, 84)}   # A, B, C, D (TR-55)
OPENMETEO = "https://archive-api.open-meteo.com/v1/archive"
YAGIS_ATIF = "ERA5 (Copernicus/ECMWF), Open-Meteo arşivi (CC BY 4.0)"
TASKIN_NOT = ("Ön hesaptır; DSİ taşkın yayılım haritasının yerine geçmez. 30 m yüzey modeli dere kanalını, menfez ve köprüleri "
              "görmez, binaları yükselti sayar. Akım düzenli ve tek boyutlu kabul edilir; menfez tıkanması ve şehir içi yağmursuyu "
              "göllenmesi hesapta yoktur. Sığ derinliklerde (< 3 m) ızgara hatası debide %20'yi aşabilir.")


def _z_t(T):
    from scipy.stats import norm
    return norm.ppf(1 - 1 / np.asarray(T, float))


def _yagis_indir(requests, param, deneme=3):
    """Yağış arşivi isteği; geçici hatada bekleyip yeniden dener."""
    import time
    for i in range(deneme):
        try:
            r_ = requests.get(OPENMETEO, params=param, timeout=120)
            r_.raise_for_status()
            if "daily" not in r_.json():
                raise ValueError("beklenmeyen yanıt")
            return r_
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(2 * (i + 1))


def yagis_tekerrur(alan, yer, kayit=None):
    """Tasarım yağışı modeli → sözlük; model["P"](T_yıl, süre_saat) mm verir.

    Kaynak sırası (veri/<alan>/): <alan>_yagis_idf.csv (MGM tablosu: sure_dk, 2, 5, 10, 25, 50, 100 sütunları, mm)
    > <alan>_yagis_yillik.csv (yil, mm: yıllık en büyük günlük yağış) > ERA5 yeniden analizi.
    kayit: {"mm", "ilk", "son"} istasyonun gözlenmiş rekoru; ERA5 uç yağışları düşük verdiğinden ölçek bununla düzeltilir.
    """
    d = f"{VERI}/{alan}/{alan}"
    sure = np.array(list(MGM_ESIK), float) / 60
    oran = np.array(list(MGM_ESIK.values())) / MGM_ESIK[1440]

    def dagit(saat):
        return np.exp(np.interp(np.log(np.clip(saat, sure[0], 24)), np.log(sure), np.log(oran)))
    if os.path.exists(d + "_yagis_idf.csv"):
        t = _tablo_oku(d + "_yagis_idf.csv")
        T = [c for c in t.columns if str(c).strip().isdigit()]
        if "sure_dk" not in t or len(T) < 3:
            raise ValueError("yagis_idf.csv: 'sure_dk' ve en az üç tekerrür sütunu (ör. 2, 10, 100) gerekir.")
        t = t.sort_values("sure_dk")
        z = _z_t([int(c) for c in T])
        kat = np.array([np.polyfit(z, np.log(np.asarray(r_, float)), 1) for r_ in t[T].to_numpy()])      # β, α
        ls = np.log(t["sure_dk"].to_numpy(float) / 60)

        def P(T_, saat):
            q = np.log(np.clip(saat, np.exp(ls[0]), np.exp(ls[-1])))
            return float(np.exp(np.interp(q, ls, kat[:, 1]) + np.interp(q, ls, kat[:, 0]) * _z_t(T_)))
        return {"P": P, "kaynak": "MGM süre–tekerrür tablosu (kullanıcı)", "olcek": 1.0, "yil": None}
    olcek = 1.0
    if os.path.exists(d + "_yagis_yillik.csv"):
        y = pd.to_numeric(_tablo_oku(d + "_yagis_yillik.csv", ["mm"])["mm"], errors="coerce").dropna().to_numpy(float)
        kaynak = "yıllık en büyük günlük yağış (kullanıcı)"
    else:
        yol = d + "_yagis_era5.csv"
        if not os.path.exists(yol):
            import requests
            lat, lon = konum(yer)
            son = pd.Timestamp.now().year - 1
            try:
                r_ = _yagis_indir(requests, {"latitude": lat, "longitude": lon, "start_date": "1950-01-01", "end_date": f"{son}-12-31",
                                                 "daily": "precipitation_sum", "timezone": "auto", "models": "era5"})
            except Exception as ex:
                if not kayit:
                    raise RuntimeError("Yağış arşivi yanıt vermedi. Sonra yeniden deneyin ya da "
                                       f"{alan}_yagis_yillik.csv (yil, mm) dosyasını koyun.") from ex
                # yalnız istasyon rekoru: değişim katsayısı 0,35 VARSAYIMIYLA lognormal; dosyaya yazılmaz, sonraki çalıştırma yeniden dener
                be = math.sqrt(math.log(1 + 0.35 ** 2))
                m_ = kayit["son"] - kayit["ilk"] + 1
                al = math.log(kayit["mm"]) - be * float(_z_t(1 / (1 - 0.5 ** (1 / m_))))
                print(f"⚠ Yağış arşivi yanıt vermedi ({type(ex).__name__}); yalnız istasyon rekoru ve varsayılan değişkenlik kullanıldı.")
                return {"P": lambda T_, saat: float(np.exp(al + be * _z_t(T_)) * GUNLUK_24S * dagit(saat)),
                        "kaynak": f"istasyon rekoru {kayit['mm']} mm, değişkenlik varsayım (CV 0,35)", "olcek": 1.0, "yil": None}
            g = r_.json()["daily"]
            sr = pd.Series(pd.to_numeric(pd.Series(g["precipitation_sum"]), errors="coerce").to_numpy(), index=pd.to_datetime(g["time"]))
            ym = sr.groupby(sr.index.year).agg(["max", "count"])
            ym = ym[ym["count"] >= 350]["max"].rename("mm").rename_axis("yil").reset_index()
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            ym.to_csv(yol, index=False, encoding="utf-8-sig")
        y = pd.read_csv(yol)["mm"].to_numpy(float)
        kaynak = "ERA5 günlük yağış"
        if kayit:                                        # gözlenen rekor = modelin aynı uzunluktaki medyan rekoru
            m_ = kayit["son"] - kayit["ilk"] + 1
            beklenen = np.exp(np.log(y).mean() + np.log(y).std(ddof=1) * _z_t(1 / (1 - 0.5 ** (1 / m_))))
            olcek = float(np.clip(kayit["mm"] / beklenen, 0.7, 3.0))
            kaynak += f", istasyon rekoruna ({kayit['mm']} mm) ölçekli"
    y = y[y > 0]
    if len(y) < 10:
        raise ValueError("Tekerrür hesabı için en az 10 yıl gerekir.")
    al, be = np.log(y * olcek).mean(), np.log(y).std(ddof=1)

    def P(T_, saat):
        return float(np.exp(al + be * _z_t(T_)) * GUNLUK_24S * dagit(saat))
    return {"P": P, "kaynak": kaynak, "olcek": olcek, "yil": len(y)}


def _alansal(A_km2, D_saat):
    """Alansal azaltma katsayısı (Leclerc ve Schaake 1972; alan mil²)."""
    u = np.exp(-1.1 * np.asarray(D_saat, float) ** 0.25)
    return 1 - u + u * np.exp(-0.01 * np.asarray(A_km2, float) / 2.58999)


def _scs_akis(P, CN):
    S = 25400 / CN - 254
    return np.where(P > 0.2 * S, (P - 0.2 * S) ** 2 / np.maximum(P + 0.8 * S, 1e-9), 0.0)


def _cn3(CN):
    """Doygun ön nem (AMC III) eğri numarası (Chow, Maidment ve Mays 1988)."""
    return 23 * CN / (10 + 0.13 * CN)


def _tepe_debi(A, L, S, CN, P, T):
    """Havza: A km², en uzun yol L m, eğim S, CN; P(T, saat) → (Q m³/s, Tc saat, süre D saat, akış mm)."""
    Tc = 0.0195 * L ** 0.77 * S ** -0.385 / 60
    D = min(max(2 * math.sqrt(Tc), 0.25), 24)
    h = float(_scs_akis(P(T, D) * _alansal(A, D), CN))
    return 0.208 * A * h / (D / 2 + 0.6 * Tc), Tc, D, h


def _kollar(drenaj, hedef, acc, res, en_uzun=1500.0):
    """Drenaj hücrelerini kollara böler → (kol no dizisi, kol çıkış hücresi, kol uzunluğu m)."""
    W = drenaj.shape[1]
    d = drenaj.ravel()
    gelen = np.zeros(d.size, np.int32)
    ix = np.nonzero(d)[0]
    asagi = hedef[ix]
    ok = asagi >= 0
    np.add.at(gelen, asagi[ok], 1)
    kol, uz = np.full(d.size, -1, np.int64), []
    cikis = []
    for i in ix[np.argsort(acc.ravel()[ix], kind="stable")]:
        if kol[i] < 0:
            kol[i] = len(uz)
            uz.append(0.0), cikis.append(i)
        k = kol[i]
        cikis[k] = i
        h = hedef[i]
        adim = res * (1.41421356 if h >= 0 and (h // W != i // W) and (h % W != i % W) else 1.0)
        uz[k] += adim
        if h >= 0 and d[h] and gelen[h] == 1 and uz[k] < en_uzun:
            kol[h] = k
    return kol, np.array(cikis, np.int64), np.array(uz)


def _anahtar_egrisi(hand, bed, uz, S, n, res, hs):
    """Kolun HAND hücrelerinden debi–derinlik eğrisi: A = V/L, R = V/yatak yüzeyi, Manning."""
    a = res * res
    V = np.array([np.clip(h - hand, 0, None).sum() * a for h in hs])
    Y = np.array([(bed[hand < h]).sum() * a for h in hs])
    with np.errstate(divide="ignore", invalid="ignore"):
        Q = np.where(Y > 0, V / uz * (V / Y) ** (2 / 3) * math.sqrt(S) / n, 0.0)
    return np.maximum.accumulate(Q)


def _havza_kirp(z, x0, y0, res, kutu, drenaj_km2):
    """90 m'de kareden geçen derelerin havza sınır kutusunu bulur → (r0, r1, c0, c1) 30 m satır/sütun."""
    k = 3
    H, W = (z.shape[0] // k) * k, (z.shape[1] // k) * k
    with np.errstate(invalid="ignore"):
        zz = np.nanmean(z[:H, :W].reshape(H // k, k, W // k, k), axis=(1, 3))
    zf = _priority_flood(zz)
    acc, hedef = _akis(zf, _d8(zf, res * k))
    R_, C_ = np.indices(zz.shape)
    X, Y = x0 + (C_ + 0.5) * res * k, y0 - (R_ + 0.5) * res * k
    ic = (X > kutu[0]) & (X < kutu[2]) & (Y > kutu[1]) & (Y < kutu[3])
    m = (ic & (acc * (res * k) ** 2 / 1e6 >= drenaj_km2)).ravel()
    for i in np.argsort(np.nan_to_num(zf.ravel(), nan=1e18), kind="stable"):
        h = hedef[i]
        if h >= 0 and m[h]:
            m[i] = True
    m = m.reshape(zz.shape) | ic
    rr, cc = np.nonzero(m)
    p_ = 10                                              # 900 m pay
    return (max((rr.min() - p_) * k, 0), min((rr.max() + 1 + p_) * k, z.shape[0]),
            max((cc.min() - p_) * k, 0), min((cc.max() + 1 + p_) * k, z.shape[1]))


GEDTM30_URL = "https://s3.opengeohub.org/global/dtm/v1.2/gedtm_rf_m_30m_s_20060101_20151231_go_epsg.4326.3855_v1.2.tif"
GEDTM30_ATIF = "GEDTM30 v1.2, Ho ve diğ. (2025), OpenGeoHub (CC BY 4.0)"


def arazi_modeli(alan, yer, dist):
    """Binası ve ağacı ayıklanmış arazi modeli (GEDTM30, 30 m) → (z, transform, crs); dem() ile aynı ızgarada."""
    z0, tr, crs = dem(alan, yer, dist)
    yol = _vy(alan, dist, "gedtm30", "tif")
    if os.path.exists(yol):
        a, t2, c2, _ = _raster_oku(yol)
        if a.shape == z0.shape:
            return a, t2, c2
    print("İndiriliyor: arazi modeli (GEDTM30, binasız)")
    a = _stac_oku("/vsicurl/" + GEDTM30_URL if GEDTM30_URL.startswith("http") else GEDTM30_URL, tr, z0.shape, crs, "bilinear")
    a[(a < -5000) | (a > 90000)] = np.nan
    ok = np.isfinite(a) & np.isfinite(z0)
    if ok.mean() < 0.5:
        raise RuntimeError("GEDTM30 bu alanda okunamadı.")
    if np.nanmedian(a[ok] / np.maximum(z0[ok], 1)) > 5:  # dosya desimetre tutuyorsa metreye çevir (GLO-30 ile karşılaştırılır)
        a = a / 10
    fark = float(np.nanmedian(a[ok] - z0[ok]))
    if abs(fark) > 15:
        raise RuntimeError(f"GEDTM30 ile GLO-30 arasında {fark:.0f} m fark var; veri kullanılmadı.")
    _raster_yaz(yol, a.astype("float32"), tr, crs, kaynak=GEDTM30_ATIF)
    return a.astype("float32"), tr, crs


def _bina_ayikla(z, kentsel):
    """Yüzey modelinden bina kabarıklığını ayıklar: kentsel hücrelerde 210 m'lik gri açma, kenarlarda yumuşak geçiş."""
    from scipy.ndimage import grey_opening, gaussian_filter
    dolu = np.where(np.isfinite(z), z, np.nanmean(z))
    if not kentsel.any():
        return z.copy()
    acik = gaussian_filter(grey_opening(dolu, size=(7, 7), mode="nearest"), 1.5, mode="nearest")
    w = np.clip(gaussian_filter(kentsel.astype("float64"), 1.5) * 2, 0, 1)
    return np.where(np.isfinite(z), (1 - w) * z + w * np.minimum(acik, dolu), np.nan)


def taskin(alan, yer, dist, T=(100, 500), zemin_grubu="C", manning=0.06, manning_kent=0.10, ana_kol_km2=50.0, kanal=None, olay=None, drenaj_km2=1.0,
           havza_dist=30000, yak_m=5.0, arazi="glo30", esik_m=None, onizleme=True):
    """Dere taşkın ön hesabı → (derinlik Katman'ları sözlüğü, kol tablosu GeoDataFrame, maruziyet tablosu).

    T            : tekerrür süreleri (yıl); her biri normal ve doygun ön nemle hesaplanır
    zemin_grubu  : SCS hidrolojik zemin grubu A/B/C/D (killi, az geçirimli: C–D)
    manning      : kanal ve taşkın yatağı ortak pürüzlülüğü; yapılaşmış alanda manning_kent'e doğru artırılır (kabul)
    ana_kol_km2  : havzası bundan büyük ana dereler yan derelerden bağımsız hesaplanır; böylece ana derenin suyu
                   yan derelerin su toplama sınırlarını aşıp taşkın düzlüğüne yayılabilir
    kanal        : {"kapasite": m³/s, "havza_km2": bu havzadan büyük kollarda düşülür}; verilmezse vaka paketinden
    olay         : gözlenmiş taşkın {"debi", "havza_km2", ...}; hesap onunla kıyaslanır; verilmezse vaka paketinden
    arazi        : "glo30" (yüzey modeli, bina kabarıklığı burada ayıklanır) | "gedtm30" (binasız arazi modeli)
    esik_m       : verilirse su, çukura ancak yolu üzerindeki en yüksek kotu (− esik_m tolerans) aşınca girer
    havza_dist   : havza aranan yarıçap (m); kesilen havzalar işaretlenir ve hesaba katılmaz
    """
    from rasterio.transform import from_origin
    vk = vaka(yer) or {}
    kanal, olay = kanal or vk.get("kanal"), olay or vk.get("taskin_olay")
    T = tuple(sorted(int(t) for t in T))
    yg = yagis_tekerrur(alan, yer, vk.get("yagis_kayit"))
    kare, crs = _kare_m(yer, dist)
    havza_dist = max(havza_dist, dist)
    if arazi not in ("glo30", "gedtm30"):
        raise ValueError("arazi: 'glo30' ya da 'gedtm30'")
    z, x0, y0, res = _dem_kare(alan, yer, havza_dist)
    if arazi == "gedtm30":
        zg, gtr, _ = arazi_modeli(alan, yer, havza_dist)
        sc, sr = int(round((x0 - gtr.c) / res)), int(round((gtr.f - y0) / res))
        zg = zg[sr:sr + z.shape[0], sc:sc + z.shape[1]]
        z = np.where(np.isfinite(zg), zg, z)
    r0, r1, c0, c1 = _havza_kirp(z, x0, y0, res, kare.bounds, drenaj_km2)
    kesik_kenar = np.array([r0 == 0, r1 >= z.shape[0] - 3, c0 == 0, c1 >= z.shape[1] - 3])
    z = z[r0:r1, c0:c1].astype("float64")
    x0, y0 = x0 + c0 * res, y0 - r0 * res
    tr = from_origin(x0, y0, res, res)
    H, W = z.shape
    zb = z.copy()
    try:
        ak = getir(alan, yer, havza_dist, "akarsu")
    except Exception:
        ak = getir(alan, yer, dist, "su")
        ak = ak[ak["waterway"].astype(str).isin(["river", "stream"])] if len(ak) and "waterway" in ak else _bos()
        print("⚠ Geniş alandaki akarsular alınamadı; yalnız çalışma karesindekiler kullanıldı.")
    if len(ak):
        ak = ak[ak.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
        zb[_rasterle(ak, 1, tr, z.shape, 0, "uint8", tumu=True) > 0] -= yak_m
    zf = _priority_flood(zb)
    acc, hedef = _akis(zf, _d8(zf, res))
    # havza özellikleri: en uzun yol, kaynağın kotu, ortalama CN, kırpma kenarı katkısı
    try:
        wc = _worldcover(alan, yer, havza_dist, res=30)
        R_, C_ = np.indices(z.shape)
        sinif = _ornekle(wc, (x0 + (C_ + 0.5) * res).ravel(), (y0 - (R_ + 0.5) * res).ravel(), "nearest")
        cn_kaynak = "ESA WorldCover + TR-55"
    except Exception as ex:
        sinif, cn_kaynak = np.full(z.size, 40.0), f"tek değer (tarım); arazi örtüsü alınamadı: {type(ex).__name__}"
    g_ = "ABCD".index(zemin_grubu.upper())
    cn = np.full(z.size, float(CN_TABLO[40][g_]))
    for k_, v_ in CN_TABLO.items():
        cn[sinif == k_] = v_[g_]
    gec = np.isfinite(zf.ravel())
    cnt = np.where(gec, cn, 0.0)
    kn = np.zeros(z.shape, bool)
    kn[0], kn[-1], kn[:, 0], kn[:, -1] = kesik_kenar[0], kesik_kenar[1], kesik_kenar[2] | kn[:, 0], kesik_kenar[3] | kn[:, -1]
    kn = kn.ravel().astype(np.int64)
    uzy, bas = np.zeros(z.size), np.nan_to_num(z.ravel(), nan=0.0).astype("float64")
    cek = _cekirdek() if z.size > 40000 else {}
    if "ozellik" in cek:
        cek["ozellik"](_sira(zf, True), hedef, W, float(res), cnt, kn, uzy, bas)
    for i in _sira(zf, True) if "ozellik" not in cek else ():
        h = hedef[i]
        if h >= 0:
            cnt[h] += cnt[i]
            kn[h] += kn[i]
            u = uzy[i] + res * (1.41421356 if (h // W != i // W) and (h % W != i % W) else 1.0)
            if u > uzy[h]:
                uzy[h], bas[h] = u, bas[i]
    from scipy.ndimage import median_filter
    kentsel = (sinif == 50).reshape(z.shape)
    zt = _bina_ayikla(z, kentsel) if arazi == "glo30" else z.copy()
    A_km2 = acc * res * res / 1e6
    taban = zt.copy()
    if kanal:                                            # kapasitesi ayrıca düşülen kanalın çukuru derinliğe bir daha sayılmaz
        m_ = A_km2 >= kanal["havza_km2"]
        taban[m_] = np.maximum(zt, median_filter(np.where(np.isfinite(zt), zt, np.nanmean(zt)), size=3))[m_]
    # yalnız kareye değen kollar
    R_, C_ = np.divmod(np.arange(z.size), W)
    X, Y = x0 + (C_ + 0.5) * res, y0 - (R_ + 0.5) * res
    bx = kare.bounds
    ic = (X > bx[0]) & (X < bx[2]) & (Y > bx[1]) & (Y < bx[3])
    gy, gx = np.gradient(np.where(np.isfinite(zt), zt, np.nanmean(zt)), res)
    bed = np.sqrt(1 + gx ** 2 + gy ** 2).ravel()
    hs = np.r_[np.arange(0, 3, 0.05), np.arange(3, 15.01, 0.25)]
    # yukarı akım komşusu (en büyük havzalı) — yatak eğimi için
    ust = np.full(z.size, -1, np.int64)
    dix = np.nonzero((A_km2 >= drenaj_km2).ravel())[0]
    af = acc.ravel()
    for i in dix[np.argsort(af[dix], kind="stable")]:
        if hedef[i] >= 0:
            ust[hedef[i]] = i
    zr, kr = zt.ravel(), kentsel.ravel()
    sen = [(t, nem) for t in T for nem in ("normal", "doygun")]
    satir, geo, ana_h = [], [], {}                       # ana_h: ana kol hücresi → senaryo derinlikleri
    adlar = sen + (["olay", "olay_tikali", "olay_yan"] if olay else [])
    olay_kat = None
    if olay:                                             # olayın yağışı: ana derede gözlenen debiyi verecek katsayı geri hesaplanır
        aday = np.nonzero(ic & (A_km2.ravel() >= 0.5 * olay["havza_km2"]) & (kn == 0))[0]
        if len(aday):
            o = aday[np.argmax(af[aday])]
            A_, L_ = af[o] * res * res / 1e6, max(uzy[o], res)
            S_ = max((bas[o] - zr[o]) / L_, 1e-3)
            hedef_q = olay["debi"] * (A_ / olay["havza_km2"]) ** 0.6
            lo, hi = 0.05, 20.0
            for _ in range(50):
                olay_kat = math.sqrt(lo * hi)
                q_ = _tepe_debi(A_, L_, S_, _cn3(cnt[o] / af[o]), lambda T_, s_: olay_kat * yg["P"](500, s_), 500)[0]
                lo, hi = (olay_kat, hi) if q_ < hedef_q else (lo, olay_kat)
    derin = {q: np.zeros(z.size) for q in adlar}
    ana_derin = {q: np.zeros(z.size) for q in adlar}     # yalnız ana derelerin suyu (yan dere uyarısını ayırmak için)
    from shapely.geometry import LineString
    seviye = ([ana_kol_km2] if (A_km2[ic.reshape(z.shape)] >= ana_kol_km2).any() and ana_kol_km2 > drenaj_km2 else []) + [drenaj_km2]
    sira_z = _sira(zf)
    for esik in seviye:
        yalniz_ana = esik != drenaj_km2                  # önce ana dereler, sonra bütün kollar
        drenaj = A_km2 >= esik
        kol, cikis, kuz = _kollar(drenaj, hedef, acc, res)
        hr = _hand(zt, zf, hedef, drenaj, taban).ravel()
        er = _esik_yuksekligi(zt, zf, hedef, drenaj, taban).ravel() - esik_m if esik_m is not None else None
        ait = kol.copy()                                 # her hücrenin boşaldığı kol
        if "bos_yay" in cek:
            ait = cek["bos_yay"](sira_z, hedef, ait)
        else:
            for i in sira_z:
                if ait[i] < 0 and hedef[i] >= 0:
                    ait[i] = ait[hedef[i]]
        sirali = np.argsort(ait, kind="stable")
        a_s = ait[sirali]
        su_h = {q: np.zeros(len(cikis) + 1) for q in adlar}
        for k in np.unique(ait[ic & (ait >= 0)]):
            o = cikis[k]
            A, L = af[o] * res * res / 1e6, max(uzy[o], res)
            S = max((bas[o] - zr[o]) / L, 1e-3)
            CN = cnt[o] / af[o]
            # yatak eğimi: kol çevresinde ±1,5 km akış yolu boyunca doğrusal uyum
            yolu, j, u = [o], o, 0.0
            while hedef[j] >= 0 and u < 1500:
                j = hedef[j]
                yolu.append(j)
                u += res
            geri, j, u = [], o, 0.0
            while ust[j] >= 0 and u < 1500 + kuz[k]:
                j = ust[j]
                geri.append(j)
                u += res
            yolu = np.array(geri[::-1] + yolu)
            if len(yolu) > 3:
                adim = np.r_[0, np.cumsum(np.hypot(np.diff(X[yolu]), np.diff(Y[yolu])))]
                Sy = max(-np.polyfit(adim, zr[yolu], 1)[0], 5e-4)
            else:
                Sy = 5e-4
            h_ = sirali[np.searchsorted(a_s, k):np.searchsorted(a_s, k, side="right")]
            hh = hr[h_]
            iyi = np.isfinite(hh)
            yakin = iyi & (hh < 3)
            f_ = float(kr[h_][yakin].mean()) if yakin.any() else 0.0
            n_ = manning * (1 - f_) + max(manning_kent, manning) * f_
            Qe = _anahtar_egrisi(hh[iyi], bed[h_][iyi], kuz[k], Sy, n_, res, hs)
            kesik = bool(kn[o] > 0)
            dus = kanal["kapasite"] if kanal and A >= kanal["havza_km2"] else 0.0
            st = {"kol": int(k), "havza_km2": round(A, 1), "yol_km": round(L / 1000, 1), "cn": round(CN, 0), "yatak_egimi": round(Sy, 4),
                  "havza_kesik": kesik, "manning": round(n_, 3), "kanal_m3s": dus}
            for t, nem in sen:
                Q, Tc, D, akis = _tepe_debi(A, L, S, CN if nem == "normal" else _cn3(CN), yg["P"], t)
                net = max(Q - dus, 0)
                h = 0.0 if kesik else float(np.interp(net, Qe, hs)) if net > 0 else 0.0
                if not yalniz_ana and o in ana_h:                           # ana kolun derinliği ana dere hesabından gelir
                    h = ana_h[o][(t, nem)]
                else:
                    su_h[(t, nem)][k] = h
                if yalniz_ana:
                    for c_ in np.nonzero(kol == k)[0]:
                        ana_h.setdefault(c_, {})[(t, nem)] = h
                st[f"Q{t}_{nem}"], st[f"h{t}_{nem}"] = round(Q, 1), round(h, 2)
            st["tc_saat"] = round(Tc, 2)
            if olay and A >= 0.5 * olay["havza_km2"] and not kesik and (yalniz_ana or o not in ana_h):
                q_ = olay["debi"] * (A / olay["havza_km2"]) ** 0.6
                for ad_, d_ in (("olay", dus), ("olay_tikali", 0.0), ("olay_yan", dus)):
                    su_h[ad_][k] = float(np.interp(max(q_ - d_, 0), Qe, hs))
            elif olay_kat and not yalniz_ana and not kesik and o not in ana_h:
                q_ = _tepe_debi(A, L, S, _cn3(CN), lambda T_, s_: olay_kat * yg["P"](500, s_), 500)[0]
                su_h["olay_yan"][k] = float(np.interp(max(q_ - dus, 0), Qe, hs))
            if yalniz_ana:
                continue
            kh = np.nonzero(kol == k)[0]
            kh = kh[np.argsort(af[kh])]
            if hedef[o] >= 0:
                kh = np.r_[kh, hedef[o]]
            if len(kh) > 1:
                satir.append(st)
                geo.append(LineString(np.c_[X[kh], Y[kh]]))
        for q in adlar:
            su_ = su_h[q][ait]
            girer = su_ > 0 if er is None else (su_ > 0) & (su_ > np.nan_to_num(er, nan=1e9))
            derin[q] = np.maximum(derin[q], np.nan_to_num(np.clip(su_ - hr, 0, None)) * girer)
        if yalniz_ana:
            ana_derin = {q: v_.copy() for q, v_ in derin.items()}
    kt = gpd.GeoDataFrame(satir, geometry=geo, crs=crs)
    if len(kt):
        kt = kt[kt.intersects(kare)].sort_values("havza_km2", ascending=False).reset_index(drop=True)
        if len(ak) and "name" in ak:
            adli = ak[ak["name"].notna()][["name", "geometry"]]
            if len(adli):
                orta = kt.assign(geometry=kt.geometry.interpolate(0.5, normalized=True))[["kol", "geometry"]]
                j_ = gpd.sjoin_nearest(orta, adli, max_distance=150).drop_duplicates("kol").set_index("kol")["name"]
                kt.insert(1, "dere", kt["kol"].map(j_))
    # derinlik rasterleri (çalışma karesi)
    pr = np.nonzero(ic.reshape(z.shape).any(axis=1))[0]
    pc = np.nonzero(ic.reshape(z.shape).any(axis=0))[0]
    ktr = from_origin(x0 + pc[0] * res, y0 - pr[0] * res, res, res)
    kat = {}
    for q, dizi in derin.items():
        d = dizi.reshape(z.shape)[pr[0]:pr[-1] + 1, pc[0]:pc[-1] + 1].astype("float32")
        ad = q if isinstance(q, str) else f"{q[0]}{q[1]}"
        kat[ad] = Katman(f"taskin_{ad}", d, ktr, crs, "m su derinliği", f"{DEM_ATIF}; {yg['kaynak']}")
        _raster_yaz(_vy(alan, dist, f"taskin{ad}", "tif"), d, ktr, crs)
        kat[ad].tablo = ana_derin[q].reshape(z.shape)[pr[0]:pr[-1] + 1, pc[0]:pc[-1] + 1].astype("float32")
    # maruziyet
    b, _, _ = _binalar_m(alan, yer, dist)
    try:
        import rasterio
        na, ntr, _ = nufus(alan, yer, dist)
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        np_ = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
    except Exception:
        np_ = None
    ms = []
    for ad, k_ in kat.items():
        bd = _ornekle(k_, b.geometry.centroid.x, b.geometry.centroid.y, "nearest") if len(b) else np.array([])
        sst = {"senaryo": ad, "alan_ha": round(float((k_.dizi >= 0.1).sum()) * res * res / 1e4, 1),
               "bina": int((bd >= 0.1).sum()), "bina_50cm": int((bd >= 0.5).sum()), "en_derin_m": round(float(k_.dizi.max()), 2)}
        if np_ is not None:
            nd = _ornekle(k_, np_.geometry.x, np_.geometry.y, "nearest")
            sst["nufus"] = int(round(np_["kisi"].to_numpy()[nd >= 0.1].sum()))
        ms.append(sst)
    mt = pd.DataFrame(ms)
    kok = f"{_ck(alan, 'tablo')}/{alan}_{dist}_taskin"
    kt.drop(columns="geometry").to_csv(kok + "_kollar.csv", index=False, encoding="utf-8-sig")
    mt.to_csv(kok + "_maruziyet.csv", index=False, encoding="utf-8-sig")
    if len(kt):
        kt.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_taskin_kollar.geojson", driver="GeoJSON")
    print(f"Yağış: {yg['kaynak']}" + (f" ({yg['yil']} yıl, ölçek ×{yg['olcek']:.2f})" if yg["yil"] else ""))
    print("  24 saat: " + ", ".join(f"{t} yıl {yg['P'](t, 24):.0f} mm" for t in T) + " | 1 saat: " +
          ", ".join(f"{t} yıl {yg['P'](t, 1):.0f} mm" for t in T))
    print(f"Yükseklik: {'GLO-30, kentte bina kabarıklığı ayıklanmış' if arazi == 'glo30' else 'GEDTM30 (binasız)'}" +
          (f" · çukurlara eşik denetimi ({esik_m:g} m tolerans)" if esik_m is not None else ""))
    if olay_kat:
        print(f"Olay: yan dereler için yağış, 500 yıllık yağışın {olay_kat:.2f} katı (ana derede {olay['debi']:g} m³/s'yi veren değer; yağışın havzada eşit düştüğü kabulü)")
    print(f"Arazi: {cn_kaynak}, zemin grubu {zemin_grubu} | Manning n = {manning:g}, kentte {manning_kent:g}'e kadar" +
          (f" | kanal kapasitesi {kanal['kapasite']:g} m³/s düşüldü (havza ≥ {kanal['havza_km2']:g} km²)" if kanal else ""))
    if len(kt):
        bas_ = kt[~kt["havza_kesik"]]
        s_ = [c for c in ["dere", "havza_km2", "cn", "tc_saat"] + [f"{h}{t}_{m}" for t in T for m in ("normal", "doygun") for h in ("Q", "h")] if c in kt]
        print("\nBüyük kollar (Q m³/s, h m):")
        print(bas_[s_].head(8).to_string(index=False))
        if kt["havza_kesik"].any():
            print(f"⚠ {int(kt['havza_kesik'].sum())} kolun havzası aranan alanın dışına taşıyor; hesaba katılmadı. havza_dist büyütün ya da DSİ akım verisi kullanın.")
    print("\nSu altında kalan (≥ 10 cm):")
    print(mt.to_string(index=False))
    if olay and "olay" in kat:
        o_, o2 = mt.set_index("senaryo").loc["olay"], mt.set_index("senaryo").loc["olay_tikali"]
        print(f"\nKıyas — {olay['ad']} ({olay['debi']:g} m³/s, {olay['kaynak']}):")
        for ad, c in (("alan (ha)", "alan_ha"), ("bina", "bina"), ("nüfus", "nufus")):
            if olay.get(c) and c in o_:
                print(f"  {ad}: kanal tam açık {o_[c]:.0f}, kanal tıkalı {o2[c]:.0f} | yayın {olay[c]} | oran {o_[c] / olay[c]:.2f}–{o2[c] / olay[c]:.2f}")
    print("  100/500 yıllık senaryolar ve olay_yan, yan dereleri de içerir. Yan derelerin payı Batman 2006 sınamasında az hasarlı mahallelerin "
          "çoğunu da ıslattı; ana dereden ayırmak için taskin_guven kullanın.")
    print("⚠", TASKIN_NOT)
    if onizleme:
        try:
            from IPython.display import display
            display(taskin_harita(kat, kt))
        except Exception:
            pass
    return kat, kt, mt


def taskin_kiyas(alan, yer, dist, kat, senaryo=("olay", "olay_tikali", "olay_yan"), esik_m=0.1, sessiz=False):
    """Taşkın hesabını mahalle bazındaki resmî hasar kaydıyla kıyaslar → tablo (vaka paketinde kayıt varsa).

    Ölçüt sayı eşitliği değildir (su altında kalan her bina hasarlı sayılmaz, bugünkü bina stoku farklıdır):
    hasarlı mahalleler yakalanıyor mu ve sıralama benzer mi?
    """
    from scipy.stats import spearmanr
    mh = (vaka(yer) or {}).get("mahalle_hasar")
    if not mh:
        print("Bu konum için mahalle bazında hasar kaydı yok.")
        return None
    yol = f"{VERI}/{alan}/{alan}_mahalle.geojson"
    if os.path.exists(yol):
        g = gpd.read_file(yol)
    else:
        sat = []
        for ad in mh["veri"]:
            geo, tur = _mahalle_alani(ad, vaka(yer)["sehir"])
            if tur == "sınır":
                sat.append({"mahalle": ad, "geometry": geo})
        if not sat:
            raise RuntimeError("Mahalle sınırları alınamadı; sonra yeniden deneyin.")
        g = gpd.GeoDataFrame(sat, crs=4326)
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        g.to_file(yol, driver="GeoJSON")
    kare, crs = _kare_m(yer, dist)
    g = g.to_crs(crs)
    g["alan_ici"] = g.intersection(kare).area / g.area
    b, _, _ = _binalar_m(alan, yer, dist)
    p = b.geometry.centroid
    t = pd.DataFrame({"mahalle": g["mahalle"], "resmi_hasarli": [sum(mh["veri"][m]) for m in g["mahalle"]], "alan_ici": g["alan_ici"].round(2).to_numpy()})
    ic = [p.within(q).to_numpy() for q in g.geometry]
    t["bina"] = [int(i.sum()) for i in ic]
    for s_ in senaryo:
        su = _ornekle(kat[s_], p.x, p.y, "nearest") >= esik_m
        t[s_] = [int((su & i).sum()) for i in ic]
    t = t[t["alan_ici"] >= 0.5].sort_values("resmi_hasarli", ascending=False).reset_index(drop=True)
    cok, az = t["resmi_hasarli"] >= 20, t["resmi_hasarli"] <= 5

    def rho(x, y):
        return float(spearmanr(x, y).statistic) if len(x) > 3 and y.nunique() > 1 and x.nunique() > 1 else np.nan
    ol = []
    for s_ in senaryo:
        # hacim sapması: |log oran| ortancası; yalnız çok hasarlı mahalleler, +5 küçük sayı yumuşatması
        sap = float(np.median(np.abs(np.log((t.loc[cok, s_] + 5) / (t.loc[cok, "resmi_hasarli"] + 5))))) if cok.any() else np.nan
        ol.append({"senaryo": s_, "yakalanan": int((t.loc[cok, s_] >= 5).sum()), "cok_hasarli": int(cok.sum()),
                   "yanlis_alarm": int((t.loc[az, s_] >= 5).sum()), "az_hasarli": int(az.sum()),
                   "rho_hepsi": round(rho(t["resmi_hasarli"], t[s_]), 2), "rho_cok_hasarli": round(rho(t.loc[cok, "resmi_hasarli"], t.loc[cok, s_]), 2),
                   "tipik_sapma_kat": round(float(np.exp(sap)), 2), "bina": int(t[s_].sum()), "resmi": int(t["resmi_hasarli"].sum())})
    t.attrs["olcut"] = pd.DataFrame(ol)
    if not sessiz:
        print(f"{mh['ad']} ({mh['kaynak']}): {len(t)} mahalle kıyaslandı")
        print(t.to_string(index=False))
        print(t.attrs["olcut"].to_string(index=False))
        print("  yakalanan: en az 20 hasarlı mahallelerden en az 5 binası su altında çıkanlar · yanlış alarm: en çok 5 hasarlı olup su çıkanlar · "
              "rho_cok_hasarli: yalnız çok hasarlı mahalleler arasında sıra uyumu (daha zorlu ölçüt)")
        print("  Sınır: tek olay, az sayıda mahalle; kayıt ağır ve orta hasarlı yapıyı sayar, su giren her binayı değil. "
              "Sokak düzeyinde doğruluk göstermez.")
    t.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_taskin_kiyas.csv", index=False, encoding="utf-8-sig")
    return t


def taskin_sinama(alan, yer, dist, **ayar):
    """Taşkın hesabını iki yükseklik modeli ve eşik denetimiyle çalıştırıp resmî hasar kaydına göre kıyaslar → ölçüt tablosu.

    Hiçbir ayar kayda göre değiştirilmez; dört düzen önceden bellidir. Az sayıda mahalleyle yapılan seçim kesin kanıt değildir.
    """
    satir, sonuc = [], {}
    for ar in ("glo30", "gedtm30"):
        for es in (None, 0.25):
            ad = f"{ar}{'+eşik' if es is not None else ''}"
            try:
                with _ctx.redirect_stdout(_io.StringIO()):
                    kat, kt, mt = taskin(alan, yer, dist, arazi=ar, esik_m=es, onizleme=False, **ayar)
                    k = taskin_kiyas(alan, yer, dist, kat, sessiz=True)
            except Exception as ex:
                print(f"{ad}: yapılamadı ({type(ex).__name__}: {str(ex)[:120]})")
                continue
            if k is None:
                print("Mahalle hasar kaydı yok; sınama yapılamaz.")
                return None, {}
            sonuc[ad] = (kat, kt, mt, k)
            for _, q in k.attrs["olcut"].iterrows():
                satir.append({"duzen": ad, **q.to_dict(), "alan_ha": float(mt.set_index("senaryo").loc[q["senaryo"], "alan_ha"])})
    t = pd.DataFrame(satir)
    print(t.to_string(index=False))
    if sonuc:
        ilk = next(iter(sonuc.values()))[3][["mahalle", "resmi_hasarli"]].copy()
        for ad, v in sonuc.items():
            ilk[ad] = ilk["mahalle"].map(v[3].set_index("mahalle")["olay_yan"])
        print("\nMahalle bazında su altındaki bina (olay_yan):")
        print(ilk.to_string(index=False))
    t.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_taskin_sinama.csv", index=False, encoding="utf-8-sig")
    # raster dosyaları varsayılan düzende kalsın
    with _ctx.redirect_stdout(_io.StringIO()):
        taskin(alan, yer, dist, onizleme=False, **ayar)
    return t, sonuc


GUVEN_AD = {3: "güçlü (ana dere, iki arazi modelinde de)", 2: "olası (ana dere, yalnız birinde)", 1: "uyarı (yalnız yan dere)"}
GUVEN_RENK = {3: "#12275a", 2: "#4f93c4", 1: "#d9b36c"}


def taskin_guven(alan, yer, dist, senaryo=None, onizleme=True, **ayar):
    """Taşkını iki arazi modeliyle hesaplayıp her hücreye güven düzeyi verir → (sınıf Katman'ları, tablo).

    3 güçlü : ana derenin suyu iki modelde de var · 2 olası : yalnız birinde · 1 uyarı : su yalnız yan dereden geliyor
    Sınıflar olasılık değildir. senaryo verilmezse 500doygun ve varsa olay_tikali.
    """
    cift = {}
    for ar in ("gedtm30", "glo30"):                      # glo30 sonda: raster dosyaları varsayılan düzende kalır
        with _ctx.redirect_stdout(_io.StringIO()):
            cift[ar] = taskin(alan, yer, dist, arazi=ar, onizleme=False, **ayar)[0]
    G, D = cift["glo30"], cift["gedtm30"]
    # olay_yan uyarı katmanını, olay_tikali ana dereyi taşır; olayda ikisi birleştirilir
    senaryo = senaryo or [s_ for s_ in ("500doygun", "olay_tikali") if s_ in G]
    b, _, crs = _binalar_m(alan, yer, dist)
    p = b.geometry.centroid
    try:
        import rasterio
        na, ntr, _ = nufus(alan, yer, dist)
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        np_ = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
    except Exception:
        np_ = None
    kat, sat = {}, []
    for s_ in senaryo:
        if G[s_].dizi.shape != D[s_].dizi.shape:
            raise RuntimeError("İki arazi modelinin ızgarası uyuşmuyor.")
        y_ = "olay_yan" if s_.startswith("olay") else s_
        say = (G[s_].tablo >= 0.1).astype(int) + (D[s_].tablo >= 0.1)
        yan = (G[y_].dizi >= 0.1) | (D[y_].dizi >= 0.1)
        c = np.where(say == 2, 3, np.where(say == 1, 2, np.where(yan, 1, 0))).astype("float32")
        kat[s_] = Katman(f"taskin_guven_{s_}", c, G[s_].transform, G[s_].crs, "güven sınıfı", f"{DEM_ATIF}; {GEDTM30_ATIF}")
        _raster_yaz(_vy(alan, dist, f"taskinguven_{s_}", "tif"), c, G[s_].transform, G[s_].crs)
        bs = _ornekle(kat[s_], p.x, p.y, "nearest") if len(b) else np.array([])
        ns = _ornekle(kat[s_], np_.geometry.x, np_.geometry.y, "nearest") if np_ is not None else None
        for q in (3, 2, 1):
            u = {"senaryo": s_, "guven": GUVEN_AD[q], "alan_ha": round(float((c == q).sum()) * G[s_].transform.a ** 2 / 1e4, 1), "bina": int((bs == q).sum())}
            if ns is not None:
                u["nufus"] = int(round(np_["kisi"].to_numpy()[ns == q].sum()))
            sat.append(u)
    t = pd.DataFrame(sat)
    print(t.to_string(index=False))
    if not any((G[s_].tablo >= 0.1).any() or (D[s_].tablo >= 0.1).any() for s_ in senaryo):
        print(f"⚠ Bu karede havzası {ayar.get('ana_kol_km2', 50):g} km²'yi aşan, su taşıran ana dere yok; bütün su yan derelerden geliyor. ana_kol_km2 küçültülebilir.")
    if "olay_tikali" in kat and (vaka(yer) or {}).get("mahalle_hasar"):
        o_ = kat["olay_tikali"]
        dz = {"guclu": o_.dizi >= 3, "guclu_olasi": o_.dizi >= 2, "hepsi": o_.dizi >= 1}
        print("\nResmî hasar kaydıyla kıyas (güven düzeyine göre, birikimli):")
        k = taskin_kiyas(alan, yer, dist, {a: Katman(a, v_.astype("float32"), o_.transform, o_.crs) for a, v_ in dz.items()},
                         senaryo=tuple(dz), sessiz=True)
        if k is not None:
            print(k.drop(columns="alan_ici").to_string(index=False))
            print(k.attrs["olcut"].to_string(index=False))
    print("⚠ Güven sınıfı olasılık değildir; iki modelin uyuşup uyuşmadığını gösterir. 'Uyarı' alanı tehlikesiz demek değildir: yan dereler "
          "2006'da eksik kalan mahalleleri yakalar ama az hasarlıları da ıslatır.")
    t.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_taskin_guven.csv", index=False, encoding="utf-8-sig")
    from matplotlib.colors import ListedColormap
    for s_, k_ in kat.items():
        cm_ = ListedColormap([GUVEN_RENK[q] for q in (1, 2, 3)])
        analiz_paftasi(alan, dist, k_.crs, k_.kapsam, lambda ax, d_=k_, c_=cm_: ax.imshow(np.ma.masked_equal(d_.dizi, 0), extent=d_.kapsam, cmap=c_, vmin=0.5, vmax=3.5,
                       interpolation="nearest", zorder=1.2, alpha=0.88), f"{alan}_{dist}_taskin_guven_{s_}", [("alan", GUVEN_RENK[q], GUVEN_AD[q]) for q in (3, 2, 1)],
                       kaynak=DEM_ATIF + " · GEDTM30 (CC BY 4.0) · " + ATIF, onizleme=onizleme)
    return kat, t


SU_RAMPA = ["#bfe3ea", "#6db7cf", "#2f7fb0", "#1d4f8c", "#12275a"]


def taskin_harita(kat, kollar=None):
    """Su derinliği katmanları (açılıp kapanır) ve dere kolları; kola gelince debi ve derinlik görünür."""
    from matplotlib.colors import LinearSegmentedColormap
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    from rasterio.transform import array_bounds
    cm = LinearSegmentedColormap.from_list("su", SU_RAMPA)
    ilk = next(iter(kat.values()))
    H, W = ilk.dizi.shape
    m = None
    for ad, k in kat.items():
        s_ = array_bounds(H, W, k.transform)
        t2, w2, h2 = calculate_default_transform(k.crs, 4326, W, H, *s_)
        a = np.zeros((h2, w2), "float32")
        reproject(k.dizi, a, src_transform=k.transform, src_crs=k.crs, dst_transform=t2, dst_crs=4326, resampling=Resampling.nearest)
        x0, y0, x1, y1 = array_bounds(h2, w2, t2)
        if m is None:
            m = folium.Map(location=[(y0 + y1) / 2, (x0 + x1) / 2], zoom_start=14, tiles=None)
            for al in ("Açık gri", "Uydu"):
                folium.TileLayer(ALTLIKLAR[al], attr="Esri | " + ATIF, name=al, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[al],
                                 show=al == "Açık gri").add_to(m)
        rgba = cm(np.clip(a / 3.0, 0, 1))
        rgba[..., 3] = np.where(a >= 0.1, 0.8, 0)
        baslik = {"olay": "gözlenmiş taşkın debisi", "olay_tikali": "gözlenmiş debi, kanal tıkalı", "olay_yan": "uyarı katmanı: olay, yan derelerle (sınamada fazla ıslatıyor)"}.get(ad) or _re.sub(r"(\d+)(\w+)", r"\1 yıllık, \2 zemin", ad)
        folium.raster_layers.ImageOverlay(rgba, bounds=[[y0, x0], [y1, x1]], name=baslik, mercator_project=True,
                                          show=ad == list(kat)[min(3, len(kat) - 1)]).add_to(m)
    if kollar is not None and len(kollar):
        g = kollar.to_crs(4326)
        al_ = [c for c in g.columns if c in ("dere", "havza_km2") or _re.match(r"[Qh]\d+_", c)]
        folium.GeoJson(g[al_ + ["geometry"]].to_json(), name="dere kolları",
                       style_function=lambda f: {"color": "#0b3c5d", "weight": 2.5},
                       tooltip=folium.GeoJsonTooltip(fields=al_)).add_to(m)
    folium.LayerControl().add_to(m)
    return m


# ================================================================ KENT NEREYE BÜYÜDÜ?
# Seçicilik = (dönemde yerleşime açılan alandaki pay) / (dönem başında boş duran alandaki pay). 1'den büyükse büyüme o koşula
# yönelmiş, küçükse kaçınmış demektir. Payda kentin yakın çevresidir: dönem sonu yerleşimine BUYUME_CEVRE'den yakın boş yer.
BUYUME_CEVRE = 1000.0      # m; kabul. Uzak dağ yamacı ya da ova "seçenek" sayılmasın diye
BUYUME_KOPUK = 150.0       # m; kabul. Kente bundan uzak yerleşimler (köy, tesis) kentin parçası sayılmaz
BUYUME_KOSUL = {"taskin_guclu": "ana dere taşkını (güçlü)", "taskin_ana": "ana dere taşkını (güçlü + olası)",
                "yan_dere": "yan dere uyarısı", "zayif_zemin": "ZD ya da daha zayıf zemin (tahmin)", "dik": "eğim ≥ 15°"}
BUYUME_NOT = ("Bugünkü tehlike haritaları geçmişe uygulanır: kanal, dolgu ve yağmursuyu hattı sonradan yapılmış olabilir. Zemin sınıfı topoğrafyadan "
              "tahmindir. Nüfus bugünkü nüfustur. Seçicilik ilişkiyi gösterir, nedeni göstermez; tapu, imar ve gecekondu süreci veride yoktur.")
YONLER = ("doğu", "kuzeydoğu", "kuzey", "kuzeybatı", "batı", "güneybatı", "güney", "güneydoğu")


def _izgaraya(a, tr, k):
    """Aynı koordinat sistemindeki rasteri k Katman'ının hücre merkezlerinde okur (en yakın komşu)."""
    H, W = k.dizi.shape
    X, Y = np.meshgrid(k.transform.c + (np.arange(W) + 0.5) * k.transform.a, k.transform.f + (np.arange(H) + 0.5) * k.transform.e)
    return _ornekle(Katman("a", a, tr, k.crs), X.ravel(), Y.ravel(), "nearest").reshape(H, W)


def _kent_maske(dn, res):
    """Kent: aralarında 2 × BUYUME_KOPUK'tan az boşluk olan en büyük yerleşim kümesi; köy ve tesisler dışarıda."""
    from scipy.ndimage import distance_transform_edt, label
    bag, nb = label(distance_transform_edt(dn == 0, sampling=res) <= BUYUME_KOPUK)
    return bag == np.argmax(np.bincount(bag[dn > 0], minlength=nb + 1)) if nb else dn > 0


def _kente_kadraj(ax, alan, yer, dist, pay=0.07):
    """Tuvali, oranını bozmadan, köyler hariç kente oturtur → (x0, x1, y0, y1). Kent kareyi zaten dolduruyorsa dokunmaz."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    try:
        k = yerlesim_yili(alan, yer, dist)
        m = _kent_maske(_donem(k.dizi), k.transform.a) & np.isfinite(k.dizi)
        r_, c_ = np.nonzero(m)
        a0, a1 = (k.transform.c + np.percentile(c_, q) * k.transform.a for q in (0.5, 99.5))
        b1, b0 = (k.transform.f + np.percentile(r_, q) * k.transform.e for q in (0.5, 99.5))
    except Exception:
        return x0, x1, y0, y1
    oran = (x1 - x0) / (y1 - y0)
    gx, gy = (a1 - a0) * (1 + 2 * pay), (b1 - b0) * (1 + 2 * pay)
    gx, gy = max(gx, gy * oran), max(gy, gx / oran)
    if gx >= (x1 - x0) * 0.97:
        return x0, x1, y0, y1
    mx, my = (a0 + a1) / 2, (b0 + b1) / 2
    ax.set_xlim(mx - gx / 2, mx + gx / 2), ax.set_ylim(my - gy / 2, my + gy / 2)
    return mx - gx / 2, mx + gx / 2, my - gy / 2, my + gy / 2


def _kent_donem(alan, yer, dist):
    """Sınanmış yerleşim yılı ızgarası, yalnız kent → (Katman, dönem kodu dizisi, kent dışı ha, sınama sonucu)."""
    with _ctx.redirect_stdout(_io.StringIO()):
        gecti, _ = yas_sinama(alan, yer)
    if gecti is False:
        raise RuntimeError("Tarihleme verisi bu kentte sınamayı geçmedi; büyüme yorumu yapılmaz (ka.yas_sinama).")
    k = yerlesim_yili(alan, yer, dist)
    dn = _donem(k.dizi)
    kent = _kent_maske(dn, k.transform.a)
    disarida = float(((dn > 0) & ~kent).sum() * k.transform.a ** 2 / 1e4)
    dn = np.where(kent, dn, 0)
    if not (dn > 1).any():
        raise RuntimeError("Bu karede 1985 sonrası yeni yerleşim yok.")
    return k, dn, disarida, gecti


def _nufus_nokta(alan, yer, dist, crs):
    """Nüfus rasterı → noktalar (kisi), metrik."""
    import rasterio
    na, ntr, _ = nufus(alan, yer, dist)
    with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
        ncrs = d_.crs
    return _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)


def kent_buyumesi(alan, yer, dist, onizleme=True):
    """Kent nereye büyüdü? Yerleşim yılını taşkın, zemin, eğim ve nüfusla birleştirir → (dönem tablosu, seçicilik tablosu, Katman).

    Kent kaydı varsa önce yas_sinama yapılır; geçmezse hesap durur. Taşkın güven haritası yoksa üretilir (uzun sürebilir).
    """
    from scipy.ndimage import distance_transform_edt
    k, dn, disarida, gecti = _kent_donem(alan, yer, dist)
    a_ha = k.transform.a ** 2 / 1e4
    gy_ = _vy(alan, dist, "taskinguven_500doygun", "tif")
    if not os.path.exists(gy_):
        with _ctx.redirect_stdout(_io.StringIO()):
            taskin_guven(alan, yer, dist, onizleme=False)
    g, gt, _, _ = _raster_oku(gy_)
    g = np.nan_to_num(_izgaraya(g, gt, k))
    v, vt, _, _ = _vs30_raster(alan, yer, dist)
    vs = _izgaraya(v, vt, k)
    dk = _dem_kare(alan, yer, dist)
    from rasterio.transform import from_origin
    eg = _izgaraya(egim(np.nan_to_num(dk[0], nan=float(np.nanmean(dk[0]))), dk[3]), from_origin(dk[1], dk[2], dk[3], dk[3]), k)
    kosul = {"taskin_guclu": g >= 3, "taskin_ana": g >= 2, "yan_dere": g == 1, "zayif_zemin": vs <= 360, "dik": eg >= 15}
    H, W = dn.shape
    X = k.transform.c + (np.arange(W) + 0.5) * k.transform.a
    Y = k.transform.f + (np.arange(H) + 0.5) * k.transform.e
    X, Y = np.meshgrid(X, Y)
    cek = dn == 1 if (dn == 1).sum() >= 50 else dn > 0
    mx, my = X[cek].mean(), Y[cek].mean()                # 1985 yerleşiminin ağırlık merkezi
    yon = np.round(np.degrees(np.arctan2(Y - my, X - mx)) / 45).astype(int) % 8
    uz = np.hypot(X - mx, Y - my) / 1000
    try:                                                 # bugünkü nüfus, oturduğu yerin dönemine göre
        q = _nufus_nokta(alan, yer, dist, k.crs)
        nd = _donem(_yil_nokta(k, q.geometry.x, q.geometry.y, en_cok=75))
        nk = {n: _ornekle(Katman("m", m_.astype("float32"), k.transform, k.crs), q.geometry.x, q.geometry.y, "nearest") > 0.5 for n, m_ in kosul.items()}
        kisi = q["kisi"].to_numpy()
    except Exception as ex:
        print(f"⚠ Nüfus katılamadı ({type(ex).__name__}).")
        kisi = None
    ilk = {1: 1985, 2: 1986, 3: 1991, 4: 2001, 5: 2011}
    sat, sec = [], []
    for d in YAS_DONEM:
        m = dn == d
        if not m.any():
            continue
        st = {"donem": YAS_DONEM[d], "alan_ha": round(m.sum() * a_ha, 0),
              "ha_yil": round(m.sum() * a_ha / (YAS_SINIR[d - 1] - ilk[d] + 1), 0) if d > 1 else np.nan, "uzaklik_km": round(float(np.median(uz[m])), 1)}
        if d > 1:
            say = np.bincount(yon[m], minlength=8)
            iki = np.argsort(say)[::-1][:2]
            st["yon"] = ", ".join(f"{YONLER[i]} %{100 * say[i] / m.sum():.0f}" for i in iki)
        for n, c in kosul.items():
            st[f"{n}_%"] = round(100 * float(c[m].mean()), 1)
        if kisi is not None:
            st["nufus"] = int(kisi[nd == d].sum().round(-2))
            st["nufus_taskin_ana"] = int(kisi[(nd == d) & nk["taskin_ana"]].sum().round(-1))
        sat.append(st)
        if d > 1:
            once = (dn > 0) & (dn < d)
            sonra = once | m
            bos = ~once & (distance_transform_edt(~sonra, sampling=k.transform.a) <= BUYUME_CEVRE)
            ss = {"donem": YAS_DONEM[d], "secenek_ha": round(bos.sum() * a_ha, 0)}
            for n, c in kosul.items():
                pb, pm = float(c[bos].mean()), float(c[m].mean())
                ss[n] = round(pm / pb, 2) if c[bos].sum() * a_ha >= 5 else np.nan      # 5 ha'dan az seçenekte oran anlamsız
            sec.append(ss)
    t, sc = pd.DataFrame(sat), pd.DataFrame(sec)
    print(f"Kent: bitişik yerleşim {(dn > 0).sum() * a_ha:.0f} ha. Kente {BUYUME_KOPUK:g} m'den uzak {disarida:.0f} ha (köy, tesis) hesaba katılmadı.")
    print("Dönem dönem yerleşime açılan yer:")
    print(t.to_string(index=False))
    print("\nSeçicilik (1: rastgele, > 1: büyüme oraya yönelmiş, < 1: kaçınmış; boş: 5 ha'dan az seçenek):")
    print(sc.to_string(index=False))
    print("  " + " · ".join(f"{n}: {a_}" for n, a_ in BUYUME_KOSUL.items()))
    yeni, eski = dn > 1, dn == 1
    for n in ("taskin_ana", "zayif_zemin"):
        c = kosul[n]
        if eski.any():
            print(f"{BUYUME_KOSUL[n]} payı: 1985 yerleşiminde %{100 * c[eski].mean():.1f}, sonradan açılan yerde %{100 * c[yeni].mean():.1f} "
                  f"({(c & yeni).sum() * a_ha:.0f} ha)")
    if gecti is None:
        print("⚠ Bu kent için bağımsız kayıt yok; tarihleme sınanmadı.")
    print("⚠", YAS_NOT)
    print("⚠", BUYUME_NOT)
    kok = f"{alan}_{dist}_buyume"
    t.to_csv(f"{_ck(alan, 'tablo')}/{kok}.csv", index=False, encoding="utf-8-sig")
    sc.to_csv(f"{_ck(alan, 'tablo')}/{kok}_secicilik.csv", index=False, encoding="utf-8-sig")
    from matplotlib.colors import ListedColormap

    def ciz(ax):
        ax.imshow(np.ma.masked_equal(dn, 0), extent=k.kapsam, cmap=ListedColormap([YAS_RENK[i] for i in range(1, 6)]), vmin=0.5, vmax=5.5, interpolation="nearest", zorder=1.2, alpha=0.88)
        if kosul["taskin_ana"].any():
            ax.contour(X, Y, kosul["taskin_ana"].astype(float), levels=[0.5], colors="#0b4f8a", linewidths=1.3, zorder=6)
    analiz_paftasi(alan, dist, k.crs, k.kapsam, ciz, kok, [("alan", YAS_RENK[i], a_) for i, a_ in YAS_DONEM.items()] + [("çizgi", "#0b4f8a", "ana dere taşkını")],
                   kaynak=WSF_ATIF + " · " + ATIF, bina=False, onizleme=onizleme)
    return t, sc, k


# ================================================================ HİZMET BÜYÜMEYE YETİŞTİ Mİ?
# Her dönemde açılan yerde bugün yaşayanların okula, sağlığa ve parka sokak ağı mesafesi. Hizmet yerleri OSM'den gelir ve eksiktir;
# bu yüzden eksik tesisler (resmî sayı − OSM sayısı) iki varsayımla rastgele eklenip eski–yeni farkının ayakta kalıp kalmadığına bakılır.
HIZMET = {"okul": ("okul (ilk ve orta)", 500), "saglik": ("sağlık (ASM, klinik, hastane)", 500), "park": ("park ve oyun alanı", 500),
          "cami": ("cami (karşılaştırma için)", 400)}       # mesafe: MPYY Madde 12
HIZMET_NOT = ("Mesafe bugünkü tesislere ve bugünkü nüfusa göredir; tesisin ne zaman açıldığı bilinmez. OSM'de olmayan tesis 'yok' görünür. "
              "Kapasite, sınıf mevcudu ve hekim sayısı hesapta yoktur; yakın okul yer bulunduğu anlamına gelmez. "
              "Seyrek yerleşimde MPYY 12(4) daha uzun mesafeye izin verir.")


def _hizmet_yerleri(alan, yer, dist, crs):
    """Hizmet noktaları → {tür: (N, 2) koordinat dizisi}, {tür: tesis sayısı}. Parkta giriş bilinmediği için kenar noktaları kullanılır."""
    import shapely
    nok = lambda g: np.c_[g.geometry.representative_point().x, g.geometry.representative_point().y] if len(g) else np.empty((0, 2))
    d = donatilar(alan, yer, dist)
    d = d.to_crs(crs) if len(d) else d
    P, n = {}, {}
    o = d[d["tur"].isin(["ilkokul", "ortaokul", "okul_turu_bilinmiyor"])] if len(d) else d
    P["okul"] = np.unique(np.round(nok(o)), axis=0)      # ilköğretim iki türde de geçer: aynı nokta bir kez
    c = d[d["tur"] == "cami"] if len(d) else d
    P["cami"] = nok(c)
    h = getir(alan, yer, dist, "saglik")
    if len(h):
        h = h.to_crs(crs)
        h = h[h["amenity"].astype(str) != "pharmacy"] if "amenity" in h else h
    P["saglik"] = nok(h)
    y = getir(alan, yer, dist, "yesil")
    if len(y) and "leisure" in y:
        y = y[y["leisure"].astype(str).isin(["park", "playground"])].to_crs(crs)
        q = []
        for g in y.geometry:
            if g.geom_type in ("Polygon", "MultiPolygon"):
                q.append(shapely.get_coordinates(shapely.segmentize(g.boundary, 40)))
            else:
                q.append(np.array([[g.representative_point().x, g.representative_point().y]]))
        P["park"] = np.vstack(q) if q else np.empty((0, 2))
        n["park"] = len(y)
    else:
        P["park"], n["park"] = np.empty((0, 2)), 0
    for t in ("okul", "cami", "saglik"):
        n[t] = len(P[t])
    return P, n


def _agirlikli_ortanca(x, w):
    i = np.argsort(x)
    c = np.cumsum(np.asarray(w)[i])
    return float(np.asarray(x)[i][np.searchsorted(c, c[-1] / 2)]) if len(x) and c[-1] > 0 else np.nan


def _ag_seyrek(alan, yer, dist, crs):
    """Yürüme ağı → (seyrek komşuluk matrisi, düğüm koordinatları, kenarlar). Yalnız en büyük bağlı parça."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    G, ids, xy = _ag(alan, yer, dist, crs)
    no = {n: i for i, n in enumerate(ids)}
    u, v, w, geo = [], [], [], []
    for a, b, e in G.edges(data=True):
        if a == b:
            continue
        u.append(no[a]), v.append(no[b]), w.append(max(float(e.get("length", 0)), 0.1)), geo.append(e.get("geometry"))
    u, v, w = np.array(u), np.array(v), np.array(w)
    s_ = np.lexsort((w, np.maximum(u, v), np.minimum(u, v)))     # paralel kenarların en kısası (matris toplamasın)
    k_ = np.c_[np.minimum(u, v), np.maximum(u, v)][s_]
    ilk = np.r_[True, (np.diff(k_, axis=0) != 0).any(axis=1)]
    s_ = s_[ilk]
    M = coo_matrix((np.r_[w[s_], w[s_]], (np.r_[u[s_], v[s_]], np.r_[v[s_], u[s_]])), shape=(len(ids),) * 2).tocsr()
    _, et = connected_components(M, directed=False)
    ana = et == np.argmax(np.bincount(et))
    return M, xy, ana, (u, v, geo)


def _uzaklik(M, xy, ana, P, sinir=3000.0):
    """Her düğümün en yakın tesise ağ mesafesi (m); tesisin ağa bağlanma mesafesi dahil."""
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    if not len(P):
        return np.full(len(xy), np.inf)
    ix = np.nonzero(ana)[0]
    d, i = cKDTree(xy[ix]).query(P)
    ok = d <= 300
    if not ok.any():
        return np.full(len(xy), np.inf)
    return dijkstra(M, directed=False, indices=np.unique(ix[i[ok]]), min_only=True, limit=sinir)


def hizmet_buyume(alan, yer, dist, tekrar=60, onizleme=True):
    """Hizmet büyümeye yetişti mi? → (dönem tablosu, dayanıklılık tablosu, nüfus noktaları GeoDataFrame).

    Dönem tablosu: her dönemde açılan yerde bugün yaşayanların ortanca mesafesi (<tür>_m) ve MPYY mesafesindeki payı (<tür>_%).
    Dayanıklılık: eski (1985) ile yeni (1991 sonrası) farkı; OSM'de eksik tesisler eklendiğinde fark sürüyor mu?
    """
    from scipy.spatial import cKDTree
    k, dn, _, gecti = _kent_donem(alan, yer, dist)
    q = _nufus_nokta(alan, yer, dist, k.crs)
    kk = Katman("y", np.where(dn > 0, k.dizi, np.nan).astype("float32"), k.transform, k.crs)
    q["donem"] = _donem(_yil_nokta(kk, q.geometry.x, q.geometry.y, en_cok=75))
    q = q[q["donem"] > 0].reset_index(drop=True)
    M, xy, ana, _ = _ag_seyrek(alan, yer, dist, k.crs)
    ix = np.nonzero(ana)[0]
    dq, iq = cKDTree(xy[ix]).query(np.c_[q.geometry.x, q.geometry.y])
    iq = ix[iq]
    P, say = _hizmet_yerleri(alan, yer, dist, k.crs)
    kenar = np.nonzero(dn > 0)
    ka_ = cKDTree(np.c_[k.transform.c + (kenar[1] + 0.5) * k.transform.a, k.transform.f + (kenar[0] + 0.5) * k.transform.e])
    icinde = {t: (ka_.query(p)[0] <= 200) if len(p) else np.zeros(0, bool) for t, p in P.items()}
    w = q["kisi"].to_numpy()
    for t in HIZMET:
        q[f"{t}_m"] = np.minimum(_uzaklik(M, xy, ana, P[t])[iq] + dq, 3000)
    dnm = q["donem"].to_numpy()
    sat, a_ha = [], k.transform.a ** 2 / 1e4
    for d in YAS_DONEM:
        m = dnm == d
        if not m.any():
            continue
        st = {"donem": YAS_DONEM[d], "nufus": int(w[m].sum().round(-2)), "kisi_ha": int(round(w[m].sum() / max((dn == d).sum() * a_ha, 1e-9)))}
        for t, (_, r_) in HIZMET.items():
            if say[t]:
                x = q[f"{t}_m"].to_numpy()[m]
                st[f"{t}_m"], st[f"{t}_%"] = int(round(_agirlikli_ortanca(x, w[m]))), int(round(100 * w[m][x <= r_].sum() / w[m].sum()))
        uc = [t for t in ("okul", "saglik", "park") if say[t]]
        st["hicbiri_%"] = int(round(100 * w[m][np.all([q[f"{t}_m"].to_numpy()[m] > HIZMET[t][1] for t in uc], axis=0)].sum() / w[m].sum())) if uc else np.nan
        sat.append(st)
    t_ = pd.DataFrame(sat)
    # dayanıklılık
    eski, yeni = dnm == 1, dnm >= 3
    pay = lambda x, r_, m: 100 * w[m][x[m] <= r_].sum() / max(w[m].sum(), 1e-9)
    resmi = (vaka(yer) or {}).get("resmi_tesis", {})
    rng, dy = np.random.default_rng(1), []
    if eski.any() and yeni.any():
        for t, (ad, r_) in HIZMET.items():
            if not say[t]:
                continue
            x = q[f"{t}_m"].to_numpy()
            u = {"hizmet": ad, "OSM_kentte": int(icinde[t].sum()) if t != "park" else say[t], "eski_%": round(pay(x, r_, eski)), "yeni_%": round(pay(x, r_, yeni)),
                 "fark": round(pay(x, r_, yeni) - pay(x, r_, eski))}
            rs = resmi.get(t)
            if rs:
                eksik = max(rs["sayi"] - u["OSM_kentte"], 0)
                u["resmi"], u["eksik"] = rs["sayi"], eksik
                taban = _uzaklik(M, xy, ana, P[t])
                for et, agir in (("esit", w), ("hepsi_yeni", w * yeni)):       # eksik tesisler nüfusa göre dağılsa / hepsi yeni yerlerde olsa
                    f_ = []
                    for _ in range(tekrar if eksik else 1):
                        if eksik:
                            sec = rng.choice(len(q), eksik, p=agir / agir.sum())
                            ek = np.c_[q.geometry.x.to_numpy()[sec], q.geometry.y.to_numpy()[sec]] + rng.uniform(-100, 100, (eksik, 2))
                            xx = np.minimum(taban, _uzaklik(M, xy, ana, ek))[iq] + dq
                        else:
                            xx = x
                        f_.append(pay(xx, r_, yeni) - pay(xx, r_, eski))
                    u[f"fark_{et}"] = f"{np.median(f_):.0f} ({np.percentile(f_, 5):.0f}…{np.percentile(f_, 95):.0f})"
                    u[f"_{et}"] = np.percentile(f_, 95)
                u["karar"] = ("fark yok ya da yeni daha iyi" if u["fark"] >= -5 else "fark sağlam" if u["_hepsi_yeni"] < -5 else
                              "büyük olasılıkla fark var" if u["_esit"] < -5 else "belirsiz: eksik veri farkı açıklayabilir")
                u.pop("_esit"), u.pop("_hepsi_yeni")
            else:
                u["karar"] = "resmî sayı yok: OSM eksikliği sınanamadı"
            dy.append(u)
    dy = pd.DataFrame(dy)
    print("Dönem dönem hizmete mesafe (<tür>_m ortanca, <tür>_% MPYY mesafesindeki nüfus payı; hicbiri_%: okul, sağlık, park üçü de uzak):")
    print(t_.to_string(index=False))
    bos = [HIZMET[t][0] for t in HIZMET if not say[t]]
    if bos:
        print("⚠ OSM'de hiç kayıt yok, hesaplanmadı: " + ", ".join(bos))
    if len(dy):
        print("\nEski (1985 yerleşimi) ile yeni (1991 sonrası) farkı, yüzde puan; eksik tesisler eklenince ortanca (%5…%95):")
        print(dy.to_string(index=False))
    for t, rs in resmi.items():
        print(f"  Resmî sayı ({HIZMET[t][0]}): {rs['sayi']}, {rs['kaynak']}")
    print("⚠", HIZMET_NOT)
    kok = f"{alan}_{dist}_hizmet_buyume"
    t_.to_csv(f"{_ck(alan, 'tablo')}/{kok}.csv", index=False, encoding="utf-8-sig")
    dy.to_csv(f"{_ck(alan, 'tablo')}/{kok}_dayaniklilik.csv", index=False, encoding="utf-8-sig")
    q["hizmet_sayisi"] = sum((q[f"{t}_m"] <= HIZMET[t][1]).astype(int) for t in ("okul", "saglik", "park"))
    q.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{kok}.geojson", driver="GeoJSON")
    renk = {0: "#b3392f", 1: "#efb052", 2: "#7fb7d6", 3: "#1d5f8a"}
    X_, Y_ = k.transform.c + (np.arange(dn.shape[1]) + 0.5) * k.transform.a, k.transform.f + (np.arange(dn.shape[0]) + 0.5) * k.transform.e

    def ciz(ax):
        ax.scatter(q.geometry.x, q.geometry.y, s=np.clip(q["kisi"] / max(q["kisi"].quantile(0.95), 1e-9), 0.15, 1.5) * 9, c=q["hizmet_sayisi"].map(renk), linewidths=0, zorder=5)
        if (dn == 1).any():
            ax.contour(X_, Y_, (dn == 1).astype(float), levels=[0.5], colors=PAFTA["murekkep"], linewidths=0.7, zorder=6)
    analiz_paftasi(alan, dist, k.crs, k.kapsam, ciz, kok, [("nokta", renk[i], f"{i} / 3 hizmet yakın") for i in (3, 2, 1, 0)] + [("çizgi", PAFTA["murekkep"], "1985 yerleşimi")],
                   kaynak=NUFUS_ATIF + " · " + ATIF, bina=False, onizleme=onizleme)
    return t_, dy, q


# ================================================================ SONDAJ YERİ ÖNERİSİ
# Yöntem: ağırlıklı kapsama. Hücre ağırlığı = nüfus × tehlike göstergesi. Bir sondajın d uzaklıktaki hücrede giderdiği
# belirsizlik payı ρ²(d) = exp(−6d/L): üstel korelasyonda tek veriyle basit krigingin varyans azalması (L: etkin menzil).
# Farklı zemin/topoğrafya biriminde bu pay SONDAJ_BIRIM ile azaltılır. Amaç fonksiyonu alt modüler olduğundan açgözlü seçim
# en iyi çözümün en az %63'ünü (1 − 1/e) garanti eder: Nemhauser, Wolsey ve Fisher (1978) Math. Programming 14:265–294.
SONDAJ_MENZIL = 2000.0      # m; varsayım. Sondaj verisi birikince variogramla değiştirilmeli
SONDAJ_BIRIM = 0.25
SONDAJ_NOT = ("Bu bir ön araştırma planıdır. Resmî etüt esasları (30.01.2015) sondaj sayısı vermez; homojen dağılım, alüvyon ve "
              "duraysız alanlarda sıklaştırma ister (Madde 4). Kesin sayı, yer ve derinliği etüdü yapan mühendisler belirler. "
              "Arazide mülkiyet, altyapı hattı ve makine erişimi ayrıca kontrol edilmeli; OSM'de eksik bina olabilir.")


def _acgozlu(W, G, n, once=()):
    """Σ W·max(G[seçilen]) değerini açgözlü büyütür → (seçilen aday sırası, birikimli pay)."""
    en = G[list(once)].max(axis=0) if len(once) else np.zeros(G.shape[1])
    top, sec, pay = W.sum() or 1.0, [], []
    for _ in range(min(n, G.shape[0])):
        kaz = (np.maximum(G, en) - en) @ W
        kaz[sec] = -1
        k = int(np.argmax(kaz))
        if kaz[k] <= 1e-12:
            break
        sec.append(k)
        en = np.maximum(en, G[k])
        pay.append(float(W @ en / top))
    return sec, pay


def _bos_nokta(hucre, engel, aralik=10.0, pay_m=5.0, hedef_m=15.0):
    """Hücre içinde engellere en az pay_m uzak, merkeze yakın nokta; yoksa None."""
    from shapely import STRtree, points
    x0, y0, x1, y1 = hucre.bounds
    X, Y = np.meshgrid(np.arange(x0 + aralik / 2, x1, aralik), np.arange(y0 + aralik / 2, y1, aralik))
    p = points(X.ravel(), Y.ravel())
    p = p[[hucre.contains(q) for q in p]]
    if not len(p):
        return None, 0.0
    d = np.full(len(p), hedef_m)
    if len(engel):
        i, u = STRtree(engel).query_nearest(p, return_distance=True, all_matches=False)
        d[i[0]] = np.minimum(u, hedef_m)
    if d.max() < pay_m:
        return None, float(d.max())
    c = hucre.centroid
    m = np.array([q.distance(c) for q in p])
    uygun = d >= min(hedef_m, d.max())
    k = int(np.argmin(np.where(uygun, m, np.inf)))
    return p[k], float(d[k])


def sondaj_onerisi(alan, yer, dist, n=10, hx=None, menzil_m=SONDAJ_MENZIL, boyut=250, homojen=0.3, onizleme=True):
    """n sondajın en çok belirsizlik gidereceği yerler → (öneri tablosu, sayı–bilgi eğrisi).

    hx: ka.uygunluk / ka.sentez çıktısı (verilmezse hesaplanır). Mevcut kuyular (<alan>_sondaj.csv) hesaba katılır.
    homojen: noktaların bu payı nüfus ve tehlikeye bakmadan en boş kalan bölgelere ayrılır (Etüt Esasları Madde 4).
    kararlilik: aynı yerin 9 varsayım bileşiminin (3 menzil × 3 ağırlık) kaçında seçildiği; düşükse yer varsayıma bağlıdır.
    Derinlik ve deneyler: TBDY 2018 Ek 16A. Çıktı: tablo/ (CSV), qgis/ (GeoJSON, KML), raster/ (PNG).
    """
    if int(n) < 1:
        raise ValueError("n en az 1 olmalı.")
    n = int(n)
    if hx is None or "uygunluk" not in hx:
        with _ctx.redirect_stdout(_io.StringIO()):
            hx, _, _ = uygunluk(alan, yer, dist, boyut, onizleme=False)
    hx = hx.reset_index(drop=True)
    crs = hx.crs

    def sut(c, v=np.nan):
        return hx[c] if c in hx.columns else pd.Series(v, index=hx.index)

    # birim: zemin sınıfı + topoğrafik konum
    tas, dik = sut("taskin_pay").fillna(0) >= UYG_ESIK["taskin_pay"], sut("egim_maks").fillna(0) >= UYG_ESIK["egim_oa"]
    konum_ = np.where(dik, "yamaç", np.where(tas, "dere kuşağı", "düzlük"))
    zs = sut("zemin_sinifi", None)
    birim = np.array([f"{z if isinstance(z, str) else 'sınıf ?'} {k}" for z, k in zip(zs, konum_)])
    nuf = sut("nufus", 0.0).fillna(0).to_numpy(float)
    # yalnız sondajın çözebileceği sorular: taşkın ve fay uzaklığı ağırlığa girmez (onları su hesabı / fay etüdü çözer)
    zayif = ~zs.isin(["ZA", "ZB", "ZC"]).to_numpy()
    acik = zayif & sut("lpi_maks").isna().to_numpy() & ~(sut("yass_ort") > 20).to_numpy()
    SORU = {"sıvılaşma açık": np.where(acik, np.where(tas, 2, 1), 0),       # dere kuşağı: genç alüvyon, sığ su beklentisi
            "sıvılaşma": np.where(sut("lpi_maks") > 5, 2, 0), "yumuşak zemin": np.where(zs == "ZE", 2, 0),
            "şev": np.where(dik, 2, 0), "çökme": np.select([sut("cokme", None) == "yüksek", sut("cokme", None) == "orta"], [3, 2], 0)}
    teh = np.minimum(np.max(np.stack(list(SORU.values())), axis=0), 3) / 3
    nn = np.minimum(nuf / max(np.percentile(nuf[nuf > 0], 95), 1), 1) if (nuf > 0).any() else np.ones(len(hx))
    etutlu = np.where(sut("etut_sinifi", None).map(lambda v: isinstance(v, str)), 0.25, 1.0)

    def agirlik(a, b):
        return (0.25 + 0.75 * nn) ** a * (0.25 + 0.75 * teh) ** b * etutlu * hx.area.to_numpy() / hx.area.max()
    P = np.c_[hx.centroid.x, hx.centroid.y]
    D = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1])
    benzer = np.where(birim[:, None] == birim[None, :], 1.0, SONDAJ_BIRIM)

    def kazanc(L):
        return np.exp(-6 * D / L) * benzer
    once = list(np.flatnonzero(sut("kuyu_sayisi", 0).fillna(0).to_numpy() > 0))

    # engeller: bina, yol ekseni, su, demiryolu, kapalı alan
    engel, eksik = [], []
    for ad, tampon in (("bina", 0), ("yol", 4), ("su", 10), ("demiryolu", 20), ("kapali", 0)):
        try:
            with _ctx.redirect_stdout(_io.StringIO()):
                g = getir(alan, yer, dist, ad)
            if len(g):
                g = g.to_crs(crs).geometry
                g = g[~g.is_empty & g.notna()]
                engel += list(g.buffer(tampon) if tampon else g)
        except Exception:
            eksik.append(ad)
    engel = np.array(engel, dtype=object)
    nokta, bosluk = {}, {}

    olmaz = set()

    def sec(W, G, adet, once_):                          # yer bulunamayan hücreyi eleyip yeniden seçer
        G = G.copy()
        while True:
            G[list(olmaz)] = 0
            s_, _ = _acgozlu(W, G, adet, once_)
            for k in s_:
                if k not in nokta:
                    nokta[k], bosluk[k] = _bos_nokta(hx.geometry[k], engel)
                if nokta[k] is None:
                    olmaz.add(k)
            if not olmaz & set(s_):
                return s_
    alan_w = hx.area.to_numpy() / hx.area.max()

    def plan(a_, b_, L, adet):                           # önce risk ağırlıklı, sonra boş kalan bölgeler
        n2 = int(round(homojen * adet))
        s1 = sec(agirlik(a_, b_), kazanc(L), adet - n2, once)
        s2 = sec(alan_w, np.exp(-6 * D / L), n2, once + s1) if n2 else []
        return s1, s2
    W, G = agirlik(1, 1), kazanc(menzil_m)

    def bilgi(secim):
        return float(W @ G[list(secim)].max(axis=0) / W.sum()) if len(secim) else 0.0
    risk, temsil = plan(1, 1, menzil_m, n)
    secilen = risk + temsil
    if not secilen:
        raise ValueError("Uygun sondaj yeri bulunamadı.")
    temel = bilgi(once)
    pay = [bilgi(once + secilen[:i + 1]) for i in range(len(secilen))]
    # kararlılık: 3 menzil × 3 ağırlık
    sen = [sum(plan(a_, b_, menzil_m * c, n), []) for c in (0.5, 1, 2) for a_, b_ in ((1, 1), (1, 0), (0, 1))]
    yakin = 2 * float(np.sqrt(hx.area.max() / 2.598)) * 3 ** 0.5 / 2 * 1.05         # komşu hücre merkezi uzaklığı
    kar = [sum(D[k, s_].min() <= yakin for s_ in sen) for k in secilen]
    rng = np.random.default_rng(0)
    m_ = min(n, len(hx))
    rast = np.mean([W @ G[list(rng.choice(len(hx), m_, replace=False)) + once].max(axis=0) for _ in range(300)]) / W.sum()

    from pyproj import Transformer
    don = Transformer.from_crs(crs, 4326, always_xy=True)
    sat, gorulen, onceki = [], set(birim[once]), temel
    for i, k in enumerate(secilen):
        lon, lat = don.transform(nokta[k].x, nokta[k].y)
        z, yer_ = zs[k] if isinstance(zs[k], str) else None, konum_[k]
        ilk = birim[k] not in gorulen
        gorulen.add(birim[k])
        der, ned = (30, "bu birimdeki ilk kuyu; yerel zemin sınıfı üst 30 m'den (TBDY 16.4)") if ilk else (20, "TBDY 16A.1.4(d) en az 20 m")
        if yer_ == "yamaç":
            ned += "; olası kayma yüzeyinin altına kadar (16A.1.4c)"
        dn = ["SPT (1,5 m'de bir)", "YASS ölçümü", "elek + hidrometre + kıvam limitleri"]
        if z not in ("ZA", "ZB", "ZC"):
            dn.append("sıvılaşma değerlendirmesi (16.6)")
        if yer_ == "yamaç":
            dn.append("örselenmemiş örnekte kesme / üç eksenli")
        else:
            dn.append("kil çıkarsa ödometre ve şişme")
        if ilk:
            dn.append("yanında MASW (Vs30)")
        if isinstance(sut("cokme", None)[k], str):
            dn.append("ERT (boşluk)")
        neden = [f"{nuf[k]:.0f} kişi"] if nuf[k] else []
        neden += [ad for ad, v in SORU.items() if v[k] > 0]
        sat.append({"oneri": f"ÖS-{i + 1}", "hex_no": int(hx["hex_no"][k]), "enlem": round(lat, 6), "boylam": round(lon, 6),
                    "amac": "risk" if i < len(risk) else "temsil", "birim": birim[k], "derinlik_m": der, "kazanc_yuzde": round(100 * (pay[i] - onceki), 1),
                    "kararlilik": f"{kar[i]}/9", "neden": ", ".join(neden), "derinlik_gerekcesi": ned,
                    "deneyler": "; ".join(dn), "bina_yol_bosluk_m": round(bosluk[k], 0)})
        onceki = pay[i]
    t = gpd.GeoDataFrame(sat, geometry=[nokta[k] for k in secilen], crs=crs)
    sayilar = sorted({max(1, n // 2), n, n + n // 2, 2 * n} - {0})
    egri = pd.DataFrame({"sondaj": [0] + sayilar, "bilgi_yuzde": np.round(100 * np.array(
        [temel] + [bilgi(once + (secilen if q == n else sum(plan(1, 1, menzil_m, q), []))) for q in sayilar]), 1)})
    kok = f"{alan}_{dist}_sondaj_onerisi"
    t.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{kok}.csv", index=False, encoding="utf-8-sig")
    t.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{kok}.geojson", driver="GeoJSON")
    yer_im = "".join(f"<Placemark><name>{q['oneri']}</name><description>{q['derinlik_m']} m. {q['deneyler'].replace('&', 've').replace('<', '')}"
                     f"</description><Point><coordinates>{q['boylam']},{q['enlem']}</coordinates></Point></Placemark>" for q in sat)
    with open(f"{_ck(alan, 'qgis')}/{kok}.kml", "w", encoding="utf-8") as fh:
        fh.write(f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>{yer_im}</Document></kml>')
    print(f"{len(t)} sondaj, toplam {t['derinlik_m'].sum()} m" + (f" | mevcut kuyulu hücre: {len(once)}" if once else ""))
    print(t[["oneri", "enlem", "boylam", "amac", "birim", "derinlik_m", "kazanc_yuzde", "kararlilik", "neden"]].to_string(index=False))
    uzak = D[:, secilen + once].min(axis=1)
    print(f"\nEn uzak hücrenin sondaja uzaklığı: {uzak.max():.0f} m | alanın %{100 * hx.area[uzak <= 1000].sum() / hx.area.sum():.0f}'i 1 km içinde")
    print(f"Giderilen ağırlıklı belirsizlik: %{100 * pay[-1]:.0f} | aynı sayıda rastgele nokta: %{100 * rast:.0f}")
    print("Sayı artarsa: " + ", ".join(f"{q.sondaj} → %{q.bilgi_yuzde:.0f}" for q in egri.itertuples() if q.sondaj))
    print(f"Yüzdeler {menzil_m:g} m etkin menzil varsayımına bağlıdır; sıralama için kullanın. Kararlılığı 5/9'un altındaki yerler varsayıma duyarlıdır.")
    if eksik:
        print("⚠ Okunamayan engel katmanı:", ", ".join(eksik))
    print("⚠", SONDAJ_NOT)
    from matplotlib import colormaps
    W_ = W / W.max()

    def ust(ax):
        ax.scatter(t.geometry.x, t.geometry.y, s=52, c="#12324a", edgecolors="white", linewidths=1.2, zorder=7)
        for q in t.itertuples():
            ax.annotate(q.oneri, (q.geometry.x, q.geometry.y), xytext=(6, 5), textcoords="offset points", fontsize=8, fontweight="bold", color="#12324a", zorder=8,
                        path_effects=[_pe.withStroke(linewidth=2, foreground="white")])
    _hucre_harita(hx, [colormaps["YlOrBr"](0.05 + 0.6 * v) for v in W_], kok, alan, dist, [("nokta", "#12324a", "önerilen sondaj"), ("alan", colormaps["YlOrBr"](0.6), "bilgi ihtiyacı yüksek"),
                  ("alan", colormaps["YlOrBr"](0.08), "bilgi ihtiyacı düşük")], ust=ust, onizleme=onizleme)
    return t, egri


def sondaj_onerisi_harita(t, hx=None):
    """Önerilen sondajlar uydu/gri altlıkta; noktaya gelince derinlik, deneyler ve gerekçe görünür."""
    g = t.to_crs(4326)
    m = uygunluk_harita(hx) if hx is not None else folium.Map(location=[g.geometry.y.mean(), g.geometry.x.mean()], zoom_start=14, tiles=None)
    for ad in (["Uydu"] if hx is not None else ["Açık gri", "Uydu"]):
        folium.TileLayer(ALTLIKLAR[ad], attr="Esri | " + ATIF, name=ad, max_zoom=20, max_native_zoom=ALTLIK_ZOOM[ad],
                         show=ad == "Açık gri").add_to(m)
    for q in g.itertuples():
        yazi = f"<b>{q.oneri}</b> · {q.derinlik_m} m<br>{q.birim} ({q.amac})<br>{q.neden}<br>{q.deneyler}<br>kararlılık {q.kararlilik}"
        folium.CircleMarker([q.geometry.y, q.geometry.x], radius=7, color="#fff", weight=2, fill=True, fill_color="#12324a",
                            fill_opacity=1, tooltip=folium.Tooltip(yazi)).add_to(m)
    folium.LayerControl().add_to(m)
    return m


def sentez(alan, yer, dist, boyut=250, senaryo_m=2.0, uydu=True, erisim_ekle=True, SDS=None, Mw=7.5,
           onizleme=True, fay=True, gunes=True):
    """Zemin, su, topoğrafya ve kentsel üst yapıyı altıgen ızgarada birleştirir.

    → (altıgenler, öncelik matrisi, rehber kararları); bulgular ve tablolar tablo/ klasörüne yazılır.
    senaryo_m: taşkın senaryosu (kanal seviyesi yükselmesi, m) · SDS verilirse sondajlardan LPI eklenir
    fay: GEM aktif fay uzaklığı · gunes: 21 Mart güneşlenmesi (BRE 209) ve kentsel pürüzlülük (z0) eklenir
    """
    kare, crs = _kare_m(yer, dist)
    durum = {}

    def dene(ad, f):
        try:
            with _ctx.redirect_stdout(_io.StringIO()):
                v = f()
            durum[ad] = "var"
            return v
        except Exception as ex:
            durum[ad] = f"yok ({type(ex).__name__})"
            return None

    # kentsel morfoloji (altıgen tabanı)
    mr = dene("morfoloji", lambda: morfoloji(alan, yer, dist, boyut, profil=True))
    if mr is not None:
        binalar, sokaklar, hx = mr
    else:
        binalar, hx = None, _hex_izgara(kare, boyut, crs)
        hx["alan_ha"] = hx.area / 1e4
    dk = dene("yükseklik", lambda: _dem_katman(alan, yer, dist))
    if dk is not None:
        ek = Katman("egim", egim(np.where(np.isfinite(dk.dizi), dk.dizi, np.nanmean(dk.dizi)), dk.transform.a),
                    dk.transform, dk.crs)
        hx = _zonal(hx, ek, "egim_ort", "ort")
        hx = _zonal(hx, ek, "egim_maks", "maks")
        hx = _zonal(hx, Katman("d", np.where(np.isfinite(ek.dizi), (ek.dizi >= UYG_ESIK["egim_oa"]).astype("float32"), np.nan),
                               ek.transform, ek.crs), "dik_pay", "ort")
    vr = dene("vs30", lambda: _vs30_raster(alan, yer, dist))
    if vr is not None:
        hx = _zonal(hx, Katman("vs30", vr[0], vr[1], vr[2]), "vs30_ort", "ort")
        hx["zemin_sinifi"] = hx["vs30_ort"].map(lambda v: _tbdy(v) if np.isfinite(v) else None)
    hk = None
    if os.path.exists(_vy(alan, dist, "hand", "tif")):
        a, tr, c, _ = _raster_oku(_vy(alan, dist, "hand", "tif"))
        hk = Katman("hand", a, tr, c)
        durum["hand"] = "var"
    else:
        r = dene("hand", lambda: su(alan, yer, dist, uydu=False, onizleme=False))
        hk = r[0] if r else None
    td = _vy(alan, dist, "taskin500doygun", "tif")
    if os.path.exists(td):                               # ka.taskin çalıştıysa: debiye dayalı su derinliği HAND senaryosunun yerine geçer
        a, tr, c, _ = _raster_oku(td)
        hx = _zonal(hx, Katman("t", (a >= 0.1).astype("float32"), tr, c), "taskin_pay", "ort")
        if hk is not None:                               # hesap DSİ verisiyle doğrulanana kadar iki göstergeden elverişsizi
            hx = _zonal(hx, Katman("t", (hk.dizi <= senaryo_m).astype("float32"), hk.transform, hk.crs), "taskin_pay_hand", "ort")
            hx["taskin_pay_debi"] = hx["taskin_pay"]
            hx["taskin_pay"] = hx[["taskin_pay_debi", "taskin_pay_hand"]].max(axis=1)
        hx = _zonal(hx, Katman("d", a, tr, c), "taskin_derinlik", "maks")
        gy_ = _vy(alan, dist, "taskinguven_500doygun", "tif")
        if os.path.exists(gy_):                          # ka.taskin_guven çalıştıysa: güven düzeyi gerekçeye yazılır
            ga, gt, gc, _ = _raster_oku(gy_)
            hx = _zonal(hx, Katman("g", (ga >= 3).astype("float32"), gt, gc), "taskin_guclu", "ort")
            hx = _zonal(hx, Katman("g", (ga >= 2).astype("float32"), gt, gc), "taskin_olasi", "ort")
        hx["taskin_kaynak"] = "debi hesabı (Q500, doygun) ile dere yükselme senaryosunun elverişsizi"
        durum["taşkın hesabı"] = "var"
    elif hk is not None:
        hx = _zonal(hx, Katman("t", (hk.dizi <= senaryo_m).astype("float32"), hk.transform, hk.crs), "taskin_pay", "ort")
    if hk is not None:
        hx = _zonal(hx, hk, "hand_min", "min")
    ys = dene("yass", lambda: yeraltisuyu(alan, yer, dist, onizleme=False)) if os.path.exists(
        f"{VERI}/{alan}/{alan}_sondaj.csv") else None
    if ys is not None:
        hx = _zonal(hx, ys[0], "yass_ort", "ort")
    if SDS is not None and os.path.exists(f"{VERI}/{alan}/{alan}_sondaj.csv"):
        sv = dene("sıvılaşma", lambda: sivilasma(alan, SDS=SDS, Mw=Mw, grafik=False))
        if sv is not None:
            k = sv[1].dropna(subset=["enlem", "boylam"])
            kp = gpd.GeoDataFrame(k, geometry=gpd.points_from_xy(k["boylam"], k["enlem"]), crs=4326).to_crs(crs)
            j = gpd.sjoin(kp[["LPI", "geometry"]], hx[["hex_no", "geometry"]], predicate="within")
            hx["lpi_maks"] = hx["hex_no"].map(j.groupby("hex_no")["LPI"].max())
    if os.path.exists(f"{VERI}/{alan}/{alan}_obruk.csv"):
        ob = dene("çökme", lambda: obruk(alan, yer, dist))
        if ob is not None and len(ob):
            o = ob.to_crs(crs)
            for seviye in ("orta", "yüksek"):
                kes = gpd.overlay(o[o["oncelik"] == seviye][["geometry"]], hx[["hex_no", "geometry"]], how="intersection")
                if len(kes):
                    hx.loc[hx["hex_no"].isin(kes["hex_no"]), "cokme"] = seviye
    # aktif fay yakınlığı (GEM)
    fy = dene("aktif fay", lambda: faylar(alan, yer, dist, onizleme=False)) if fay else None
    if fy is not None and len(fy):
        gs = fy.to_crs(crs).geometry
        birlesik = gs.union_all() if hasattr(gs, "union_all") else gs.unary_union
        hx["fay_km"] = (hx.geometry.representative_point().distance(birlesik) / 1000).round(2)
    # 3B: güneşlenme (21 Mart) ve pürüzlülük
    if gunes:
        gr = dene("güneşlenme", lambda: golge(alan, yer, dist, res=max(4, int(round(dist / 600))), onizleme=False))
        if gr is not None:
            k_ = gr[0]
            pay = np.where(k_.acik, (k_.dizi >= 2.0).astype("float32"), np.nan)
            hx = _zonal(hx, Katman("g", pay, k_.transform, k_.crs), "gunes_2saat_pay", "ort")
        pz = dene("pürüzlülük", lambda: puruzluluk(alan, yer, dist, boyut, onizleme=False))
        if pz is not None and "z0_m" in pz:
            pn = pz[["z0_m", "lambda_f", "geometry"]].copy()
            pn["geometry"] = pz.representative_point()
            j = gpd.sjoin(pn, hx[["hex_no", "geometry"]], predicate="within")
            j = j[~j.index.duplicated()]
            hx["z0_m"] = hx["hex_no"].map(j.set_index("hex_no")["z0_m"])
            hx["lambda_f"] = hx["hex_no"].map(j.set_index("hex_no")["lambda_f"])
    # nüfus, yeşil alan
    try:
        na, ntr, _ = nufus(alan, yer, dist)
        import rasterio
        with rasterio.open(_vy(alan, dist, "nufus", "tif")) as d_:
            ncrs = d_.crs
        npt = _raster_noktalar(np.where(na > 0, na, np.nan), ntr, ncrs, "kisi").to_crs(crs)
        j = gpd.sjoin(npt, hx[["hex_no", "geometry"]], predicate="within").groupby("hex_no")["kisi"].sum()
        hx["nufus"] = hx["hex_no"].map(j).fillna(0).round(0)
        durum["nüfus"] = "var"
    except Exception as ex:
        durum["nüfus"] = f"yok ({type(ex).__name__})"
    ye = getir(alan, yer, dist, "yesil")
    if len(ye):
        ye = ye[ye.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs)
        kes = gpd.overlay(ye[["geometry"]], hx[["hex_no", "geometry"]], how="intersection")
        hx["yesil_m2"] = hx["hex_no"].map(kes.assign(a=kes.area).groupby("hex_no")["a"].sum()).fillna(0).round(0)
        if "nufus" in hx:
            hx["yesil_m2_kisi"] = (hx["yesil_m2"] / hx["nufus"].where(hx["nufus"] > 0)).round(1)
    if uydu:
        lr = dene("yüzey sıcaklığı", lambda: sicaklik(alan, yer, dist, onizleme=False))
        if lr is not None:
            hx = _zonal(hx, lr[0], "lst_ort", "ort")
            hx, _ = mekansal_istatistik(hx, "lst_ort")
        br = dene("NDVI", lambda: bitki(alan, yer, dist, onizleme=False))
        if br is not None:
            hx = _zonal(hx, br[0], "ndvi_ort", "ort")
        by = dene("yaz NDVI", lambda: bitki(alan, yer, dist, aylar=(6, 8), onizleme=False))      # sıcaklıkla aynı mevsim
        if by is not None:
            hx = _zonal(hx, by[0], "ndvi_yaz_ort", "ort")
    if erisim_ekle:
        er = dene("erişim", lambda: erisim(alan, yer, dist, boyut=boyut, onizleme=False))
        if er is not None:
            for c in er[2].columns:
                if c.startswith("kapsam_"):
                    hx[c] = hx["hex_no"].map(er[2].set_index("hex_no")[c])

    # tehlike düzeyleri (0–3) ve ÖA/UOA ön etiketleri
    def sut(c, v=np.nan):
        return hx[c] if c in hx.columns else pd.Series(v, index=hx.index)

    em = sut("egim_maks")
    t_egim = np.select([em >= 30, em >= 15], [3, 2], 0)
    tp = sut("taskin_pay").fillna(0)
    t_taskin = np.select([tp >= 0.25, tp > 0.05], [2, 1], 0)          # HAND senaryosu tek başına en fazla 2
    dsi = f"{VERI}/{alan}/{alan}_dsi_taskin.geojson"
    if os.path.exists(dsi):                                            # DSİ taşkın yayılım sınırı: resmî veri, 3'e çıkabilir
        g_ = gpd.read_file(dsi).to_crs(crs)
        kes = gpd.overlay(g_[["geometry"]].dissolve(), hx[["hex_no", "geometry"]], how="intersection")
        hx["dsi_taskin_pay"] = (hx["hex_no"].map(kes.assign(a=kes.area).groupby("hex_no")["a"].sum()) / hx.area).fillna(0).round(3)
        dp = hx["dsi_taskin_pay"]
        t_taskin = np.maximum(t_taskin, np.select([dp >= 0.25, dp > 0.05, dp > 0], [3, 2, 1], 0))
        durum["DSİ taşkın"] = "var"
    zs = sut("zemin_sinifi", None)
    t_zemin = np.select([zs == "ZE", zs == "ZD"], [2, 1], 0)
    lpi = sut("lpi_maks")
    yass = sut("yass_ort")
    t_sivi = np.select([lpi > 15, lpi > 5, lpi > 0, zs.isin(["ZD", "ZE"]) & (yass <= 20)], [3, 2, 1, 1], 0)
    ck = sut("cokme", None)
    t_cokme = np.select([ck == "yüksek", ck == "orta"], [3, 2], 0)
    t_fay = np.where(sut("fay_km") <= FAY_ESIK_KM, 2, 0)
    hx["t_egim"], hx["t_taskin"], hx["t_zemin"], hx["t_sivilasma"], hx["t_cokme"] = t_egim, t_taskin, t_zemin, t_sivi, t_cokme
    hx["t_fay"] = t_fay
    T = hx[["t_egim", "t_taskin", "t_zemin", "t_sivilasma", "t_cokme", "t_fay"]]
    hx["tetik_sayisi"] = (T >= 2).sum(axis=1)
    # en üst düzey: bir göstergenin kendisi 3 (sondaj, DSİ, eğim ≥ 30°, çökme) ya da iki ayrı gösterge aynı hücrede ≥ 2
    hx["tehlike"] = np.where(hx["tetik_sayisi"] >= 2, 3, T.max(axis=1))
    GOSTERGE = {"t_egim": "eğim", "t_taskin": "taşkın", "t_zemin": "zemin", "t_sivilasma": "sıvılaşma", "t_cokme": "çökme", "t_fay": "fay"}
    hx["belirleyen"] = [", ".join(ad for c, ad in GOSTERGE.items() if v[c] >= min(max(v.values()), 2) and v[c] > 0) or None
                        for v in T.to_dict("records")]
    hx = _uygunluk_ata(hx, alan, crs, durum)
    # maruziyet
    m_deg = sut("nufus") if "nufus" in hx and hx["nufus"].sum() > 0 else sut("yogunluk_emsal")
    hx["maruziyet_olcu"] = m_deg
    pozitif = m_deg[m_deg > 0]
    if len(pozitif) >= 3:
        q1, q2 = pozitif.quantile([1 / 3, 2 / 3])
        hx["maruziyet"] = np.select([m_deg <= 0, m_deg <= q1, m_deg <= q2], [0, 1, 2], 3)
    else:
        hx["maruziyet"] = np.where(m_deg > 0, 2, 0)
    hx["oncelik"] = [ONCELIK[int(t)][int(m)] if m > 0 else "boş" for t, m in zip(hx["tehlike"], hx["maruziyet"])]
    # rehber kararları
    kararlar = []
    medyan_ndvi = sut("ndvi_yaz_ort").median()
    yogunluk = sut("nufus", 0).fillna(0) / (hx.area / 1e4)
    hx["yogunluk_kisi_ha"] = yogunluk.round(0)
    for r in hx.itertuples():
        k = []
        i = r.Index
        if r.tehlike >= 3 and r.maruziyet > 0:
            k.append("R1")
        if (r.t_sivilasma >= 2 or r.t_zemin == 2) and r.maruziyet >= 2:
            k.append("R2")
        if r.t_taskin >= 2 and sut("bina", 0).fillna(0).at[i] > 0:
            k.append("R3")
        kume = sut("lst_ort_kume", "").at[i]
        if kume == "sıcak nokta" and sut("ndvi_yaz_ort").at[i] < medyan_ndvi and (
                not np.isfinite(sut("yesil_m2_kisi").at[i]) or sut("yesil_m2_kisi").at[i] < YESIL_STANDART):
            k.append("R4")
        kap = [sut(c).at[i] for c in ("kapsam_ilkokul_%", "kapsam_aile_sagligi_%", "kapsam_oyun_alani_%") if c in hx]
        if yogunluk.at[i] > 100 and sum(np.isfinite(v) and v < 50 for v in kap) >= 2:
            k.append("R5")
        if sut("baglanti_hw_ort").at[i] >= 1 and kume == "sıcak nokta":
            k.append("R6")
        if r.t_egim >= 2 and sut("bina", 0).fillna(0).at[i] > 0:
            k.append("R7")
        if r.t_fay >= 2 and r.maruziyet > 0:
            k.append("R8")
        if r.maruziyet > 0 and sut("gunes_2saat_pay").at[i] < 0.5:
            k.append("R9")
        hx.at[i, "rehber"] = ", ".join(k)
        for kod in k:
            kararlar.append({"hex_no": r.hex_no, "kod": kod, "karar": REHBER[kod][0], "oncelik": hx.at[i, "oncelik"],
                             "nufus": sut("nufus").at[i], "gerekce": REHBER[kod][1], "dayanak": REHBER[kod][2]})
    kt = pd.DataFrame(kararlar)
    # öncelik matrisi
    dolu = hx[hx["maruziyet"] > 0]
    mat = pd.crosstab(dolu["tehlike"], dolu["maruziyet"]).reindex(index=range(4), columns=range(1, 4), fill_value=0)
    mat.index.name, mat.columns.name = "tehlike", "maruziyet"
    # zemin–yapı kesişimi
    bulgular = []
    if binalar is not None and len(binalar):
        bc = binalar.representative_point()
        xs, ys_ = bc.x.to_numpy(), bc.y.to_numpy()
        bb = binalar[["kat", "taban_m2"]].copy()
        bb["kat_sinifi"] = _kat_sinif(bb["kat"])
        if vr is not None:
            bb["zemin"] = [_tbdy(v) if np.isfinite(v) else None for v in _ornekle(Katman("v", vr[0], vr[1], vr[2]), xs, ys_, "nearest")]
            ct = pd.crosstab(bb["kat_sinifi"], bb["zemin"], normalize="index").mul(100).round(1)
            ct.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_kat_x_zemin.csv", encoding="utf-8-sig")
            bilinen = bb[binalar["yukseklik_kaynak"].to_numpy() != "tahmin"] if "yukseklik_kaynak" in binalar else bb
            yuk = bilinen[bilinen["kat"] >= 6]
            if len(yuk):
                bulgular.append(f"Kat bilgisi OSM'de kayıtlı {len(bilinen)} binadan 6 kat ve üstü olan {len(yuk)} binanın "
                                f"%{100 * yuk['zemin'].isin(['ZD', 'ZE']).mean():.0f}'i ZD/ZE ön sınıfında (topoğrafik Vs30).")
        if hk is not None:
            bh = _ornekle(hk, xs, ys_, "nearest")
            n_t = int((bh <= senaryo_m).sum())
            bulgular.append(f"{n_t} bina (%{100 * n_t / len(bh):.1f}) HAND ≤ {senaryo_m} m taşkın senaryosu içinde.")
        if dk is not None:
            be = _ornekle(ek, xs, ys_, "nearest")
            bulgular.append(f"{int((be >= 15).sum())} bina eğimi ≥ 15° hücrede.")
    if "fay_km" in hx:
        en = fy.iloc[0]
        bulgular.append(f"En yakın aktif fay izi merkezden {en['uzaklik_km']:.1f} km ({en['kayma_turu']}, "
                        f"{en['uzunluk_km']:.0f} km, Mw≈{en['Mw_wc94']:.1f}); {int((hx['fay_km'] <= FAY_ESIK_KM).sum())} "
                        f"altıgen {FAY_ESIK_KM:g} km bandında.")
    if "gunes_2saat_pay" in hx:
        dolu_ = hx[hx["maruziyet"] > 0]
        bulgular.append(f"21 Mart'ta açık zeminin yarısından azı ≥ 2 saat güneş alan yerleşik altıgen: "
                        f"{int((dolu_['gunes_2saat_pay'] < 0.5).sum())} / {len(dolu_)} (BRE 209).")
    if "z0_m" in hx:
        bulgular.append(f"Pürüz uzunluğu z0 medyanı {hx['z0_m'].median():.2f} m; z0 ≤ 0,25 m (havalandırma koridoru "
                        f"adayı) {int((hx['z0_m'] <= 0.25).sum())} altıgen.")
    if "lst_ort" in hx and "ndvi_yaz_ort" in hx:
        from scipy.stats import spearmanr
        m = hx[["lst_ort", "ndvi_yaz_ort", "yogunluk_bsf_%"]].dropna() if "yogunluk_bsf_%" in hx else hx[["lst_ort", "ndvi_yaz_ort"]].dropna()
        if len(m) > 10:
            r1 = spearmanr(m["lst_ort"], m["ndvi_yaz_ort"])[0]
            bulgular.append(f"Yaz yüzey sıcaklığı ile yaz NDVI arasında ρ = {r1:+.2f}" + (
                f"; bina taban oranıyla ρ = {spearmanr(m['lst_ort'], m['yogunluk_bsf_%'])[0]:+.2f}." if "yogunluk_bsf_%" in m else "."))
    # çıktılar
    print("Katmanlar:", ", ".join(f"{k}: {v}" for k, v in durum.items()))
    print("\nÖncelik dağılımı (altıgen):", hx["oncelik"].value_counts().to_dict())
    ust = hx[(hx["tehlike"] >= 2) & (hx["maruziyet"] > 0)]
    if len(ust):
        print("Düzey 2–3 hücreleri belirleyen gösterge:", ust["belirleyen"].value_counts().to_dict())
    if "DSİ taşkın" not in durum:
        print(f"DSİ taşkın sınırı yok: HAND senaryosu tek başına en fazla düzey 2 verir ({alan}_dsi_taskin.geojson ekleyin).")
    print("Tehlike × maruziyet matrisi (altıgen sayısı):")
    print(mat.to_string())
    if bulgular:
        print("\nZemin–yapı–çevre kesişimi:")
        for b_ in bulgular:
            print(" •", b_)
    if len(kt):
        print("\nKentsel rehber kararları (altıgen sayısı):")
        print(kt.groupby(["kod", "karar"]).size().rename("altigen").reset_index().to_string(index=False))
    print("⚠", SENTEZ_NOT)
    hx.attrs.update({"matris": mat, "bulgular": bulgular, "durum": durum})
    hx.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_sentez.geojson", driver="GeoJSON")
    hx.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_sentez.csv", index=False, encoding="utf-8-sig")
    kt.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_rehber.csv", index=False, encoding="utf-8-sig")
    mat.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_matris.csv", encoding="utf-8-sig")
    _hucre_harita(hx, hx["oncelik"].map(ONCELIK_RENK), f"{alan}_{dist}_oncelik", alan, dist,
                  [("alan", ONCELIK_RENK[q], q) for q in ("çok yüksek", "yüksek", "orta", "düşük", "boş") if (hx["oncelik"] == q).any()], onizleme=onizleme)
    return hx, mat, kt


def sentez_harita(hx):
    """Sentez altıgenleri: öncelik rengi, üstüne gelince ÖA/UOA etiketi ve rehber kararları."""
    g = hx.to_crs(4326)
    x0, y0, x1, y1 = g.total_bounds
    m = folium.Map(location=[(y0 + y1) / 2, (x0 + x1) / 2], zoom_start=14, tiles=None)
    folium.TileLayer(ALTLIKLAR["Açık gri"], attr="Esri | " + ATIF, name="Açık gri", max_zoom=20, max_native_zoom=ALTLIK_ZOOM["Açık gri"]).add_to(m)
    alanlar = [c for c in ("oncelik", "uygunluk", "on_uygunluk", "uygunluk_eksik", "rehber", "nufus", "zemin_sinifi", "taskin_pay", "lst_ort") if c in g]
    folium.GeoJson(g[alanlar + ["geometry"]].to_json(),
                   style_function=lambda f: {"fillColor": ONCELIK_RENK.get(f["properties"]["oncelik"], "#ccc"),
                                             "color": "#ffffff", "weight": 0.5, "fillOpacity": 0.75},
                   tooltip=folium.GeoJsonTooltip(fields=alanlar)).add_to(m)
    return m


# ================================================================ ÜRÜN: KENTSEL KESİT VE EDİTORYAL LEVHA
# Kesit: zemin çizgisi (DEM), şerit içindeki binalar (yükseklikleriyle), kesişen sokaklar ve su, altta 30 m
# derinliğe kadar Vs30 ön zemin sınıfı bandı, varsa yeraltı suyu çizgisi ve HAND taşkın senaryosu derinliği.
# Görseller yazısızdır (yalnız zorunlu atıf); SVG'de her öğe ayrı grup (Corel'de düzenlenir).
KESIT_ZEMIN = {"ZA": "#5d7488", "ZB": "#8aa1b1", "ZC": "#b8c6a8", "ZD": "#e3cf9a", "ZE": "#d59a6c"}


def _kesit_veri(alan, yer, dist, a=None, b=None, aci=None, uzunluk=None, serit_m=40, adim=5.0, senaryo_m=2.0):
    from shapely.geometry import LineString
    x0, y0, x1, y1, crs = _hat(yer, dist, a, b, aci, uzunluk)
    L = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    s = np.arange(0, L + adim, adim)
    xs, ys = x0 + ux * s, y0 + uy * s
    dk = _dem_katman(alan, yer, dist)
    kot = _ornekle(dk, xs, ys)
    kot = pd.Series(kot).interpolate(limit_direction="both").to_numpy()
    hat = LineString([(x0, y0), (x1, y1)])
    serit = hat.buffer(serit_m / 2, cap_style=2)
    v = {"s": s, "kot": kot, "L": L, "hat": (x0, y0, x1, y1), "crs": crs, "binalar": [], "sokak": [], "su": []}

    def izdus(geo):
        c = np.asarray(geo.exterior.coords if geo.geom_type == "Polygon" else
                       [p for g_ in geo.geoms for p in g_.exterior.coords])
        t = (c[:, 0] - x0) * ux + (c[:, 1] - y0) * uy
        return float(np.clip(t.min(), 0, L)), float(np.clip(t.max(), 0, L))

    bn, _, _ = _binalar_m(alan, yer, dist)
    if len(bn):
        bb = bn[bn.intersects(serit)]
        for geo, h in zip(bb.geometry, bb["yukseklik_m"]):
            parca = geo.intersection(serit)
            if parca.is_empty or parca.geom_type not in ("Polygon", "MultiPolygon"):
                continue
            t0, t1 = izdus(parca)
            if t1 - t0 < 1:
                continue
            m = (s >= t0) & (s <= t1)
            taban = float(np.nanmin(kot[m])) if m.any() else float(np.interp((t0 + t1) / 2, s, kot))
            v["binalar"].append({"t0": t0, "t1": t1, "taban": taban, "h": float(h),
                                 "uzaklik": float(geo.centroid.distance(hat))})
    yol = getir(alan, yer, dist, "yol")
    if len(yol):
        yy = yol.to_crs(crs)
        yy = yy[yy.intersects(hat) & yy["sinif"].isin(["arter", "cadde", "sokak"])]
        for geo, snf in zip(yy.geometry, yy["sinif"]):
            p = geo.intersection(hat)
            for q in (getattr(p, "geoms", None) or [p]):
                if q.geom_type == "Point":
                    v["sokak"].append({"t": (q.x - x0) * ux + (q.y - y0) * uy, "sinif": snf})
    sw = getir(alan, yer, dist, "su")
    if len(sw):
        ss = sw.to_crs(crs)
        ss = ss[ss.intersects(hat)]
        for geo in ss.geometry:
            p = geo.intersection(hat)
            for q in (getattr(p, "geoms", None) or [p]):
                if q.is_empty:
                    continue
                c = np.asarray(q.coords) if q.geom_type in ("LineString", "Point") else None
                if c is not None and len(c):
                    t = (c[:, 0] - x0) * ux + (c[:, 1] - y0) * uy
                    v["su"].append((float(t.min()), float(t.max())))
    try:
        vr = _vs30_raster(alan, yer, dist)
        vs = _ornekle(Katman("v", vr[0], vr[1], vr[2]), xs, ys, "nearest")
        v["zemin"] = np.array([_tbdy(q) if np.isfinite(q) else None for q in vs], dtype=object)
    except Exception:
        v["zemin"] = None
    yol_y = _vy(alan, dist, "yass", "tif")
    v["yass"] = _ornekle(Katman("y", *_raster_oku(yol_y)[:3]), xs, ys) if os.path.exists(yol_y) else None
    yol_h = _vy(alan, dist, "hand", "tif")
    if os.path.exists(yol_h) and senaryo_m:
        hd = _ornekle(Katman("h", *_raster_oku(yol_h)[:3]), xs, ys)
        v["taskin"] = np.clip(senaryo_m - hd, 0, None)
    else:
        v["taskin"] = None
    return v


def _kesit_ciz(ax, v, abart=None, renk="#141414", vurgu="#d7263d", zemin_renk=None, olcek=1.0, derinlik=30):
    from matplotlib.patches import Rectangle
    s, kot, L = v["s"], v["kot"], v["L"]
    tepe = max([b["taban"] + b["h"] for b in v["binalar"]] + [float(np.nanmax(kot))])
    dip = float(np.nanmin(kot)) - derinlik
    if abart is None:
        abart = float(np.clip(0.26 * L / max(tepe - dip, 1), 1, 12))
    pal = zemin_renk or KESIT_ZEMIN
    z = 1
    if v.get("zemin") is not None:
        sinif = v["zemin"]
        bas = 0
        for i in range(1, len(s) + 1):
            if i == len(s) or sinif[i] != sinif[bas]:
                if sinif[bas]:
                    p = ax.fill_between(s[bas:i + 1 if i < len(s) else i], (kot[bas:i + 1 if i < len(s) else i] - derinlik) * abart,
                                        kot[bas:i + 1 if i < len(s) else i] * abart, color=pal.get(sinif[bas], "#ccc"),
                                        lw=0, zorder=z)
                    p.set_gid(f"zemin_{sinif[bas]}")
                bas = i
    else:
        p = ax.fill_between(s, (kot - derinlik) * abart, kot * abart, color="#e7e1d3", lw=0, zorder=z)
        p.set_gid("zemin")
    for k in range(1, 4):                                    # derinlik çizgileri (10, 20, 30 m)
        ln, = ax.plot(s, (kot - k * derinlik / 3) * abart, color=renk, lw=0.15 * olcek, alpha=0.35, zorder=z + 0.1)
        ln.set_gid(f"derinlik_{int(k * derinlik / 3)}m")
    if v.get("yass") is not None and np.isfinite(v["yass"]).any():
        ln, = ax.plot(s, (kot - v["yass"]) * abart, color="#2c6fa8", lw=0.6 * olcek, ls=(0, (4, 2)), zorder=z + 0.3)
        ln.set_gid("yeralti_suyu")
    if v.get("taskin") is not None and (v["taskin"] > 0).any():
        d = v["taskin"]
        p = ax.fill_between(s, kot * abart, (kot + d) * abart, where=d > 0, color="#6fa8d6", alpha=0.75, lw=0, zorder=z + 0.4)
        p.set_gid("taskin_senaryosu")
    for b in sorted(v["binalar"], key=lambda q: -q["uzaklik"]):
        ton = _karis(renk, "#ffffff", min(0.65, b["uzaklik"] / 40))
        r = Rectangle((b["t0"], b["taban"] * abart), b["t1"] - b["t0"], b["h"] * abart, facecolor=ton,
                      edgecolor="none", zorder=z + 1)
        r.set_gid("bina")
        ax.add_patch(r)
    for a_, b_ in v["su"]:
        ln, = ax.plot([a_, max(b_, a_ + 3)], [np.interp(a_, s, kot) * abart] * 2, color="#2c6fa8", lw=2.2 * olcek,
                      solid_capstyle="butt", zorder=z + 2)
        ln.set_gid("su")
    for k in v["sokak"]:
        y = np.interp(k["t"], s, kot) * abart
        ln, = ax.plot([k["t"], k["t"]], [y - 1.2 * abart, y], color=vurgu if k["sinif"] == "arter" else renk,
                      lw={"arter": 0.9, "cadde": 0.6}.get(k["sinif"], 0.35) * olcek, zorder=z + 2.5)
        ln.set_gid(f"sokak_{k['sinif']}")
    ln, = ax.plot(s, kot * abart, color=renk, lw=0.9 * olcek, zorder=z + 3)
    ln.set_gid("zemin_cizgisi")
    ax.set_xlim(0, L)
    ax.set_ylim(dip * abart, (tepe + 0.15 * (tepe - dip)) * abart)
    ax.axis("off")
    return abart


def kesit(alan, yer, dist, a=None, b=None, aci=90, uzunluk=None, serit_m=40, senaryo_m=2.0, abart=None,
          renk="#141414", vurgu="#d7263d", zemin="#f4f1ea", onizleme=True):
    """Kentsel kesit: topoğrafya–bina–sokak–zemin–su ilişkisi → SVG/PDF/PNG ve kesit tablosu.

    a, b   : (enlem, boylam) uçları; verilmezse merkezden geçen 'aci' azimutlu (derece) hat
    serit_m: hattın iki yanında toplam şerit genişliği (bu şeritteki binalar çizilir)
    """
    v = _kesit_veri(alan, yer, dist, a, b, aci, uzunluk, serit_m, senaryo_m=senaryo_m)
    fig = Figure(figsize=(420 / 25.4, 170 / 25.4), facecolor=zemin)
    ax = fig.add_axes([0.04, 0.12, 0.92, 0.8])
    ab = _kesit_ciz(ax, v, abart, renk, vurgu, olcek=2.0)
    atif = f"{ATIF} | {DEM_ATIF} | Vs30 ön tahmini"
    t = fig.text(0.96, 0.04, atif, ha="right", va="bottom", fontsize=5, color=_karis(renk, zemin, 0.4))
    t.set_gid("atif")
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_kesit_{'ab' if a is not None else int(aci)}"
    _kaydet(fig, ad, zemin, onizleme, gen=900)
    pd.DataFrame({"mesafe_m": v["s"], "kot_m": np.round(v["kot"], 2),
                  "zemin_sinifi": v["zemin"] if v["zemin"] is not None else None,
                  "yass_m": np.round(v["yass"], 2) if v["yass"] is not None else None,
                  "taskin_derinligi_m": np.round(v["taskin"], 2) if v["taskin"] is not None else None}).to_csv(
        ad + ".csv", index=False, encoding="utf-8-sig")
    print(f"Kesit: {v['L']:.0f} m, {len(v['binalar'])} bina, {len(v['sokak'])} sokak kesişimi | düşey abartma ×{ab:.1f}")
    print("Kesit:", ad + ".svg | .pdf | .png | .csv")
    return ad


# ---------------------------------------------------------------- editoryal levha
def _cerceve(fig, kutu, renk, lw=0.4):
    from matplotlib.patches import Rectangle
    r = Rectangle((kutu[0], kutu[1]), kutu[2], kutu[3], transform=fig.transFigure, fill=False,
                  edgecolor=renk, linewidth=lw, zorder=10)
    fig.add_artist(r)


def _panel_kur(ax, cx, cy, W, H, zemin):
    ax.set_xlim(cx - W / 2, cx + W / 2)
    ax.set_ylim(cy - H / 2, cy + H / 2)
    ax.set_aspect("equal")
    ax.set_facecolor(zemin)
    ax.axis("off")


def levha(alan, yer, dist, aci=90, senaryo_m=2.0, uydu=True, zemin="#f4f1ea", renk="#141414",
          vurgu="#d7263d", onizleme=True):
    """Editoryal mimari pafta (A2 dikey): figür–zemin, topoğrafya, zemin sınıfı, su, ısı, bitki örtüsü/öncelik
    panelleri ve tüm genişlikte kentsel kesit. Yazısız; kesit hattı her panelde aynı vurgu rengiyle işaretlenir."""
    W_mm, H_mm, m_mm, g_mm = 420, 594, 18, 8
    fig = Figure(figsize=(W_mm / 25.4, H_mm / 25.4), facecolor=zemin)
    lat, lon = konum(yer)
    kare, crs = _kare_m(yer, dist)
    cx, cy = kare.centroid.x, kare.centroid.y
    iw = W_mm - 2 * m_mm
    hero_h, kucuk = 170, (iw - 2 * g_mm) / 3
    kes_h = H_mm - 2 * m_mm - hero_h - 2 * kucuk - 3 * g_mm

    def kutu(x, y, w, h):
        return [x / W_mm, y / H_mm, w / W_mm, h / H_mm]

    y_hero = H_mm - m_mm - hero_h
    y_r1 = y_hero - g_mm - kucuk
    y_r2 = y_r1 - g_mm - kucuk
    x0_, y0_, x1_, y1_, _ = _hat(yer, dist, aci=aci)

    def hat_ciz(ax):
        ln, = ax.plot([x0_, x1_], [y0_, y1_], color=vurgu, lw=0.7, zorder=20)
        ln.set_gid("kesit_hatti")

    atiflar = [ATIF, DEM_ATIF]
    bn, _, _ = _binalar_m(alan, yer, dist)
    su_ = getir(alan, yer, dist, "su")
    su_ = su_.to_crs(crs) if len(su_) else su_
    # 1) figür–zemin (kahraman panel)
    k = kutu(m_mm, y_hero, iw, hero_h)
    ax = fig.add_axes(k)
    _panel_kur(ax, cx, cy, 2 * dist, 2 * dist * hero_h / iw, zemin)
    if len(su_):
        _ciz(ax, su_, "alan", dict(fc=_karis("#7f9fb0", zemin, 0.35)), 1.0, "su", 1)
    _ciz(ax, bn, "alan", dict(fc=renk), 1.0, "bina", 2)
    hat_ciz(ax)
    _cerceve(fig, k, _karis(renk, zemin, 0.5))
    paneller = []
    # 2) topoğrafya + drenaj
    def p_topo(ax):
        with _ctx.redirect_stdout(_io.StringIO()):
            _topo_ciz(ax, alan, yer, dist, 1.0, "#6b6252")
        g = f"{_ck(alan, 'qgis')}/{alan}_{dist}_drenaj.geojson"
        if os.path.exists(g):
            d = gpd.read_file(g).to_crs(crs)
            _ciz(ax, d, "cizgi", dict(color="#2c6fa8", lw=0.5), 1.0, "drenaj", 3)
    paneller.append(("topografya", p_topo))

    def p_zemin(ax):
        vr = _vs30_raster(alan, yer, dist)
        kod = np.vectorize(lambda q: {"ZA": 1, "ZB": 2, "ZC": 3, "ZD": 4, "ZE": 5}.get(_tbdy(q), 0) if np.isfinite(q) else 0)(vr[0])
        from matplotlib.colors import ListedColormap
        cm = ListedColormap([zemin] + [KESIT_ZEMIN[c] for c in ("ZA", "ZB", "ZC", "ZD", "ZE")])
        im = ax.imshow(kod, extent=Katman("v", vr[0], vr[1], vr[2]).kapsam, cmap=cm, vmin=0, vmax=5,
                       interpolation="nearest", zorder=0)
        im.set_gid("zemin_sinifi")
        _ciz(ax, bn, "alan", dict(fc="none", ec=_karis(renk, zemin, 0.35), lw=0.08), 1.0, "bina_kontur", 2)
    paneller.append(("zemin", p_zemin))

    def p_su(ax):
        if not os.path.exists(_vy(alan, dist, "hand", "tif")):
            with _ctx.redirect_stdout(_io.StringIO()):
                su(alan, yer, dist, uydu=False, onizleme=False)
        a, tr, c, _ = _raster_oku(_vy(alan, dist, "hand", "tif"))
        kk = Katman("h", a, tr, c)
        cm = LinearSegmentedColormap.from_list("su", ["#1f4e79", "#6fa8d6", _karis("#6fa8d6", zemin, 0.8), zemin])
        im = ax.imshow(np.clip(a, 0, 12), extent=kk.kapsam, cmap=cm, vmin=0, vmax=12, interpolation="bilinear", zorder=0)
        im.set_gid("hand")
        if len(bn):
            bh = _ornekle(kk, bn.representative_point().x, bn.representative_point().y, "nearest")
            _ciz(ax, bn[bh > senaryo_m], "alan", dict(fc=_karis(renk, zemin, 0.55)), 1.0, "bina", 2)
            _ciz(ax, bn[bh <= senaryo_m], "alan", dict(fc=vurgu), 1.0, "bina_taskin_senaryosu", 3)
    paneller.append(("su", p_su))

    def p_raster(ad, dosya_kalibi, cmap, alt=2, ust=98):
        def ciz(ax):
            adaylar = sorted(f for f in os.listdir(f"{VERI}/{alan}") if f.startswith(f"{alan}_{dist}_{dosya_kalibi}"))
            if not adaylar:
                raise FileNotFoundError(dosya_kalibi)
            a, tr, c, _ = _raster_oku(f"{VERI}/{alan}/{adaylar[-1]}")
            im = ax.imshow(a, extent=Katman("r", a, tr, c).kapsam, cmap=cmap, vmin=np.nanpercentile(a, alt),
                           vmax=np.nanpercentile(a, ust), interpolation="bilinear", zorder=0)
            im.set_gid(ad)
            if len(su_):
                _ciz(ax, su_, "alan", dict(fc=_karis("#7f9fb0", zemin, 0.2)), 1.0, "su", 2)
        return ciz

    if uydu:
        try:
            with _ctx.redirect_stdout(_io.StringIO()):
                sicaklik(alan, yer, dist, onizleme=False)
            paneller.append(("isi", p_raster("isi", "lst_", LinearSegmentedColormap.from_list(
                "isi", ["#26303d", "#59476b", "#a24f5b", "#dd7a45", "#f2c46d", "#fbf0cf"]))))
            atiflar.append(UYDU_ATIF["landsat"])
        except Exception as ex:
            print("Isı paneli atlandı:", type(ex).__name__)
        try:
            with _ctx.redirect_stdout(_io.StringIO()):
                bitki(alan, yer, dist, onizleme=False)
            paneller.append(("bitki", p_raster("bitki", "ndvitepe_", LinearSegmentedColormap.from_list(
                "bitki", ["#efe7d4", "#d9d4a7", "#a8bf7f", "#6d9a58", "#2f6b3a", "#173d25"]))))
            atiflar.append(UYDU_ATIF["s2"])
        except Exception as ex:
            print("Bitki paneli atlandı:", type(ex).__name__)

    def p_gunes(ax):
        with _ctx.redirect_stdout(_io.StringIO()):
            k_, _ = golge(alan, yer, dist, res=max(4, int(round(dist / 250))), onizleme=False)
        cm = LinearSegmentedColormap.from_list("gunes", [_karis(renk, zemin, 0.15), "#5a4a6e", "#c98a3c", "#f3d27a", zemin])
        im = ax.imshow(k_.dizi, extent=k_.kapsam, cmap=cm, vmin=float(np.nanpercentile(k_.dizi, 2)),
                       vmax=float(np.nanpercentile(k_.dizi, 99)), interpolation="bilinear", zorder=0)
        im.set_gid("gunes")

    def p_golge(ax):
        if not len(bn):
            raise ValueError("bina yok")
        yk_, az_, _ = gunes_konumu(lat, lon, [_yerel_saat_utc(pd.Timestamp(year=pd.Timestamp.now().year, month=12,
                                                                           day=21), "10:00", 3)])
        g_ = gpd.GeoDataFrame(geometry=_golge_poligonlari(bn.explode(index_parts=False).reset_index(drop=True)
                                                          .pipe(lambda x: x[x.geom_type == "Polygon"]),
                                                          float(yk_[0]), float(az_[0])), crs=crs)
        _ciz(ax, g_, "alan", dict(fc=_karis(renk, zemin, 0.62)), 1.0, "golge_21aralik_1000", 1)
        _ciz(ax, bn, "alan", dict(fc=renk), 1.0, "bina", 2)

    def p_morf(ax):
        with _ctx.redirect_stdout(_io.StringIO()):
            _, _, hx = morfoloji(alan, yer, dist, profil=False)
        cm = LinearSegmentedColormap.from_list("em", [zemin, _karis(renk, zemin, 0.7), _karis(renk, zemin, 0.35), renk])
        hx.plot(ax=ax, column="yogunluk_emsal", cmap=cm, edgecolor=zemin, linewidth=0.3, zorder=1).collections[-1].set_gid("emsal")
    paneller += [("gunes", p_gunes), ("golge", p_golge), ("emsal", p_morf)]
    for i, (ad, fonk) in enumerate(paneller[:6]):
        satir, sutun = divmod(i, 3)
        k = kutu(m_mm + sutun * (kucuk + g_mm), y_r1 if satir == 0 else y_r2, kucuk, kucuk)
        ax = fig.add_axes(k)
        ax.set_gid(f"panel_{ad}")
        _panel_kur(ax, cx, cy, 2 * dist, 2 * dist, zemin)
        try:
            fonk(ax)
        except Exception as ex:
            print(f"Panel '{ad}' çizilemedi:", type(ex).__name__)
        hat_ciz(ax)
        _cerceve(fig, k, _karis(renk, zemin, 0.5))
    # kesit
    k = kutu(m_mm, m_mm + 6, iw, kes_h - 6)
    ax = fig.add_axes(k)
    ax.set_gid("panel_kesit")
    v = _kesit_veri(alan, yer, dist, aci=aci, senaryo_m=senaryo_m)
    ab = _kesit_ciz(ax, v, None, renk, vurgu, olcek=1.2)
    t = fig.text(1 - m_mm / W_mm, 6 / H_mm, " | ".join(dict.fromkeys(atiflar)), ha="right", va="bottom",
                 fontsize=4.2, color=_karis(renk, zemin, 0.45))
    t.set_gid("atif")
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_levha_A2"
    _kaydet(fig, ad, zemin, onizleme, gen=520)
    print(f"Levha (A2): {len(paneller[:6])} panel + kesit (abartma ×{ab:.1f}) → {ad}.svg | .pdf | .png")
    return ad


# ---------------------------------------------------------------- poster için raster temalar
def _raster_tema_ciz(ax, alan, yer, dist, tema, renk, olcek):
    """isi | bitki | su | gunes temalarının raster zeminini çizer → ek atıf."""
    zemin = "#f2efe8"
    if tema == "gunes":                                  # 21 Mart güneşlenme süresi (gölge analizi)
        with _ctx.redirect_stdout(_io.StringIO()):
            k_, _ = golge(alan, yer, dist, res=max(4, int(round(dist / 250))), onizleme=False)
        r = renk or "#f2b33d"
        cm = LinearSegmentedColormap.from_list("gunes", ["#1c1830", "#3d2c5c", _karis("#3d2c5c", r, 0.55), r,
                                                         _karis(r, "#fff8e1", 0.7)])
        im = ax.imshow(k_.dizi, extent=k_.kapsam, cmap=cm, vmin=float(np.nanpercentile(k_.dizi, 2)),
                       vmax=float(np.nanpercentile(k_.dizi, 99)), interpolation="bilinear", zorder=0)
        im.set_gid("gunes")
        return DEM_ATIF + " — güneşlenme (NOAA)"
    if tema == "su":
        if not os.path.exists(_vy(alan, dist, "hand", "tif")):
            with _ctx.redirect_stdout(_io.StringIO()):
                su(alan, yer, dist, uydu=False, onizleme=False)
        a, tr, c, _ = _raster_oku(_vy(alan, dist, "hand", "tif"))
        r = renk or "#1f4e79"
        cm = LinearSegmentedColormap.from_list("su", [r, _karis(r, "#ffffff", 0.45), _karis(r, zemin, 0.85), zemin])
        im = ax.imshow(np.clip(a, 0, 15), extent=Katman("h", a, tr, c).kapsam, cmap=cm, vmin=0, vmax=15,
                       interpolation="bilinear", zorder=0)
        im.set_gid("hand")
        return DEM_ATIF + " — HAND"
    kalip = {"isi": "lst_", "bitki": "ndvitepe_"}[tema]
    adaylar = sorted(f for f in os.listdir(f"{VERI}/{alan}") if f.startswith(f"{alan}_{dist}_{kalip}"))
    if not adaylar:
        with _ctx.redirect_stdout(_io.StringIO()):
            (sicaklik if tema == "isi" else bitki)(alan, yer, dist, onizleme=False)
        adaylar = sorted(f for f in os.listdir(f"{VERI}/{alan}") if f.startswith(f"{alan}_{dist}_{kalip}"))
    a, tr, c, _ = _raster_oku(f"{VERI}/{alan}/{adaylar[-1]}")
    if tema == "isi":
        r = renk or "#dd7a45"
        cm = LinearSegmentedColormap.from_list("isi", ["#1f2430", _karis("#1f2430", r, 0.45), r, _karis(r, "#fff6dc", 0.6)])
    else:
        r = renk or "#2f6b3a"
        cm = LinearSegmentedColormap.from_list("bitki", ["#efe7d4", _karis(r, "#efe7d4", 0.6), r, _karis(r, "#000", 0.45)])
    im = ax.imshow(a, extent=Katman("r", a, tr, c).kapsam, cmap=cm, vmin=np.nanpercentile(a, 2),
                   vmax=np.nanpercentile(a, 98), interpolation="bilinear", zorder=0)
    im.set_gid(tema)
    return UYDU_ATIF["landsat" if tema == "isi" else "s2"]


# ---------------------------------------------------------------- rapor: tam kapsam bölümleri
# ================================================================ 0.24.0
# ---------------------------------------------------------------- TBDY 2018 tasarım spektrumu
# TBDY 2018 2.3.2 (Denk. 2.1 SDS = SS·FS, SD1 = S1·F1), 2.3.3 (Tablo 2.1–2.2; ara değerlerde doğrusal enterpolasyon),
# 2.3.4 (Denk. 2.2 yatay, 2.3 köşe periyotları, TL = 6 s, Denk. 2.4 yerdeğiştirme), 2.3.5 (Denk. 2.5–2.6 düşey),
# Tablo 3.2 (DTS, DD-2 SDS ile). Tablo uçlarında değer sabit tutulur (SS ≤ 0,25 ve SS ≥ 1,50 sütunları).
TBDY_SS = (0.25, 0.50, 0.75, 1.00, 1.25, 1.50)
TBDY_S1 = (0.10, 0.20, 0.30, 0.40, 0.50, 0.60)
TBDY_FS = {"ZA": (0.8,) * 6, "ZB": (0.9,) * 6, "ZC": (1.3, 1.3, 1.2, 1.2, 1.2, 1.2),
           "ZD": (1.6, 1.4, 1.2, 1.1, 1.0, 1.0), "ZE": (2.4, 1.7, 1.3, 1.1, 0.9, 0.8)}
TBDY_F1 = {"ZA": (0.8,) * 6, "ZB": (0.8,) * 6, "ZC": (1.5, 1.5, 1.5, 1.5, 1.5, 1.4),
           "ZD": (2.4, 2.2, 2.0, 1.9, 1.8, 1.7), "ZE": (4.2, 3.3, 2.8, 2.4, 2.2, 2.0)}
SPEKTRUM_KAYNAK = "TBDY 2018 Madde 2.3.2–2.3.5 (Denk. 2.1–2.6, Tablo 2.1–2.2) ve Tablo 3.2"


def zemin_katsayilari(Ss, S1, zemin):
    """TBDY 2018 Tablo 2.1 / 2.2 yerel zemin etki katsayıları (doğrusal enterpolasyon) → (FS, F1)."""
    z = str(zemin).upper().strip()
    if z == "ZF":
        raise ValueError("ZF: tablo katsayısı yok; sahaya özel zemin davranış analizi gerekir (TBDY 2.3.3.2, 16.5).")
    if z not in TBDY_FS:
        raise ValueError(f"Yerel zemin sınıfı ZA–ZE olmalı (verilen: {zemin}).")
    fs = float(np.interp(Ss, TBDY_SS, TBDY_FS[z]))
    f1 = float(np.interp(S1, TBDY_S1, TBDY_F1[z])) if S1 is not None else float("nan")
    return fs, f1


def deprem_tasarim_sinifi(SDS_dd2, bks=2):
    """TBDY 2018 Tablo 3.2: DD-2 SDS ve bina kullanım sınıfı → DTS."""
    for sinir, a, b in ((0.33, "4a", "4"), (0.50, "3a", "3"), (0.75, "2a", "2"), (float("inf"), "1a", "1")):
        if SDS_dd2 < sinir:
            return a if int(bks) == 1 else b


def spektrum_ordinat(T, SDS, SD1, TL=6.0):
    """Yatay Sae(T) [g], düşey SaeD(T) [g] (T ≤ TLD) ve yatay yerdeğiştirme Sde(T) [m] (TBDY Denk. 2.2, 2.4, 2.5)."""
    T = np.asarray(T, dtype=float)
    TA, TB = 0.2 * SD1 / SDS, SD1 / SDS
    Tg = np.maximum(T, 1e-9)
    Sae = np.select([T <= TA, T <= TB, T <= TL], [(0.4 + 0.6 * T / TA) * SDS, np.full_like(T, SDS), SD1 / Tg],
                    SD1 * TL / Tg ** 2)
    TAD, TBD, TLD = TA / 3, TB / 3, TL / 2
    SaeD = np.select([T <= TAD, T <= TBD, T <= TLD],
                     [(0.32 + 0.48 * T / TAD) * SDS, np.full_like(T, 0.8 * SDS), 0.8 * SDS * TBD / Tg], np.nan)
    Sde = T ** 2 / (4 * math.pi ** 2) * 9.81 * Sae
    return Sae, SaeD, Sde


def tasarim_spektrumu(Ss, S1, zemin, bks=2, duzey="DD-2", TL=6.0, Tmaks=6.0, alan=None, grafik=True, onizleme=True):
    """TBDY 2018 yatay ve düşey elastik tasarım spektrumu.

    Ss, S1: AFAD TDTH harita spektral ivme katsayıları (seçilen deprem yer hareketi düzeyi için)
    zemin: yerel zemin sınıfı ZA–ZE (ZF → sahaya özel analiz) · bks: bina kullanım sınıfı (DTS yalnız DD-2'de)
    → (parametreler: Series, spektrum: DataFrame T_s / Sae_g / SaeD_g / Sde_m); alan verilirse CSV + grafik yazılır.
    """
    fs, f1 = zemin_katsayilari(Ss, S1, zemin)
    SDS, SD1 = Ss * fs, S1 * f1
    TA, TB = 0.2 * SD1 / SDS, SD1 / SDS
    p = pd.Series({"duzey": duzey, "zemin": str(zemin).upper(), "Ss": Ss, "S1": S1, "Fs": fs, "F1": f1,
                   "SDS": SDS, "SD1": SD1, "TA": TA, "TB": TB, "TL": TL, "TAD": TA / 3, "TBD": TB / 3, "TLD": TL / 2,
                   "PGA_tahmini_g": 0.4 * SDS,
                   "DTS": deprem_tasarim_sinifi(SDS, bks) if str(duzey).upper() == "DD-2" else None})
    T = np.unique(np.concatenate([np.linspace(0, Tmaks, 601), [TA, TB, TA / 3, TB / 3, min(TL, Tmaks), TL / 2]]))
    Sae, SaeD, Sde = spektrum_ordinat(T, SDS, SD1, TL)
    sp = pd.DataFrame({"T_s": T, "Sae_g": Sae.round(4), "SaeD_g": SaeD.round(4), "Sde_m": Sde.round(4)})
    print(f"TBDY 2018 tasarım spektrumu ({duzey}, {p['zemin']}): Fs = {fs:.3f}, F1 = {f1:.3f} → SDS = {SDS:.3f}, "
          f"SD1 = {SD1:.3f} | TA = {TA:.3f} s, TB = {TB:.3f} s, TL = {TL:g} s | düşey: TAD = {TA / 3:.3f}, "
          f"TBD = {TB / 3:.3f}, TLD = {TL / 2:g} s" + (f" | DTS = {p['DTS']} (BKS={bks})" if p["DTS"] else ""))
    print("  Kaynak:", SPEKTRUM_KAYNAK, "· 0,4·SDS sıvılaşmada amax olarak kullanılır (TBDY 16B).")
    if alan:
        d = _ck(alan, "tablo")
        ad = f"{alan}_spektrum_{str(duzey).replace('-', '').lower()}_{p['zemin']}"
        sp.to_csv(f"{d}/{ad}.csv", index=False, encoding="utf-8-sig")
        p.to_frame("deger").to_csv(f"{d}/{ad}_parametre.csv", encoding="utf-8-sig")
        if grafik:
            fig = Figure(figsize=(6.4, 3.6), facecolor="white")
            ax = fig.add_axes([0.1, 0.15, 0.86, 0.78])
            ax.plot(T, Sae, color="#141414", lw=1.4, label="Yatay Sae(T)")
            ax.plot(T, SaeD, color="#d7263d", lw=1.1, ls="--", label="Düşey SaeD(T)")
            for t_, ad_ in ((TA, "TA"), (TB, "TB")):
                ax.axvline(t_, color="#999", lw=0.5, ls=":")
                ax.text(t_, SDS * 1.04, ad_, fontsize=7, ha="center", color="#555")
            ax.set_xlim(0, Tmaks)
            ax.set_ylim(0, SDS * 1.15)
            ax.set_xlabel("T (s)", fontsize=8)
            ax.set_ylabel("Spektral ivme (g)", fontsize=8)
            ax.tick_params(labelsize=7)
            ax.legend(fontsize=7, frameon=False)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            hedef = f"{d}/{ad}.png"
            fig.savefig(hedef, dpi=180)
            if onizleme:
                _onizle(hedef, 560)
    return p, sp


# ---------------------------------------------------------------- aktif faylar (GEM Global Active Faults)
# Styron ve Pagani (2020), Earthquake Spectra 36(1_suppl):160–180; veri CC BY-SA. Özellikler "(tercih,min,maks)"
# biçiminde metin demetidir. Mw: Wells ve Coppersmith (1994) BSSA 84(4), Tablo 2A, yüzey kırığı uzunluğu (SRL, km):
# doğrultu atımlı 5,16 + 1,12·log SRL; ters 5,00 + 1,22·log SRL; normal 4,86 + 1,32·log SRL; tümü 5,08 + 1,16·log SRL.
GEM_FAY_URL = ("https://raw.githubusercontent.com/GEMScienceTools/gem-global-active-faults/master/geojson/"
               "gem_active_faults_harmonized.geojson")
FAY_ATIF = "Aktif faylar: GEM Global Active Faults Database (Styron ve Pagani 2020), CC BY-SA"
FAY_NOT = ("GEM fay izleri farklı ölçekli bölgesel derlemelerden gelir; konum belirsizliği yüzlerce metreden birkaç "
           "kilometreye çıkabilir. Mw, izin tamamının tek seferde kırıldığı varsayımıyla Wells ve Coppersmith (1994) "
           "bağıntısından hesaplanan senaryo büyüklüğüdür; çok segmentli kırılma daha büyük olabilir. Tasarım yükü için "
           "AFAD TDTH esastır; fay yakınlığı yalnız 'fay zonu etüdü gerekir' göstergesidir.")
WC94 = {"SS": (5.16, 1.12), "R": (5.00, 1.22), "N": (4.86, 1.32), "ALL": (5.08, 1.16)}


def _demet(s):
    """GEM '(tercih,min,maks)' metnini ilk sayıya çevirir."""
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return np.nan
    parcalar = [p.strip() for p in str(s).strip("()").split(",")]
    for p in parcalar:
        try:
            return float(p)
        except ValueError:
            continue
    return np.nan


def _wc_tur(tur):
    t = str(tur or "").lower().split("-")[0].split("_")[0]
    if t in ("dextral", "sinistral", "strike", "strike slip"):
        return "SS"
    if t in ("reverse", "thrust", "blind"):
        return "R"
    if t in ("normal",):
        return "N"
    return "ALL"


def mw_wells_coppersmith(srl_km, tur="ALL"):
    """Wells ve Coppersmith (1994) moment büyüklüğü — yüzey kırığı uzunluğundan (km)."""
    a, b = WC94.get(tur, WC94["ALL"])
    return a + b * np.log10(np.maximum(np.asarray(srl_km, dtype=float), 1e-3))


def _gem_faylar():
    yol = f"{KURESEL}/gem_aktif_faylar.geojson"
    if not os.path.exists(yol):
        import requests
        os.makedirs(KURESEL, exist_ok=True)
        r = requests.get(GEM_FAY_URL, timeout=180)
        r.raise_for_status()
        with open(yol, "wb") as f:
            f.write(r.content)
    return gpd.read_file(yol)


def faylar(alan, yer, dist, yaricap_km=150, onizleme=True):
    """Çalışma alanı çevresindeki aktif faylar (GEM) → GeoDataFrame (metrik CRS).

    Sütunlar: ad, kayma_turu, kayma_hizi_mm_yil, egim, uzunluk_km, Mw_wc94, uzaklik_km (çalışma merkezine en kısa)
    Çıktılar: qgis/<alan>_faylar.geojson, tablo/<alan>_faylar.csv
    """
    lat, lon = konum(yer)
    crs = _metrik_crs(lat, lon)
    g = _gem_faylar()
    merkez = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        kaba = merkez.buffer(1.2 * yaricap_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))).iloc[0]
    g = g[g.intersects(kaba)].copy()
    if not len(g):
        print(f"{yaricap_km} km içinde GEM kataloğunda aktif fay yok.")
        return gpd.GeoDataFrame(geometry=[], crs=crs)
    g = g.to_crs(crs)
    m = merkez.to_crs(crs).iloc[0]
    g["uzaklik_km"] = (g.distance(m) / 1000).round(2)
    g = g[g["uzaklik_km"] <= yaricap_km].copy()
    g["uzunluk_km"] = (g.length / 1000).round(1)
    g["kayma_turu"] = g.get("slip_type")
    g["kayma_hizi_mm_yil"] = g.get("net_slip_rate").map(_demet) if "net_slip_rate" in g else np.nan
    g["egim"] = g.get("average_dip").map(_demet) if "average_dip" in g else np.nan
    g["wc_tur"] = g["kayma_turu"].map(_wc_tur)
    g["Mw_wc94"] = [round(float(mw_wells_coppersmith(L, t)), 1) for L, t in zip(g["uzunluk_km"], g["wc_tur"])]
    g["ad"] = g.get("name").fillna("") if "name" in g else ""
    g["katalog"] = g.get("catalog_name")
    sut = ["ad", "katalog", "kayma_turu", "kayma_hizi_mm_yil", "egim", "uzunluk_km", "Mw_wc94", "uzaklik_km"]
    g = g[sut + ["geometry"]].sort_values("uzaklik_km").reset_index(drop=True)
    g.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_faylar.geojson", driver="GeoJSON")
    g.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_faylar.csv", index=False, encoding="utf-8-sig")
    print(f"Aktif faylar (GEM, {yaricap_km} km): {len(g)} iz; en yakın {g['uzaklik_km'].iloc[0]:.1f} km "
          f"({g['kayma_turu'].iloc[0]}, {g['uzunluk_km'].iloc[0]:.0f} km, Mw≈{g['Mw_wc94'].iloc[0]:.1f}).")
    print(g.drop(columns="geometry").head(8).to_string(index=False))
    print("⚠", FAY_NOT)
    if onizleme:
        try:
            from IPython.display import display
            display(fay_harita(g, yer))
        except Exception:
            pass
    return g


FAY_RENK = {"SS": "#1f4e79", "R": "#d7263d", "N": "#2e8b57", "ALL": "#555555"}


def fay_harita(fay, yer):
    """Aktif fay izleri (renk: kayma türü) ve çalışma merkezi."""
    lat, lon = konum(yer)
    m = folium.Map(location=[lat, lon], zoom_start=8, tiles=None)
    folium.TileLayer("CartoDB positron", attr="© OpenStreetMap katkıcıları © CARTO · " + FAY_ATIF).add_to(m)
    for r in fay.to_crs(4326).itertuples():
        folium.GeoJson(r.geometry.__geo_interface__, style_function=lambda _, c=FAY_RENK[_wc_tur(r.kayma_turu)]: {
            "color": c, "weight": 2.5}, tooltip=f"{r.kayma_turu} · {r.uzunluk_km} km · Mw≈{r.Mw_wc94} · "
                                                f"{r.uzaklik_km} km").add_to(m)
    folium.CircleMarker([lat, lon], radius=5, color="#141414", fill=True).add_to(m)
    return m


# ---------------------------------------------------------------- 3B: güneş konumu, gölge ve güneşlenme
GUNES_NOT = ("Doğrudan güneş; ağaç, bulut ve yansıma yok. Binalar OSM yükseklik/kat bilgisiyle (yoksa taban alanından "
             "tahminle) prizma olarak girer; arazi 30 m yüzey modelinin morfolojik açılımıyla (bina tümsekleri "
             "süzülmüş) yaklaşık zemin modelidir. Kare kenarından dışarıdaki engeller hesaba girmez. BRE 209 (2022): "
             "bir bahçe ya da açık alanın en az yarısı 21 Mart'ta 2 saat ya da daha fazla güneş almalı.")


def gunes_konumu(lat, lon, zaman):
    """NOAA güneş konumu algoritması (Meeus 1998) → (yükseklik açısı °, azimut ° kuzeyden saat yönünde, deklinasyon °).

    zaman: UTC zaman damgaları (DatetimeIndex ya da liste). Atmosferik kırılma düzeltmesi yapılmaz (5° üstünde < 0,2°).
    """
    t = pd.DatetimeIndex(zaman)
    t = t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")
    jd = t.to_julian_date().to_numpy()
    jc = (jd - 2451545.0) / 36525.0
    L0 = np.mod(280.46646 + jc * (36000.76983 + jc * 0.0003032), 360.0)
    M = np.radians(357.52911 + jc * (35999.05029 - 0.0001537 * jc))
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    C = (np.sin(M) * (1.914602 - jc * (0.004817 + 0.000014 * jc)) + np.sin(2 * M) * (0.019993 - 0.000101 * jc)
         + np.sin(3 * M) * 0.000289)
    om = np.radians(125.04 - 1934.136 * jc)
    lam = np.radians(L0 + C - 0.00569 - 0.00478 * np.sin(om))
    eps0 = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    eps = np.radians(eps0 + 0.00256 * np.cos(om))
    dek = np.arcsin(np.sin(eps) * np.sin(lam))
    y = np.tan(eps / 2) ** 2
    L0r = np.radians(L0)
    zd = 4 * np.degrees(y * np.sin(2 * L0r) - 2 * e * np.sin(M) + 4 * e * y * np.sin(M) * np.cos(2 * L0r)
                        - 0.5 * y * y * np.sin(4 * L0r) - 1.25 * e * e * np.sin(2 * M))      # zaman denklemi (dk)
    dak = t.hour.to_numpy() * 60 + t.minute.to_numpy() + t.second.to_numpy() / 60
    ha = np.radians(np.mod(dak + zd + 4 * lon, 1440) / 4 - 180)                              # saat açısı
    fi = math.radians(lat)
    cz = np.clip(math.sin(fi) * np.sin(dek) + math.cos(fi) * np.cos(dek) * np.cos(ha), -1, 1)
    yuk = 90 - np.degrees(np.arccos(cz))
    az = np.mod(np.degrees(np.arctan2(np.sin(ha), np.cos(ha) * math.sin(fi) - np.tan(dek) * math.cos(fi))) + 180, 360)
    return yuk, az, np.degrees(dek)


def _golge_maske(z, res, yuk, az, en_uzun_m=600.0):
    """Yüzey ızgarasında (m) güneş yönüne ışın yürütme → True: gölgede (Ratti ve Richens 2004 kaydırmalı yöntem)."""
    H, W = z.shape
    tg = math.tan(math.radians(yuk))
    gol = np.zeros((H, W), dtype=bool)
    if tg <= 0:
        gol[:] = True
        return gol
    L = min((np.nanmax(z) - np.nanmin(z)) / tg, en_uzun_m)
    sx, sy = math.sin(math.radians(az)), math.cos(math.radians(az))
    onceki = None
    for k in range(1, int(L / res) + 2):
        dc, dr = int(round(k * sx)), int(round(-k * sy))
        if (dc, dr) == onceki or (dc, dr) == (0, 0):
            continue
        onceki = (dc, dr)
        if abs(dc) >= W or abs(dr) >= H:
            break
        d = res * math.hypot(dc, dr)
        r0, r1, c0, c1 = max(0, -dr), min(H, H - dr), max(0, -dc), min(W, W - dc)
        g = gol[r0:r1, c0:c1]
        g |= z[r0 + dr:r1 + dr, c0 + dc:c1 + dc] > z[r0:r1, c0:c1] + d * tg
    return gol


def _zemin_kotu(alan, yer, dist):
    """30 m yüzey modelinden yaklaşık zemin: 3×3 (90 m) gri açılım bina/ağaç tümseklerini süzer (Zhang ve diğ. 2003)."""
    from scipy.ndimage import grey_opening
    dk = _dem_katman(alan, yer, dist)
    z = np.where(np.isfinite(dk.dizi), dk.dizi, np.nanmean(dk.dizi))
    return Katman("zemin_kotu", grey_opening(z, size=(3, 3)).astype("float32"), dk.transform, dk.crs, "m",
                  DEM_ATIF + " (açılım süzgeci)")


def _yuzey(alan, yer, dist, res, kat_m=3.0, arazi=True):
    """İnce ızgarada yüzey: zemin kotu (+ bina yüksekliği) → (yüzey, bina_yuksekligi, tr, crs, binalar)."""
    tr, shape, crs, _ = _izgara(yer, dist, res)
    b, _, _ = _binalar_m(alan, yer, dist, kat_m)
    hb = _rasterle(b, "yukseklik_m", tr, shape, 0.0, "float32") if len(b) else np.zeros(shape, "float32")
    if arazi:
        try:
            zk = _zemin_kotu(alan, yer, dist)
            xs = tr.c + (np.arange(shape[1]) + 0.5) * res
            ys = tr.f - (np.arange(shape[0]) + 0.5) * res
            X, Y = np.meshgrid(xs, ys)
            z0 = _ornekle(zk, X.ravel(), Y.ravel(), "bilinear").reshape(shape).astype("float32")
        except Exception as ex:
            print(f"Arazi kotu alınamadı ({type(ex).__name__}); düz zemin kabul edildi.")
            z0 = np.zeros(shape, "float32")
    else:
        z0 = np.zeros(shape, "float32")
    return z0 + hb, hb, tr, crs, b


def golge(alan, yer, dist, tarih=None, res=4, adim_dk=10, kat_m=3.0, arazi=True, esik_saat=2.0,
          en_dusuk_aci=0.0, onizleme=True):
    """Güneşlenme süresi (saat) — bina ve arazi gölgesiyle, tek gün için.

    tarih: 'YYYY-AA-GG' (varsayılan bu yılın 21 Mart'ı — BRE 209 ölçüt günü); 21 Aralık kış gündönümü için verilebilir.
    → (Katman güneşlenme saati [zemin + çatı], açık alan tablosu); raster/ klasörüne tif + png yazılır.
    Açık alan tablosu (OSM yeşil alanlar): alanın ≥ esik_saat güneş alan payı ve BRE 209 sonucu (pay ≥ %50).
    """
    tarih = pd.Timestamp(tarih) if tarih else pd.Timestamp(year=pd.Timestamp.now().year, month=3, day=21)
    lat, lon = konum(yer)
    z, hb, tr, crs, _ = _yuzey(alan, yer, dist, res, kat_m, arazi)
    zaman = pd.date_range(tarih - pd.Timedelta(hours=12), tarih + pd.Timedelta(hours=36), freq=f"{adim_dk}min")
    yk, az, _ = gunes_konumu(lat, lon, zaman)
    # yerel güneş gününü seç: güneş öğlesine en yakın gündüz dilimi
    yerel_ogle = tarih + pd.Timedelta(hours=12 - lon / 15)
    gun = (yk > en_dusuk_aci) & (np.abs((zaman - yerel_ogle) / pd.Timedelta(hours=1)) < 12)
    yol = _vy(alan, dist, f"gunes_{tarih:%Y%m%d}_{res}_{adim_dk}", "tif")
    if os.path.exists(yol):
        saat = _raster_oku(yol)[0]
    else:
        saat = np.zeros(z.shape, "float32")
        for y_, a_ in zip(yk[gun], az[gun]):
            saat += ~_golge_maske(z, res, y_, a_)
        saat *= adim_dk / 60.0
        _raster_yaz(yol, saat.astype("float32"), tr, crs, tarih=f"{tarih:%Y-%m-%d}", adim_dk=adim_dk, res=res)
    k = Katman("gunes_saat", saat, tr, crs, "saat", "NOAA güneş konumu; OSM binaları; Copernicus DEM")
    acik = hb <= 0
    k.acik = acik
    gun_uzun = gun.sum() * adim_dk / 60
    print(f"Güneşlenme ({tarih:%d.%m.%Y}, {res} m, {adim_dk} dk adım): açık alanda gün boyu {gun_uzun:.1f} saat "
          f"güneş üstte; zemin medyanı {np.median(saat[acik]):.1f} saat, açık zeminin "
          f"%{100 * np.mean(saat[acik] >= esik_saat):.0f}'i ≥ {esik_saat:g} saat; çatı medyanı "
          f"{np.median(saat[~acik]) if (~acik).any() else float('nan'):.1f} saat.")
    # açık alanlar (BRE 209)
    tablo = pd.DataFrame()
    ye = getir(alan, yer, dist, "yesil")
    if len(ye):
        ye = ye[ye.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs).reset_index(drop=True)
        ye = ye[ye.area >= 4 * res * res].reset_index(drop=True)
        if len(ye):
            ye["_no"] = np.arange(1, len(ye) + 1)
            etiket = _rasterle(ye, "_no", tr, z.shape, 0, "int32")
            satir = []
            for no in ye["_no"]:
                m = (etiket == no) & acik
                if m.sum() < 4:
                    continue
                pay = float(np.mean(saat[m] >= esik_saat))
                satir.append({"no": int(no), "ad": ye.loc[no - 1].get("name", None) if "name" in ye else None,
                              "alan_m2": round(float(ye.loc[no - 1].geometry.area)), "ort_saat": round(float(saat[m].mean()), 2),
                              f"pay_{esik_saat:g}saat_%": round(100 * pay, 1), "BRE209": "uygun" if pay >= 0.5 else "yetersiz"})
            tablo = pd.DataFrame(satir)
            if len(tablo):
                tablo.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_gunes_acik_alan.csv", index=False, encoding="utf-8-sig")
                print(f"Açık alanlar (OSM yeşil, {len(tablo)}): BRE 209 uygun {int((tablo['BRE209'] == 'uygun').sum())}, "
                      f"yetersiz {int((tablo['BRE209'] == 'yetersiz').sum())}.")
    print("⚠", GUNES_NOT)
    _hizli_harita(k, "magma", f"{alan}_{dist}_gunes_{tarih:%m%d}", 0, max(1.0, float(np.nanmax(saat))), alan=alan,
                  onizleme=onizleme)
    return k, tablo


# ---------------------------------------------------------------- 3B: kentsel pürüzlülük ve havalandırma
# Grimmond ve Oke (1999) JAM 38:1262–1292 (λp, λf); Macdonald, Griffiths ve Hall (1998) Atmos. Environ. 32(11):
# 1857–1864: zd/H = 1 + α^(−λp)(λp − 1), z0/H = (1 − zd/H)·exp[−(0,5·β·CD/κ²·(1 − zd/H)·λf)^(−0,5)],
# α = 4,43 (şaşırtmalı dizilim), β = 1,0, CD = 1,2, κ = 0,4. Sınıflar: Davenport ve diğ. (2000) pürüzlülük sınıfları.
DAVENPORT = [(0.0002, "1 engelsiz düz yüzey"), (0.005, "2 pürüzsüz"), (0.03, "3 açık"), (0.10, "4 kısmen açık"),
             (0.25, "5 pürüzlü"), (0.5, "6 çok pürüzlü"), (1.0, "7 sıkışık (skimming)"), (2.0, "8 kaotik")]
PURUZ_NOT = ("Bina yükseklikleri OSM yükseklik/kat bilgisinden (yoksa taban alanından tahmin); ağaçlar yok. Macdonald "
             "(1998) düzenli dizilim deneylerinden türetilmiştir, karmaşık kent dokusunda büyüklük mertebesi verir. "
             "Düşük z0 şeritleri (sınıf ≤ 5) havalandırma koridoru adayıdır; hakim rüzgâr MGM ölçümüyle doğrulanmalıdır.")


def _davenport(z0):
    if not np.isfinite(z0):
        return None
    sinif = [s for s, _ in DAVENPORT]
    i = int(np.argmin(np.abs(np.log(np.array(sinif)) - math.log(max(z0, 1e-5)))))
    return DAVENPORT[i][1]


def macdonald(lp, lf, H, alfa=4.43, beta=1.0, CD=1.2, kappa=0.4):
    """Macdonald ve diğ. (1998) → (zd, z0) metre."""
    lp, lf, H = (np.asarray(v, dtype=float) for v in (lp, lf, H))
    zdH = 1 + alfa ** (-lp) * (lp - 1)
    ic = 0.5 * beta * CD / kappa ** 2 * (1 - zdH) * lf
    z0H = np.where(ic > 0, (1 - zdH) * np.exp(-np.power(np.maximum(ic, 1e-12), -0.5)), 0.0)
    return zdH * H, z0H * H


def puruzluluk(alan, yer, dist, boyut=250, ruzgar=None, yon_sayisi=8, kat_m=3.0, onizleme=True):
    """Kentsel pürüzlülük: λp, λf, ortalama yükseklik, zd, z0 ve Davenport sınıfı (altıgen başına).

    ruzgar: hakim rüzgârın geldiği yön (°, kuzeyden saat yönü); verilmezse yon_sayisi yönün ortalaması alınır.
    → altıgen GeoDataFrame (qgis/ GeoJSON + tablo/ CSV)
    """
    b, kare, crs = _binalar_m(alan, yer, dist, kat_m)
    hx = _hex_izgara(kare, boyut, crs)
    hx["alan_m2"] = hx.area
    if not len(b):
        print("Bina yok: pürüzlülük hesaplanamaz.")
        return hx
    b = b.explode(index_parts=False).reset_index(drop=True)
    b = b[b.geom_type == "Polygon"].reset_index(drop=True)
    yonler = [float(ruzgar)] if ruzgar is not None else [i * 360.0 / yon_sayisi for i in range(yon_sayisi)]
    gen = np.zeros(len(b))
    for th in yonler:
        r = math.radians(th)
        px, py = math.cos(r), -math.sin(r)                    # rüzgâra dik eksen
        gen += [np.ptp(np.asarray(p.exterior.coords)[:, 0] * px + np.asarray(p.exterior.coords)[:, 1] * py)
                for p in b.geometry]
    b["cephe_m2"] = gen / len(yonler) * b["yukseklik_m"]
    b["taban_m2"] = b.area
    nok = b.copy()
    nok["geometry"] = b.representative_point()
    j = gpd.sjoin(nok[["cephe_m2", "taban_m2", "yukseklik_m", "geometry"]], hx[["hex_no", "geometry"]], predicate="within")
    j["hA"] = j["yukseklik_m"] * j["taban_m2"]
    s = j.groupby("hex_no").agg(cephe=("cephe_m2", "sum"), taban=("taban_m2", "sum"), hA=("hA", "sum"))
    hx = hx.merge(s, left_on="hex_no", right_index=True, how="left")
    hx["lambda_p"] = (hx["taban"] / hx["alan_m2"]).fillna(0).clip(0, 0.95)
    hx["lambda_f"] = (hx["cephe"] / hx["alan_m2"]).fillna(0)
    hx["H_ort_m"] = (hx["hA"] / hx["taban"]).round(1)
    zd, z0 = macdonald(hx["lambda_p"], hx["lambda_f"], hx["H_ort_m"].fillna(0))
    hx["zd_m"], hx["z0_m"] = np.round(zd, 2), np.round(z0, 3)
    hx.loc[hx["taban"].isna(), ["zd_m", "z0_m"]] = np.nan
    hx["davenport"] = hx["z0_m"].map(_davenport)
    hx["havalandirma_aday"] = hx["z0_m"] <= 0.25
    hx = hx.drop(columns=["cephe", "taban", "hA"])
    hx[["lambda_p", "lambda_f"]] = hx[["lambda_p", "lambda_f"]].round(3)
    hx.to_crs(4326).to_file(f"{_ck(alan, 'qgis')}/{alan}_{dist}_puruzluluk.geojson", driver="GeoJSON")
    hx.drop(columns="geometry").to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_puruzluluk.csv", index=False,
                                       encoding="utf-8-sig")
    d = hx.dropna(subset=["z0_m"])
    print(f"Pürüzlülük ({'rüzgâr ' + format(ruzgar, 'g') + '°' if ruzgar is not None else f'{yon_sayisi} yön ortalaması'}, "
          f"{len(d)} dolu altıgen): λp medyan {d['lambda_p'].median():.2f}, λf medyan {d['lambda_f'].median():.2f}, "
          f"z0 medyan {d['z0_m'].median():.2f} m, zd medyan {d['zd_m'].median():.1f} m.")
    print("Davenport sınıfları:", d["davenport"].value_counts().sort_index().to_dict())
    print("⚠", PURUZ_NOT)
    if onizleme:
        from matplotlib import colormaps
        en_ = max(float(np.nanmax(hx["z0_m"])), 1e-6)
        _hucre_harita(hx, [colormaps["YlGnBu"](v / en_) if np.isfinite(v) else "#f1efe9" for v in hx["z0_m"]], f"{alan}_{dist}_z0", alan, dist, skala=("YlGnBu", 0, en_, "pürüzlülük boyu z0 (m)"))
    return hx


# ---------------------------------------------------------------- 3B: LoD1 kent modeli ve etkileşimli görüntüleyici
KENT3D_NOT = ("LoD1 model: binalar düz çatılı prizmalardır; taban kotu ayak izi altındaki en düşük yaklaşık zemin "
              "kotudur, yükseklik OSM yükseklik/kat bilgisinden (yoksa taban alanından tahmin). Görüntüleyici deck.gl'i "
              "internetten yükler; dosya çevrimdışı açılmaz.")
DECKGL_URL = "https://cdn.jsdelivr.net/npm/deck.gl@9.4.2/dist.min.js"
YUKSEKLIK_RENK = [(2, "#d9d4c7"), (5, "#b9b2a1"), (9, "#8c8576"), (1e9, "#4a463e")]   # kat sınıflarına göre


def _hex_rgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


def _terrarium_png(z):
    """Yükseklik dizisini Terrarium PNG'ye kodlar (R·256 + G + B/256 − 32768)."""
    from PIL import Image
    v = np.clip(np.nan_to_num(z, nan=float(np.nanmin(z))) + 32768.0, 0, 65535.99)
    r = np.floor(v / 256)
    g = np.floor(v - r * 256)
    b = np.floor((v - np.floor(v)) * 256)
    im = Image.fromarray(np.dstack([r, g, b]).astype("uint8"), "RGB")
    buf = _io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _data_uri(baytlar, tur="image/png"):
    import base64
    return f"data:{tur};base64," + base64.b64encode(baytlar).decode()


def _bina_renkleri(b, alan, yer, dist, renk, crs):
    """Bina renkleri (RGBA listesi) ve açıklama."""
    if renk == "zemin":
        try:
            vr = _vs30_raster(alan, yer, dist)
            v, tr, c = vr[0], vr[1], vr[2]
            p = b.representative_point()
            vs = _ornekle(Katman("v", v, tr, c), p.x.to_numpy(), p.y.to_numpy(), "nearest")
            return [_hex_rgb(TBDY_RENK.get(_tbdy(x) if np.isfinite(x) else "", "#cccccc")) for x in vs], "TBDY zemin sınıfı"
        except Exception as ex:
            print(f"Zemin sınıfı rengi yok ({type(ex).__name__}); yükseklik rengi kullanıldı.")
    if renk == "oncelik":
        yol = f"{_ck(alan, 'qgis')}/{alan}_{dist}_sentez.geojson"
        if os.path.exists(yol):
            hx = gpd.read_file(yol).to_crs(crs)
            p = gpd.GeoDataFrame(geometry=b.representative_point(), crs=crs)
            j = gpd.sjoin(p, hx[["oncelik", "geometry"]], predicate="within", how="left")
            j = j[~j.index.duplicated()]
            return [_hex_rgb(ONCELIK_RENK.get(o, "#cccccc")) for o in j["oncelik"]], "sentez öncelik sınıfı"
        print("Sentez dosyası yok (önce ka.sentez); yükseklik rengi kullanıldı.")
    if renk == "taskin":
        yol = _vy(alan, dist, "hand", "tif")
        if os.path.exists(yol):
            a, tr, c, _ = _raster_oku(yol)
            p = b.representative_point()
            h = _ornekle(Katman("h", a, tr, c), p.x.to_numpy(), p.y.to_numpy(), "nearest")
            return [_hex_rgb("#2f6db5" if (np.isfinite(x) and x <= 2) else "#d9d4c7") for x in h], "HAND ≤ 2 m"
        print("HAND yok (önce ka.su); yükseklik rengi kullanıldı.")
    if renk == "gunes":
        try:
            with _ctx.redirect_stdout(_io.StringIO()):
                k_, _ = golge(alan, yer, dist, res=max(4, int(round(dist / 250))), onizleme=False)
            p = b.representative_point()
            v = _ornekle(k_, p.x.to_numpy(), p.y.to_numpy(), "nearest")
            sinir = np.nanpercentile(v, [20, 40, 60, 80]) if np.isfinite(v).any() else [0, 0, 0, 0]
            pal = ["#3d2c5c", "#7a4b6e", "#c46d4f", "#e9a13b", "#f7dc7c"]
            return [_hex_rgb(pal[int(np.searchsorted(sinir, x_))] if np.isfinite(x_) else "#cccccc") for x_ in v], \
                "çatı güneşlenmesi (21 Mart)"
        except Exception as ex:
            print(f"Güneşlenme rengi yok ({type(ex).__name__}); yükseklik rengi kullanıldı.")
    kat = b["yukseklik_m"] / 3.0
    return [_hex_rgb(next(c for s, c in YUKSEKLIK_RENK if k_ <= s)) for k_ in kat], "kat sınıfı"


def _doku_png(zk4326, sinir, alan, yer, dist, gen=1024):
    """Arazi dokusu: tepe gölgesi + OSM su, yeşil, yol (metinsiz)."""
    from matplotlib.colors import LightSource
    w, s, e, n = sinir
    fig = Figure(figsize=(gen / 100, gen / 100), dpi=100, facecolor="#f4f1ea")
    ax = fig.add_axes([0, 0, 1, 1])
    ls = LightSource(azdeg=315, altdeg=40)
    z = np.nan_to_num(zk4326, nan=float(np.nanmean(zk4326)))
    gol = ls.hillshade(z, vert_exag=3, dx=1, dy=1)
    ax.imshow(gol, extent=(w, e, s, n), cmap="Greys_r", vmin=-0.3, vmax=1.6, interpolation="bilinear", alpha=0.55)
    for kat, stil in (("yesil", {"color": "#b5c99a", "lw": 0}), ("su", {"color": "#9cc3d5", "lw": 0}),
                      ("yol", {"color": "#ffffff", "lw": 0.8})):
        try:
            g = getir(alan, yer, dist, kat)
            if len(g):
                g = g.to_crs(4326)
                if kat == "yol":
                    g[g.geom_type.isin(["LineString", "MultiLineString"])].plot(ax=ax, color=stil["color"], linewidth=stil["lw"])
                else:
                    g[g.geom_type.isin(["Polygon", "MultiPolygon"])].plot(ax=ax, color=stil["color"], linewidth=0)
        except Exception:
            pass
    ax.set_xlim(w, e)
    ax.set_ylim(s, n)
    ax.set_axis_off()
    buf = _io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=fig.get_facecolor())
    return buf.getvalue()


def _cityjson(b, crs, x0, y0, z0):
    """LoD1 CityJSON 2.0 (Solid; dış kabuk dışa bakan yüzeylerle)."""
    import pyproj
    from shapely.geometry.polygon import orient
    kod = pyproj.CRS.from_user_input(crs).to_epsg()
    ver, nesne = [], {}
    for i, r in enumerate(b.itertuples()):
        p = orient(r.geometry, sign=1.0)
        halkalar = [list(p.exterior.coords)[:-1]] + [list(h.coords)[:-1] for h in p.interiors]
        alt, ust = [], []
        for hl in halkalar:
            ia, iu = [], []
            for x, y in hl:
                ia.append(len(ver))
                ver.append([round((x - x0) * 1000), round((y - y0) * 1000), round((r.taban_kot - z0) * 1000)])
                iu.append(len(ver))
                ver.append([round((x - x0) * 1000), round((y - y0) * 1000), round((r.cati_kot - z0) * 1000)])
            alt.append(ia)
            ust.append(iu)
        yuzey = [[list(reversed(h)) for h in alt], ust]               # taban aşağı, çatı yukarı bakar
        for ia, iu in zip(alt, ust):
            n = len(ia)
            for k in range(n):
                yuzey.append([[ia[k], ia[(k + 1) % n], iu[(k + 1) % n], iu[k]]])
        nesne[f"bina_{i + 1}"] = {"type": "Building",
                                  "attributes": {"measuredHeight": round(float(r.yukseklik_m), 2),
                                                 "yukseklik_kaynak": str(getattr(r, "yukseklik_kaynak", "")),
                                                 "taban_kot": round(float(r.taban_kot), 2)},
                                  "geometry": [{"type": "Solid", "lod": "1", "boundaries": [yuzey]}]}
    return {"type": "CityJSON", "version": "2.0",
            "transform": {"scale": [0.001, 0.001, 0.001], "translate": [x0, y0, z0]},
            "metadata": {"referenceSystem": f"https://www.opengis.net/def/crs/EPSG/0/{kod}"},
            "CityObjects": nesne, "vertices": ver}


def _ucgenle(p):
    try:
        import shapely
        u = shapely.constrained_delaunay_triangles(p)
        return [list(t.exterior.coords)[:3] for t in u.geoms]
    except Exception:
        return [list(p.exterior.coords)[:-1]]


def _obj(b, x0, y0, z0):
    """Wavefront OBJ (Y yukarı; x doğu, z güney): her bina bir grup; çatı/taban kısıtlı Delaunay ile üçgenlenir."""
    from shapely.geometry import Polygon as _P
    from shapely.geometry.polygon import orient
    sat, nv = ["# kentanalizi LoD1 - Y yukari, birim m, yerel koken"], 0
    for i, r in enumerate(b.itertuples()):
        p = orient(r.geometry, sign=1.0)
        sat.append(f"g bina_{i + 1}")
        for t in _ucgenle(p):
            if len(t) >= 3 and not _P(t).exterior.is_ccw:
                t = t[::-1]
            for zz, yuz in ((r.cati_kot, t), (r.taban_kot, t[::-1])):     # çatı yukarı, taban aşağı bakar
                sat.extend(f"v {x - x0:.2f} {zz - z0:.2f} {-(y - y0):.2f}" for x, y in yuz)
                sat.append("f " + " ".join(str(nv + k + 1) for k in range(len(yuz))))
                nv += len(yuz)
        for hl in [p.exterior] + list(p.interiors):
            c = list(hl.coords)
            for k in range(len(c) - 1):
                (xa, ya), (xb, yb) = c[k], c[k + 1]
                for x, y, zz in ((xa, ya, r.taban_kot), (xb, yb, r.taban_kot), (xb, yb, r.cati_kot), (xa, ya, r.cati_kot)):
                    sat.append(f"v {x - x0:.2f} {zz - z0:.2f} {-(y - y0):.2f}")
                sat.append(f"f {nv + 1} {nv + 2} {nv + 3} {nv + 4}")
                nv += 4
    return "\n".join(sat) + "\n"


def kent3d(alan, yer, dist, renk="yukseklik", kat_m=3.0, abart=1.0, bicimler=("html", "cityjson", "obj", "dxf"),
           golge_tarihi=None, utc_fark=3, onizleme=True):
    """LoD1 3B kent modeli: binalar arazi kotuna oturtulup yükseklikleriyle yükseltilir.

    renk: 'yukseklik' (kat sınıfı) | 'zemin' (TBDY Vs30 sınıfı) | 'oncelik' (ka.sentez sonucu) | 'taskin' (HAND ≤ 2 m)
          | 'gunes' (çatının 21 Mart güneşlenmesi, beş dilim)
    abart: düşey abartma (yalnız HTML görüntüleyici) · bicimler: html, cityjson, obj, dxf
    golge_tarihi: HTML'de saat kaydırıcısıyla gölge çalışması günü ('YYYY-AA-GG'; varsayılan 21 Aralık; False: kapalı)
    Çıktılar cikti/<alan>/3b/: etkileşimli HTML (telefonda döndürülebilir), CityJSON 2.0 (QGIS/ninja), OBJ (Blender,
    SketchUp), DXF (taban polyline + kalınlık = yükseklik; CAD'de 3B görünüm) → binalar GeoDataFrame
    """
    import json
    import pyproj
    lat, lon = konum(yer)
    b, kare, crs = _binalar_m(alan, yer, dist, kat_m)
    if not len(b):
        raise ValueError("Bina yok: 3B model kurulamaz.")
    b = b.explode(index_parts=False).reset_index(drop=True)
    b = b[b.geom_type == "Polygon"].reset_index(drop=True)
    b["geometry"] = b.geometry.simplify(0.2)
    b = b[b.is_valid & (b.area > 4)].reset_index(drop=True)
    try:
        zk = _zemin_kotu(alan, yer, dist)
    except Exception as ex:
        print(f"Arazi kotu alınamadı ({type(ex).__name__}); 0 m kabul edildi.")
        zk = None
    if zk is not None:
        taban = []
        for p in b.geometry:
            xy = np.asarray(p.exterior.coords)
            taban.append(float(np.nanmin(_ornekle(zk, xy[:, 0], xy[:, 1], "bilinear"))))
        b["taban_kot"] = np.round(taban, 2)
    else:
        b["taban_kot"] = 0.0
    b["cati_kot"] = (b["taban_kot"] + b["yukseklik_m"]).round(2)
    x0, y0 = [round(v) for v in kare.centroid.coords[0]]
    z0 = float(np.floor(b["taban_kot"].min()))
    d = _ck(alan, "3b")
    ad = f"{alan}_{dist}_lod1"
    yazilan = []
    if "cityjson" in bicimler:
        with open(f"{d}/{ad}.city.json", "w", encoding="utf-8") as f:
            json.dump(_cityjson(b, crs, x0, y0, z0), f, separators=(",", ":"))
        yazilan.append(f"{ad}.city.json")
    if "obj" in bicimler:
        with open(f"{d}/{ad}.obj", "w", encoding="utf-8") as f:
            f.write(_obj(b, x0, y0, z0))
        yazilan.append(f"{ad}.obj")
    if "dxf" in bicimler:
        import ezdxf
        doc = ezdxf.new("R2010")
        doc.layers.add("BINA_LOD1", color=8)
        doc.layers.add("ARAZI", color=9)
        msp = doc.modelspace()
        for r in b.itertuples():
            pl = msp.add_lwpolyline(list(r.geometry.exterior.coords)[:-1], close=True,
                                    dxfattribs={"layer": "BINA_LOD1", "elevation": float(r.taban_kot),
                                                "thickness": float(r.yukseklik_m)})
        if zk is not None:
            from ezdxf.render import MeshBuilder
            a, t = zk.dizi, zk.transform
            mb = MeshBuilder()
            H, W = a.shape
            xs = t.c + (np.arange(W) + 0.5) * t.a
            ys = t.f + (np.arange(H) + 0.5) * t.e
            for i in range(H - 1):
                for j in range(W - 1):
                    q = [(xs[j], ys[i], a[i, j]), (xs[j + 1], ys[i], a[i, j + 1]),
                         (xs[j + 1], ys[i + 1], a[i + 1, j + 1]), (xs[j], ys[i + 1], a[i + 1, j])]
                    if all(np.isfinite(v[2]) for v in q):
                        mb.add_face(q)
            mb.render_mesh(msp, dxfattribs={"layer": "ARAZI"})
        doc.saveas(f"{d}/{ad}_EPSG{pyproj.CRS.from_user_input(crs).to_epsg()}.dxf")
        yazilan.append(f"{ad}_EPSG{pyproj.CRS.from_user_input(crs).to_epsg()}.dxf")
    if "html" in bicimler:
        renkler, aciklama = _bina_renkleri(b, alan, yer, dist, renk, crs)
        b4 = b.to_crs(4326)
        veri = []
        for g_, tk, h, c in zip(b4.geometry, b["taban_kot"], b["yukseklik_m"], renkler):
            zz = round((tk - z0) * abart, 2)
            halka = [[[round(x, 6), round(y, 6), zz] for x, y in hl.coords] for hl in [g_.exterior] + list(g_.interiors)]
            veri.append({"p": halka[0] if len(halka) == 1 else halka, "h": round(float(h) * abart, 2), "c": c})
        dok, sinir = None, None
        if zk is not None:
            from rasterio.warp import reproject, Resampling, transform_bounds
            w, s, e, n = transform_bounds(crs, 4326, zk.kapsam[0], zk.kapsam[2], zk.kapsam[1], zk.kapsam[3])
            from rasterio.transform import from_bounds
            Wn = Hn = 128
            hedef = np.full((Hn, Wn), np.nan, "float32")
            reproject(zk.dizi.astype("float32"), hedef, src_transform=zk.transform, src_crs=crs,
                      dst_transform=from_bounds(w, s, e, n, Wn, Hn), dst_crs="EPSG:4326",
                      resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
            dok = _arazi_ag(hedef, (w, s, e, n), lon, lat, z0, abart)
            dok["doku"] = _data_uri(_doku_png(hedef, (w, s, e, n), alan, yer, dist))
        gunes_ = None
        if golge_tarihi is not False:
            gt = pd.Timestamp(golge_tarihi) if golge_tarihi else pd.Timestamp(year=pd.Timestamp.now().year, month=12, day=21)
            z_ = pd.date_range(gt + pd.Timedelta(hours=6 - utc_fark), gt + pd.Timedelta(hours=19 - utc_fark), freq="20min")
            yk_, az_, _ = gunes_konumu(lat, lon, z_)
            m_ = yk_ > 3
            if m_.any():
                t_ = [[round(float(a_), 2), round(float(y_), 2)] for a_, y_ in zip(az_[m_], yk_[m_])]
                saat_ = (z_[m_] + pd.Timedelta(hours=utc_fark)).hour + (z_[m_] + pd.Timedelta(hours=utc_fark)).minute / 60
                gunes_ = {"t": t_, "i": int(np.argmin(np.abs(np.asarray(saat_) - 10.0)))}
        html = _deck_html(veri, dok, lat, lon, aciklama, gunes_)
        with open(f"{d}/{ad}.html", "w", encoding="utf-8") as f:
            f.write(html)
        yazilan.append(f"{ad}.html")
        if onizleme:
            try:
                from IPython.display import HTML, display
                display(HTML(f'<iframe srcdoc="{_html_kac(html)}" style="width:100%;height:520px;border:0"></iframe>'))
            except Exception:
                pass
    print(f"3B kent modeli (LoD1): {len(b)} bina, yükseklik medyanı {b['yukseklik_m'].median():.1f} m "
          f"(OSM yükseklik/kat: %{100 * (b['yukseklik_kaynak'] != 'tahmin').mean():.0f}), taban kotu "
          f"{b['taban_kot'].min():.0f}–{b['taban_kot'].max():.0f} m, renk: {renk}.")
    print(f"Dosyalar ({d}):", ", ".join(yazilan))
    print("⚠", KENT3D_NOT)
    return b


def _html_kac(s):
    return s.replace("&", "&amp;").replace('"', "&quot;")


def _arazi_ag(z, sinir, lon0, lat0, z0, abart=1.0):
    """EPSG:4326 ızgarasındaki zemin kotunu deck.gl SimpleMeshLayer ağına çevirir (metre ofset; deck.gl'in Web
    Mercator sabitiyle, bina koordinatlarıyla aynı ölçekte). Satır 0 = kuzey."""
    w, s, e, n = sinir
    H, W = z.shape
    C = 40.03e6                                           # @math.gl/web-mercator EARTH_CIRCUMFERENCE
    lon = np.linspace(w, e, W)
    lat = np.linspace(n, s, H)
    LON, LAT = np.meshgrid(lon, lat)
    zz = np.nan_to_num(z, nan=float(np.nanmin(z)))
    pos = np.dstack([(LON - lon0) * C * math.cos(math.radians(lat0)) / 360.0, (LAT - lat0) * C / 360.0,
                     (zz - z0) * abart]).reshape(-1, 3)
    U, Vv = np.meshgrid(np.linspace(0, 1, W), np.linspace(0, 1, H))
    i = np.arange(H * W).reshape(H, W)
    a, b_, c, d = i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, 1:].ravel(), i[1:, :-1].ravel()
    tri = np.column_stack([a, d, b_, b_, d, c]).ravel()       # yukarı bakan üçgenler (saat yönü tersine)
    return {"p": np.round(pos, 1).ravel().tolist(), "t": np.round(np.dstack([U, Vv]).reshape(-1), 4).tolist(),
            "i": tri.tolist()}


def _deck_html(veri, dok, lat, lon, aciklama, gunes=None):
    import json
    atif = ATIF + (" · " + DEM_ATIF if dok else "")
    arazi = ("new deck.SimpleMeshLayer({id:'arazi',data:[{p:[" + f"{lon:.7f},{lat:.7f},0" + "]}],getPosition:d=>d.p,"
             "mesh:{attributes:{POSITION:{value:new Float32Array(V.dok.p),size:3},"
             "TEXCOORD_0:{value:new Float32Array(V.dok.t),size:2}},indices:{value:new Uint32Array(V.dok.i),size:1}},"
             "texture:V.dok.doku,getColor:[255,255,255],material:false}),") if dok else ""
    kaydirici = ("<input id='saat' type='range' min='0' max='" + str(len(gunes["t"]) - 1) + "' value='" + str(gunes["i"])
                 + "' step='1'>") if gunes else ""
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>kentanalizi 3B</title><script src="{DECKGL_URL}"></script>
<style>html,body{{margin:0;height:100%;background:#f4f1ea;overflow:hidden}}
#atif{{position:absolute;right:6px;bottom:4px;font:10px/1.3 sans-serif;color:#6b665c;z-index:2}}
#saat{{position:absolute;left:50%;bottom:26px;transform:translateX(-50%);width:min(70vw,420px);z-index:3;
accent-color:#d9603b;height:28px}}</style></head>
<body><div id="atif">{atif}</div>{kaydirici}<script>
const V={json.dumps({"binalar": veri, "dok": dok, "aciklama": aciklama, "gunes": gunes}, separators=(",", ":"))};
const LAT={lat:.6f}, R=Math.PI/180;
function zarf(n){{n.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);const c=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const a=[],u=[];for(const p of n){{while(a.length>1&&c(a[a.length-2],a[a.length-1],p)<=0)a.pop();a.push(p);}}
  for(let i=n.length-1;i>=0;i--){{const p=n[i];while(u.length>1&&c(u[u.length-2],u[u.length-1],p)<=0)u.pop();u.push(p);}}
  u.pop();a.pop();return a.concat(u);}}
function golgeler(k){{
  if(!V.gunes)return [];
  const [az,el]=V.gunes.t[k];const tg=Math.tan(Math.max(el,2)*R);
  const vx=-Math.sin(az*R)/tg/(111320*Math.cos(LAT*R)), vy=-Math.cos(az*R)/tg/110540;
  return V.binalar.map(d=>{{const h=Array.isArray(d.p[0][0])?d.p[0]:d.p;const z=h[0][2]+0.3;const n=[];
    for(const q of h){{n.push([q[0],q[1]]);n.push([q[0]+vx*d.h,q[1]+vy*d.h]);}}
    return {{p:zarf(n).map(q=>[q[0],q[1],z])}};}});
}}
const ARAZI=[{arazi}][0]||null;
const BINA=new deck.PolygonLayer({{id:'bina',data:V.binalar,extruded:true,wireframe:false,getPolygon:d=>d.p,
  getElevation:d=>d.h,getFillColor:d=>d.c,material:{{ambient:0.45,diffuse:0.55,shininess:8,specularColor:[40,40,40]}}}});
function katmanlar(k){{return [ARAZI,
    V.gunes?new deck.PolygonLayer({{id:'golge',data:golgeler(k),getPolygon:d=>d.p,filled:true,stroked:false,
      extruded:false,getFillColor:[38,34,30,105]}}):null, BINA].filter(Boolean);}}
const ilk=V.gunes?V.gunes.i:0;
const dg=new deck.DeckGL({{
  initialViewState:{{longitude:{lon:.6f},latitude:{lat:.6f},zoom:15,pitch:55,bearing:-25,maxPitch:85}},
  controller:true, layers:katmanlar(ilk)
}});
const s=document.getElementById('saat');
if(s)s.addEventListener('input',e=>dg.setProps({{layers:katmanlar(+e.target.value)}}));
</script></body></html>
"""


# ---------------------------------------------------------------- kurulum ve erişim denetimi
# ---------------------------------------------------------------- veri hazırlığı ve durumu
RESMI_VERI = {                                           # ad: (dosya eki, neyi iyileştirir, nereden alınır)
    "Ss (DD-2)": ("resmi.json", "deprem hasarı", "tdth.afad.gov.tr → DD-2 → Ss; ka.resmi_deger(alan, Ss=...)"),
    "DSİ taşkın sınırı": ("dsi_taskin.geojson", "taşkın ve uygunluk", "DSİ Bölge Müdürlüğü'ne resmî yazıyla başvuru"),
    "onaylı etüt haritası": ("etut.geojson", "yerleşime uygunluk", "belediye ya da Çevre ve Şehircilik İl Müdürlüğü"),
    "sondaj ve SPT": ("sondaj.csv", "zemin, sıvılaşma, yeraltı suyu", "zemin etüt raporları; ka.sondaj_sablon(alan)"),
    "laboratuvar": ("lab.csv", "şişme potansiyeli", "zemin etüt raporları; ka.lab_sablon(alan)"),
    "yıllık en büyük yağış": ("yagis_yillik.csv", "taşkın debisi", "MGM Bölge Müdürlüğü; yil, mm sütunları")}
_VERI_ANALIZ = {"bina": "bütün analizler", "yol": "erişim, posterler", "su": "taşkın, posterler", "akarsu": "taşkın", "okul": "hizmete erişim", "saglik": "hizmete erişim",
                "yesil": "hizmete erişim, posterler", "ibadet": "hizmete erişim", "sanayi": "posterler", "dem": "taşkın, zemin, kabartma", "nufus": "etkilenen kişi",
                "yerlesim_yili": "kent büyümesi, deprem", "gedtm30": "taşkın güven düzeyi"}


def resmi_deger(alan, Ss=None, kaynak="AFAD TDTH, DD-2"):
    """Resmî sayısal değerleri alanın verisine kaydeder; ilgili analizler kendiliğinden kullanır. Değer vermeden çağrılırsa kayıtlıyı döndürür."""
    import json
    yol = f"{VERI}/{alan}/{alan}_resmi.json"
    d = json.load(open(yol, encoding="utf-8")) if os.path.exists(yol) else {}
    if Ss is not None:
        Ss = float(Ss)
        if not 0.05 <= Ss <= 3.5:
            raise ValueError(f"Ss = {Ss} olağan aralığın dışında (0,05–3,5). DD-2 düzeyindeki Ss değerini, ondalık ayırıcı nokta ile yazın.")
        d["Ss"] = {"deger": Ss, "kaynak": kaynak, "tarih": f"{pd.Timestamp.now():%Y-%m-%d}"}
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        _guvenli_yaz(yol, lambda g: open(g, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1)))
        print(f"Kaydedildi: Ss = {Ss:g} ({kaynak})")
    return d


def _osm_tamlik(alan, yer, dist):
    """OSM bina verisinin tamlığı: uydunun yerleşim dediği hücrelerin yüzde kaçında 60 m içinde çizilmiş bina var?"""
    from scipy.spatial import cKDTree
    k = yerlesim_yili(alan, yer, dist)
    b = getir(alan, yer, dist, "bina")
    r_, c_ = np.nonzero(np.isfinite(k.dizi))
    if not len(r_) or not len(b):
        return 0.0
    p = b.to_crs(k.crs).representative_point()
    d = cKDTree(np.c_[p.x, p.y]).query(np.c_[k.transform.c + (c_ + 0.5) * k.transform.a, k.transform.f + (r_ + 0.5) * k.transform.e], distance_upper_bound=60)[0]
    return float(np.isfinite(d).mean())


def _kuyu_kokeni(alan, ek, yer):
    """Sondaj/laboratuvar dosyası kimin verisi? → (durum, kayıt sayısı, not). Şablonun örnek satırları veri sayılmaz."""
    try:
        t = pd.read_csv(f"{VERI}/{alan}/{alan}_{ek}", encoding="utf-8-sig")
        n = len(t)
        z = pd.to_numeric(t["derinlik_m"], errors="coerce")
        kim = list(zip(t["kuyu"].astype(str), z.round(2)))
        if ek == "sondaj.csv":
            deger = list(zip(kim, pd.to_numeric(t["N"], errors="coerce")))
            ornek = [(("SK-1", 1.5), 12), (("SK-1", 3.0), 16), (("SK-1", 7.5), 9)]
        else:
            deger = list(zip(kim, pd.to_numeric(t["LL"], errors="coerce")))
            ornek = [((f"SK-{i + 1}", 3.0), v) for i, v in enumerate([42.7, 49.7, 37.0, 51.8, 47.2, 32.2])]
    except Exception as ex:
        return "BOZUK", "", f"okunamadı ({type(ex).__name__}); dosyayı düzeltin"
    if not n:
        return "yok", "", "dosya boş"
    k = sum(q in ornek for q in deger)
    if k == n:
        return "ŞABLON", n, "örnek satırlar duruyor; kendi verinizi girin"
    if k == len(ornek):
        return "ŞABLON", n, f"{k} örnek satır verinin içinde kalmış; silin"
    kuyu = t["kuyu"].nunique()
    s_ = (vaka(yer) or {}).get("sondaj")
    if s_:
        yayim = {((q[0], q[1]), q[2]) for q in s_["spt"]} if ek == "sondaj.csv" else {((q[0], q[1]), q[3]) for q in s_["lab"]}
        m = sum(q in yayim for q in deger)
        if m == n:
            return "yayın", n, f"{kuyu} kuyu, {s_['kaynak']}; resmî rapor değil"
        if m:
            return "hazır", n, f"{kuyu} kuyu; {m} kayıt yayından ({s_['kaynak']})"
    return "hazır", n, f"{kuyu} kuyu"


def veri_durumu(alan, yer, dist, yaz=True):
    """Alanın bütün verisi tek tabloda: hazır, boş, eksik ya da bozuk; hangi analizi etkilediği ve resmî verinin nereden alınacağı → DataFrame."""
    sat = []
    for k, etki in _VERI_ANALIZ.items():
        yol = _vy(alan, dist, k, "tif" if k in ("dem", "nufus", "yerlesim_yili", "gedtm30") else "geojson")
        d = {"veri": k, "tur": "açık veri", "durum": "EKSİK", "kayit": "", "tarih": "", "etkiledigi": etki, "not": "ka.veri_hazirla indirir"}
        if os.path.exists(yol):
            d["tarih"] = f"{pd.Timestamp(os.path.getmtime(yol), unit='s'):%Y-%m-%d}"
            if not _saglam(yol):
                d["durum"] = "BOZUK"
            else:
                d.update({"durum": "hazır", "not": ""})
                if yol.endswith(".geojson"):
                    d["kayit"] = len(getir(alan, yer, dist, k))
                if (pd.Timestamp.now() - pd.Timestamp(os.path.getmtime(yol), unit="s")).days > 365:
                    d["not"] = "1 yıldan eski; ka.yenile ile güncellenir"
        elif os.path.exists(yol + ".yok"):
            d.update({"durum": "boş", "not": "kaynakta kayıt yok"})
        sat.append(d)
    for ad, (ek, etki, nereden) in RESMI_VERI.items():
        yol = f"{VERI}/{alan}/{alan}_{ek}"
        var = os.path.exists(yol) and (ek != "resmi.json" or "Ss" in resmi_deger(alan))
        sat.append({"veri": ad, "tur": "resmî veri", "durum": "hazır" if var else "yok", "kayit": "", "tarih": f"{pd.Timestamp(os.path.getmtime(yol), unit='s'):%Y-%m-%d}" if var else "",
                    "etkiledigi": etki, "not": "" if var else nereden})
        if var and ek in ("sondaj.csv", "lab.csv"):
            sat[-1]["durum"], sat[-1]["kayit"], sat[-1]["not"] = _kuyu_kokeni(alan, ek, yer)
    t = pd.DataFrame(sat)
    if yaz:
        print(t.to_string(index=False))
        ek_ = t[t["durum"].isin(["EKSİK", "BOZUK"]) & (t["tur"] == "açık veri")]["veri"].tolist()
        for q in t[(t["tur"] == "resmî veri") & t["durum"].isin(["ŞABLON", "BOZUK"])].itertuples():
            print(f"⚠ {q.veri}: {t.loc[q.Index, 'not']}")
        print("\nAçık veri tam." if not ek_ else "\n⚠ Eksik açık veri: " + ", ".join(ek_) + " → ka.veri_hazirla")
        try:
            tm = _osm_tamlik(alan, yer, dist)
            print(f"Bina haritasının tamlığı: uydunun yerleşim gösterdiği yerin %{100 * tm:.0f}'inde çizilmiş bina var" +
                  (". ⚠ Eksik; bina sayısına dayanan sonuçlar düşük çıkar." if tm < 0.8 else "."))
        except Exception:
            pass
        rz = t[(t["tur"] == "resmî veri") & t["durum"].isin(["yok", "yayın", "ŞABLON", "BOZUK"])]
        if len(rz):
            print("Resmî veri gelirse iyileşecekler: " + "; ".join(f"{q.etkiledigi} ({q.veri})" for q in rz.itertuples()))
    return t


def veri_hazirla(alan, yer, dist=7000, kucuk=(3000,), tekrar=2):
    """Bütün açık veriyi en geniş alan için bir kez indirir, küçük alanları ondan keser, denetler → durum tablosu.

    Yarıda kesilirse yeniden çalıştırın: inmiş olanlar atlanır, yalnız eksikler denenir.
    """
    import time as _t
    is_ = [(k, lambda D, k=k: getir(alan, yer, D, k)) for k in ("bina", "yol", "su", "akarsu", "okul", "saglik", "yesil", "ibadet", "sanayi")]
    is_ = [("dem", lambda D: dem(alan, yer, D))] + is_ + [("nufus", lambda D: nufus(alan, yer, D)), ("yerlesim_yili", lambda D: yerlesim_yili(alan, yer, D)),
                                                          ("gedtm30", lambda D: arazi_modeli(alan, yer, D))]
    kalan = {}
    for D in [dist] + sorted((q for q in kucuk if q < dist), reverse=True):
        for ad, f in is_:
            yol = _vy(alan, D, ad, "tif" if ad in ("dem", "nufus", "yerlesim_yili", "gedtm30") else "geojson")
            hata = None
            for t in range(tekrar):
                if os.path.exists(yol + ".yok") or (os.path.exists(yol) and _saglam(yol)):
                    hata = None
                    break
                try:
                    f(D)
                    hata = None if os.path.exists(yol) or os.path.exists(yol + ".yok") else "indirilemedi"
                except Exception as ex:
                    hata = f"{type(ex).__name__}: {str(ex)[:80]}"
                if hata is None:
                    break
                _t.sleep(5 * (t + 1) if t + 1 < tekrar else 0)
            if hata:
                kalan[f"{ad} ({D} m)"] = hata
    if kalan:
        print("\n⚠ İndirilemeyenler (aynı komutu sonra yeniden çalıştırın; inenler tekrar inmez):")
        for a, h in kalan.items():
            print(f"  {a}: {h}")
    print()
    return veri_durumu(alan, yer, dist)


def denetim(ag=True):
    """Paketler, Drive kökü ve veri uç noktaları → DataFrame (Başlat'tan sonra bir kez çalıştırın)."""
    import importlib
    import importlib.util
    satir = []
    for p in ("osmnx", "geopandas", "rasterio", "scipy", "contourpy", "momepy", "esda", "libpysal", "pykrige",
              "ezdxf", "pystac_client", "planetary_computer", "PIL"):
        var = importlib.util.find_spec(p) is not None
        surum = ""
        if var:
            try:
                surum = getattr(importlib.import_module(p), "__version__", "")
            except Exception as ex:
                var, surum = False, type(ex).__name__
        satir.append({"tur": "paket", "ad": p, "durum": "var" if var else "YOK", "ayrinti": surum})
    try:
        os.makedirs(KOK, exist_ok=True)
        deneme = f"{KOK}/.yazma_denemesi"
        open(deneme, "w").close()
        os.remove(deneme)
        satir.append({"tur": "klasör", "ad": KOK, "durum": "yazılabilir", "ayrinti": ""})
    except Exception as ex:
        satir.append({"tur": "klasör", "ad": KOK, "durum": "YOK", "ayrinti": type(ex).__name__})
    if ag:
        import requests
        uclar = {"Overpass (OSM)": SUNUCULAR[0] if isinstance(SUNUCULAR[0], str) else SUNUCULAR[0][0],
                 "Planetary Computer STAC": PC_STAC, "GEM aktif faylar": GEM_FAY_URL,
                 "Copernicus DEM": "https://copernicus-dem-30m.s3.amazonaws.com/readme.html",
                 "Macrostrat": MACROSTRAT_URL, "deck.gl (3B görüntüleyici)": DECKGL_URL}
        for ad, url in uclar.items():
            try:
                r = requests.head(url, timeout=12, allow_redirects=True)
                kod = r.status_code
                if kod in (400, 403, 405):
                    kod = requests.get(url, timeout=12, stream=True).status_code
                satir.append({"tur": "uç nokta", "ad": ad, "durum": "erişiliyor" if kod < 500 else "HATA",
                              "ayrinti": f"HTTP {kod}"})
            except Exception as ex:
                satir.append({"tur": "uç nokta", "ad": ad, "durum": "ERİŞİLEMİYOR", "ayrinti": type(ex).__name__})
    t = pd.DataFrame(satir)
    print(f"kentanalizi {SURUM} denetimi:")
    print(t.to_string(index=False))
    eksik = t[t["durum"].isin(["YOK", "ERİŞİLEMİYOR", "HATA"])]
    if len(eksik):
        print("\nEksik/erişilemeyen:", ", ".join(eksik["ad"]), "— Başlat hücresindeki pip satırını yeniden çalıştırın; "
              "uç nokta hatası geçiciyse birkaç dakika sonra tekrar deneyin.")
    return t


# ---------------------------------------------------------------- 3B: görünürlük (viewshed)
GORUNUR_NOT = ("Görünürlük yüzey modelinde (bina prizmaları + yaklaşık zemin) görüş hattı örneklemesiyle hesaplanır; ağaç, "
               "dünya eğriliği ve kırılma yok (5 km altında etkisi < 2 m). Kare dışı engeller hesaba girmez.")


def _gorus_alani(z, res, oi, oj, h_gozlemci=1.7, h_hedef=0.0):
    """Tek gözlemciden görünürlük: her hücre için görüş hattı boyunca en büyük eğimle hedef eğimi kıyaslanır."""
    H, W = z.shape
    zo = float(z[oi, oj]) + h_gozlemci
    I, J = np.mgrid[0:H, 0:W]
    di, dj = (I - oi).astype("float32"), (J - oj).astype("float32")
    D = np.hypot(di, dj)
    D[oi, oj] = 1.0
    K = int(np.ceil(D.max()))
    maks = np.full((H, W), -np.inf, "float32")
    for k in range(1, K):
        t = k / K
        ii = np.rint(oi + di * t).astype(np.int32)
        jj = np.rint(oj + dj * t).astype(np.int32)
        ara = (ii != I) | (jj != J)
        dd = np.hypot(ii - oi, jj - oj).astype("float32")          # örneklenen hücre merkezinin uzaklığı
        e = (z[ii, jj] - zo) / (np.maximum(dd, 1e-6) * res)
        np.maximum(maks, np.where(ara & (dd > 0), e, -np.inf), out=maks)
    hedef = (z + h_hedef - zo) / (D * res)
    gor = hedef >= maks
    gor[oi, oj] = True
    return gor


def gorunurluk(alan, yer, dist, gozlemciler=None, res=4, h_gozlemci=1.7, h_hedef=0.0, kat_m=3.0, arazi=True,
               onizleme=True):
    """Görünürlük analizi (viewshed): gözlemcilerden görülen hücreler ve görülme sayısı.

    gozlemciler: [(enlem, boylam), ...]; verilmezse kare merkezi. Bir yapının/simgenin nereden görüldüğü için
    gözlemciyi o yapıya koyup h_gozlemci = yapı yüksekliği, h_hedef = 1,7 verin (karşılıklılık).
    → Katman (hücre başına gören gözlemci sayısı; 0 = görünmez)
    """
    from pyproj import Transformer
    z, hb, tr, crs, _ = _yuzey(alan, yer, dist, res, kat_m, arazi)
    gozlemciler = gozlemciler or [konum(yer)]
    tf = Transformer.from_crs(4326, crs, always_xy=True)
    say = np.zeros(z.shape, "int16")
    for la, lo in gozlemciler:
        x, y = tf.transform(lo, la)
        oj, oi = int((x - tr.c) / tr.a), int((y - tr.f) / tr.e)
        if not (0 <= oi < z.shape[0] and 0 <= oj < z.shape[1]):
            print(f"Gözlemci kare dışında, atlandı: {la:.5f}, {lo:.5f}")
            continue
        say += _gorus_alani(z, res, oi, oj, h_gozlemci, h_hedef)
    _raster_yaz(_vy(alan, dist, f"gorunurluk_{res}", "tif"), say.astype("float32"), tr, crs, gozlemci=len(gozlemciler))
    k = Katman("gorunurluk", say.astype("float32"), tr, crs, "gözlemci", "OSM binaları; Copernicus DEM")
    acik = hb <= 0
    print(f"Görünürlük ({len(gozlemciler)} gözlemci, göz {h_gozlemci:g} m, hedef +{h_hedef:g} m, {res} m): zeminin "
          f"%{100 * np.mean(say[acik] > 0):.1f}'i en az bir gözlemciden görünür; çatıların %"
          f"{100 * np.mean(say[~acik] > 0) if (~acik).any() else 0:.1f}'i.")
    print("⚠", GORUNUR_NOT)
    _hizli_harita(k, "viridis", f"{alan}_{dist}_gorunurluk", 0, max(1, len(gozlemciler)), alan=alan, onizleme=onizleme)
    return k


# ================================================================ 0.25.0 — görselleştirme
# Yazısız ürünler (yalnız zorunlu atıf). Paletler birbirinin şablonu değildir: maket (mimari gölge etüdü),
# kiremit, gece, mürekkep, okyanus. Her ürün SVG + PDF + PNG (ya da MP4) olarak poster/ klasörüne yazılır.
PALETLER = {
    "maket":   {"zemin": "#cfc9bd", "golge": "#4b463f", "golge_a": 0.55, "bina": "#fbf9f4", "yol": "#dcd7cc",
                "su": "#b9c3c2", "atif": "#6f695e"},
    "kiremit": {"zemin": "#c4593a", "golge": "#4d170c", "golge_a": 0.42, "bina": "#f4ead6", "yol": "#d27255",
                "su": "#8e3b28", "atif": "#f4ead6"},
    "gece":    {"zemin": "#2a3243", "golge": "#06080d", "golge_a": 0.7, "bina": "#f0cf6a", "yol": "#364156",
                "su": "#1b2230", "atif": "#9aa0ab"},
    "murekkep": {"zemin": "#f1ece1", "golge": "#1a1a1f", "golge_a": 0.16, "bina": "#16161a", "yol": "#ffffff",
                 "su": "#d9dcd6", "atif": "#7a7468"},
    "okyanus": {"zemin": "#123c4a", "golge": "#03131a", "golge_a": 0.5, "bina": "#e9f1ec", "yol": "#1b4c5c",
                "su": "#0b2c37", "atif": "#9fc1c4"},
}
GOLGE_GORSEL_NOT = ("Gölgeler düz zemin kabulüyle (ayak izi ve yükseklikten) çizilir; içbükey ayak izlerinde dışbükey "
                    "zarf kullanıldığından gölge biraz büyük görünebilir. Analiz değerleri için ka.golge() kullanın.")


def _palet(ad):
    if isinstance(ad, dict):
        return {**PALETLER["maket"], **ad}
    if ad not in PALETLER:
        raise ValueError(f"palet: {', '.join(PALETLER)} ya da renk sözlüğü")
    return PALETLER[ad]


def _pencere(yer, dist, oran):
    """Format oranına göre kare içinden kırpılan görüntü penceresi (metrik) → (x0, x1, y0, y1, crs)."""
    kare, crs = _kare_m(yer, dist)
    cx, cy = kare.centroid.coords[0]
    H = 2 * dist if oran <= 1 else 2 * dist / oran
    W = H * oran
    return cx - W / 2, cx + W / 2, cy - H / 2, cy + H / 2, crs


def _yerel_saat_utc(tarih, saat, utc_fark):
    t = pd.Timestamp(f"{pd.Timestamp(tarih):%Y-%m-%d} {saat}")
    return t - pd.Timedelta(hours=utc_fark)


def _golge_poligonlari(b, yuk, az, en_dusuk=2.0):
    """Düz zeminde bina gölgeleri: ayak izi ve güneşin tersine kaydırılmış kopyasının dışbükey zarfı (vektörel)."""
    import shapely
    tg = math.tan(math.radians(max(yuk, en_dusuk)))
    vx, vy = -math.sin(math.radians(az)) / tg, -math.cos(math.radians(az)) / tg
    xy, idx = shapely.get_coordinates(b.geometry.to_numpy(), return_index=True)
    h = b["yukseklik_m"].to_numpy()[idx]
    hepsi = np.vstack([xy, np.column_stack([xy[:, 0] + vx * h, xy[:, 1] + vy * h])])
    kim = np.concatenate([idx, idx])
    sira = np.argsort(kim, kind="stable")
    return shapely.convex_hull(shapely.multipoints(hepsi[sira], indices=kim[sira]))


def _gorsel_katmanlar(alan, yer, dist, crs, kat_m=3.0):
    b, _, _ = _binalar_m(alan, yer, dist, kat_m)
    if len(b):
        b = b.explode(index_parts=False).reset_index(drop=True)
        b = b[b.geom_type == "Polygon"].reset_index(drop=True)
    yol = getir(alan, yer, dist, "yol")
    yol = yol[yol.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs) if len(yol) else yol
    su = getir(alan, yer, dist, "su")
    su = su[su.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs) if len(su) else su
    return b, yol, su


def _yol_genislik(yol, olcek):
    if not len(yol) or "highway" not in yol:
        return 0.5 * olcek
    s = yol["highway"].map(lambda v: yol_sinifi(v) if not isinstance(v, list) else yol_sinifi(v[0]))
    return s.map({"arter": 1.3, "cadde": 0.9, "sokak": 0.55, "servis": 0.4, "yaya": 0.3}).fillna(0.4).to_numpy() * olcek


def golge_poster(alan, yer, dist, tarih=None, saat="10:00", utc_fark=3, palet="maket", format="ig", kenar=0.0,
                 yollar=True, kat_m=3.0, onizleme=True):
    """Gölge posteri: binalar ve verilen an'daki gölgeleri (yazısız; mimari gölge etüdü estetiği).

    tarih: 'YYYY-AA-GG' (varsayılan bu yılın 21 Aralık'ı: en uzun gölgeler) · saat: yerel saat 'SS:DD'
    utc_fark: yerel saatin UTC farkı (Türkiye +3) · palet: maket | kiremit | gece | murekkep | okyanus | sözlük
    """
    from matplotlib.collections import PolyCollection, LineCollection as _LC
    import shapely
    p = _palet(palet)
    tarih = pd.Timestamp(tarih) if tarih else pd.Timestamp(year=pd.Timestamp.now().year, month=12, day=21)
    lat, lon = konum(yer)
    yk, az, _ = gunes_konumu(lat, lon, [_yerel_saat_utc(tarih, saat, utc_fark)])
    yk, az = float(yk[0]), float(az[0])
    if yk <= 0:
        raise ValueError(f"{tarih:%d.%m.%Y} {saat}'te güneş ufkun altında (yükseklik {yk:.1f}°).")
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    k = kenar * min(win, hin)
    ax_w, ax_h = win - 2 * k, hin - 2 * k
    x0, x1, y0, y1, crs = _pencere(yer, dist, ax_w / ax_h)
    b, yol, su = _gorsel_katmanlar(alan, yer, dist, crs, kat_m)
    fig = Figure(figsize=(win, hin), facecolor=p["zemin"])
    ax = fig.add_axes([k / win, k / hin, ax_w / win, ax_h / hin])
    ax.set_facecolor(p["zemin"])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_axis_off()

    def poli(geoms):
        parca = []
        for g in geoms:
            for q in getattr(g, "geoms", [g]):
                if q.geom_type == "Polygon" and not q.is_empty:
                    parca.append(np.asarray(q.exterior.coords))
        return parca

    if len(su):
        pc = PolyCollection(poli(su.geometry), facecolors=p["su"], edgecolors="none", zorder=1)
        pc.set_gid("su")
        ax.add_collection(pc)
    if yollar and len(yol):
        seg, gen = [], []
        lw = _yol_genislik(yol, olcek)
        for g, w_ in zip(yol.geometry, lw):
            for q in getattr(g, "geoms", [g]):
                seg.append(np.asarray(q.coords))
                gen.append(w_)
        lc = _LC(seg, colors=p["yol"], linewidths=gen, capstyle="round", zorder=2)
        lc.set_gid("yollar")
        ax.add_collection(lc)
    if len(b):
        gol = _golge_poligonlari(b, yk, az)
        renk = _karis(p["zemin"], p["golge"], p["golge_a"])
        pc = PolyCollection(poli(gol), facecolors=renk, edgecolors="none", zorder=3)
        pc.set_gid("golgeler")
        ax.add_collection(pc)
        delikli = []
        for g in b.geometry:
            delikli.append(np.asarray(g.exterior.coords))
        pc = PolyCollection(delikli, facecolors=p["bina"], edgecolors="none", zorder=4)
        pc.set_gid("binalar")
        ax.add_collection(pc)
        avlu = [np.asarray(i.coords) for g in b.geometry for i in g.interiors]
        if avlu:
            ax.add_collection(PolyCollection(avlu, facecolors=renk, edgecolors="none", zorder=4.5))
    t = fig.text(1 - (k / win) - 0.012, (k / hin) + 0.008, ATIF, ha="right", va="bottom", fontsize=3.2 * olcek,
                 color=p["atif"], alpha=0.85)
    t.set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_golge_{tarih:%m%d}_{saat.replace(':', '')}_{pal}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Gölge posteri ({tarih:%d.%m.%Y} {saat}, güneş {yk:.1f}° yükseklik, {az:.0f}° azimut; "
          f"10 m bina gölgesi {10 / math.tan(math.radians(yk)):.1f} m): {ad}.svg | .pdf | .png")
    print("⚠", GOLGE_GORSEL_NOT)
    return ad


# ================================================================ GÖRSEL: TAŞKIN, SONDAJ VE KONUM (yazısız)
TASKIN_PALET = {
    "gece": {"zemin": "#0c151d", "yol": "#1a2833", "bina": "#2e4152", "su": ["#12384a", "#14566b", "#19798c", "#2aa3ab", "#7fd6cf"],
             "islak": ["#f2c14e", "#f08a3c", "#e2492f"], "kiyi": "#bdeee6", "atif": "#7f93a1"},
    "kil": {"zemin": "#d9a08f", "yol": "#cf9180", "bina": "#b97c6b", "su": ["#8fa9b5", "#5f8ba3", "#376b8c", "#1c4a6e", "#0f1d33"],
            "islak": ["#f3e3c3", "#fbf3df", "#ffffff"], "kiyi": "#0f1d33", "atif": "#5d3a30"},
}
SONDAJ_PALET = {"kiremit": {"zemin": "#b4452c", "bina": "#a03a23", "yol": "#a93f27", "halka": "#f0dcc0", "nokta": "#141311", "atif": "#f0dcc0"},
                "petrol": {"zemin": "#141311", "bina": "#211f1b", "yol": "#1d1b18", "halka": "#e2c548", "nokta": "#fff6d8", "atif": "#8d8569"}}


def _tuval(yer, dist, format, zemin):
    """Yazısız poster tuvali → (fig, ax, (x0, x1, y0, y1), crs, ölçek)."""
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    x0, x1, y0, y1, crs = _pencere(yer, dist, win / hin)
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor(zemin)
    ax.set_xlim(x0, x1), ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_axis_off()
    return fig, ax, (x0, x1, y0, y1), crs, min(win, hin) / 3.6


def _atif_yaz(fig, metin, renk, olcek):
    t = fig.text(0.985, 0.010, metin, ha="right", va="bottom", fontsize=3.2 * olcek, color=renk,
                 bbox={"facecolor": fig.get_facecolor(), "edgecolor": "none", "pad": 1.6 * olcek, "alpha": 0.9})
    t.set_gid("atif")


def _kent_ciz(ax, b, yol, p, olcek, bina_renk=None):
    from matplotlib.collections import PolyCollection, LineCollection as _LC
    if len(yol):
        seg, gen = [], []
        for g, w_ in zip(yol.geometry, np.broadcast_to(_yol_genislik(yol, olcek), len(yol))):
            for q in getattr(g, "geoms", [g]):
                seg.append(np.asarray(q.coords)), gen.append(w_)
        lc = _LC(seg, colors=p["yol"], linewidths=gen, capstyle="round", zorder=1)
        lc.set_gid("yollar")
        ax.add_collection(lc)
    if len(b):
        pc = PolyCollection([np.asarray(g.exterior.coords) for g in b.geometry],
                            facecolors=p["bina"] if bina_renk is None else bina_renk, edgecolors="none", zorder=4)
        pc.set_gid("binalar")
        ax.add_collection(pc)


def taskin_poster(alan, yer, dist, senaryo="500doygun", palet="gece", format="ig", onizleme=True):
    """Taşkın posteri: su derinliği yumuşak katmanlarla, suya giren binalar derinliğe göre renkle ayrılır (yazısız).

    Önce ka.taskin çalışmış olmalı. senaryo: 100normal | 100doygun | 500normal | 500doygun | olay · palet: gece | kil
    """
    from scipy.ndimage import zoom, gaussian_filter
    yol_ = _vy(alan, dist, f"taskin{senaryo}", "tif")
    if not os.path.exists(yol_):
        raise FileNotFoundError(f"'{senaryo}' derinliği yok; önce ka.taskin(alan, yer, dist) çalıştırın.")
    p = TASKIN_PALET[palet]
    a, tr, c, _ = _raster_oku(yol_)
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    b, yol, _su = _gorsel_katmanlar(alan, yer, dist, crs)
    renk = None
    if len(b):
        bd = np.nan_to_num(_ornekle(Katman("d", a, tr, c), b.geometry.centroid.x, b.geometry.centroid.y, "nearest"))
        renk = np.select([bd >= 1.0, bd >= 0.5, bd >= 0.1], p["islak"][::-1], p["bina"])
    _kent_ciz(ax, b, yol, p, olcek, None if renk is None else list(renk))
    f = 6
    d = gaussian_filter(np.clip(zoom(a, f, order=1), 0, None), f * 0.45)
    X = tr.c + (np.arange(d.shape[1]) + 0.5) * tr.a / f
    Y = tr.f + (np.arange(d.shape[0]) + 0.5) * tr.e / f
    if d.max() > 0.1:
        cf = ax.contourf(X, Y, d, levels=[0.1, 0.4, 0.8, 1.3, 2.0, max(20.0, d.max() + 1)], colors=p["su"], zorder=2, antialiased=True)
        cf.set_gid("su_derinligi")
        ck = ax.contour(X, Y, d, levels=[0.1], colors=p["kiyi"], linewidths=0.35 * olcek, zorder=3)
        ck.set_gid("kiyi")
    _atif_yaz(fig, ATIF + " · Copernicus GLO-30", p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_taskin_{senaryo}_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Taşkın posteri: {ad}.svg | .pdf | .png")
    return ad


def sondaj_poster(alan, yer, dist, oneri, palet="kiremit", format="ig", halka_m=70, onizleme=True):
    """Sondaj posteri: her sondajın bilgi alanı uzaklıkla sönen halkalarla; halkalar kesişince girişim deseni (yazısız)."""
    from matplotlib.collections import LineCollection as _LC
    from matplotlib.colors import to_rgba
    p = SONDAJ_PALET[palet]
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    b, yol, _su = _gorsel_katmanlar(alan, yer, dist, crs)
    _kent_ciz(ax, b, yol, p, olcek)
    t = np.linspace(0, 2 * np.pi, 181)
    seg, renk, gen = [], [], []
    enb = 0.45 * SONDAJ_MENZIL * (dist / 3000)
    for q in oneri.to_crs(crs).geometry:
        for R_ in np.arange(halka_m, enb + 1, halka_m) * 1.0:
            seg.append(np.c_[q.x + R_ * np.cos(t), q.y + R_ * np.sin(t)])
            k = 1 - R_ / (enb + halka_m)
            renk.append(to_rgba(p["halka"], 0.15 + 0.85 * k))
            gen.append((0.25 + 0.9 * k) * olcek)
    lc = _LC(seg, colors=renk, linewidths=gen, zorder=5)
    lc.set_gid("halkalar")
    ax.add_collection(lc)
    g = oneri.to_crs(crs).geometry
    ax.scatter(g.x, g.y, s=16 * olcek ** 2, c=p["nokta"], linewidths=0, zorder=6)
    _atif_yaz(fig, ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_sondaj_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Sondaj posteri: {ad}.svg | .pdf | .png")
    return ad


YAS_PALET = {
    "tortu": {"zemin": "#1c1512", "yol": "#2a201b", "bina": "#3b2e27", "atif": "#a08c7c",
              "donem": {1: "#f4e3c1", 2: "#eab765", 3: "#d9772f", 4: "#a93a24", 5: "#5c1f2b"}},
    "deniz": {"zemin": "#eef0ea", "yol": "#dfe3dc", "bina": "#cfd5cf", "atif": "#5c6b6b",
              "donem": {1: "#0b2b3c", 2: "#17566b", 3: "#2f8f8b", 4: "#86c19c", 5: "#e6b84a"}}}


def yas_poster(alan, yer, dist, palet="tortu", format="ig", onizleme=True):
    """Bina yaşı posteri: kentin büyüme katmanları, her bina döneminin renginde (yazısız)."""
    p = YAS_PALET[palet]
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    b, yol, _su = _gorsel_katmanlar(alan, yer, dist, crs)
    dn = _donem(_yil_nokta(yerlesim_yili(alan, yer, dist), b.geometry.centroid.x, b.geometry.centroid.y))
    _kent_ciz(ax, b, yol, p, olcek, [p["donem"].get(int(k), p["bina"]) for k in dn])
    _atif_yaz(fig, ATIF + " · " + WSF_ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_yas_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Bina yaşı posteri: {ad}.svg | .pdf | .png")
    return ad


BUYUME_PALET = {
    "halka": {"zemin": "#f1ece1", "yol": "#ffffff", "atif": "#7a6f60", "ilk": "#2a1a14", "son": "#e7cfa6", "su": "#1f6f86"},
    "kor": {"zemin": "#14110f", "yol": "#0d0b0a", "atif": "#8d8070", "ilk": "#ffe9bd", "son": "#4a1d1a", "su": "#3ba3ac"}}


def buyume_poster(alan, yer, dist, palet="halka", format="ig", adim=2, kadraj="kent", onizleme=True):
    """Büyüme halkaları posteri: kentin 1985–2015 yayılışı ağaç halkaları gibi üst üste (yazısız); ana dere taşkını varsa ince çizgiyle."""
    from scipy.ndimage import zoom, gaussian_filter
    from matplotlib.colors import LinearSegmentedColormap
    p = BUYUME_PALET[palet]
    k = yerlesim_yili(alan, yer, dist)
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    if kadraj == "kent":
        _kente_kadraj(ax, alan, yer, dist)
    f = max(int(round(1400 / max(k.dizi.shape))), 1)   # eğriler zaten yumuşak; büyük ızgara belleği taşırıyor
    H, W = (n * f for n in k.dizi.shape)
    X = k.transform.c + (np.arange(W) + 0.5) * k.transform.a / f
    Y = k.transform.f + (np.arange(H) + 0.5) * k.transform.e / f
    cm = LinearSegmentedColormap.from_list("b", [p["ilk"], p["son"]])
    yil = list(range(2015, 1984, -adim))
    for i, y in enumerate(yil):                          # en yeni altta, en eski üstte
        m = gaussian_filter(zoom((k.dizi <= y).astype("float32"), f, order=1, grid_mode=True, mode="nearest"), 1.1 * f)
        if m.max() < 0.45:
            continue
        renk = cm((y - 1985) / 30)
        c = ax.contourf(X, Y, m, levels=[0.45, 2], colors=[renk], zorder=2 + i * 0.05)
        c.set_gid(f"yayilis_{y}")
        ax.contour(X, Y, m, levels=[0.45], colors=[p["zemin"]], linewidths=0.22 * olcek, zorder=2.02 + i * 0.05)
    yol = getir(alan, yer, dist, "yol")
    if len(yol):
        yol = yol[yol.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
        from matplotlib.collections import LineCollection as _LC
        ana = [(np.asarray(q.coords), w_) for g, w_ in zip(yol.geometry, np.broadcast_to(_yol_genislik(yol, olcek), len(yol)))
               if w_ >= 0.85 * olcek for q in getattr(g, "geoms", [g])]
        if ana:
            lc = _LC([a for a, _ in ana], colors=p["yol"], linewidths=[0.45 * w_ for _, w_ in ana], zorder=5)
            lc.set_gid("yollar")
            ax.add_collection(lc)
    gy_ = _vy(alan, dist, "taskinguven_500doygun", "tif")
    if os.path.exists(gy_):
        g, gt, _, _ = _raster_oku(gy_)
        d = gaussian_filter(zoom((g >= 2).astype("float32"), 4, order=1, grid_mode=True, mode="nearest"), 3)
        gx, gyy = gt.c + (np.arange(d.shape[1]) + 0.5) * gt.a / 4, gt.f + (np.arange(d.shape[0]) + 0.5) * gt.e / 4
        if d.max() > 0.5:
            c = ax.contour(gx, gyy, d, levels=[0.5], colors=p["su"], linewidths=0.9 * olcek, zorder=6)
            c.set_gid("taskin")
    _atif_yaz(fig, ATIF + " · " + WSF_ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_buyume_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Büyüme posteri: {ad}.svg | .pdf | .png")
    return ad


ISIK_PALET = {
    "gece": {"zemin": "#0c0f16", "atif": "#7d8494", "renk": {0: "#232a3a", 1: "#5b4a6e", 2: "#d98a4e", 3: "#ffe6a8"}},
    "kagit": {"zemin": "#f3efe6", "atif": "#7a7264", "renk": {0: "#dcd5c6", 1: "#b9b7a4", 2: "#4f8a80", 3: "#123c43"}}}


def hizmet_poster(alan, yer, dist, palet="gece", format="ig", kadraj="kent", onizleme=True):
    """Işığı yanan sokaklar: her sokak, yürüme mesafesindeki hizmet sayısına (okul, sağlık, park) göre parlar; hizmetsiz sokak sönük (yazısız)."""
    from matplotlib.collections import LineCollection as _LC
    p = ISIK_PALET[palet]
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    if kadraj == "kent":
        _kente_kadraj(ax, alan, yer, dist)
    M, xy, ana, (u, v, geo) = _ag_seyrek(alan, yer, dist, crs)
    P, _ = _hizmet_yerleri(alan, yer, dist, crs)
    say = sum((_uzaklik(M, xy, ana, P[t]) <= HIZMET[t][1]).astype(int) for t in ("okul", "saglik", "park"))
    c = np.minimum(say[u], say[v])
    kes = [np.asarray(g.coords) if g is not None else xy[[a, b]] for g, a, b in zip(geo, u, v)]
    for i, kal in ((0, 0.35), (1, 0.45), (2, 0.6), (3, 0.8)):
        lc = _LC([kes[j] for j in np.nonzero(c == i)[0]], colors=p["renk"][i], linewidths=kal * olcek, capstyle="round", zorder=2 + i)
        lc.set_gid(f"hizmet_{i}")
        ax.add_collection(lc)
    _atif_yaz(fig, ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_hizmet_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Hizmet posteri: {ad}.svg | .pdf | .png")
    return ad


# ================================================================ GÖRSEL DİLLER: desen, kabartma, ufuk, odak ağı, iki ölçek
DESEN_PALET = {
    "murekkep": {"zemin": "#d3d0c8", "ana": "#17171a", "vurgu": "#d92b1c", "su": "#c3d3d8", "atif": "#5f5c55"},
    "gece": {"zemin": "#15202b", "ana": "#e8dfcc", "vurgu": "#f0b429", "su": "#24506b", "atif": "#8796a3"},
    "kiremit": {"zemin": "#c4532f", "ana": "#fbeeda", "vurgu": "#1d2a35", "su": "#a8431f", "atif": "#f3d7c0"}}


def desen_poster(alan, yer, dist, palet="murekkep", format="ig", sik=84, kadraj="kent", onizleme=True):
    """Desenle kodlanmış kent (yazısız): her büyüme dönemi ayrı bir işaretle dokunur, ana yollar boşluk olarak açılır.

    1985 ve öncesi: sık yatay çizgi · 1986–1990: iri nokta · 1991–2000: küçük nokta · 2001 sonrası: vurgu renginde artı ·
    kadraj: "kent" (köyler dışında kalır) | "kare" (bütün alan)
    sanayi: eğik tarama · yeşil: üçgen · ana dere taşkını (taskin_guven varsa): dolu vurgu
    """
    from matplotlib.collections import LineCollection as _LC, PolyCollection
    p = DESEN_PALET[palet]
    fig, ax, (x0, x1, y0, y1), crs, olcek = _tuval(yer, dist, format, p["zemin"])
    if kadraj == "kent":
        x0, x1, y0, y1 = _kente_kadraj(ax, alan, yer, dist)
    k = yerlesim_yili(alan, yer, dist)
    a = (x1 - x0) / sik                                  # doku aralığı (m)
    X, Y = np.meshgrid(np.arange(x0 + a / 2, x1, a), np.arange(y0 + a / 2, y1, a))
    X = X + (np.arange(X.shape[0])[:, None] % 2) * a / 2          # şaşırtmalı dizi
    x, y = X.ravel(), Y.ravel()
    d = _donem(_yil_nokta(k, x, y, en_cok=a / 2))

    def alan_ici(katman, sutun=None, deger=None):
        g = getir(alan, yer, dist, katman)
        if not len(g):
            return np.zeros(len(x), bool), g
        g = g[g.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(crs)
        g["geometry"] = g.geometry.make_valid()
        ic = np.zeros(len(x), bool)
        if len(g):
            q = gpd.sjoin(gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=crs), g[["geometry"]], predicate="within")
            ic[np.unique(q.index)] = True
        return ic, g
    su_ic, su_g = alan_ici("su")
    san, _ = alan_ici("sanayi")
    yes, _ = alan_ici("yesil")
    gy_ = _vy(alan, dist, "taskinguven_500doygun", "tif")
    tas = np.zeros(len(x), bool)
    if os.path.exists(gy_):
        a_, t_, c_, _ = _raster_oku(gy_)
        tas = np.nan_to_num(_ornekle(Katman("g", a_, t_, c_), x, y, "nearest")) >= 2
    if len(su_g):
        pc = PolyCollection([np.asarray(q.exterior.coords) for g in su_g.geometry for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"],
                            facecolors=p["su"], edgecolors="none", zorder=1)
        pc.set_gid("su")
        ax.add_collection(pc)
    yaz_ = d > 0
    pt = 72 * fig.get_size_inches()[0] / (x1 - x0)       # metre → punto
    dolu = yaz_ & tas & ~su_ic
    kare = PolyCollection([np.array([[u - a / 2, v - a / 2], [u + a / 2, v - a / 2], [u + a / 2, v + a / 2], [u - a / 2, v + a / 2]]) for u, v in zip(x[dolu], y[dolu])],
                          facecolors=p["vurgu"], edgecolors=p["vurgu"], linewidths=0.1, zorder=3)
    kare.set_gid("taskin")
    ax.add_collection(kare)
    kalan = ~dolu & ~su_ic
    m = kalan & san
    lc = _LC([[(u - a * .5, v - a * .5), (u + a * .5, v + a * .5)] for u, v in zip(x[m], y[m])], colors=p["ana"], linewidths=0.16 * a * pt, zorder=3)
    lc.set_gid("sanayi")
    ax.add_collection(lc)
    kalan &= ~san
    m = kalan & yes
    ax.scatter(x[m], y[m], s=(0.62 * a * pt) ** 2, marker="^", c=p["ana"], linewidths=0, zorder=3).set_gid("yesil")
    kalan &= ~yes
    m = kalan & (d == 1)
    lc = _LC([[(u - a * .5, v + o * a), (u + a * .5, v + o * a)] for o in (-0.25, 0.25) for u, v in zip(x[m], y[m])], colors=p["ana"],
             linewidths=0.27 * a * pt, capstyle="butt", zorder=3)
    lc.set_gid("donem_1")
    ax.add_collection(lc)
    for kod, cap in ((2, 0.72), (3, 0.42)):
        m = kalan & (d == kod)
        ax.scatter(x[m], y[m], s=(cap * a * pt) ** 2, c=p["ana"], linewidths=0, zorder=3).set_gid(f"donem_{kod}")
    m = kalan & (d >= 4)
    b_ = 0.32 * a
    lc = _LC([s_ for u, v in zip(x[m], y[m]) for s_ in ([(u - b_, v), (u + b_, v)], [(u, v - b_), (u, v + b_)])], colors=p["vurgu"],
             linewidths=0.17 * a * pt, zorder=3)
    lc.set_gid("donem_4_5")
    ax.add_collection(lc)
    yol = getir(alan, yer, dist, "yol")
    if len(yol):
        yol = yol[yol.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
        yol = yol[yol["sinif"].isin(["arter", "cadde"])] if "sinif" in yol else yol
        seg, gen = [], []
        for g, sn in zip(yol.geometry, yol["sinif"] if "sinif" in yol else ["cadde"] * len(yol)):
            for q in getattr(g, "geoms", [g]):
                seg.append(np.asarray(q.coords)), gen.append((0.62 if sn == "arter" else 0.34) * a * pt)
        lc = _LC(seg, colors=p["zemin"], linewidths=gen, capstyle="round", zorder=4)
        lc.set_gid("yollar")
        ax.add_collection(lc)
    _atif_yaz(fig, ATIF + " · " + WSF_ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_desen_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    print(f"Desen posteri: {ad}.svg | .pdf | .png")
    return ad


KABARTMA_PALET = {
    "toprak": {"kagit": "#dcdad5", "skala": ["#8d8a55", "#a89a5b", "#b98a4d", "#a3623a", "#7d3f2b", "#e9ddca"], "atif": "#77736b"},
    "bakir": {"kagit": "#1b1a1d", "skala": ["#3b2430", "#6d2f33", "#a94a35", "#d98149", "#f1c27a", "#fff1d2"], "atif": "#86817c"},
    "yosun": {"kagit": "#eceae1", "skala": ["#23443c", "#3e6a52", "#7c9a6a", "#bcbf8f", "#dccfa6", "#f7f1e0"], "atif": "#7b7a70"}}


def _golge_yuru(h, yon_x, yon_y, tan_, adim_en_cok):
    """Yükseklik alanında ışına karşı yürüyerek düşen gölge payı (0–1); h ve adım aynı birimde (piksel)."""
    g = np.zeros(h.shape, "float32")
    H, W = h.shape
    for i in range(1, adim_en_cok + 1):
        dx, dy = int(round(yon_x * i)), int(round(yon_y * i))
        kay = np.full(h.shape, -1e9, "float32")
        r0, r1, c0, c1 = max(0, -dy), min(H, H - dy), max(0, -dx), min(W, W - dx)
        if r0 >= r1 or c0 >= c1:
            break
        kay[r0:r1, c0:c1] = h[r0 + dy:r1 + dy, c0 + dx:c1 + dx]
        g = np.maximum(g, np.clip((kay - h - i * tan_) / 2.0, 0, 1))
    return g


def kabartma_poster(alan, sinir, palet="toprak", format="ig", abart=None, piksel=1500, onizleme=True):
    """Kesilip kâğıda konmuş kabartma: idari sınırın içi gerçek yükseklikle kabarır, gölgesi kâğıda düşer (yazısız).

    sinir: il ya da ilçe adı ("Batman, Türkiye") ya da 4326 Polygon/GeoDataFrame
    """
    from scipy.ndimage import gaussian_filter
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin
    p = KABARTMA_PALET[palet]
    g = ox.geocode_to_gdf(sinir) if isinstance(sinir, str) else sinir if hasattr(sinir, "geometry") else gpd.GeoDataFrame(geometry=[sinir], crs=4326)
    g = g[g.geom_type.isin(["Polygon", "MultiPolygon"])]
    if not len(g):
        raise ValueError("Sınır alan olarak bulunamadı; il ya da ilçe adını tam yazın.")
    orta = g.to_crs(_crs_g(g)).union_all().centroid
    lon, lat = gpd.GeoSeries([orta], crs=_crs_g(g)).to_crs(4326).iloc[0].coords[0]
    crs = _metrik_crs(lat, lon)
    gm = g.to_crs(crs).union_all()
    bx = gm.bounds
    cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
    merkez = gpd.GeoSeries(gpd.points_from_xy([cx], [cy]), crs=crs).to_crs(4326).iloc[0]
    yari = int(math.ceil(max(bx[2] - bx[0], bx[3] - bx[1]) / 2 / 1000) * 1000)
    if yari > 160000:
        raise ValueError("Alan 320 km'den geniş; daha küçük bir sınır verin.")
    z, x0, y0, res = _dem_kare(alan, (merkez.y, merkez.x), yari)
    adim = max(int(round(max(z.shape) / piksel)), 1)     # blok ortalaması
    H, W = (n // adim * adim for n in z.shape)
    z = np.nanmean(np.nan_to_num(z[:H, :W], nan=float(np.nanmean(z))).reshape(H // adim, adim, W // adim, adim), axis=(1, 3)).astype("float32")
    r_ = res * adim
    kenar = int(0.16 * max(z.shape))
    z = np.pad(z, kenar, mode="edge")
    tr = from_origin(x0 - kenar * r_, y0 + kenar * r_, r_, r_)
    ic = geometry_mask([gm], z.shape, tr, invert=True)
    alt, ust = np.percentile(z[ic], [0.5, 99.7])
    rol = max(ust - alt, 1.0)
    ab = abart or 0.045 * max(z.shape) * r_ / rol        # rölyef, görüntü eninin ~%4,5'i kadar kabarsın
    hp = np.where(ic, (np.clip(z, alt - 50, None) - alt) * ab / r_ + 0.018 * max(z.shape), 0).astype("float32")      # piksel cinsinden, kaidesiyle
    ls = LightSource(315, 42)
    isik = 0.62 * ls.hillshade(z, vert_exag=ab, dx=r_, dy=r_) + 0.38 * LightSource(270, 60).hillshade(z, vert_exag=ab * 0.7, dx=r_, dy=r_)
    gol = _golge_yuru(hp, -0.7071, -0.7071, 0.42, int(0.22 * max(z.shape)))
    gol = np.where(ic, gaussian_filter(gol, 0.8), gaussian_filter(gol, 0.0045 * max(z.shape)))
    cm = LinearSegmentedColormap.from_list("k", p["skala"])
    rgb = cm(np.clip((z - alt) / rol, 0, 1) ** 0.85)[..., :3] * (0.42 + 0.78 * isik[..., None]) * (1 - 0.55 * gol[..., None])
    kg = np.array(to_rgb(p["kagit"]))
    koyu = kg * (0.25 if kg.mean() > 0.4 else 0.15)
    kagit = kg * (1 - 0.62 * gol[..., None]) + koyu * 0.62 * gol[..., None]
    m = gaussian_filter(ic.astype("float32"), 0.6)[..., None]
    im = np.clip(rgb * m + kagit * (1 - m), 0, 1)
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=p["kagit"])
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.imshow(im, extent=(0, z.shape[1], 0, z.shape[0]), interpolation="lanczos").set_gid("kabartma")
    rr, cc = np.nonzero(ic)
    gx, gy = np.ptp(cc) * 1.24, np.ptp(rr) * 1.24
    ox_, oy_ = (cc.min() + cc.max()) / 2 + 0.03 * gx, z.shape[0] - (rr.min() + rr.max()) / 2 - 0.03 * gy
    gx, gy = max(gx, gy * win / hin), max(gy, gx * hin / win)
    ax.set_xlim(ox_ - gx / 2, ox_ + gx / 2), ax.set_ylim(oy_ - gy / 2, oy_ + gy / 2)
    ax.set_facecolor(p["kagit"])
    _atif_yaz(fig, "Sınır © OpenStreetMap katkıcıları (ODbL) · " + DEM_ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_kabartma_{palet}_{format}"
    _kaydet(fig, ad, p["kagit"], onizleme)
    print(f"Kabartma posteri: {ad}.svg | .pdf | .png · yükseklik {alt:.0f}–{ust:.0f} m, abartma ×{ab:.1f}")
    return ad


UFUK_PALET = {
    "cini": {"gok": "#f6e8d2", "dag": "#21409a", "dag_cizgi": "#8fa6df", "uzak": "#e8d8bd", "uzak_cizgi": "#b9a988", "kent": "#f8efdd",
             "kent_cizgi": "#2b4aa0", "yan": "#d9cfbf", "atif": "#8b7f69"},
    "safak": {"gok": "#f3c9a5", "dag": "#5a2a3c", "dag_cizgi": "#c27b72", "uzak": "#e7ab89", "uzak_cizgi": "#c98668", "kent": "#fbe6cd",
              "kent_cizgi": "#5a2a3c", "yan": "#e3b796", "atif": "#7d5147"},
    "gece": {"gok": "#0f1526", "dag": "#1d3b4a", "dag_cizgi": "#5d8c96", "uzak": "#18263a", "uzak_cizgi": "#41566f", "kent": "#22283a",
             "kent_cizgi": "#f0c987", "yan": "#161b2a", "atif": "#7d8699"}}


def ufuk_poster(alan, yer, dist, yon=None, palet="cini", format="dikey", abart=None, goz_m=190, gorus=40, kat_m=3.0, onizleme=True):
    """Dağın önünde kent: kentin üstünden bakış; önde gerçek binalar, arkada gerçek yükseklik profilleri (yazısız).

    yon    : bakış yönü, derece (0 kuzey, 90 doğu); verilmezse en yüksek ufkun yönü
    abart  : arazi yükselti abartması; verilmezse dağ kadrajı doldursun diye 2–6 arasında seçilir ve yazılır · goz_m: göz yüksekliği (m, kent zemininden) · gorus: yatay görüş açısı (°)
    """
    from matplotlib.collections import PolyCollection
    from scipy.ndimage import map_coordinates, gaussian_filter
    p = UFUK_PALET[palet]
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    uzak_m = 28000
    z, x0, y0, res = _dem_kare(alan, yer, 30000)
    z = gaussian_filter(np.nan_to_num(z, nan=float(np.nanmean(z))), 1.0)
    kare, crs = _kare_m(yer, dist)
    cx, cy = kare.centroid.x, kare.centroid.y
    kot = lambda X, Y: map_coordinates(z, [(y0 - np.asarray(Y)) / res - 0.5, (np.asarray(X) - x0) / res - 0.5], order=1, mode="nearest")
    z0 = float(np.median(kot(*np.meshgrid(np.linspace(cx - dist / 2, cx + dist / 2, 20), np.linspace(cy - dist / 2, cy + dist / 2, 20)))))
    if yon is None:                                      # görüş açısı kadar genişlikte ortalama ufuk açısı en yüksek yön
        aci = np.radians(np.arange(0, 360, 3))
        D = np.arange(4000, uzak_m, 300)
        A_, D_ = np.meshgrid(aci, D)
        uf = ((kot(cx + np.sin(A_) * D_, cy + np.cos(A_) * D_) - z0) / D_).max(axis=0)
        n = max(int(gorus / 3), 1)
        yon = float(np.degrees(aci[np.argmax(np.convolve(np.r_[uf, uf[:n]], np.ones(n) / n, "same")[:len(aci)])]))
    t = math.radians(yon)
    ux, uy, sx, sy = math.sin(t), math.cos(t), math.cos(t), -math.sin(t)
    ex, ey = cx - ux * dist * 0.62, cy - uy * dist * 0.62                                 # göz: kentin içinde, dağın karşı yanında
    ez = goz_m
    yf = 0.5 / math.tan(math.radians(gorus / 2))

    def ekran(ileri, yanal, yuk):                        # perspektif: ekran eni 1
        return 0.5 + yf * yanal / ileri, yf * (yuk - ez) / ileri
    fig = Figure(figsize=(win, hin), facecolor=p["gok"])
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor(p["gok"])
    ax.set_axis_off()
    kent_son = 1.6 * dist                               # kent kuşağının gözden uzaklığı
    if abart is None:
        yk_ = np.linspace(-0.5, 0.5, 61)
        en_ = max(float(((kot(ex + ux * m + sx * yk_ * m / yf, ey + uy * m + sy * yk_ * m / yf) - z0) / m).max()) for m in np.arange(kent_son * 1.1, uzak_m, 400))
        abart = float(np.clip(0.34 / max(yf * en_, 1e-3), 2, 6))
    mes = np.concatenate([np.geomspace(60, kent_son, 30), np.geomspace(kent_son * 1.05, uzak_m, 95)])
    s_ = np.linspace(-0.75, 0.75, 620)
    profil = []
    for m in mes:
        yan = s_ * m / yf
        dz = (kot(ex + ux * m + sx * yan, ey + uy * m + sy * yan) - z0) * (abart if m > kent_son else 1 + (abart - 1) * (m / kent_son) ** 2)
        profil.append(ekran(m, yan, dz - m * m / (2 * 6.371e6 * 1.16)))                  # yer eğriliği ve kırılma
    tepe = max(q[1][(q[0] >= 0) & (q[0] <= 1)].max() for q in profil)
    zirve = np.array([q[1][(q[0] >= 0) & (q[0] <= 1)].max() for q in profil])
    # en uzak sırt silik; aradakiler dağ rengi: görünen en yüksek %18'in arkası uzak sayılır
    cizilen = np.maximum.accumulate(zirve)
    uzak_esik = mes[np.argmax(cizilen >= tepe * 0.999)] if tepe > 0 else uzak_m
    taban = -6.0
    for i in range(len(mes) - 1, -1, -1):
        m, (X, Y) = mes[i], profil[i]
        kentte = m <= kent_son
        uz = m > uzak_esik * 1.02
        t_ = np.clip((m - kent_son) / max(uzak_esik - kent_son, 1), 0, 1)
        dolgu = p["kent"] if kentte else p["uzak"] if uz else _karis(p["dag"], p["gok"], 0.10 * t_)
        ax.fill_between(X, Y, taban, color=dolgu, lw=0, zorder=10000 - m / 10).set_gid(f"arazi_{int(m)}")
        if not kentte:
            ax.plot(X, Y, color=p["uzak_cizgi"] if uz else p["dag_cizgi"], lw=(0.28 if uz else 0.34) * olcek, zorder=10000.5 - m / 10)
    b, _, _ = _binalar_m(alan, yer, dist, kat_m)
    b = b.explode(index_parts=False)
    b = b[b.geom_type == "Polygon"]
    c = b.geometry.centroid
    il = (c.x - ex) * ux + (c.y - ey) * uy
    yn = (c.x - ex) * sx + (c.y - ey) * sy
    gor = (il > 110) & (il < kent_son) & (np.abs(yf * yn / il) < 0.56)
    b, il = b[gor.to_numpy()], il[gor]
    sira = np.argsort(-il.to_numpy())
    yuz, ren, ck = [], [], []
    nk = kot(b.geometry.centroid.x, b.geometry.centroid.y) - z0
    for j in sira:
        g, hh, m, k0 = b.geometry.iloc[j], b["yukseklik_m"].iloc[j], il.iloc[j], nk[j] * (1 + (abart - 1) * (il.iloc[j] / kent_son) ** 2)
        q = np.asarray(g.exterior.simplify(0.8).coords)
        f = (q[:, 0] - ex) * ux + (q[:, 1] - ey) * uy
        l_ = (q[:, 0] - ex) * sx + (q[:, 1] - ey) * sy
        if f.min() <= 30:
            continue
        xa, ya = ekran(f, l_, k0)
        xu, yu = ekran(f, l_, k0 + hh)
        dv = []
        for i in range(len(q) - 1):                      # göze dönük duvar: ekranda soldan sağa giden kenar
            on = (xa[i + 1] - xa[i]) * (1 if g.exterior.is_ccw else -1) > 0
            if on:
                egik = abs(f[i + 1] - f[i]) / max(math.hypot(f[i + 1] - f[i], l_[i + 1] - l_[i]), 1e-6)
                dv.append((np.array([[xa[i], ya[i]], [xa[i + 1], ya[i + 1]], [xu[i + 1], yu[i + 1]], [xu[i], yu[i]]]), egik))
        for d_, egik in dv:
            yuz.append(d_), ren.append(_karis(p["kent"], p["yan"], float(egik))), ck.append(np.clip(0.34 * (dist * 0.5 / m) ** 0.45, 0.10, 0.42) * olcek)
        yuz.append(np.c_[xu, yu]), ren.append(p["kent"]), ck.append(ck[-1] if ck else 0.2)
    if yuz:
        pc = PolyCollection(yuz, facecolors=ren, edgecolors=p["kent_cizgi"], linewidths=ck, joinstyle="round", zorder=20000)
        pc.set_gid("binalar")
        ax.add_collection(pc)
    oran = hin / win
    ust = tepe + 0.24 * oran                             # gökyüzü payı
    ax.set_xlim(0, 1), ax.set_ylim(ust - oran, ust)
    _atif_yaz(fig, ATIF + " · " + DEM_ATIF, p["atif"], olcek)
    fig.texts[-1].set_zorder(1e6)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_ufuk_{int(round(yon))}_{palet}_{format}"
    _kaydet(fig, ad, p["gok"], onizleme)
    print(f"Ufuk posteri: {ad}.svg | .pdf | .png · bakış yönü {yon:.0f}°, {int(gor.sum())} bina, arazi abartması ×{abart:.1f}")
    return ad


ODAK_PALET = {
    "limon": {"zemin": "#ffffff", "blok": "#c9c9c7", "yeni": "#e6e6e3", "yol": "#ffffff", "su": "#0b0b0b", "vurgu": "#c8e600", "atif": "#8a8a86"},
    "fusya": {"zemin": "#f1f1ef", "blok": "#cfcfcc", "yeni": "#dfdfdb", "yol": "#f1f1ef", "su": "#3c3c3c", "vurgu": "#c4007a", "atif": "#8a8a86"},
    "mercan": {"zemin": "#101418", "blok": "#39424c", "yeni": "#262d35", "yol": "#101418", "su": "#e8e4da", "vurgu": "#ff6b4a", "atif": "#77808a"}}


def odak_poster(alan, yer, dist, tur="park", palet="limon", format="ig", en_cok=36, kadraj="kent", onizleme=True):
    """Odak ağı: kentin parkları (ya da okulları, sağlık yerleri) düğüm; komşu düğümler kesikli çizgiyle bağlanır, dere kalın siyah (yazısız).

    Bağ kuralı Gabriel komşuluğudur: iki düğümü çap kabul eden dairede başka düğüm yoksa bağlanırlar. Uzun bağ, arada boşluk demektir.
    Daire büyüklüğü, en yakın odağı orası olan nüfusun kareköküyle orantılıdır.
    """
    from scipy.spatial import Delaunay, cKDTree
    from matplotlib.collections import LineCollection as _LC, PolyCollection
    p = ODAK_PALET[palet]
    fig, ax, (x0, x1, y0, y1), crs, olcek = _tuval(yer, dist, format, p["zemin"])
    if kadraj == "kent":
        x0, x1, y0, y1 = _kente_kadraj(ax, alan, yer, dist)
    _, yol, su = _gorsel_katmanlar(alan, yer, dist, crs)
    k = yerlesim_yili(alan, yer, dist)
    H, W = k.dizi.shape
    from scipy.ndimage import gaussian_filter
    X, Y = k.transform.c + (np.arange(W) + 0.5) * k.transform.a, k.transform.f + (np.arange(H) + 0.5) * k.transform.e
    for m_, renk, gid in ((np.isfinite(k.dizi), p["yeni"], "yerlesim_yeni"), (k.dizi <= 1990, p["blok"], "yerlesim_eski")):
        d_ = gaussian_filter(m_.astype("float32"), 0.9)
        if d_.max() > 0.5:
            ax.contourf(X, Y, d_, levels=[0.45, 2], colors=[renk], zorder=1).set_gid(gid)
    if len(yol):
        seg, gen = [], []
        for g, w_ in zip(yol.geometry, np.broadcast_to(_yol_genislik(yol, olcek), len(yol))):
            for q in getattr(g, "geoms", [g]):
                seg.append(np.asarray(q.coords)), gen.append(0.5 * w_)
        lc = _LC(seg, colors=p["yol"], linewidths=gen, zorder=2)
        lc.set_gid("yollar")
        ax.add_collection(lc)
    ak = getir(alan, yer, dist, "akarsu")
    if len(ak):
        ak = ak[ak.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
        nehir = ak["waterway"].astype(str) == "river" if "waterway" in ak else pd.Series(False, index=ak.index)
        lc = _LC([np.asarray(q.coords) for g in ak.geometry for q in getattr(g, "geoms", [g])], colors=p["su"], capstyle="round",
                 linewidths=[(2.6 if n_ else 0.7) * olcek for g, n_ in zip(ak.geometry, nehir) for _ in getattr(g, "geoms", [g])], zorder=3)
        lc.set_gid("dere")
        ax.add_collection(lc)
    if len(su):
        pc = PolyCollection([np.asarray(q.exterior.coords) for g in su.geometry for q in getattr(g, "geoms", [g])], facecolors=p["su"], edgecolors="none", zorder=3)
        pc.set_gid("su")
        ax.add_collection(pc)
    P, _ = _hizmet_yerleri(alan, yer, dist, crs)
    pol = None
    if tur == "park":
        g = getir(alan, yer, dist, "yesil")
        g = g[g["leisure"].astype(str) == "park"].to_crs(crs) if len(g) and "leisure" in g else g.iloc[:0]
        g = g[g.geom_type.isin(["Polygon", "MultiPolygon"])]
        g = g.assign(a=g.area).sort_values("a", ascending=False)
        pol, N = g, np.c_[g.representative_point().x, g.representative_point().y] if len(g) else np.empty((0, 2))
    else:
        N = P[tur]
    N = N[(N[:, 0] > x0) & (N[:, 0] < x1) & (N[:, 1] > y0) & (N[:, 1] < y1)] if len(N) else N
    sec = []                                             # büyükten küçüğe, birbirine 350 m'den yakın olanlar tek odak
    for q in N:
        if all(np.hypot(*(q - o)) > max(350, dist / 18) for o in sec):
            sec.append(q)
        if len(sec) >= en_cok:
            break
    N = np.array(sec) if sec else np.empty((0, 2))
    if len(N) < 4:
        raise RuntimeError(f"Haritada yeterli '{tur}' yok ({len(N)}); en az 4 gerekir. tur: park | okul | saglik")
    kn = set()
    for s_ in Delaunay(N).simplices:
        for i, j in ((0, 1), (1, 2), (0, 2)):
            kn.add(tuple(sorted((int(s_[i]), int(s_[j])))))
    agac = cKDTree(N)
    bag = [(i, j) for i, j in sorted(kn) if len(agac.query_ball_point((N[i] + N[j]) / 2, np.hypot(*(N[i] - N[j])) / 2 * (1 - 1e-9))) == 0]
    try:
        q = _nufus_nokta(alan, yer, dist, crs)
        yakin = agac.query(np.c_[q.geometry.x, q.geometry.y])[1]
        yuk = np.bincount(yakin, weights=q["kisi"].to_numpy(), minlength=len(N))
    except Exception:
        yuk = np.ones(len(N))
    if pol is not None and len(pol):
        pc = PolyCollection([np.asarray(q.exterior.coords) for g in pol.geometry for q in getattr(g, "geoms", [g])], facecolors=p["vurgu"], edgecolors="none", zorder=5)
        pc.set_gid("odak_alan")
        ax.add_collection(pc)
    lc = _LC([[N[i], N[j]] for i, j in bag], colors=_karis(p["vurgu"], "#000000", 0.25) if palet == "limon" else p["vurgu"], linewidths=0.55 * olcek,
             linestyles=[(0, (3.2, 2.2))], zorder=6)
    lc.set_gid("odak_ag")
    ax.add_collection(lc)
    cap = 3.2 + 11 * np.sqrt(yuk / max(yuk.max(), 1e-9))
    ax.scatter(N[:, 0], N[:, 1], s=(cap * olcek) ** 2, facecolors="none", edgecolors=p["vurgu"], linewidths=0.8 * olcek, zorder=7).set_gid("odak_halka")
    ax.scatter(N[:, 0], N[:, 1], s=(2.6 * olcek) ** 2, c=p["vurgu"], edgecolors=p["su"], linewidths=0.35 * olcek, zorder=8).set_gid("odak")
    _atif_yaz(fig, ATIF + " · " + WSF_ATIF, p["atif"], olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_odak_{tur}_{palet}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    uz = np.array([np.hypot(*(N[i] - N[j])) for i, j in bag])
    print(f"Odak posteri: {ad}.svg | .pdf | .png · {len(N)} odak, {len(bag)} bağ, ortanca bağ {np.median(uz):.0f} m, en uzun {uz.max():.0f} m")
    return ad


IKI_OLCEK_PALET = {"cimen": ("#f7f8f3", "#2f9a52", "#0f3d22"), "lacivert": ("#f4f3ee", "#3c6fb6", "#122347"), "kiremit": ("#f8f3ea", "#d9683c", "#4a1c10")}


def iki_olcek(alan, yer, dist, yakin=None, palet="cimen", format="ig", bolme=0.40, onizleme=True):
    """Aynı yer iki ölçekte: üstte geniş çevre, altta yakın plan; tek mürekkebin tonlarıyla topoğrafya, yol ve bina (yazısız).

    Arazinin yüksek yarısı düz tonla boyanır (üst %35), dik yerler koyulaşır; binalar en koyu. yakin: alt parçanın yarıçapı (varsayılan dist/4).
    """
    from matplotlib.collections import LineCollection as _LC, PolyCollection
    from scipy.ndimage import gaussian_filter
    zem, ton, koyu = IKI_OLCEK_PALET[palet]
    yakin = yakin or max(int(dist / 4), 600)
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=zem)
    crs = _kare_m(yer, dist)[1]
    cx, cy = _kare_m(yer, dist)[0].centroid.coords[0]
    b, yol, su = _gorsel_katmanlar(alan, yer, dist, crs)
    ak = getir(alan, yer, dist, "akarsu")
    ak = ak[ak.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs) if len(ak) else ak
    z, x0, y0, res = _dem_kare(alan, yer, dist)
    z = np.nan_to_num(z, nan=float(np.nanmean(z)))
    for (alt, boy, yari, kal) in ((1 - bolme, bolme, dist, 1.0), (0, 1 - bolme - 0.006, yakin, 2.6)):
        ax = fig.add_axes([0, alt, 1, boy])
        ax.set_axis_off(), ax.set_facecolor(zem)
        en, yk = win, hin * boy
        gx, gy = (yari, yari * yk / en) if en >= yk else (yari * en / yk, yari)
        ax.set_xlim(cx - gx, cx + gx), ax.set_ylim(cy - gy, cy + gy)
        zs = gaussian_filter(z, 2.2 if kal == 1 else 1.4)
        X, Y = x0 + (np.arange(z.shape[1]) + 0.5) * res, y0 - (np.arange(z.shape[0]) + 0.5) * res
        g_ = (np.abs(X - cx) <= gx * 1.05), (np.abs(Y - cy) <= gy * 1.05)
        par = zs[np.ix_(g_[1], g_[0])]
        X, Y = X[g_[0]], Y[g_[1]]
        e65, e88 = np.percentile(par, [65, 88])
        ax.contourf(X, Y, par, levels=[e65, e88, par.max() + 1], colors=[_karis(ton, zem, 0.62), _karis(ton, zem, 0.40)], zorder=0).set_gid("yuksek")
        ar = _egri_araligi(np.ptp(par), 20)
        ax.contour(X, Y, par, levels=np.arange(math.floor(par.min() / ar) * ar, par.max(), ar), colors=[_karis(ton, zem, 0.15)], linewidths=0.18 * olcek * kal ** 0.4,
                   zorder=1).set_gid("egri")
        if len(ak):
            ax.add_collection(_LC([np.asarray(q.coords) for g in ak.geometry for q in getattr(g, "geoms", [g])], colors=ton, linewidths=1.3 * olcek * kal ** 0.6, zorder=4.5))
        if len(yol):
            wl = np.broadcast_to(_yol_genislik(yol, olcek), len(yol))
            seg = [(np.asarray(q.coords), w_) for g, w_ in zip(yol.geometry, wl) for q in getattr(g, "geoms", [g])]
            if kal == 1:
                seg = [q for q in seg if q[1] >= 0.5 * olcek]
            ax.add_collection(_LC([q[0] for q in seg], colors=_karis(ton, zem, 0.1), linewidths=[0.62 * kal * q[1] + 0.25 * olcek for q in seg], zorder=3))
            ax.add_collection(_LC([q[0] for q in seg], colors=zem, linewidths=[0.62 * kal * q[1] for q in seg], zorder=4))
        if len(b):
            pc = PolyCollection([np.asarray(g.exterior.coords) for g in b.geometry], facecolors=koyu if kal > 1 else ton, edgecolors="none", zorder=5)
            pc.set_gid("binalar")
            ax.add_collection(pc)
    ek = fig.add_axes([0, 1 - bolme - 0.006, 1, 0.006])
    ek.set_axis_off(), ek.set_facecolor(zem)
    _atif_yaz(fig, ATIF + " · " + DEM_ATIF, _karis(koyu, zem, 0.25), olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_ikiolcek_{palet}_{format}"
    _kaydet(fig, ad, zem, onizleme)
    print(f"İki ölçek posteri: {ad}.svg | .pdf | .png")
    return ad


def konum_haritasi(alan, yer, dist, cevre=12000, renk="#d8432b", format="kare", onizleme=True):
    """Posterlerin yanına konacak konum haritası: çevrenin kabartması, akarsular ve posterin kapsadığı alan (yazısız)."""
    from matplotlib.patches import Rectangle
    from matplotlib.collections import LineCollection as _LC
    from matplotlib.colors import LinearSegmentedColormap
    hazir = [int(m.group(1)) for f in os.listdir(f"{VERI}/{alan}") if (m := _re.match(rf"{_re.escape(alan)}_(\d+)_dem\.tif$", f))
             and int(m.group(1)) >= cevre * 1.1] if os.path.isdir(f"{VERI}/{alan}") else []
    genis = min(hazir) if hazir else int(cevre * 1.15)
    z, tr, c = dem(alan, yer, genis)
    zemin = "#e7e2d6"
    fig, ax, (x0, x1, y0, y1), crs, olcek = _tuval(yer, cevre, format, zemin)
    zz = np.where(np.isfinite(z), z, np.nanmean(z)).astype("float64")
    gy, gx = np.gradient(zz, tr.a)
    abart = 4.0
    e, b_ = np.arctan(abart * np.hypot(gx, gy)), np.arctan2(-gx, gy)
    y_, a_ = math.radians(45), math.radians(315)
    isik = np.clip(np.sin(y_) * np.cos(e) + np.cos(y_) * np.sin(e) * np.cos(a_ - b_), 0, 1)
    cm = LinearSegmentedColormap.from_list("k", ["#3d4a4c", "#a9aa9c", "#e7e2d6", "#fbf8f0"])
    H, W = z.shape
    im = ax.imshow(isik, cmap=cm, vmin=0.1, vmax=1.0, extent=(tr.c, tr.c + W * tr.a, tr.f + H * tr.e, tr.f), interpolation="bilinear", zorder=1)
    im.set_gid("kabartma")
    ax.set_xlim(x0, x1), ax.set_ylim(y0, y1)
    ak = None
    for d_ in sorted({genis, 30000}, reverse=True):
        if os.path.exists(_vy(alan, d_, "akarsu")):
            ak = getir(alan, yer, d_, "akarsu")
            break
    if ak is None:
        try:
            ak = getir(alan, yer, genis, "akarsu")
        except Exception:
            ak = _bos()
    if len(ak):
        ak = ak[ak.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
        seg, gen = [], []
        for g, w_ in zip(ak.geometry, ak["waterway"] if "waterway" in ak else ["stream"] * len(ak)):
            for q in getattr(g, "geoms", [g]):
                seg.append(np.asarray(q.coords)), gen.append((1.5 if w_ == "river" else 0.45) * olcek)
        ax.add_collection(_LC(seg, colors="#2f6f86", linewidths=gen, capstyle="round", zorder=2))
    kare, _ = _kare_m(yer, dist)
    k = kare.bounds
    ax.add_patch(Rectangle((k[0], k[1]), k[2] - k[0], k[3] - k[1], facecolor=renk, alpha=0.22, edgecolor="none", zorder=3))
    ax.add_patch(Rectangle((k[0], k[1]), k[2] - k[0], k[3] - k[1], fill=False, edgecolor=renk, linewidth=1.6 * olcek, zorder=4))
    _atif_yaz(fig, ATIF + " · Copernicus GLO-30", "#3d4a4c", olcek)
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_konum_{format}"
    _kaydet(fig, ad, zemin, onizleme)
    print(f"Konum haritası (çevre {2 * cevre / 1000:g} km, işaretli alan {2 * dist / 1000:g} km): {ad}.svg | .pdf | .png")
    return ad


def _font(boyut):
    from PIL import ImageFont
    try:
        from matplotlib import font_manager
        return ImageFont.truetype(font_manager.findfont("DejaVu Sans"), boyut)
    except Exception:
        return ImageFont.load_default()


def golge_animasyon(alan, yer, dist, tarih=None, adim_dk=5, fps=15, palet="maket", format="dikey", utc_fark=3,
                    kat_m=3.0, gunes_izi=True, onizleme=True):
    """Gün boyu gölge animasyonu (MP4, H.264; ffmpeg yoksa GIF) — Reels/hikâye için yazısız.

    tarih: varsayılan bu yılın 21 Aralık'ı · adim_dk: kare aralığı (dk) · gunes_izi: köşede güneş yayı ve konumu
    """
    import shutil as _shutil
    import subprocess
    import tempfile
    from PIL import Image, ImageDraw
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    p = _palet(palet)
    tarih = pd.Timestamp(tarih) if tarih else pd.Timestamp(year=pd.Timestamp.now().year, month=12, day=21)
    lat, lon = konum(yer)
    w, h, birim = FORMATLAR[format]
    if birim != "px":
        raise ValueError("Animasyon için piksel formatı seçin: ig, kare, dikey")
    x0, x1, y0, y1, crs = _pencere(yer, dist, w / h)
    b, yol, su = _gorsel_katmanlar(alan, yer, dist, crs, kat_m)
    if not len(b):
        raise ValueError("Bina yok: gölge animasyonu kurulamaz.")
    S = 2                                                     # kenar yumuşatma için 2× çizim
    W, H = w * S, h * S
    tr = from_bounds(x0, y0, x1, y1, W, H)
    px = (x1 - x0) / W

    def maske(geoms, tumu=False):
        g = [q for q in geoms if q is not None and not q.is_empty]
        return rasterize([(q, 1) for q in g], out_shape=(H, W), transform=tr, fill=0, dtype="uint8",
                         all_touched=tumu).astype(bool) if g else np.zeros((H, W), bool)

    def rgb(hx):
        return np.array([int(hx.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)

    taban = np.empty((H, W, 3), np.uint8)
    taban[:] = rgb(p["zemin"]).astype(np.uint8)
    if len(su):
        taban[maske(su.geometry)] = rgb(p["su"]).astype(np.uint8)
    if len(yol):
        gen = _yol_genislik(yol, 1.0) * 7.7                       # metre: arter ≈ 10, cadde ≈ 7, sokak ≈ 4
        taban[maske([g.buffer(max(gw, 1.5 * px) / 2) for g, gw in zip(yol.geometry, gen)])] = \
            rgb(p["yol"]).astype(np.uint8)
    bm = maske(b.geometry)
    zaman = pd.date_range(tarih - pd.Timedelta(hours=utc_fark), tarih + pd.Timedelta(hours=24 - utc_fark),
                          freq=f"{adim_dk}min")
    yk, az, _ = gunes_konumu(lat, lon, zaman)
    sec = yk > 4.0
    yk, az = yk[sec], az[sec]
    if not len(yk):
        raise ValueError("Bu tarihte güneş yeterince yükselmiyor.")
    gc, gs = rgb(p["golge"]), p["golge_a"]
    bc = rgb(p["bina"])
    atif_font = _font(int(13 * S * w / 1080))
    gecici = tempfile.mkdtemp(prefix="ka_anim_")
    az_min, az_max, yk_maks = az.min(), az.max(), yk.max()
    for i, (y_, a_) in enumerate(zip(yk, az)):
        img = taban.copy()
        gm = maske(_golge_poligonlari(b, y_, a_)) & ~bm
        img[gm] = (img[gm].astype(np.float32) * (1 - gs) + gc * gs).clip(0, 255).astype(np.uint8)
        img[bm] = bc.astype(np.uint8)
        im = Image.fromarray(img)
        d = ImageDraw.Draw(im)
        if gunes_izi:                                          # sol altta güneş yayı: azimut → yatay, yükseklik → düşey
            r = int(0.07 * W)
            ox, oy = int(0.06 * W), int(H - 0.06 * W - 0.04 * H)
            yay = [(ox + r * (az_ - az_min) / max(az_max - az_min, 1e-6) * 2, oy - r * yy / max(yk_maks, 1e-6))
                   for az_, yy in zip(az, yk)]
            d.line(yay, fill=p["atif"], width=max(1, S))
            gx = ox + r * (a_ - az_min) / max(az_max - az_min, 1e-6) * 2
            gy = oy - r * y_ / max(yk_maks, 1e-6)
            rr = int(0.012 * W)
            d.ellipse([gx - rr, gy - rr, gx + rr, gy + rr], fill=p["bina"])
        tw = d.textlength(ATIF, font=atif_font)
        d.text((W - tw - 0.02 * W, H - 0.02 * H - atif_font.size), ATIF, fill=p["atif"], font=atif_font)
        im.resize((w, h), Image.LANCZOS).save(f"{gecici}/{i:04d}.png")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_golge_anim_{tarih:%m%d}_{pal}_{format}"
    if _shutil.which("ffmpeg"):
        hedef = ad + ".mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", f"{gecici}/%04d.png",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", hedef], check=True)
    else:
        hedef = ad + ".gif"
        kareler = [Image.open(f"{gecici}/{i:04d}.png") for i in range(len(yk))]
        kareler[0].save(hedef, save_all=True, append_images=kareler[1:], duration=int(1000 / fps), loop=0)
    _shutil.copy(f"{gecici}/{len(yk) // 2:04d}.png", ad + "_ogle.png")
    _shutil.rmtree(gecici, ignore_errors=True)
    print(f"Gölge animasyonu ({tarih:%d.%m.%Y}, {len(yk)} kare, {len(yk) / fps:.1f} s, {w}×{h}): {hedef}")
    print("⚠", GOLGE_GORSEL_NOT)
    if onizleme:
        try:
            from IPython.display import Video, Image as _Im, display
            display(Video(hedef, embed=True, width=320) if hedef.endswith(".mp4") else _Im(hedef, width=320))
        except Exception:
            pass
    return hedef


# ---------------------------------------------------------------- sırt çizgileri (yükselti profilleri)
SIRT_PALET = {"gece": ("#0e1016", "#ece6d6"), "kagit": ("#efe9dc", "#1b1a1f"), "kiremit": ("#bf5638", "#f6ecd8"),
              "okyanus": ("#0f3442", "#d8ece6"), "zeytin": ("#5b6236", "#f1ead2")}


def sirt_cizgileri(alan, yer, dist, cizgi=72, abart=5.0, palet="gece", format="ig", kenar=0.07, kalinlik=0.7,
                   yumusat=1.2, renk_skala=None, onizleme=True):
    """Yükselti profillerinden sırt çizgisi posteri (kuzeyden güneye, öndeki profil arkadakini örter; yazısız).

    cizgi: profil sayısı · abart: en yüksek kabartmanın profil aralığına oranı · palet: gece | kagit | kiremit |
    okyanus | zeytin | (zemin, çizgi) · geniş alan (dist 3–15 km) ve belirgin rölyefte en iyi sonuç verir.
    renk_skala: çizgiyi yükseltiye göre renklendirir — renk listesi (düşük → yüksek) ya da matplotlib adı ("magma")
    """
    from scipy.ndimage import gaussian_filter, zoom
    zemin, renk = SIRT_PALET[palet] if isinstance(palet, str) else palet
    dk = _dem_katman(alan, yer, dist)
    z = np.where(np.isfinite(dk.dizi), dk.dizi, np.nanmin(dk.dizi)).astype("float64")
    if yumusat:
        z = gaussian_filter(z, yumusat)
    z = zoom(z, (1, max(1, 600 // z.shape[1])), order=3)
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    k = kenar * min(win, hin)
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([k / win, k / hin, 1 - 2 * k / win, 1 - 2 * k / hin])
    ax.set_facecolor(zemin)
    satir = np.linspace(0, z.shape[0] - 1, cizgi).round().astype(int)
    zmin, zmax = float(z.min()), float(z.max())
    rel = max(zmax - zmin, 1.0)
    x = np.linspace(0, 1, z.shape[1])
    aralik = 1.0
    cm = None
    if renk_skala is not None:
        from matplotlib import colormaps as _cmaps
        cm = (LinearSegmentedColormap.from_list("sirt", list(renk_skala)) if not isinstance(renk_skala, str)
              else _cmaps[renk_skala])
    for i, r in enumerate(satir):                        # kuzey (arka) → güney (ön)
        taban = -i * aralik
        yv = taban + abart * aralik * (z[r] - zmin) / rel
        ax.fill_between(x, yv, taban - abart * aralik * 2, color=zemin, lw=0, zorder=2 * i)
        if cm is None:
            ax.plot(x, yv, color=renk, lw=kalinlik * olcek, zorder=2 * i + 1, solid_capstyle="round")
        else:
            nok = np.column_stack([x, yv])
            parca = np.stack([nok[:-1], nok[1:]], axis=1)
            dz = ((z[r][:-1] + z[r][1:]) / 2 - zmin) / rel
            lc = LineCollection(parca, colors=cm(dz), linewidths=kalinlik * olcek, capstyle="round", zorder=2 * i + 1)
            ax.add_collection(lc)
    ax.set_xlim(0, 1)
    ax.set_ylim(-(cizgi - 1) * aralik - aralik, abart * aralik + aralik)
    ax.set_axis_off()
    t = fig.text(1 - (k / win), (k / hin) * 0.45, f"{DEM_ATIF}", ha="right", va="center", fontsize=3.0 * olcek,
                 color=renk, alpha=0.6)
    t.set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_sirt_{pal}_{format}"
    _kaydet(fig, ad, zemin, onizleme)
    print(f"Sırt çizgileri: {cizgi} profil, kabartma {zmin:.0f}–{zmax:.0f} m (×{abart} aralık): {ad}.svg | .pdf | .png")
    return ad


# ---------------------------------------------------------------- sokak yönelim gülü
def _yonler(cizgiler):
    """Çizgi parçalarının yönleri (0–180°, kuzeyden saat yönünde) ve uzunlukları."""
    import shapely
    xy, idx = shapely.get_coordinates(np.asarray(cizgiler), return_index=True)
    ayni = idx[1:] == idx[:-1]
    dx, dy = (xy[1:, 0] - xy[:-1, 0])[ayni], (xy[1:, 1] - xy[:-1, 1])[ayni]
    L = np.hypot(dx, dy)
    return np.mod(np.degrees(np.arctan2(dx, dy)), 180.0), L


def _yonelim_dagilim(alan, yer, dist, kutu=36):
    """Uzunluk ağırlıklı, iki yönlü sokak yönelim dağılımı → (oranlar, φ, entropi)."""
    kare, crs = _kare_m(yer, dist)
    yol = getir(alan, yer, dist, "yol")
    yol = yol[yol.geom_type.isin(["LineString", "MultiLineString"])].to_crs(crs)
    yol = yol[yol.intersects(kare)].clip(kare).explode(index_parts=False)
    yol = yol[yol.geom_type == "LineString"]
    yon, L = _yonler(yol.geometry.to_numpy())
    yon = np.concatenate([yon, yon + 180.0])
    L = np.concatenate([L, L])
    gen = 360.0 / kutu
    say, _ = np.histogram(np.mod(yon + gen / 2, 360), bins=kutu, range=(0, 360), weights=L)
    f = say / max(say.sum(), 1e-9)
    H0 = -np.sum(f[f > 0] * np.log(f[f > 0]))
    return f, 1 - ((H0 - math.log(4)) / (math.log(kutu) - math.log(4))) ** 2, H0


def _gul_ciz(ax, f, zemin, renk, alan_orantili=True):
    kutu = len(f)
    gen = 360.0 / kutu
    ax.set_facecolor(zemin)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    yuk = np.sqrt(f / max(f.max(), 1e-12)) if alan_orantili else f / max(f.max(), 1e-12)
    ax.bar(np.radians(np.arange(kutu) * gen), yuk, width=np.radians(gen) * 0.92, color=renk, edgecolor="none",
           alpha=0.95, zorder=2)
    ax.set_ylim(0, 1.05)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["polar"].set_visible(False)
    ax.grid(False)


def yonelim_seri(yerler, dist=1000, kutu=36, palet="kagit", format="ig", sutun=None, onizleme=True):
    """Birden çok yerin sokak yönelim gülleri aynı ölçekte ızgarada (Boeing 2019 karşılaştırması; yazısız).

    yerler: {ad: yer} (ad klasör adıdır) → poster yolu; φ değerleri tablo olarak yazdırılır
    """
    zemin, renk = SIRT_PALET[palet] if isinstance(palet, str) else palet
    adlar = list(yerler)
    n = len(adlar)
    sutun = sutun or int(math.ceil(math.sqrt(n)))
    satir = int(math.ceil(n / sutun))
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    kenar = 0.08
    hw, hh = (1 - 2 * kenar) / sutun, (1 - 2 * kenar) / satir
    tablo = []
    for i, ad in enumerate(adlar):
        f, phi, H0 = _yonelim_dagilim(ad, yerler[ad], dist, kutu)
        r, c = divmod(i, sutun)
        boy = 0.82 * min(hw * win, hh * hin)
        x = kenar + (c + 0.5) * hw - boy / win / 2
        y = 1 - kenar - (r + 0.5) * hh - boy / hin / 2
        ax = fig.add_axes([x, y, boy / win, boy / hin], projection="polar")
        _gul_ciz(ax, f, zemin, renk)
        ax.set_gid(f"gul_{ad}")
        tablo.append({"yer": ad, "phi": round(float(phi), 3), "entropi": round(float(H0), 3)})
    fig.text(0.985, 0.012, ATIF, ha="right", va="bottom", fontsize=3.0 * olcek, color=renk, alpha=0.55).set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    hedef = f"{_ck('seri', 'poster')}/yonelim_{'_'.join(adlar)[:60]}_{dist}_{pal}_{format}"
    _kaydet(fig, hedef, zemin, onizleme)
    t = pd.DataFrame(tablo)
    print("Sokak yönelim düzeni φ (0 düzensiz – 1 ızgara), soldan sağa, yukarıdan aşağı:")
    print(t.to_string(index=False))
    return hedef


def gunes_yolu(yer, yil=None, utc_fark=3, palet="kagit", format="kare", onizleme=True, alan=None):
    """Güneş yörünge diyagramı (kutupsal; merkez başucu, kenar ufuk): 21'lerin gün yolları ve saat eğrileri
    (analemma), gündönümleri ve ekinoks vurgulu. Yazısız; mimari/kentsel gölge çalışmalarına altlık."""
    zemin, renk = SIRT_PALET[palet] if isinstance(palet, str) else palet
    lat, lon = konum(yer)
    yil = yil or pd.Timestamp.now().year
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    r_ = 0.8 * min(win, hin)
    ax = fig.add_axes([(win - r_) / 2 / win, (hin - r_) / 2 / hin, r_ / win, r_ / hin], projection="polar")
    ax.set_facecolor(zemin)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_ylim(0, 90)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["polar"].set_color(renk)
    ax.spines["polar"].set_linewidth(0.6 * olcek)
    ince = _karis(renk, zemin, 0.6)
    for yk_ in (30, 60):
        ax.plot(np.linspace(0, 2 * np.pi, 361), np.full(361, 90 - yk_), color=ince, lw=0.25 * olcek, zorder=1)
    for az_ in range(0, 360, 30):
        ax.plot([math.radians(az_)] * 2, [0, 90], color=ince, lw=0.2 * olcek, zorder=1)
    ax.plot([0, 0], [90, 96], color=renk, lw=1.2 * olcek, clip_on=False, zorder=3)      # kuzey işareti
    gunler = {}
    for ay in range(1, 13):
        t0 = pd.Timestamp(year=yil, month=ay, day=21) - pd.Timedelta(hours=utc_fark)
        z = pd.date_range(t0, t0 + pd.Timedelta(hours=24), freq="5min")
        yk, az, _ = gunes_konumu(lat, lon, z)
        gunler[ay] = (z, yk, az)
        m = yk > 0
        vurgu = ay in (3, 6, 12)
        ax.plot(np.radians(az[m]), 90 - yk[m], color=renk if vurgu else ince, lw=(1.1 if vurgu else 0.45) * olcek,
                zorder=3 if vurgu else 2, solid_capstyle="round")
    for saat in range(4, 22):                                    # saat eğrileri (yerel saat)
        noktalar = []
        for gun in pd.date_range(f"{yil}-01-01", f"{yil}-12-31", freq="7D"):
            t = gun + pd.Timedelta(hours=saat - utc_fark)
            yk, az, _ = gunes_konumu(lat, lon, [t])
            noktalar.append((math.radians(az[0]), 90 - yk[0], yk[0]))
        ns = np.array(noktalar)
        if (ns[:, 2] > 0).sum() < 3:
            continue
        rr = np.where(ns[:, 2] > 0, ns[:, 1], np.nan)
        ax.plot(np.append(ns[:, 0], ns[0, 0]), np.append(rr, rr[0]), color=renk, lw=0.35 * olcek, alpha=0.7, zorder=2)
    ad = f"{_ck(alan or 'genel', 'poster')}/gunes_yolu_{lat:.2f}_{lon:.2f}_{yil}_{palet if isinstance(palet, str) else 'ozel'}_{format}"
    _kaydet(fig, ad, zemin, onizleme)
    _, yk6, _ = gunler[6]
    _, yk12, _ = gunler[12]
    print(f"Güneş yörüngesi ({lat:.4f}, {lon:.4f}, {yil}): öğle yüksekliği 21 Haziran {yk6.max():.1f}°, "
          f"21 Aralık {yk12.max():.1f}° (NOAA). {ad}.png")
    return ad


def yonelim_gulu(alan, yer, dist, kutu=36, palet="kagit", format="kare", alan_orantili=True, onizleme=True):
    """Sokak yönelim gülü (Boeing 2019): uzunluk ağırlıklı, iki yönlü; düzen göstergesi φ yazdırılır (yazısız görsel)."""
    zemin, renk = SIRT_PALET[palet] if isinstance(palet, str) else palet
    f, phi, H0 = _yonelim_dagilim(alan, yer, dist, kutu)
    gen = 360.0 / kutu
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    r_ = 0.78 * min(win, hin)
    ax = fig.add_axes([(win - r_) / 2 / win, (hin - r_) / 2 / hin, r_ / win, r_ / hin], projection="polar")
    ax.set_facecolor(zemin)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    _gul_ciz(ax, f, zemin, renk, alan_orantili)
    t = fig.text(0.985, 0.012, ATIF, ha="right", va="bottom", fontsize=3.0 * olcek, color=renk, alpha=0.55)
    t.set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_yonelim_{pal}_{format}"
    _kaydet(fig, ad, zemin, onizleme)
    print(f"Sokak yönelimi: düzen φ = {phi:.2f} (0 düzensiz, 1 tam ızgara), entropi {H0:.3f}; "
          f"en baskın yön {int(np.argmax(f) * gen) % 180}° / {int(np.argmax(f) * gen) % 180 + 180}° "
          f"(Boeing 2019): {ad}.png")
    return ad


# ---------------------------------------------------------------- iki değişkenli harita (bivariate)
# Stevens (2015) 3×3 renk matrisi: satır = y tertili (düşük→yüksek), sütun = x tertili.
IKI_DEGISKEN = {
    "pembe_mavi": [["#e8e8e8", "#ace4e4", "#5ac8c8"], ["#dfb0d6", "#a5add3", "#5698b9"],
                   ["#be64ac", "#8c62aa", "#3b4994"]],
    "kum_mor":    [["#e8e8e8", "#e4d9ac", "#c8b35a"], ["#cbb8d7", "#c8ada0", "#af8e53"],
                   ["#9972af", "#976b82", "#804d36"]],
}


def iki_degiskenli(hx, x, y, palet="pembe_mavi", format="ig", zemin="#f6f3ee", alan=None, ad=None, onizleme=True):
    """İki göstergeyi tek haritada (tertil × tertil, 3×3 renk) — yazısız lejant: köşede döndürülmüş renk matrisi.

    hx: altıgen GeoDataFrame (ör. ka.sentez çıktısı) · x, y: sütun adları (ör. 'lst_ort', 'yogunluk_bsf_%')
    → (hx: '<x>__<y>_sinif' sütunlu, görsel yolu)
    """
    from matplotlib.patches import Polygon as _Pg
    M = IKI_DEGISKEN[palet]
    d = hx.copy()
    gecerli = d[x].notna() & d[y].notna()
    tx = pd.qcut(d.loc[gecerli, x].rank(method="first"), 3, labels=False)
    ty = pd.qcut(d.loc[gecerli, y].rank(method="first"), 3, labels=False)
    d.loc[gecerli, "_tx"], d.loc[gecerli, "_ty"] = tx, ty
    sutun = f"{x}__{y}_sinif"
    if "_tx" not in d:
        raise ValueError(f"{x} ve {y} için ortak dolu altıgen yok.")
    d[sutun] = [f"{int(a) + 1}{int(b) + 1}" if np.isfinite(a) else None for a, b in zip(d["_tx"], d["_ty"])]
    renkler = [M[int(b)][int(a)] if np.isfinite(a) else zemin for a, b in zip(d["_tx"], d["_ty"])]
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([0.04, 0.2, 0.92, 0.76])
    d.plot(ax=ax, color=renkler, edgecolor=zemin, linewidth=0.6 * olcek)
    ax.set_aspect("equal")
    ax.set_axis_off()
    L = 0.15 * min(win, hin)
    lx = fig.add_axes([0.05, 0.03, L / win, L / hin])
    lx.set_axis_off()
    for i in range(3):
        for j in range(3):
            kose = np.array([[j, i], [j + 1, i], [j + 1, i + 1], [j, i + 1]], float)
            c, s = math.cos(math.radians(45)), math.sin(math.radians(45))
            kose = (kose - 1.5) @ np.array([[c, s], [-s, c]])
            lx.add_patch(_Pg(kose, closed=True, facecolor=M[i][j], edgecolor=zemin, lw=0.8))
    lx.set_xlim(-2.2, 2.2)
    lx.set_ylim(-2.2, 2.2)
    lx.set_aspect("equal")
    fig.text(0.985, 0.01, ATIF, ha="right", va="bottom", fontsize=3.0 * olcek, color="#8a8579").set_gid("atif")
    hedef = f"{_ck(alan or 'genel', 'poster')}/{(ad or ('iki_' + x + '_' + y)).replace('%', 'yuzde')}_{palet}_{format}"
    _kaydet(fig, hedef, zemin, onizleme)
    r = d[[x, y]].corr(method="spearman").iloc[0, 1]
    print(f"İki değişkenli harita: {x} (yatay eksen) × {y} (düşey eksen), tertiller; Spearman ρ = {r:+.2f}. "
          f"Lejant (45° dönük kare): üst köşe ikisi de yüksek, alt köşe ikisi de düşük, sağ köşe yalnız {x}, "
          f"sol köşe yalnız {y} yüksek. {hedef}.png")
    return d.drop(columns=["_tx", "_ty"]), hedef


# ---------------------------------------------------------------- sokak ağında yürüme mesafesi
AG_PALET = {"gece": ("#10131a", ["#fff1c1", "#f6b04a", "#d9603b", "#8b2f5a", "#3b2a63"]),
            "kagit": ("#efe9dc", ["#141317", "#3f3a4d", "#7a6f88", "#b4a9b4", "#d9d0c8"]),
            "deniz": ("#0f2a36", ["#e9f5db", "#97d3a0", "#3f9f9a", "#2a6f8f", "#244a6b"])}


def ag_mesafe(alan, yer, dist, kaynak=None, esikler=(250, 500, 1000, 1500, 2500), palet="gece", format="ig",
              kenar=0.0, onizleme=True):
    """Sokak ağında yürüme mesafesi haritası: her sokak parçası kaynağa (varsayılan merkez) ağ mesafesine göre
    bantlarla renklenir (eşikler MPYY Madde 12 mesafeleriyle uyumlu); yazısız. → poster yolu
    kaynak: (enlem, boylam) — ör. bir okul, park ya da meydan."""
    import networkx as nx
    from scipy.spatial import cKDTree
    from matplotlib.collections import LineCollection as _LC
    from matplotlib.colors import ListedColormap, BoundaryNorm
    zemin, renkler = AG_PALET[palet] if isinstance(palet, str) else palet
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6
    k = kenar * min(win, hin)
    ax_w, ax_h = win - 2 * k, hin - 2 * k
    x0, x1, y0, y1, crs = _pencere(yer, dist, ax_w / ax_h)
    G, ids, xy = _ag(alan, yer, dist, crs)
    from pyproj import Transformer
    la, lo = kaynak or konum(yer)
    sx, sy = Transformer.from_crs(4326, crs, always_xy=True).transform(lo, la)
    # kaynak, ağın en büyük bağlı parçasına oturtulur: kapalı site/kampüs içi yollar kent ağından kopuk olabilir
    buyuk = max(nx.connected_components(G), key=len)
    sec = np.array([n in buyuk for n in ids])
    adaylar = [n for n, s_ in zip(ids, sec) if s_]
    mesafe_, i_ = cKDTree(xy[sec]).query([sx, sy])
    kok = adaylar[int(i_)]
    yakin_ = cKDTree(xy).query([sx, sy])
    if ids[int(yakin_[1])] not in buyuk:
        print(f"Kaynağa en yakın yol kent ağından kopuk (kapalı alan olabilir); kaynak {mesafe_:.0f} m ötedeki ana ağa "
              "taşındı.")
    d = nx.single_source_dijkstra_path_length(G, kok, cutoff=esikler[-1] * 1.2, weight="length")
    konum_ = dict(zip(ids, map(tuple, xy)))
    seg, deg = [], []
    for u, v, veri in G.edges(data=True):
        g = veri.get("geometry")
        cz = np.asarray(g.coords) if g is not None else np.array([konum_[u], konum_[v]])
        du, dv = d.get(u, np.inf), d.get(v, np.inf)
        if g is not None and np.hypot(*(cz[0] - np.asarray(konum_[u]))) > np.hypot(*(cz[0] - np.asarray(konum_[v]))):
            du, dv = dv, du                                  # geometri v'den başlıyorsa
        if not (np.isfinite(du) or np.isfinite(dv)):
            seg.append(cz)
            deg.append(np.inf)
            continue
        L = np.concatenate([[0], np.cumsum(np.hypot(np.diff(cz[:, 0]), np.diff(cz[:, 1])))])
        top = max(L[-1], 1e-9)
        for i in range(len(cz) - 1):                     # parça başına: iki uçtan en kısa varış
            m = (L[i] + L[i + 1]) / 2
            seg.append(cz[i:i + 2])
            deg.append(min(du + m, dv + (top - m)))
    deg = np.array(deg)
    fig = Figure(figsize=(win, hin), facecolor=zemin)
    ax = fig.add_axes([k / win, k / hin, ax_w / win, ax_h / hin])
    ax.set_facecolor(zemin)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.set_axis_off()
    uzak = ~np.isfinite(deg) | (deg > esikler[-1])
    soluk = _karis(zemin, renkler[-1], 0.35)
    lc = _LC([s_ for s_, u_ in zip(seg, uzak) if u_], colors=soluk, linewidths=0.35 * olcek, zorder=1)
    lc.set_gid("erisilemeyen")
    ax.add_collection(lc)
    sinir = [0] + list(esikler)
    cm = ListedColormap(renkler[:len(esikler)])
    norm = BoundaryNorm(sinir, cm.N)
    yakin = ~uzak
    lc = _LC([s_ for s_, u_ in zip(seg, yakin) if u_], array=deg[yakin], cmap=cm, norm=norm,
             linewidths=0.9 * olcek, capstyle="round", zorder=2)
    lc.set_gid("mesafe_bantlari")
    ax.add_collection(lc)
    ax.plot([sx], [sy], "o", ms=3.2 * olcek, color=renkler[0], mec=zemin, mew=0.6 * olcek, zorder=3)
    fig.text(1 - (k / win) - 0.012, (k / hin) + 0.008, ATIF, ha="right", va="bottom", fontsize=3.2 * olcek,
             color=_karis(zemin, renkler[-1], 0.8), alpha=0.85).set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_agmesafe_{la:.4f}_{lo:.4f}_{pal}_{format}"
    _kaydet(fig, ad, zemin, onizleme)
    uz = np.array([np.hypot(*(s_[1] - s_[0])) for s_ in seg])
    print("Ağ üzerinde erişilen sokak uzunluğu (km): " + ", ".join(
        f"≤{e} m: {uz[np.isfinite(deg) & (deg <= e)].sum() / 1000:.1f}" for e in esikler) + f" → {ad}.png")
    return ad


def golge_matrisi(alan, yer, dist, tarihler=("03-21", "06-21", "12-21"), saatler=("09:00", "12:00", "15:00"),
                  yil=None, utc_fark=3, palet="maket", format="kare", kat_m=3.0, onizleme=True):
    """Gölge etüdü paftası: satırlar tarih (varsayılan ekinoks, yaz ve kış gündönümü), sütunlar saat; her panel aynı
    ölçekte binalar ve o anın gölgeleri (yazısız; mimari gölge etüdü düzeni). → pafta yolu"""
    from matplotlib.collections import PolyCollection, LineCollection as _LC
    p = _palet(palet)
    yil = yil or pd.Timestamp.now().year
    lat, lon = konum(yer)
    x0, x1, y0, y1, crs = _pencere(yer, dist, 1.0)
    b, yol, su = _gorsel_katmanlar(alan, yer, dist, crs, kat_m)
    w, h, birim = FORMATLAR[format]
    win, hin = (w / 300, h / 300) if birim == "px" else (w / 25.4, h / 25.4)
    olcek = min(win, hin) / 3.6 / 2.2
    m, g = 0.07 * win, 0.025 * win
    sutun, satir = len(saatler), len(tarihler)
    boy = min((win - 2 * m - (sutun - 1) * g) / sutun, (hin - 2 * m - (satir - 1) * g) / satir)
    ox = (win - sutun * boy - (sutun - 1) * g) / 2
    oy = (hin - satir * boy - (satir - 1) * g) / 2
    fig = Figure(figsize=(win, hin), facecolor=p["zemin"])
    renk_golge = _karis(p["zemin"], p["golge"], p["golge_a"])
    binalar = [np.asarray(q.exterior.coords) for q in b.geometry] if len(b) else []
    yol_seg, yol_gen = [], []
    if len(yol):
        for q, w_ in zip(yol.geometry, _yol_genislik(yol, olcek)):
            for r_ in getattr(q, "geoms", [q]):
                yol_seg.append(np.asarray(r_.coords))
                yol_gen.append(w_)
    su_poli = [np.asarray(q.exterior.coords) for gg in (su.geometry if len(su) else []) for q in getattr(gg, "geoms", [gg])
               if q.geom_type == "Polygon"]
    tablo = []
    for i, t_ in enumerate(tarihler):
        for j, saat in enumerate(saatler):
            tarih = pd.Timestamp(f"{yil}-{t_}")
            yk, az, _ = gunes_konumu(lat, lon, [_yerel_saat_utc(tarih, saat, utc_fark)])
            yk, az = float(yk[0]), float(az[0])
            ax = fig.add_axes([(ox + j * (boy + g)) / win, 1 - (oy + (i + 1) * boy + i * g) / hin, boy / win, boy / hin])
            ax.set_gid(f"panel_{t_}_{saat.replace(':', '')}")
            ax.set_facecolor(p["zemin"])
            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_color(_karis(p["zemin"], p["golge"], 0.25))
                sp.set_linewidth(0.4 * olcek)
            if su_poli:
                ax.add_collection(PolyCollection(su_poli, facecolors=p["su"], edgecolors="none", zorder=1))
            if yol_seg:
                ax.add_collection(_LC(yol_seg, colors=p["yol"], linewidths=yol_gen, capstyle="round", zorder=2))
            if yk > 0 and len(b):
                gol = [np.asarray(q.exterior.coords) for q in _golge_poligonlari(b, yk, az)
                       if q is not None and q.geom_type == "Polygon"]
                pc = PolyCollection(gol, facecolors=renk_golge, edgecolors="none", zorder=3)
                pc.set_gid("golgeler")
                ax.add_collection(pc)
            if binalar:
                ax.add_collection(PolyCollection(binalar, facecolors=p["bina"], edgecolors="none", zorder=4))
            tablo.append({"tarih": t_, "saat": saat, "yukseklik_aci": round(yk, 1), "azimut": round(az, 1),
                          "golge_boyu_10m": round(10 / math.tan(math.radians(yk)), 1) if yk > 0 else None})
    fig.text(1 - m / win, m / hin * 0.45, ATIF, ha="right", va="center", fontsize=6.5 * olcek * 2.2 / 2,
             color=p["atif"], alpha=0.85).set_gid("atif")
    pal = palet if isinstance(palet, str) else "ozel"
    ad = f"{_ck(alan, 'poster')}/{alan}_{dist}_golge_matrisi_{pal}_{format}"
    _kaydet(fig, ad, p["zemin"], onizleme)
    t = pd.DataFrame(tablo)
    t.to_csv(f"{_ck(alan, 'tablo')}/{alan}_{dist}_golge_matrisi.csv", index=False, encoding="utf-8-sig")
    print("Gölge etüdü (satır: tarih, sütun: yerel saat; 10 m binanın gölge boyu):")
    print(t.pivot(index="tarih", columns="saat", values="golge_boyu_10m").to_string())
    print(f"→ {ad}.svg | .pdf | .png")
    print("⚠", GOLGE_GORSEL_NOT)
    return ad


# ================================================================ ÜRÜN HATTI: satışa hazır dijital baskı paketleri
# Yalnız ticari kullanıma açık veri kullanılır: OpenStreetMap (ODbL; atıf zorunlu) ve WSF Evolution (CC BY 4.0). Esri uydu görüntüsü girmez.
URUN_ATIF = "Map data © OpenStreetMap contributors (ODbL), openstreetmap.org/copyright · WSF Evolution © DLR (CC BY 4.0), modified"
URUN_BOY = ("24x36", "18x24", "16x20", "11x14", "A2")    # beş çerçeve oranı: 2:3, 3:4, 4:5, 11:14, ISO
URUN_SINIR_MB = 20.0                                     # pazar yerinin dosya başına sınırı (Etsy: 5 dosya, her biri en çok 20 MB)
YIL_PALET = {
    "gece": {"zemin": "#131a26", "yol": "#1d2736", "atif": "#8c97a8", "var": "#efe3c8", "yeni": "#f0a63a", "sonra": "#2a3649"},
    "kagit": {"zemin": "#f2ede2", "yol": "#e5dece", "atif": "#7b7263", "var": "#20262e", "yeni": "#c8472b", "sonra": "#d9d1c0"},
    "cini": {"zemin": "#0f4a52", "yol": "#175a62", "atif": "#a5c6c4", "var": "#f3ead6", "yeni": "#f2b84b", "sonra": "#22666d"}}
URUN_TUR = {
    "yil": {"palet": YIL_PALET, "baslik": "{kent} Map {yil} Print, City the Year You Were Born, Birth Year Gift, Printable Wall Art, Digital Download",
            "etiket": ["{kent} map", "{kent} print", "{kent} wall art", "{kent} gift", "{kent} poster", "born in {yil}", "{yil} birthday gift", "birth year map",
                       "city map print", "hometown gift", "printable map", "housewarming gift", "map wall art", "modern map art", "digital download", "urban growth map"],
            "anlat": "{kent} around {yil}. The strongest colour marks today's buildings on land that was already built up by {yil}; the accent colour marks land that was being built on "
                     "around {yil}; everything the city added later stays in the background."},
    "yas": {"palet": YAS_PALET, "baslik": "{kent} City Growth Map Print, Every Building Coloured by Era, Printable Wall Art, Architecture Gift, Digital Download",
            "etiket": ["{kent} map", "{kent} print", "{kent} wall art", "{kent} gift", "{kent} poster", "city growth map", "architecture gift", "urban planner gift",
                       "city map print", "building age map", "printable map", "housewarming gift", "map wall art", "data art print", "digital download", "hometown gift"],
            "anlat": "How {kent} grew. Every building takes the colour of the period in which its land was first built on: up to 1985, then through the 1990s and 2000s to 2015."}}


def _urun_ciz(alan, yer, dist, tur, palet, format, yil=None):
    """Satış tasarımını verilen ölçüde çizer (yazısız; yalnız zorunlu atıf) → fig."""
    p = URUN_TUR[tur]["palet"][palet]
    fig, ax, _p, crs, olcek = _tuval(yer, dist, format, p["zemin"])
    b, yol, _su = _gorsel_katmanlar(alan, yer, dist, crs)
    y = _yil_nokta(yerlesim_yili(alan, yer, dist), b.geometry.centroid.x, b.geometry.centroid.y)
    if tur == "yil":
        renk = np.where(y <= yil, p["var"], p["sonra"]).astype(object)      # tarihsiz bina (2015 sonrası) arka planda kalır
        if yil > 1985:                                                       # 1985 ilk yıl: o yıla ait artış bilinmez
            renk[(y <= yil) & (y > yil - 2)] = p["yeni"]
        q = {**p, "bina": p["sonra"]}
    else:
        renk, q = [p["donem"].get(int(k), p["bina"]) for k in _donem(y)], p
    _kent_ciz(ax, b, yol, q, olcek, list(renk))
    _atif_yaz(fig, URUN_ATIF, p["atif"], olcek * 0.72)
    return fig


def _resim(fig, dpi):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from PIL import Image
    fig.set_dpi(dpi)
    t = FigureCanvasAgg(fig)
    t.draw()
    return Image.fromarray(np.asarray(t.buffer_rgba())[..., :3].copy())


def _jpg_yaz(im, yol, dpi, sinir_mb=URUN_SINIR_MB):
    """Sınırın altına inene kadar önce sıkıştırmayı, sonra çözünürlüğü düşürür → (MB, dpi)."""
    from PIL import Image, ImageCms
    import io
    renk = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    while True:
        for nit in (94, 90, 86, 82):
            t = io.BytesIO()
            im.save(t, "JPEG", quality=nit, subsampling=0, dpi=(dpi, dpi), icc_profile=renk)
            if t.tell() < 0.97 * sinir_mb * 1e6:
                _guvenli_yaz(yol, lambda g: open(g, "wb").write(t.getvalue()))
                return t.tell() / 1e6, dpi
        yeni = int(dpi * 0.85)
        im = im.resize((round(im.width * yeni / dpi), round(im.height * yeni / dpi)), Image.LANCZOS)
        dpi = yeni


def _duvar(im, boy=2000):
    """Vitrin görseli: baskı, duvarda ince çerçevede."""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = boy, int(boy * 1.25)
    g = np.linspace(0, 1, H)[:, None, None]
    d = np.array([226, 222, 214.0]) * (1 - g) + np.array([206, 201, 192.0]) * g
    duv = Image.fromarray(np.broadcast_to(d, (H, W, 3)).astype("uint8"))
    h = int(H * 0.70)
    w = int(h * im.width / im.height)
    ky = int(0.012 * W)
    ps = int(0.05 * W)                                   # paspartu
    tw, th = w + 2 * (ps + ky), h + 2 * (ps + ky)
    x, y = (W - tw) // 2, int((H - th) * 0.45)
    k = 4
    gol = Image.new("L", (W // k, H // k), 0)
    ImageDraw.Draw(gol).rectangle([(x + 0.012 * W) / k, (y + 0.022 * W) / k, (x + tw + 0.012 * W) / k, (y + th + 0.022 * W) / k], fill=120)
    gol = gol.filter(ImageFilter.GaussianBlur(0.014 * W / k)).resize((W, H), Image.BILINEAR)
    duv.paste((60, 54, 46), (0, 0), gol)
    c = ImageDraw.Draw(duv)
    c.rectangle([x, y, x + tw, y + th], fill="#2b2622")
    c.rectangle([x + ky, y + ky, x + tw - ky, y + th - ky], fill="#faf8f3")
    duv.paste(im.resize((w, h), Image.LANCZOS), (x + ky + ps, y + ky + ps))
    return duv


URUN_MARKA = {"batman": "DC Comics markası; ilan kaldırılabilir"}      # adı tescilli markayla çakışan kentler: ilan otomatik taramaya takılır


def _sade_ad(kent, ayrac=""):
    import unicodedata
    a = "".join(q for q in unicodedata.normalize("NFKD", kent.replace("ı", "i")) if q.isascii() and (q.isalnum() or q in " -"))
    return _re.sub(r"[ -]+", ayrac, a.strip()).lower()[:30]


def ilan_metni(kent, tur="yil", yil=None, boylar=None):
    """Satış ilanının başlığı (≤140), etiketleri (13 adet, ≤20 karakter) ve açıklaması → sözlük. İngilizce; yalnız dosyada gerçekten olanı söyler."""
    t = URUN_TUR[tur]
    f = lambda q: q.format(kent=kent, yil=yil)
    bas = f(t["baslik"])
    while len(bas) > 140:
        bas = bas.rsplit(", ", 1)[0]
    et = [e for e in dict.fromkeys(f(q).lower() for q in t["etiket"]) if len(e) <= 20][:13]
    bo = {"24x36": "24x36 in (2:3; also 20x30, 16x24, 12x18, 8x12)", "18x24": "18x24 in (3:4; also 12x16, 9x12, 6x8)",
          "16x20": "16x20 in (4:5; also 8x10)", "11x14": "11x14 in", "A2": "A2 (ISO; also A3, A4, A5)"}
    ac = [f(t["anlat"]), "", "WHAT YOU GET", "High-resolution JPG files, one for each frame ratio:"]
    ac += [f"- {bo[b]}" + (f", {boylar[b]} dpi" if isinstance(boylar, dict) else "") for b in (boylar or URUN_BOY)]
    ac += ["", "This is a digital download. No physical item is shipped. The map carries no title, so it suits any room; a small data credit is printed in the corner.",
           "", "ABOUT THE DATA",
           "Building outlines are today's OpenStreetMap data. Dates come from a satellite record of when land was first built up (1985 to 2015, 30 m resolution). "
           "They describe the land, not the construction permit of a single building, and can be off by a few years.",
           "", "Personal use. Map data © OpenStreetMap contributors, available under the Open Database Licence: openstreetmap.org/copyright. "
           "Settlement years: World Settlement Footprint Evolution © DLR, CC BY 4.0, resampled and recoloured."]
    return {"baslik": bas, "etiketler": et, "aciklama": "\n".join(ac)}


def urun_uygun(alan, yer, dist=3000, tur="yil", yil=None):
    """Bu kent satılacak nitelikte bir harita verir mi? → (uygun, ölçüler, gerekçe). Eksik çizilmiş ya da tek dönemlik kent elenir."""
    b = getir(alan, yer, dist, "bina")
    tm = _osm_tamlik(alan, yer, dist)
    crs = _kare_m(yer, dist)[1]
    c = b.to_crs(crs).representative_point()
    y = _yil_nokta(yerlesim_yili(alan, yer, dist), c.x, c.y)
    d = _donem(y)
    pay = np.bincount(d[d > 0], minlength=6)[1:] / max((d > 0).sum(), 1)
    cesit = float(np.exp(-(pay[pay > 0] * np.log(pay[pay > 0])).sum())) if pay.sum() else 0.0      # etkin dönem sayısı
    o = {"bina": len(b), "tamlik": round(tm, 2), "etkin_donem": round(cesit, 1)}
    ned = []
    if len(b) < 1500:
        ned.append(f"yalnız {len(b)} bina")
    if tm < 0.8:
        ned.append(f"bina haritası eksik (%{100 * tm:.0f})")
    if tur == "yas" and cesit < 2.2:
        ned.append(f"renk çeşidi az ({cesit:.1f} etkin dönem)")
    if tur == "yil":
        o["o_yil_var"] = round(float(np.mean(y <= yil)), 2)
        if not 0.12 <= o["o_yil_var"] <= 0.92:
            ned.append(f"{yil}'da binaların %{100 * o['o_yil_var']:.0f}'i var; karşıtlık zayıf")
    return not ned, o, "; ".join(ned)


def _urun_ad(kent, tur, yil, palet, dist):
    return "_".join(q for q in (_sade_ad(kent, "-"), tur, str(yil) if yil else "", palet, str(dist)) if q)


def urun_paketi(alan, yer, kent, dist=3000, tur="yil", yil=1990, palet=None, boylar=URUN_BOY, dpi=300, zorla=False, onizleme=True):
    """Satışa hazır dijital baskı paketi: beş çerçeve oranında JPG + vitrin görselleri + ilan metni + düzenlenebilir PDF → klasör yolu.

    kent: ilanda görünecek ad (İngilizce yazımıyla) · tur: "yil" (o yılki kent; 1985–2015) | "yas" (büyüme dönemleri)
    palet: yil → gece | kagit | cini; yas → tortu | deniz · Kaliteyi geçmeyen kent üretilmez (zorla=True ile üretilir).
    """
    import json
    if tur not in URUN_TUR:
        raise ValueError(f"tur: {', '.join(URUN_TUR)}")
    if tur == "yil" and not 1985 <= int(yil) <= 2015:
        raise ValueError("yil 1985–2015 arasında olmalı; uydu kaydı bu aralığı kapsar.")
    pl = URUN_TUR[tur]["palet"]
    palet = palet or next(iter(pl))
    if palet not in pl:
        raise ValueError(f"palet: {', '.join(pl)}")
    yil = int(yil) if tur == "yil" else None
    iyi, olcu, neden = urun_uygun(alan, yer, dist, tur, yil)
    if not iyi and not zorla:
        raise ValueError(f"{kent} bu ürüne uygun değil: {neden}")
    kok = _urun_ad(kent, tur, yil, palet, dist)
    kl = f"{_ck(alan, 'urun')}/{kok}"
    for q in ("satis", "vitrin"):
        os.makedirs(f"{kl}/{q}", exist_ok=True)
    kayit, ana = {}, None
    for bo in boylar:
        fig = _urun_ciz(alan, yer, dist, tur, palet, bo, yil)
        im = _resim(fig, dpi)
        mb, d_ = _jpg_yaz(im, f"{kl}/satis/{kok}_{bo}.jpg", dpi)
        kayit[bo] = {"mb": round(mb, 1), "dpi": d_}
        if ana is None or bo == "18x24":
            ana = im
        if bo == boylar[-1]:
            fig.savefig(f"{kl}/{kok}_{bo}_duzenlenebilir.pdf", facecolor=pl[palet]["zemin"])
        del fig, im
    from PIL import Image
    v = f"{kl}/vitrin/{kok}"
    _duvar(ana).save(f"{v}_1_duvar.jpg", quality=90)
    k = ana.copy()
    k.thumbnail((2000, 2700), Image.LANCZOS)
    k.save(f"{v}_2_tam.jpg", quality=90)
    n = min(2000, ana.width, ana.height)                 # en yoğun köşe değil, tam orta: gerçek baskı ayrıntısı
    ana.crop(((ana.width - n) // 2, (ana.height - n) // 2, (ana.width + n) // 2, (ana.height + n) // 2)).save(f"{v}_3_ayrinti.jpg", quality=90)
    ilan = ilan_metni(kent, tur, yil, {q: kayit[q]["dpi"] for q in boylar})
    _guvenli_yaz(f"{kl}/ilan.txt", lambda g: open(g, "w", encoding="utf-8").write(
        "BAŞLIK\n" + ilan["baslik"] + "\n\nETİKETLER\n" + ", ".join(ilan["etiketler"]) + "\n\nAÇIKLAMA\n" + ilan["aciklama"] + "\n"))
    _guvenli_yaz(f"{kl}/paket.json", lambda g: open(g, "w", encoding="utf-8").write(json.dumps(
        {"kent": kent, "tur": tur, "yil": yil, "palet": palet, "dist": dist, "yer": list(yer), "surum": SURUM, "olculer": olcu, "dosyalar": kayit, "ilan": ilan},
        ensure_ascii=False, indent=1)))
    sorun = urun_denetimi(kl)
    print(f"{kent} · {tur}{' ' + str(yil) if yil else ''} · {palet}: " + ", ".join(f"{q} {w['mb']} MB/{w['dpi']} dpi" for q, w in kayit.items()) +
          (" · denetim geçti" if not sorun else " · ⚠ " + "; ".join(sorun)))
    if onizleme:
        try:
            from IPython.display import Image as _I, display
            display(_I(f"{v}_1_duvar.jpg", width=360))
        except Exception:
            pass
    return kl


def urun_denetimi(klasor):
    """Paketi yayından önce denetler: dosya sayısı, boyut, çözünürlük, oran, renk profili, ad ve ilan sınırları → sorun listesi (boşsa hazır)."""
    import json
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    s_ = []
    try:
        k = json.load(open(f"{klasor}/paket.json", encoding="utf-8"))
    except Exception:
        return ["paket yarım kalmış; yeniden üretin"]
    f = sorted(q for q in os.listdir(f"{klasor}/satis") if q.endswith(".jpg"))
    if len(f) != len(k["dosyalar"]):
        s_.append(f"{len(k['dosyalar'])} dosya beklenirken {len(f)} var")
    if len(f) > 5:
        s_.append("5 dosyadan fazla")
    for q in f:
        y = f"{klasor}/satis/{q}"
        if os.path.getsize(y) > URUN_SINIR_MB * 1e6:
            s_.append(f"{q} {URUN_SINIR_MB:.0f} MB sınırını aşıyor")
        if len(q) > 70:
            s_.append(f"{q}: ad 70 karakterden uzun")
        try:
            with Image.open(y) as im:
                bo = q[:-4].rsplit("_", 1)[1]
                w, h, _ = FORMATLAR[bo]
                d = im.width / (w / 25.4)
                if d < 145:
                    s_.append(f"{bo} yalnız {d:.0f} dpi; baskıda bulanık çıkar")
                if abs(im.width / im.height - w / h) > 0.003:
                    s_.append(f"{bo} oranı bozuk")
                if not im.info.get("icc_profile"):
                    s_.append(f"{bo} renk profilsiz")
        except Exception as ex:
            s_.append(f"{q} açılmıyor ({type(ex).__name__})")
    i = k["ilan"]
    if len(i["baslik"]) > 140 or len(i["etiketler"]) > 13 or any(len(e) > 20 for e in i["etiketler"]):
        s_.append("ilan metni sınırı aşıyor")
    if len(i["etiketler"]) < 13:
        s_.append(f"etiket {len(i['etiketler'])}/13")
    if _sade_ad(k["kent"]) in URUN_MARKA:
        s_.append(f"kent adı marka riski taşıyor: {URUN_MARKA[_sade_ad(k['kent'])]}")
    if "openstreetmap.org/copyright" not in i["aciklama"]:
        s_.append("veri atfı ilanda yok")
    return s_


def urun_hatti(kentler, dist=3000, tur="yil", yillar=(1985, 1990, 1995, 2000), palet=None, boylar=URUN_BOY, dpi=300):
    """Çok kentli üretim: veriyi indirir, uygun olmayanı eler, paketleri yapar, ortak kataloğa yazar → tablo.

    kentler: {"Austin": (30.2672, -97.7431), ...} · Yarıda kesilirse yeniden çalıştırın; biten paketler atlanır, bir kentin hatası ötekileri durdurmaz.
    """
    import gc, json
    sat = []
    for kent, yer in kentler.items():
        sade = _sade_ad(kent)
        for y in (yillar if tur == "yil" else (None,)):
            d = {"kent": kent, "tur": tur, "yil": y, "durum": "", "klasor": "", "not": ""}
            try:
                iyi, olcu, neden = urun_uygun(sade, yer, dist, tur, y)
                d.update(olcu)
                if not iyi:
                    d.update({"durum": "elendi", "not": neden})
                else:
                    pl = palet or next(iter(URUN_TUR[tur]["palet"]))
                    kl = f"{_ck(sade, 'urun')}/{_urun_ad(kent, tur, y, pl, dist)}"
                    try:
                        bitti = set(json.load(open(f"{kl}/paket.json", encoding="utf-8"))["dosyalar"]) == set(boylar) and not urun_denetimi(kl)
                    except Exception:
                        bitti = False
                    if not bitti:
                        urun_paketi(sade, yer, kent, dist, tur, y or 1990, pl, boylar, dpi, onizleme=False)
                    sorun = urun_denetimi(kl)
                    d.update({"durum": "hazır" if not sorun else "sorunlu", "klasor": kl, "not": "; ".join(sorun)})
            except Exception as ex:
                d.update({"durum": "hata", "not": f"{type(ex).__name__}: {ex}"[:160]})
            sat.append(d)
            gc.collect()
        bellek_temizle()
    t = pd.DataFrame(sat)
    kat = f"{CIKTI}/urun_katalogu.csv"
    if os.path.exists(kat):
        t = pd.concat([pd.read_csv(kat, encoding="utf-8-sig"), t]).drop_duplicates(["kent", "tur", "yil"], keep="last")
    _guvenli_yaz(kat, lambda g: t.to_csv(g, index=False, encoding="utf-8-sig"))
    y_ = pd.DataFrame(sat)
    print("\n" + y_.drop(columns="klasor").to_string(index=False))
    print(f"\nHazır {int((y_['durum'] == 'hazır').sum())} paket · elenen {int((y_['durum'] == 'elendi').sum())} · hata {int((y_['durum'] == 'hata').sum())} · katalog: {kat}")
    return y_
