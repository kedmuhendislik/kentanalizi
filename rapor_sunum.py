"""kentanalizi teknik raporu: hesap sonuçlarını A4 düzeninde, numaralı şekil ve çizelgelerle belgeye çevirir.

kentanalizi.rapor() tarafından çağrılır. HTML her zaman, PDF weasyprint kuruluysa üretilir.
"""
import base64
import datetime as dt
import html as H
import io
import math
import os

import geopandas as gpd
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap, LightSource, ListedColormap, BoundaryNorm
from matplotlib.figure import Figure

FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fontlar")
VURGU = "#1e6a62"
AYLAR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


# ---------------------------------------------------------------- biçim
def s(v, d=0):
    """Türkçe sayı: 1234.5 → 1.234,5"""
    if v is None or (isinstance(v, (float, np.floating)) and not np.isfinite(v)):
        return "–"
    return f"{float(v):,.{d}f}".replace(",", "\0").replace(".", ",").replace("\0", ".").replace("-", "−")


def e(t):
    return H.escape(str(t))


def y(v, d=0, hal=""):
    """Yüzde + iyelik eki: 12 → %12'si; hal='de' → %12'sinde; hal='i' → %12'sini"""
    m = s(v, d)
    son = m.replace(".", "").split(",")[-1]
    tek = {"1": "i", "2": "si", "3": "ü", "4": "ü", "5": "i", "6": "sı", "7": "si", "8": "i", "9": "u"}
    onl = {"1": "u", "2": "si", "3": "u", "4": "ı", "5": "si", "6": "ı", "7": "i", "8": "i", "9": "ı"}
    if son[-1] != "0":
        ek = tek[son[-1]]
    elif len(son) > 2 and son.endswith("00"):
        ek = "ü"
    elif len(son) > 1:
        ek = onl[son[-2]]
    else:
        ek = "ı"
    ince = ek[-1] in "iü"
    ek += {"": "", "de": "nde" if ince else "nda", "i": "n" + ek[-1]}[hal]
    return f"%{m}'{ek}"


def _font_css():
    kural = []
    for aile, dosya, ag, stil in (("RaporMetin", "RaporMetin-Regular", 400, "normal"), ("RaporMetin", "RaporMetin-Bold", 700, "normal"),
                                  ("RaporMetin", "RaporMetin-Italic", 400, "italic"), ("RaporBaslik", "RaporBaslik-Regular", 400, "normal"),
                                  ("RaporBaslik", "RaporBaslik-Bold", 700, "normal")):
        yol = f"{FONT}/{dosya}.ttf"
        if os.path.exists(yol):
            with open(yol, "rb") as f:
                b = base64.b64encode(f.read()).decode()
            kural.append(f"@font-face{{font-family:{aile};font-weight:{ag};font-style:{stil};src:url(data:font/ttf;base64,{b})}}")
    return "".join(kural)


CSS = """
@page{size:A4;margin:24mm 20mm 22mm 20mm;
 @top-left{content:string(belge);font:8pt RaporBaslik;color:#666}
 @top-right{content:string(bolum);font:8pt RaporBaslik;color:#666}
 @bottom-right{content:counter(page);font:8.5pt RaporBaslik;color:#222}}
@page kapak{margin:0;@top-left{content:none}@top-right{content:none}@bottom-right{content:none}}
*{box-sizing:border-box}
html{font:10pt/1.5 RaporMetin,Georgia,serif;color:#1b1b1b;background:#fff;hyphens:manual}
body{margin:0}
h1,h2,h3,th,td,figcaption,caption,.et,.lj,.kunye{font-family:RaporBaslik,'Segoe UI',sans-serif}
.belge{string-set:belge content();position:absolute;width:0;height:0;overflow:hidden}
.kapak{page:kapak;position:relative;width:210mm;height:297mm;overflow:hidden;break-after:page}
.kapak img{position:absolute;left:0;top:0;width:210mm;height:210mm}
.kapak .alt{position:absolute;left:20mm;right:20mm;top:219mm}
.kapak h1{font-size:27pt;line-height:1.1;font-weight:700;margin:0 0 2mm;letter-spacing:-.3pt}
.kapak .alt p{font:11.5pt/1.4 RaporBaslik,sans-serif;margin:0 0 7mm;color:#333}
.kapak .kunye{width:100%;border-collapse:collapse;font-size:8.8pt}
.kapak .kunye td{padding:0 6mm 0 0;vertical-align:top;border:0;width:25%}
.kapak .kunye b{display:block;font-weight:400;color:#6a6a6a}
.kapak .kay{position:absolute;right:20mm;bottom:8mm;font:7pt RaporBaslik,sans-serif;color:#777}
h2{string-set:bolum content();font-size:16.5pt;line-height:1.2;font-weight:700;margin:11mm 0 4mm;break-after:avoid}
section.yeni>h2{break-before:page;margin-top:0}
h3{font-size:11pt;font-weight:700;margin:6mm 0 1.5mm;break-after:avoid}
p{margin:0 0 2.8mm;orphans:3;widows:3}
ul{margin:0 0 3mm;padding-left:4.5mm}li{margin:0 0 1.2mm}
table{border-collapse:collapse;width:100%;font-size:8.4pt;line-height:1.35;margin:0 0 5mm;border-top:.9pt solid #1b1b1b;border-bottom:.9pt solid #1b1b1b}
caption{caption-side:top;text-align:left;font-size:8.6pt;color:#1b1b1b;padding:3mm 0 1.6mm;break-after:avoid}
caption b,figcaption b{font-weight:700}
th{font-weight:700;text-align:left;vertical-align:bottom;border-bottom:.5pt solid #1b1b1b;padding:1.3mm 2.5mm 1.3mm 0}
td{vertical-align:top;padding:1.1mm 2.5mm 1.1mm 0;border-bottom:.3pt solid #cfcfcf}
tr:last-child td{border-bottom:0}tr{break-inside:avoid}thead{display:table-header-group}
.r{text-align:right;padding-right:3.5mm}th:last-child,td:last-child{padding-right:0}
figure{margin:3mm 0 5.5mm;break-inside:avoid}
figure img{display:block;width:100%}
figcaption{font-size:8.6pt;line-height:1.4;margin-top:1.8mm}
.ikili,.yan{display:table;width:100%;table-layout:fixed;break-inside:avoid;margin:3mm 0 5.5mm}
.ikili>div,.yan>div{display:table-cell;vertical-align:top}
.yan>div:first-child{padding-right:6mm}
.ikili{border-spacing:6mm 0;margin-left:-6mm;width:182mm}
sub{font-size:70%;line-height:0}
.ikili figure,.yan figure{margin:0}
.yan>div:first-child{width:122mm}
.dar{width:125mm}
.lj{font-size:8.2pt;line-height:1.3;margin:2mm 0 0;padding:0;list-style:none}
.lj li{margin:0 0 1.1mm;padding-left:6.5mm;position:relative}
.lj i{position:absolute;left:0;top:.7mm;width:4.4mm;height:2.6mm;display:block}
.lj i.cz{height:0;top:1.9mm;border-top-width:1.4pt;border-top-style:solid;background:none!important}
.yatay li{display:inline-block;margin-right:4mm}
.sk{font:7.8pt/1.2 RaporBaslik,sans-serif;margin-top:2mm}.sk .b{height:2.4mm}.sk .d{display:flex;justify-content:space-between;margin-top:.8mm}
.not{font-size:8.8pt;line-height:1.45;color:#444}
.oz td:first-child{font-weight:700;width:25mm;font-size:11pt;color:VURGU;white-space:nowrap}
.g{white-space:nowrap}
.kay td{font-size:7.9pt}
@media screen{body{max-width:190mm;margin:0 auto;padding:0 6mm 20mm}
 .kapak{width:auto;height:auto;overflow:visible;padding-bottom:8mm;border-bottom:1px solid #1b1b1b}
 .kapak img,.kapak .alt,.kapak .kay{position:static;width:100%;height:auto}.kapak .alt{margin-top:8mm}
 .kapak .kay{margin-top:5mm}}
@media screen and (max-width:640px){.ikili,.yan,.ikili>div,.yan>div,.yan>div:first-child,.dar{display:block;width:100%;margin-left:0;padding:0 0 5mm}.kapak .kunye td{display:block;width:100%;margin-bottom:2mm}
 table{display:block;overflow-x:auto}}
""".replace("VURGU", VURGU)


# ---------------------------------------------------------------- belge
class Belge:
    def __init__(self):
        self.g, self.nb, self.ns, self.nc, self.acik = [], 0, 0, 0, False

    def bolum(self, ad, yeni=False):
        if self.acik:
            self.g.append("</section>")
        self.nb += 1
        self.acik = True
        self.g.append(f"<section{' class=yeni' if yeni else ''}><h2>{self.nb}&ensp;{e(ad)}</h2>")

    def alt(self, ad):
        self.g.append(f"<h3>{e(ad)}</h3>")

    def p(self, t, sinif=None):
        self.g.append(f"<p{f' class={sinif}' if sinif else ''}>{t}</p>")

    def liste(self, m):
        self.g.append("<ul>" + "".join(f"<li>{x}</li>" for x in m) + "</ul>")

    def cizelge(self, baslik, basliklar, satirlar, sag=(), sinif=""):
        """basliklar: sütun adları; sag: sağa yaslı (sayısal) sütun sıraları."""
        self.nc += 1
        c = lambda i: " class=r" if i in sag else ""
        self.g.append(f"<table class='{sinif}'><caption><b>Çizelge {self.nc}.</b> {baslik}</caption><thead><tr>"
                      + "".join(f"<th{c(i)}>{x}</th>" for i, x in enumerate(basliklar)) + "</tr></thead><tbody>"
                      + "".join("<tr>" + "".join(f"<td{c(i)}>{x}</td>" for i, x in enumerate(r)) + "</tr>" for r in satirlar)
                      + "</tbody></table>")
        return self.nc

    def _fig(self, uri, baslik, lejant=""):
        self.ns += 1
        return f"<figure><img src='{uri}' alt=''>{lejant}<figcaption><b>Şekil {self.ns}.</b> {baslik}</figcaption></figure>"

    def sekil(self, uri, baslik, lejant="", dar=False):
        self.g.append(f"<div class={'dar' if dar else 'tam'}>{self._fig(uri, baslik, lejant)}</div>")

    def ikili(self, *sekiller):
        self.g.append("<div class=ikili>" + "".join(f"<div>{self._fig(*x)}</div>" for x in sekiller) + "</div>")

    def yan(self, uri, baslik, sag):
        self.g.append(f"<div class=yan><div>{self._fig(uri, baslik)}</div><div>{sag}</div></div>")

    def html(self):
        return "".join(self.g) + ("</section>" if self.acik else "")


def lejant(ogeler, yatay=False):
    return (f"<ul class='lj{' yatay' if yatay else ''}'>" + "".join(
        f"<li><i class='{'cz' if len(o) > 2 and o[2] == 'cizgi' else ''}' style='background:{o[0]};border-color:{o[0]}'></i>{o[1]}</li>"
        for o in ogeler) + "</ul>")


def skala(renkler, sol, orta, sag):
    return (f"<div class=sk><div class=b style='background:linear-gradient(to right,{','.join(renkler)})'></div>"
            f"<div class=d><span>{sol}</span><span>{orta}</span><span>{sag}</span></div></div>")


# ---------------------------------------------------------------- harita
class Harita:
    """Bütün rapor haritalarının ortak altlığı: yol, bina, su, demiryolu; çerçeve, ölçek çubuğu, kuzey oku."""

    def __init__(self, ka, alan, yer, dist):
        self.ka, self.dist = ka, dist
        self.kare, self.crs = ka._kare_m(yer, dist)
        self.x0, self.y0, self.x1, self.y1 = self.kare.bounds
        def al(k, turler):
            try:
                g = ka.getir(alan, yer, dist, k)
                return g[g.geom_type.isin(turler)].to_crs(self.crs) if len(g) else g
            except Exception:
                return gpd.GeoDataFrame(geometry=[], crs=self.crs)
        A, L = ["Polygon", "MultiPolygon"], ["LineString", "MultiLineString"]
        self.yol, self.ray = al("yol", L), al("demiryolu", L)
        self.su, self.dere = al("su", A), al("su", L)
        self.yesil, self.sanayi, self.tarim = al("yesil", A), al("sanayi", A), al("tarim", A)
        self.bina = ka._binalar_m(alan, yer, dist)[0]
        self.sinif = (self.yol["highway"].map(lambda v: ka.yol_sinifi(v[0] if isinstance(v, list) else v))
                      if len(self.yol) and "highway" in self.yol else pd.Series("sokak", index=self.yol.index))

    @staticmethod
    def _seg(g):
        return [np.asarray(q.coords)[:, :2] for x in g.geometry for q in getattr(x, "geoms", [x])]

    @staticmethod
    def _poli(g):
        return [np.asarray(q.exterior.coords)[:, :2] for x in g.geometry for q in getattr(x, "geoms", [x]) if q.geom_type == "Polygon"]

    def ac(self, boy=4.6):
        fig = Figure(figsize=(boy, boy), facecolor="white")
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(self.x0, self.x1)
        ax.set_ylim(self.y0, self.y1)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        for k in ax.spines.values():
            k.set_linewidth(0.8)
            k.set_color("#1b1b1b")
        self.k = boy / 4.6
        return fig, ax

    def poligon(self, ax, g, renk, z=2, alfa=1.0, kenar="none", kl=0):
        if len(g):
            ax.add_collection(PolyCollection(self._poli(g), facecolors=renk, edgecolors=kenar, linewidths=kl, alpha=alfa, zorder=z))

    def yollar(self, ax, renk="#1b1b1b", alfa=0.55, kalin=1.0, siniflar=("arter", "cadde"), z=6):
        for sn, w in (("sokak", 0.18), ("cadde", 0.4), ("arter", 0.95)):
            g = self.yol[self.sinif == sn] if sn in siniflar else []
            if len(g):
                ax.add_collection(LineCollection(self._seg(g), colors=renk, linewidths=w * kalin * self.k, alpha=alfa, zorder=z, capstyle="round"))

    def raylar(self, ax, renk="#1b1b1b", z=6):
        if len(self.ray):
            ax.add_collection(LineCollection(self._seg(self.ray), colors=renk, linewidths=0.7 * self.k, linestyles=(0, (4, 2)), zorder=z))

    def raster(self, ax, dizi, kapsam, **k):
        ax.imshow(dizi, extent=kapsam, zorder=1, interpolation=k.pop("interpolation", "nearest"), **k)
        ax.set_xlim(self.x0, self.x1)
        ax.set_ylim(self.y0, self.y1)

    def altlik(self, ax, renk="#e9e9e9"):
        self.poligon(ax, self.bina, renk, z=2)

    def bitir(self, fig, ax, olcek=True):
        if olcek:
            from matplotlib import font_manager as fm
            fp = f"{FONT}/RaporBaslik-Regular.ttf"
            fp = fm.FontProperties(fname=fp) if os.path.exists(fp) else None
            uz = min((v for v in (100, 200, 250, 500, 1000, 2000, 5000)), key=lambda v: abs(v - 2 * self.dist / 5))
            G = 2 * self.dist
            bx, by = self.x0 + 0.035 * G, self.y0 + 0.035 * G
            ax.add_patch(__import__("matplotlib").patches.Rectangle((self.x0, self.y0), uz + 0.07 * G, 0.092 * G, fc="white", ec="none", zorder=20))
            ax.plot([bx, bx + uz], [by, by], color="#1b1b1b", lw=1.6 * self.k, solid_capstyle="butt", zorder=21)
            ax.text(bx, by + 0.014 * G, f"{s(uz)} m" if uz < 1000 else f"{uz // 1000} km", fontsize=6.6 * self.k, fontproperties=fp, zorder=21, va="bottom") \
                .set_fontsize(6.6 * self.k)
            nx, ny = self.x1 - 0.04 * G, self.y1 - 0.095 * G
            ax.add_patch(__import__("matplotlib").patches.Rectangle((self.x1 - 0.08 * G, self.y1 - 0.12 * G), 0.08 * G, 0.12 * G, fc="white", ec="none", zorder=20))
            ax.fill([nx - 0.014 * G, nx, nx + 0.014 * G, nx], [ny, ny + 0.055 * G, ny, ny + 0.012 * G], color="#1b1b1b", zorder=21, lw=0)
            ax.text(nx, ny + 0.058 * G, "K", fontproperties=fp, zorder=21, ha="center", va="bottom").set_fontsize(6.4 * self.k)
        return uri(fig)

    def hex(self, hx, renk, etiket=None, yol=True, boy=4.6):
        fig, ax = self.ac(boy)
        self.altlik(ax, "#dcdcdc")
        g = hx.to_crs(self.crs)
        g.plot(ax=ax, color=list(renk), edgecolor="white", linewidth=0.35 * self.k, alpha=0.82, zorder=3)
        ax.set_xlim(self.x0, self.x1)
        ax.set_ylim(self.y0, self.y1)
        ax.set_aspect("equal")
        if yol:
            self.yollar(ax, alfa=0.45)
        if etiket is not None:
            from matplotlib import font_manager as fm
            fp = f"{FONT}/RaporBaslik-Bold.ttf"
            for r in g[g["hex_no"].isin(etiket)].itertuples():
                c = r.geometry.representative_point()
                t = ax.text(c.x, c.y, str(etiket[r.hex_no]), ha="center", va="center", color="white", zorder=9,
                            fontproperties=fm.FontProperties(fname=fp) if os.path.exists(fp) else None)
                t.set_fontsize(6.6 * self.k)
        return self.bitir(fig, ax)


def uri(fig, dpi=260, kalite=88):
    from PIL import Image
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=dpi, facecolor="white")
    im = Image.open(b).convert("RGB")
    c = io.BytesIO()
    im.save(c, "JPEG", quality=kalite, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(c.getvalue()).decode()


def dosya_uri(yol, gen=1500):
    from PIL import Image
    im = Image.open(yol).convert("RGB")
    im.thumbnail((gen, gen * 2))
    c = io.BytesIO()
    im.save(c, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(c.getvalue()).decode()


FAY_TUR = {"Reverse": "ters", "Normal": "normal", "Dextral": "sağ yanal", "Sinistral": "sol yanal", "Strike-Slip": "doğrultu atımlı",
           "Dextral-Reverse": "sağ yanal, ters bileşenli", "Sinistral-Reverse": "sol yanal, ters bileşenli",
           "Dextral-Normal": "sağ yanal, normal bileşenli", "Sinistral-Normal": "sol yanal, normal bileşenli",
           "Reverse-Dextral": "ters, sağ yanal bileşenli", "Reverse-Sinistral": "ters, sol yanal bileşenli",
           "Normal-Dextral": "normal, sağ yanal bileşenli", "Normal-Sinistral": "normal, sol yanal bileşenli"}
DONATI_AD = {"kres_anaokulu": "Kreş, anaokulu", "ilkokul": "İlkokul", "ortaokul": "Ortaokul", "lise": "Lise",
             "aile_sagligi": "Aile sağlığı merkezi", "oyun_alani": "Oyun alanı", "cami": "Cami", "mahalle_spor": "Mahalle spor alanı"}
KATMAN_AD = {"yol:arter": "Ana arter", "yol:cadde": "Cadde", "yol:sokak": "Sokak", "yol:servis": "Servis yolu", "yol:yaya": "Yaya yolu",
             "okul": "Okul, anaokulu, üniversite", "saglik": "Sağlık birimi (eczane dahil)", "yesil": "Park ve yeşil alan", "su": "Su yüzeyi ve su yolu",
             "toplanma": "Toplanma alanı", "demiryolu": "Demiryolu", "sanayi": "Sanayi alanı", "tarim": "Tarım alanı", "ibadet": "İbadet yeri",
             "kapali": "Askerî, kapalı alan"}
GUVEN = {"olcum": "Ölçüm", "turev": "Uydu ya da haritadan türetildi", "tahmin": "Kaba tahmin"}


# ---------------------------------------------------------------- rapor
def uret(ka, alan, yer, dist, kapsam="temel", uydu=True, baslik=None, hazirlayan=None, esik=15, su_m=250, yapi_m=100, boyut=250,
         SDS=None, Mw=7.5, Ss=None, S1=None, zemin_sinifi=None, vs30_olcum=False, senaryo_m=2.0, pdf=True):
    gunluk, eksik = [], []

    def al(ad, f, *a, **k):
        sonuc, t, h = ka._yakala(f, *a, **k)
        gunluk.append(f"=== {ad}\n{t}" + (f"\nHATA: {h}\n" if h else ""))
        if h:
            eksik.append((ad, h))
        return sonuc

    tam = kapsam == "tam"
    lat, lon = ka.konum(yer)
    km2 = (2 * dist / 1000) ** 2
    B, M = Belge(), Harita(ka, alan, yer, dist)
    import pyproj
    crs_ad = pyproj.CRS.from_user_input(M.crs)
    yer_ad = alan.replace("_", " ").title() if alan.islower() else alan
    baslik = baslik or f"{yer_ad} kentsel ve jeoteknik ön değerlendirme raporu"
    bugun = dt.date.today()
    tarih = f"{bugun.day} {AYLAR[bugun.month]} {bugun.year}"
    bulgu = []            # (değer, cümle, dayanak)
    yok = lambda ad: B.p(f"Bu bölümün verisi bu çalıştırmada alınamadı ({e(ad)}). Ayrıntı hesap günlüğündedir.", "not")

    # ---- veriler
    oz = al("Alan özeti", ka.ozet, alan, yer, dist)
    eg = al("Topografya", ka.topografya, alan, yer, dist, harita_goster=False)
    dk = al("Yükseklik modeli", ka._dem_katman, alan, yer, dist)
    jeo = al("Bölgesel jeoloji", ka.baglam, alan, yer, dist)

    def aday():
        try:
            import IPython.display as d_
        except Exception:
            return ka.adaylar(alan, yer, dist, esik=esik, su_m=su_m, yapi_m=yapi_m)
        eski, d_.display = d_.display, lambda *a, **k: None
        try:
            return ka.adaylar(alan, yer, dist, esik=esik, su_m=su_m, yapi_m=yapi_m)
        finally:
            d_.display = eski
    ad = al("Yamaç inceleme adayları", aday)
    zv = al("Vs30", ka.vs30, alan, yer, dist)
    vr = al("Vs30 ızgarası", ka._vs30_raster, alan, yer, dist)
    arz = al("Yer şekli", ka.arazi, alan, yer, dist, onizleme=False) if tam else None
    if tam:
        al("Eş yükselti eğrileri", ka.egriler, alan, yer, dist)
    suv = al("Yüzey suyu", ka.su, alan, yer, dist, uydu=uydu, onizleme=False) if tam else None
    fay = al("Aktif faylar", ka.faylar, alan, yer, dist, onizleme=False) if tam else None
    ndvi = al("Bitki örtüsü", ka.bitki, alan, yer, dist, onizleme=False) if tam and uydu else None
    lst = al("Yüzey sıcaklığı", ka.sicaklik, alan, yer, dist, onizleme=False) if tam and uydu else None
    gun = al("Güneşlenme", ka.golge, alan, yer, dist, res=max(4, int(round(dist / 600))), onizleme=False) if tam else None
    ruz = al("Pürüzlülük", ka.puruzluluk, alan, yer, dist, boyut, onizleme=False) if tam else None
    mor = al("Kentsel biçim", ka.morfoloji, alan, yer, dist, boyut) if tam else None
    lc = al("Yerel iklim bölgeleri", ka.lcz, alan, yer, dist, boyut, onizleme=False) if tam and uydu else None
    eri = al("Donatı erişimi", ka.erisim, alan, yer, dist, boyut=boyut, onizleme=False) if tam else None
    hkz = al("Hücre göstergeleri", ka.hekzagon, alan, yer, dist, boyut=boyut)
    sondaj_yol = f"{ka.VERI}/{alan}/{alan}_sondaj.csv"
    snd = al("Sondaj (SPT)", ka.sondaj, alan, yer, dist, grafik=False) if os.path.exists(sondaj_yol) else None
    spk = al("Tasarım spektrumu", ka.tasarim_spektrumu, Ss, S1, zemin_sinifi, alan=alan, onizleme=False) \
        if Ss is not None and S1 is not None and zemin_sinifi else None
    if spk is not None and SDS is None:
        SDS = float(spk[0]["SDS"])
    siv = al("Sıvılaşma", ka.sivilasma, alan, SDS=SDS, Mw=Mw, grafik=False) if snd is not None and SDS is not None else None
    kyas = al("Vs30 kıyası", ka.vs30_kiyas, alan, yer, dist) if vs30_olcum else None
    lab_yol = f"{ka.VERI}/{alan}/{alan}_lab.csv"
    sis = al("Şişme", ka.sisme, lab_yol) if os.path.exists(lab_yol) else None
    obr = al("Çökme", ka.obruk, alan, yer, dist) if os.path.exists(f"{ka.VERI}/{alan}/{alan}_obruk.csv") else None
    yas = None
    if snd is not None and tam:
        t_ = ka._tablo_oku(sondaj_yol, ["yass_m"])
        if "yass_m" in t_ and t_.dropna(subset=["yass_m"])["kuyu"].nunique() >= 3:
            yas = al("Yer altı suyu", ka.yeraltisuyu, alan, yer, dist, onizleme=False)
    sz = al("Sentez", ka.sentez, alan, yer, dist, boyut, senaryo_m, uydu, SDS=SDS, Mw=Mw, onizleme=False) if tam else None

    nuf = float(hkz["nufus"].sum()) if hkz is not None and "nufus" in hkz and hkz["nufus"].notna().any() else None
    nb = len(M.bina)
    kayitli = float((M.bina["yukseklik_kaynak"] != "tahmin").mean() * 100) if nb and "yukseklik_kaynak" in M.bina else 0.0

    # ---------------- bölümler (özet en sonda yazılıp başa alınır)
    B.nb = 1
    B.bolum("Çalışma alanı", yeni=True)
    B.p(f"İnceleme, merkezi {s(lat, 4)}° K, {s(lon, 4)}° D olan {s(2 * dist / 1000, 1)} × {s(2 * dist / 1000, 1)} km boyutlarında bir karede "
        f"({s(km2, 1)} km²) yapılmıştır. Karede OpenStreetMap'e göre {s(nb)} bina bulunmaktadır"
        + (f"; Meta/CIESIN nüfus modeline göre yaklaşık {s(round(nuf, -3))} kişi yaşamaktadır." if nuf else "."))
    fig, ax = M.ac(6.2)
    M.poligon(ax, M.tarim, "#efeadb", 1)
    M.poligon(ax, M.sanayi, "#dcdce2", 1.2)
    M.poligon(ax, M.yesil, "#b9d2b0", 1.4)
    M.poligon(ax, M.su, "#8fb7c9", 1.6)
    M.poligon(ax, M.bina, "#6f6b64", 3)
    M.yollar(ax, "#b9b2a4", 0.9, 1.0, ("sokak",), 2)
    M.yollar(ax, "#c2703f", 1.0, 1.25, ("cadde", "arter"), 4)
    M.raylar(ax)
    if len(M.dere):
        ax.add_collection(LineCollection(M._seg(M.dere), colors="#4f8ca5", linewidths=0.7 * M.k, zorder=3.5))
    B.yan(M.bitir(fig, ax), "Çalışma alanının arazi kullanımı ve ulaşım omurgası. Kaynak: OpenStreetMap.",
          lejant([("#6f6b64", "Bina"), ("#c2703f", "Ana arter ve cadde", "cizgi"), ("#1b1b1b", "Demiryolu", "cizgi"), ("#4f8ca5", "Su yolu", "cizgi"),
                  ("#b9d2b0", "Park, yeşil alan"), ("#efeadb", "Tarım alanı"), ("#dcdce2", "Sanayi alanı")]))
    if oz is not None:
        sat = []
        for r in oz.to_dict("records"):
            if r["katman"] in KATMAN_AD and r["adet"]:
                sat.append([KATMAN_AD[r["katman"]], s(r["adet"]), s(r["alan_ha"], 1) if r["alan_ha"] else "–", s(r["uzunluk_km"], 1) if r["uzunluk_km"] else "–"])
        B.cizelge("Haritalanmış kent öğeleri.", ["Öğe", "Adet", "Alan (ha)", "Uzunluk (km)"], sat, (1, 2, 3))
    if len(M.sanayi):
        sn = M.sanayi.assign(ha=M.sanayi.area / 1e4).sort_values("ha", ascending=False)
        bu = [f"{e(r['name'])} ({s(r['ha'])} ha)" for _, r in sn.iterrows() if r["ha"] > 50 and isinstance(r.get("name"), str)][:5]
        if bu:
            B.p(f"Karede tek parça hâlinde büyük kapalı yerleşkeler vardır: {', '.join(bu)}. Bu alanlar yaya dolaşımını keser; içlerindeki yapı ve "
                "zemin koşulları açık veriden okunamaz.")

    # arazi
    B.bolum("Arazi")
    if dk is not None:
        z = dk.dizi
        eD = ka.egim(np.where(np.isfinite(z), z, np.nanmean(z)), dk.transform.a)
        dz = 100 * float((eD < 5).mean())
        B.p(f"Arazi kotu {s(np.nanmin(z))} m ile {s(np.nanmax(z))} m arasında değişir; kot farkı {s(np.nanmax(z) - np.nanmin(z))} m, ortalama eğim "
            f"{s(np.nanmean(eD), 1)} derecedir. Alanın {y(dz)} 5 dereceden az eğimlidir.")
        kol = ["#5f7f6b", "#a9b88a", "#e6dcb4", "#cfa670", "#8d5f3d", "#f4f0ea"]
        cm = LinearSegmentedColormap.from_list("kot", kol[:5])
        gol = LightSource(315, 40).hillshade(np.nan_to_num(z, nan=np.nanmean(z)), vert_exag=4, dx=30, dy=30)
        rgb = cm((z - np.nanmin(z)) / max(np.nanmax(z) - np.nanmin(z), 1))[..., :3] * (0.55 + 0.5 * gol[..., None])
        fig, ax = M.ac()
        M.raster(ax, np.clip(rgb, 0, 1), dk.kapsam, interpolation="bilinear")
        xs = np.linspace(dk.kapsam[0], dk.kapsam[1], z.shape[1])
        ys = np.linspace(dk.kapsam[3], dk.kapsam[2], z.shape[0])
        ar = next(a_ for a_ in (5, 10, 20, 25, 50, 100, 200) if (np.nanmax(z) - np.nanmin(z)) / a_ <= 16)
        from scipy.ndimage import gaussian_filter
        ax.contour(xs, ys, gaussian_filter(np.nan_to_num(z, nan=np.nanmean(z)), 1.2), levels=np.arange(math.floor(np.nanmin(z) / ar) * ar, np.nanmax(z), ar),
                   colors="#3a2c1e", linewidths=0.35, alpha=0.7, zorder=3)
        M.yollar(ax, "#1b1b1b", 0.5)
        f1 = (M.bitir(fig, ax), f"Arazi kotu (m). Eğri aralığı {ar} m. Kaynak: Copernicus DEM.",
              skala(kol[:5], s(np.nanmin(z)), s((np.nanmin(z) + np.nanmax(z)) / 2), s(np.nanmax(z)) + " m"))
        if arz is not None:
            k = arz[0]
            kod = list(ka.YER_SEKLI)
            renk = ["#5d8aa8", "#a9c3d1", "#f1eee4", "#dccfae", "#c39a6b", "#80522f"]
            fig, ax = M.ac()
            M.raster(ax, np.where(k.dizi > 0, k.dizi, np.nan), k.kapsam, cmap=ListedColormap(renk), norm=BoundaryNorm(np.arange(0.5, 7), 6))
            M.yollar(ax)
            pay = dict(zip(arz[1]["sinif"], arz[1]["pay_%"]))
            B.ikili(f1, (M.bitir(fig, ax), "Yer şekli sınıfları (Weiss 2001).",
                         lejant([(renk[i], f"{ka.YER_SEKLI[c][0].capitalize()} %{s(pay[ka.YER_SEKLI[c][0]])}") for i, c in enumerate(kod)], True)))
            B.p("Yer şekli, her noktanın kotunu 300 m çevresinin ortalamasıyla karşılaştırarak bulunur. Yükseklik modeli bina ve ağaç üstlerini de "
                "ölçtüğü için, sınıflamadan önce 150 m'den dar tümsekler süzülmüştür; bu süzgeç dar doğal sırtları da silebilir.", "not")
        else:
            B.sekil(*f1, dar=True)
    else:
        yok("yükseklik modeli")
    B.alt("İncelenmesi önerilen yamaçlar")
    if ad is not None and len(ad):
        B.p(f"Eğimi {s(esik)} dereceyi aşan, su yapısına en çok {s(su_m)} m ve yapılaşmaya en çok {s(yapi_m)} m uzaklıktaki {len(ad)} yer belirlenmiştir "
            f"(toplam {s(ad['alan_ha'].sum(), 1)} ha). Bunlar sahada bakılacak yerlerdir; duraysızlık tespiti değildir.")
        g = ad.to_crs(M.crs) if ad.crs is not None else ad
        cc = g.geometry.representative_point().to_crs(4326)
        sat = [[int(r["bolge_no"]), f"{s(c.y, 5)}, {s(c.x, 5)}", s(r["alan_ha"], 2), s(r["ort_egim"], 1), s(r["max_egim"], 1), s(r["su_m"]), s(r["yapi_m"]),
                e(str(r["olasi_neden"]).capitalize())] for (_, r), c in zip(g.head(15).iterrows(), cc)]
        B.cizelge("Yamaç inceleme noktaları.", ["No", "Enlem, boylam", "Alan (ha)", "Ort. eğim (°)", "En çok eğim (°)", "Suya (m)", "Yapıya (m)", "Olası neden"],
                  sat, (2, 3, 4, 5, 6))
        bulgu.append((f"{len(ad)} yamaç", f"Eğimi {s(esik)} dereceyi aşan, suya ve yapıya yakın yerler; sahada görülmeli.", GUVEN["turev"]))
    else:
        B.p(f"Eğimi {s(esik)} dereceyi aşıp hem suya hem yapılaşmaya yakın olan bir yer bulunmamıştır.")

    # zemin
    B.bolum("Jeoloji ve zemin")
    if jeo is not None and len(jeo):
        CEV = {"Miocene": "Miyosen", "Eocene": "Eosen", "Holocene": "Holosen", "Pliocene": "Pliyosen", "Quaternary": "Kuvaterner", "Cretaceous": "Kretase",
               "Oligocene": "Oligosen", "Paleocene": "Paleosen", "Pleistocene": "Pleyistosen", "Cenozoic": "Senozoyik", "undifferentiated": "ayrılmamış",
               "sedimentary rocks": "tortul kayaları", "sandstone": "kumtaşı", "siltstone": "silttaşı", "limestone": "kireçtaşı", "Jurassic": "Jura",
               "Triassic": "Triyas", "Neogene": "Neojen", "Paleogene": "Paleojen"}

        def cev(t):
            t = str(t or "")
            for a_, b_ in CEV.items():
                t = t.replace(a_, b_)
            return t
        r = jeo.iloc[0]
        B.p(f"Ulaşılabilen bölgesel jeoloji haritalarında merkez, “{e(cev(r['birim']))}” birimi içinde görünür (Macrostrat, 1/1.000.000 ve daha küçük ölçek). "
            "Bu ölçek formasyon sınırını parsel düzeyinde vermez; kesin birim için MTA 1/25.000 paftası gerekir.")
    if vr is not None and zv is not None:
        zt = zv[1]
        en = zt.sort_values("oran_%", ascending=False).iloc[0]
        B.p("Yerinde ölçüm bulunmayan alanda kayma dalgası hızı (V<sub>S30</sub>) arazi eğiminden kestirilmiştir (Wald ve Allen 2007). "
            + "Alanın " + ", ".join(f"{y(r['oran_%'])} {r['tbdy_sinifi']}" for r in zt.to_dict("records")) + " sınıfına düşmektedir. "
            "Yöntem düz alüvyon ovasında hızı gerçekte olduğundan düşük gösterebilir; TBDY 2018'e göre tasarım sınıfı yalnız ölçümle belirlenir.")
        v = vr[0]
        sin = np.digitize(np.where(np.isfinite(v), v, 0), [180, 360, 760, 1500])
        from rasterio.transform import array_bounds
        w_, s_, e_, n_ = array_bounds(*v.shape, vr[1])
        rk = ["#c4573a", "#e6bd6a", "#a9c39b", "#6f9db5", "#33597d"]
        fig, ax = M.ac()
        M.raster(ax, sin, (w_, e_, s_, n_), cmap=ListedColormap(rk), norm=BoundaryNorm(np.arange(-0.5, 5), 5))
        M.poligon(ax, M.bina, "#1b1b1b", 3, 0.22)
        M.yollar(ax)
        var = [c for c in range(5) if (sin == c).any()]
        AD = ["ZE, 180 m/s altı", "ZD, 180–360 m/s", "ZC, 360–760 m/s", "ZB, 760–1.500 m/s", "ZA, 1.500 m/s üstü"]
        B.yan(M.bitir(fig, ax), "Eğimden kestirilen yerel zemin sınıfı.", lejant([(rk[c], AD[c]) for c in var])
              + "<p class=not style='margin-top:5mm'>Sınıf sınırları TBDY 2018 Tablo 16.1'den alınmıştır.</p>")
        bulgu.append((f"%{s(en['oran_%'])} {en['tbdy_sinifi']}", "Eğimden kestirilen en yaygın zemin sınıfı. Tasarımda kullanılamaz, etüdün nerede yoğunlaşacağını gösterir.",
                      GUVEN["tahmin"]))
    if kyas is not None and len(kyas):
        B.alt("V<sub>S30</sub> kestiriminin ölçümle karşılaştırılması".replace("<sub>", "").replace("</sub>", ""))
        uy = float(kyas["uyum"].astype(bool).mean() * 100) if "uyum" in kyas and kyas["uyum"].dtype != object else None
        B.cizelge("Yayımlanmış MASW ölçümleri ve kestirim.", ["Yer", "Ölçülen (m/s)", "Sınıf", "Kestirilen (m/s)", "Sınıf", "Kaynak"],
                  [[e(r.get("ad", "")), s(r.get("olculen_vs30")), e(r.get("olculen_sinif", "")), s(r.get("tahmin_vs30")), e(r.get("tahmin_sinif", "")),
                    e(r.get("kaynak", ""))] for r in kyas.drop(columns="geometry", errors="ignore").to_dict("records")], (1, 3))
    if snd is not None:
        B.alt("Sondaj verisi (SPT)")
        d = snd.drop(columns=["geometry", "enlem", "boylam"], errors="ignore")
        sut = list(d.columns)[:8]
        B.cizelge("SPT sonuçlarından zemin sınıfı.", [sutun_ad(c) for c in sut], [[temiz(x) for x in r] for r in d[sut].itertuples(index=False)])
        ka._yakala(lambda: ka._spt_grafik(alan, snd.attrs["deneyler"], snd, onizleme=False))
        pr = f"{ka.CIKTI}/{alan}/tablo/{alan}_spt_profil.png"
        if os.path.exists(pr):
            B.sekil(dosya_uri(pr), "SPT darbe sayılarının derinlikle değişimi.", dar=True)
    else:
        B.p("Bu çalışmada sondaj verisi kullanılmamıştır. Sondaj tablosu eklendiğinde zemin sınıfı SPT ile, sıvılaşma TBDY 2018 Ek 16B ile hesaplanır.", "not")
    if siv is not None:
        dn, ko = siv
        B.alt("Sıvılaşma değerlendirmesi")
        B.p(f"Hesap TBDY 2018 Ek 16B'ye göre S<sub>DS</sub> = {s(SDS, 3)} ve M<sub>w</sub> = {s(Mw, 1)} için yapılmıştır. Kuyu düzeyinde sonuç, sıvılaşma potansiyeli "
            "indisi (LPI, Iwasaki 1982) ile özetlenmiştir.")
        kd = ko.drop(columns=["enlem", "boylam", "geometry"], errors="ignore")
        B.cizelge("Kuyu bazında sıvılaşma sonucu.", [sutun_ad(c) for c in kd.columns],
                  [[temiz(x, 2) for x in r] for r in kd.itertuples(index=False)])
        ka._yakala(lambda: ka._sivi_grafik(alan, dn, ko, onizleme=False))
        pr = f"{ka.CIKTI}/{alan}/tablo/{alan}_sivilasma_profil.png"
        if os.path.exists(pr):
            B.sekil(dosya_uri(pr), "Sıvılaşmaya karşı güvenlik katsayısının derinlikle değişimi.", dar=True)
        if "LPI" in ko:
            bulgu.append((f"LPI {s(ko['LPI'].max(), 1)}", f"{len(ko)} kuyuda hesaplanan en yüksek sıvılaşma potansiyeli indisi.", GUVEN["olcum"]))
    if sis is not None and len(sis):
        B.alt("Şişme potansiyeli")
        c_ = [c for c in ("kuyu", "derinlik_m", "w", "LL", "PI", "ampirik_aralik", "uzlasi", "karar") if c in sis.columns]
        AD_ = {"kuyu": "Kuyu", "derinlik_m": "Derinlik (m)", "w": "w (%)", "ampirik_aralik": "Ampirik aralık (%)", "uzlasi": "Uzlaşı", "karar": "Karar"}
        B.cizelge("Kıvam limitlerinden şişme değerlendirmesi.", [AD_.get(c, c) for c in c_],
                  [[s(x, 1) if isinstance(x, (float, np.floating)) else e(x) for x in r] for r in sis[c_].itertuples(index=False)])
    if obr is not None and len(obr):
        B.alt("Çökme (obruk) inceleme önceliği")
        o_ = obr.drop(columns="geometry", errors="ignore")
        B.cizelge("İnceleme önceliği kuşakları.", [sutun_ad(c) for c in o_.columns],
                  [[temiz(x) for x in r] for r in o_.head(12).itertuples(index=False)])

    # deprem
    if tam or spk is not None:
        B.bolum("Deprem")
    if fay is not None and len(fay):
        en = fay.iloc[0]
        B.p(f"GEM aktif fay veritabanına göre 150 km çevrede {len(fay)} fay izi vardır. En yakını merkeze {s(en['uzaklik_km'])} km uzaklıktaki "
            f"{FAY_TUR.get(en['kayma_turu'], e(en['kayma_turu']))} faydır; izinin tamamı ({s(en['uzunluk_km'])} km) tek seferde kırılırsa Wells ve Coppersmith (1994) "
            f"bağıntısı M<sub>w</sub> ≈ {s(en['Mw_wc94'], 1)} verir. Bu bir senaryo büyüklüğüdür, beklenen deprem değildir.")
        sat = [[i + 1, s(r["uzaklik_km"]), FAY_TUR.get(r["kayma_turu"], e(r["kayma_turu"])), s(r["uzunluk_km"]), s(r["kayma_hizi_mm_yil"], 1), s(r["Mw_wc94"], 1)]
               for i, r in enumerate(fay.head(8).to_dict("records"))]
        fig = Figure(figsize=(4.6, 4.6), facecolor="white")
        ax = fig.add_axes([0, 0, 1, 1])
        cx, cy = M.kare.centroid.coords[0]
        R_ = 155e3
        from matplotlib.patches import Circle
        from matplotlib import font_manager as fm
        fp = fm.FontProperties(fname=f"{FONT}/RaporBaslik-Regular.ttf") if os.path.exists(f"{FONT}/RaporBaslik-Regular.ttf") else None
        for r in (50, 100, 150):
            ax.add_patch(Circle((cx, cy), r * 1e3, fill=False, ec="#bdbdbd", lw=0.6))
            ax.text(cx, cy + r * 1e3 - 2.5e3, f"{r} km", ha="center", va="top", color="#777", fontproperties=fp).set_fontsize(6.6)
        fr = {"SS": "#33597d", "R": "#b4452c", "N": "#3f7d4e", "ALL": "#555555"}
        for i, r in enumerate(fay.to_crs(M.crs).itertuples()):
            ax.add_collection(LineCollection(M._seg(gpd.GeoDataFrame(geometry=[r.geometry])), colors=fr[ka._wc_tur(r.kayma_turu)], linewidths=1.5))
            if i < 8:
                from shapely.geometry import box
                ic = r.geometry.intersection(box(cx - R_, cy - R_, cx + R_, cy + R_))
                if not ic.is_empty:
                    q = ic.interpolate(0.5, normalized=True) if ic.geom_type == "LineString" else ic.representative_point()
                    ax.text(q.x, q.y, str(i + 1), ha="center", va="center", fontproperties=fp, bbox=dict(boxstyle="circle,pad=0.22", fc="white", ec="#1b1b1b", lw=0.5)).set_fontsize(6.4)
        ax.plot([cx], [cy], "s", ms=5, color="#1b1b1b")
        ax.set_xlim(cx - R_, cx + R_)
        ax.set_ylim(cy - R_, cy + R_)
        ax.set_aspect("equal")
        ax.set_axis_off()
        no = B.nc + 1
        B.yan(uri(fig), f"Çevredeki aktif fay izleri. Numaralar Çizelge {no} ile aynıdır. Kaynak: GEM (Styron ve Pagani 2020).",
              lejant([("#b4452c", "Ters", "cizgi"), ("#33597d", "Doğrultu atımlı", "cizgi"), ("#3f7d4e", "Normal", "cizgi"), ("#1b1b1b", "Çalışma alanı")]))
        B.cizelge("En yakın aktif faylar.", ["No", "Uzaklık (km)", "Tür", "İz uzunluğu (km)", "Kayma hızı (mm/yıl)", "Senaryo M<sub>w</sub>"], sat, (1, 3, 4, 5))
        bulgu.append((f"{s(en['uzaklik_km'])} km", f"En yakın aktif fay izinin merkeze uzaklığı ({FAY_TUR.get(en['kayma_turu'], en['kayma_turu'])}).", GUVEN["turev"]))
    elif tam:
        yok("GEM aktif fay veritabanı") if fay is None else B.p("150 km çevrede kayıtlı aktif fay izi yoktur.")
    if spk is not None:
        p_ = spk[0]
        B.alt("Tasarım spektrumu (TBDY 2018, DD-2)")
        B.cizelge("Tasarım spektrumu parametreleri.", ["Zemin", "S<sub>S</sub>", "S<sub>1</sub>", "F<sub>S</sub>", "F<sub>1</sub>", "S<sub>DS</sub>", "S<sub>D1</sub>", "T<sub>A</sub> (s)", "T<sub>B</sub> (s)", "DTS"],
                  [[p_["zemin"]] + [s(p_[c], 3) for c in ("Ss", "S1", "Fs", "F1", "SDS", "SD1", "TA", "TB")] + [p_["DTS"]]], range(1, 9))
        g_ = f"{ka.CIKTI}/{alan}/tablo/{alan}_spektrum_dd2_{str(zemin_sinifi).upper()}.png"
        if os.path.exists(g_):
            B.sekil(dosya_uri(g_), "Yatay ve düşey elastik tasarım ivme spektrumu.", dar=True)
    elif tam:
        B.p("Tasarım ivmesi bu raporda verilmemiştir. AFAD Türkiye Deprem Tehlike Haritası'ndan alınan S<sub>S</sub> ve S<sub>1</sub> değerleri girildiğinde TBDY 2018 "
            "spektrumu bu bölüme eklenir.", "not")

    # su
    if tam:
        B.bolum("Su")
        if suv is not None:
            hk, st, _ = suv
            sr = st[st["senaryo_h_m"] == senaryo_m]
            sr = (sr if len(sr) else st).iloc[0]
            B.p("Her noktanın, sularının ulaştığı en yakın dere yatağından ne kadar yüksekte olduğu hesaplanmıştır (HAND yöntemi). Dere seviyesi belirli bir "
                "miktar yükselirse, bu yükseklikten alçakta kalan yerler su altında kalabilir.")
            rk = ["#1f4e6b", "#3f7d9c", "#7fb0c4", "#c5dbe3"]
            h = [1, 2, 3, 5]
            kd = np.digitize(np.where(np.isfinite(hk.dizi), hk.dizi, 999), h, right=True).astype(float)
            kd[kd > 3] = np.nan
            fig, ax = M.ac()
            M.poligon(ax, M.bina, "#d5d2cb", 1)
            M.raster(ax, kd, hk.kapsam, cmap=ListedColormap(rk), norm=BoundaryNorm(np.arange(-0.5, 4), 4), alpha=0.85)
            M.poligon(ax, M.bina, "#1b1b1b", 3, 0.25)
            M.yollar(ax)
            B.yan(M.bitir(fig, ax), "Dere seviyesi yükselme senaryolarında etkilenebilecek alanlar.",
                  lejant([(rk[0], "1 m yükselmede"), (rk[1], "2 m"), (rk[2], "3 m"), (rk[3], "5 m"), ("#d5d2cb", "Bina, senaryo dışı")]))
            B.cizelge("Senaryolara göre etkilenen alan, bina ve nüfus.", ["Yükselme (m)", "Alan (ha)", "Alanın payı (%)", "Bina", "Nüfus"],
                      [[s(r["senaryo_h_m"]), s(r["alan_ha"]), s(100 * r["alan_ha"] / (km2 * 100), 1), s(r["bina"]), s(round(r["nufus"], -2)) if pd.notna(r.get("nufus")) else "–"]
                       for r in st.to_dict("records")], (0, 1, 2, 3, 4))
            B.p("Bu bir taşkın hesabı değildir: yağış, debi, tekerrür süresi ve kanal kesiti içermez. Kentte köprü, menfez ve yağmur suyu hattı da modelde yoktur. "
                "Resmî değerlendirme DSİ taşkın tehlike haritalarıdır.", "not")
            bulgu.append((f"{s(sr['bina'])} bina", f"Dere seviyesi {s(sr['senaryo_h_m'])} m yükselirse etkilenebilecek alanda kalıyor"
                          + (f" (yaklaşık {s(round(sr['nufus'], -3))} kişi)." if pd.notna(sr.get("nufus")) else "."), GUVEN["turev"]))
        else:
            yok("yükselti ve drenaj")
        if yas is not None:
            B.alt("Yer altı suyu derinliği")
            pr = f"{ka.CIKTI}/{alan}/raster/{alan}_{dist}_yass.png"
            if os.path.exists(pr):
                B.sekil(dosya_uri(pr), "Sondaj ölçümlerinden enterpolasyonla yer altı suyu derinliği (m).", dar=True)
            B.p(e(ka.YAS_NOT), "not")

        # iklim
        B.bolum("Bitki örtüsü, sıcaklık ve güneş")
        cift = []
        if ndvi is not None:
            k, t = ndvi
            rn = ["#c9b18a", "#e9e2c8", "#b5c99a", "#6c9a5b", "#2c5e34"]
            fig, ax = M.ac()
            M.raster(ax, k.dizi, k.kapsam, cmap=LinearSegmentedColormap.from_list("n", rn), vmin=0.05, vmax=0.7)
            M.yollar(ax)
            cift.append((M.bitir(fig, ax), "Bitki örtüsü yoğunluğu (NDVI), Mart–Haziran arası en yüksek aylık değer. Kaynak: Sentinel-2.",
                         skala(rn, "0,05 çıplak", "", "0,70 yoğun bitki")))
        if lst is not None:
            k, t = lst
            a_, b_ = float(np.nanpercentile(k.dizi, 2)), float(np.nanpercentile(k.dizi, 98))
            rl = ["#2f4b6e", "#7f8fa6", "#ead9c0", "#d98a55", "#9c2f1f"]
            fig, ax = M.ac()
            M.raster(ax, k.dizi, k.kapsam, cmap=LinearSegmentedColormap.from_list("l", rl), vmin=a_, vmax=b_)
            M.yollar(ax)
            cift.append((M.bitir(fig, ax), "Yaz yüzey sıcaklığı (°C), Haziran–Ağustos medyanı. Kaynak: Landsat 8/9.", skala(rl, s(a_), s((a_ + b_) / 2), s(b_) + " °C")))
        if lst is not None:
            g = dict(zip(lst[1]["gosterge"], lst[1]["deger"]))
            fark = g.get("yüzey ısı adası farkı (K)")
            m_ = f"Yaz aylarında uydu geçiş saatinde (yaklaşık 10.30) yüzey sıcaklığı medyanı {s(g['yüzey sıcaklığı medyanı (°C)'], 1)} °C, en sıcak %5'lik kesim {s(g['en sıcak %5 eşiği (°C)'], 1)} °C'nin üzerindedir. "
            if fark is not None:
                m_ += (f"Yapılaşmış alan çevresinden {s(abs(fark), 1)} °C {'sıcaktır' if fark > 0 else 'serindir'}. " if abs(fark) >= 0.5 else
                       "Yapılaşmış alan ile çevresindeki açık arazi arasında anlamlı fark yoktur; yarı kurak iklimde yazın kuruyan çıplak toprak kent kadar ısınır. ")
            ag = g.get("ağaç örtüsü ortalaması (°C)")
            cp = g.get("çıplak/seyrek ortalaması (°C)")
            if ag and cp and cp - ag > 1:
                m_ += f"Ağaçlı yüzeyler çıplak yüzeylerden {s(cp - ag, 1)} °C serindir."
            B.p(m_)
            bulgu.append((f"{s(g['yüzey sıcaklığı medyanı (°C)'], 1)} °C", "Yaz yüzey sıcaklığı medyanı. Çatı, asfalt ve toprak sıcaklığıdır; hava sıcaklığı değildir.", GUVEN["turev"]))
        if len(cift) == 2:
            B.ikili(*cift)
        elif cift:
            B.sekil(*cift[0], dar=True)
        else:
            yok("uydu görüntüleri")
        if ndvi is not None:
            t = ndvi[1]
            lk = {}
            if lst is not None:
                lk = {k.replace(" ortalaması (°C)", ""): v for k, v in zip(lst[1]["gosterge"], lst[1]["deger"])}
            B.cizelge("Arazi örtüsü sınıflarının payı, bitki yoğunluğu ve yaz sıcaklığı.", ["Örtü (ESA WorldCover 2021)", "Pay (%)", "NDVI medyanı", "Yüzey sıcaklığı (°C)"],
                      [[e(r["sinif"].capitalize()), s(r["pay_%"], 1), s(r["ndvi_medyan"], 2), s(lk.get(r["sinif"]), 1)] for r in t.to_dict("records")], (1, 2, 3))
        if gun is not None:
            k, t = gun
            ac = k.dizi[k.acik]
            B.alt("Güneşlenme")
            az = int((t["BRE209"] == "yetersiz").sum()) if len(t) else 0
            m_ = (f"21 Mart'ta bina ve arazi gölgeleri hesaba katıldığında açık zeminin medyan güneşlenme süresi {s(np.median(ac), 1)} saattir. "
                  f"Açık zeminin {y(100 * np.mean(ac < 2), 1)} iki saatten az güneş almaktadır. ")
            if len(t):
                m_ += (f"Haritalanmış {s(len(t))} yeşil alanın tamamı BRE 209 ölçütünü (alanın yarısında en az iki saat) sağlamaktadır." if not az else
                       f"Haritalanmış {s(len(t))} yeşil alanın {s(az)} tanesi BRE 209 ölçütünü (alanın yarısında en az iki saat) sağlamamaktadır.")
            B.p(m_)
            if az:
                y_ = t[t["BRE209"] == "yetersiz"].sort_values("alan_m2", ascending=False).head(10)
                py = [c for c in t.columns if c.startswith("pay_")][0]
                B.cizelge("Güneşlenmesi yetersiz yeşil alanlar (en büyük 10).", ["No", "Ad", "Alan (m²)", "Ortalama süre (saat)", "İki saat alan pay (%)"],
                          [[int(r["no"]), e(r["ad"]) if isinstance(r["ad"], str) else "–", s(r["alan_m2"]), s(r["ort_saat"], 1), s(r[py])] for r in y_.to_dict("records")], (2, 3, 4))
            if kayitli < 50:
                B.p(f"Binaların {y(100 - kayitli, 0, 'de')} kat sayısı bilinmediği için gölge boyları tahminî yüksekliklere dayanır.", "not")

        # yapılaşma
        B.bolum("Yapılaşma")
        if mor is not None:
            o_ = mor[2].attrs.get("ozet")
            g = dict(zip(o_["olcu"], o_["deger"]))
            al_ = lambda b_: next((v for k, v in g.items() if k.startswith(b_)), None)
            phi = al_("sokak yönelim düzeni")
            B.p(f"Binalar alanın {y(al_('bina taban oranı'), 1, 'i')} kaplar; ortalama taban alanı {s(al_('ortalama taban alanı'))} m²'dir. Kilometrekarede "
                f"{s(al_('kavşak yoğunluğu'))} kavşak vardır. " + (f"Sokak doğrultuları {'belirgin bir ızgaraya oturur' if phi > 0.5 else 'kısmen düzenlidir' if phi > 0.15 else 'belirgin bir ızgaraya oturmaz'} "
                                                             f"(yönelim düzeni {s(phi, 2)}; 0 düzensiz, 1 tam ızgara)." if phi is not None else ""))
            B.p(f"Binaların {y(kayitli, 0, 'de')} yükseklik ya da kat bilgisi kayıtlıdır. Bu nedenle emsal, sokak en kesiti ve rüzgâr pürüzlülüğü gibi yüksekliğe "
                "bağlı göstergeler büyüklük mertebesi olarak okunmalı, proje kararında kullanılmamalıdır." if kayitli < 80 else
                f"Binaların {y(kayitli, 0, 'de')} yükseklik ya da kat bilgisi kayıtlıdır.")
        if hkz is not None and nuf:
            q = hkz.to_crs(M.crs)
            yg = q["nufus"].fillna(0) / (q.area / 1e4)
            sn = [0, 25, 50, 100, 150]
            rk = ["#f1efe9", "#dfc9b8", "#cf9f86", "#b56a52", "#7e3527"]
            kd = np.clip(np.digitize(yg, sn) - 1, 0, 4)
            f1 = (M.hex(q, [rk[i] for i in kd]), "Brüt nüfus yoğunluğu (kişi/ha). Kaynak: Meta/CIESIN HRSL.",
                  lejant([(rk[0], "0–25"), (rk[1], "25–50"), (rk[2], "50–100"), (rk[3], "100–150"), (rk[4], "150 üstü")], True))
            if lc is not None:
                g = lc[0]
                py = lc[1]
                rn = dict(zip(g["lcz"], g["lcz_renk"]))
                B.ikili(f1, (M.hex(g, g["lcz_renk"]), "Yerel iklim bölgeleri (Stewart ve Oke 2012).",
                             lejant([(rn[r["lcz"]], f"{e(r['lcz_ad'].capitalize())} %{s(r['pay_%'])}") for r in py.head(6).to_dict("records")], True)))
                B.p("Yerel iklim bölgesi, bina sıklığı, yükseklik ve bitki örtüsüne göre benzer ısıl davranış beklenen kent parçalarını gösterir. “Alçak” ve “orta” ayrımı "
                    "tahminî yüksekliklere dayanır.", "not")
            else:
                B.sekil(*f1, dar=True)

        # erişim
        B.bolum("Donatılara yürüme mesafesi")
        if eri is not None:
            t, _, hx = eri
            B.p("Mekânsal Planlar Yapım Yönetmeliği'nin 12. maddesi donatılar için yürüme mesafesi verir. Aşağıdaki oranlar kuş uçuşu değil, sokak ağı üzerinden ölçülen "
                "mesafeyle hesaplanmıştır. Yönetmelik, brüt yoğunluğun 100 kişi/ha'ı aşmadığı yerlerde mesafelerin artırılmasına izin verir.")
            var = [c for c in ("ilkokul", "aile_sagligi", "oyun_alani") if f"kapsam_{c}_%" in hx]
            rk = ["#a33a26", "#dc9a6c", "#efe3c6", "#9dbfae", "#1e6a62"]
            sk = []
            for c in var:
                v = hx[f"kapsam_{c}_%"]
                renk = [rk[int(min(x // 20, 4))] if np.isfinite(x) else "#f3f3f3" for x in v.astype(float)]
                sk.append((M.hex(hx, renk), f"{DONATI_AD[c]}: {MPY(ka, c)} m içinde yaşayan nüfus payı.", ""))
            if sk:
                B.ikili(*sk)
                B.g.append(lejant([(rk[0], "%0–20"), (rk[1], "%20–40"), (rk[2], "%40–60"), (rk[3], "%60–80"), (rk[4], "%80–100"), ("#f3f3f3", "Nüfus yok")], True))
            B.cizelge("Donatı erişimi.", ["Donatı", "Tesis sayısı", "Yönetmelik mesafesi (m)", "Medyan mesafe (m)", "Kapsanan nüfus (%)", "Kapsam dışı nüfus"],
                      [[DONATI_AD.get(r["donati"], e(str(r["donati"]).replace("_", " ").capitalize())), s(r["tesis"]), s(r["mpyy_m"]), s(r.get("medyan_mesafe_m")),
                        s(r.get("nufus_kapsam_%")), s(round(r["kapsam_disi_nufus"], -2)) if pd.notna(r.get("kapsam_disi_nufus")) else "–"] for r in t.to_dict("records")], (1, 2, 3, 4, 5))
            B.p("Yalnız OpenStreetMap'e işlenmiş ve adı ya da türü belli tesisler sayılmıştır. Haritada bulunmayan bir okul ya da sağlık merkezi, gerçekte olmayan bir açık "
                "gibi görünür; sonuç, Millî Eğitim ve Sağlık müdürlüklerinin tesis listesiyle karşılaştırılmadan kullanılmamalıdır.", "not")
            r = t[t["donati"] == "aile_sagligi"]
            if len(r) and pd.notna(r.iloc[0].get("nufus_kapsam_%")):
                bulgu.append((f"%{s(r.iloc[0]['nufus_kapsam_%'])}", f"Aile sağlığı merkezine {s(r.iloc[0]['mpyy_m'])} m yürüme mesafesinde yaşayan nüfus. Haritada eksik tesis varsa gerçek oran daha yüksektir.",
                              GUVEN["turev"]))
        else:
            yok("sokak ağı ve donatılar")

        # sentez
        B.bolum("Birleşik değerlendirme ve öneriler", yeni=True)
        if sz is not None:
            hx, mat, kt = sz
            CQ = [("çok yüksek", "#7a1f16"), ("yüksek", "#c4573a"), ("orta", "#e8c078"), ("düşük", "#dfe3da"), ("boş", "#f7f7f7")]
            rn = dict(CQ)
            say = hx["oncelik"].value_counts()
            ka_ = hx[hx["oncelik"] == "çok yüksek"].copy()
            if len(ka_) < 5:
                ka_ = hx[hx["oncelik"].isin(["çok yüksek", "yüksek"])].copy()
            ka_["_s"] = ka_["oncelik"].map({"çok yüksek": 0, "yüksek": 1})
            olc = "nufus" if "nufus" in ka_ else "maruziyet_olcu"
            ka_ = ka_.sort_values(["_s", olc], ascending=[True, False]).head(12)
            no = {h_: i + 1 for i, h_ in enumerate(ka_["hex_no"])}
            B.p(f"Alan, kenarı {s(boyut)} m olan altıgen hücrelere bölünmüştür. Her hücrede eğim, taşkın, zemin, sıvılaşma, çökme ve fay göstergelerinin en yükseği tehlike "
                "düzeyini; yaşayan nüfus ise etkilenme düzeyini belirler. İkisi birlikte inceleme önceliğini verir.")
            B.yan(M.hex(hx, [rn.get(o, "#f7f7f7") for o in hx["oncelik"]], etiket=no), f"İnceleme önceliği. Numaralar Çizelge {B.nc + 1} ile aynıdır.",
                  lejant([(c, f"{o.capitalize()}: {s(say.get(o, 0))} hücre" if o != "boş" else f"Yerleşim yok: {s(say.get(o, 0))} hücre") for o, c in CQ]))
            NED = {"t_egim": "eğim", "t_taskin": "taşkın", "t_zemin": "zemin", "t_sivilasma": "sıvılaşma", "t_cokme": "çökme", "t_fay": "fay"}
            c4 = ka_.geometry.representative_point().to_crs(4326)
            if len(ka_):
                B.cizelge("Önce incelenmesi önerilen hücreler.", ["No", "Merkez (enlem, boylam)", "Öncelik", "Belirleyen gösterge", "Nüfus", "En çok eğim (°)", "Taşkın payı (%)"],
                          [[no[r["hex_no"]], f"{s(c.y, 5)}, {s(c.x, 5)}", r["oncelik"].capitalize(),
                            ", ".join(v for k, v in NED.items() if r.get(k, 0) == r["tehlike"] and r["tehlike"] > 0).capitalize() or "–",
                            s(r.get("nufus")), s(r.get("egim_maks"), 1), s(100 * r["taskin_pay"]) if pd.notna(r.get("taskin_pay")) else "–"]
                           for r, c in zip(ka_.to_dict("records"), c4)], (4, 5, 6))
            cy_ = int(say.get("çok yüksek", 0))
            if cy_:
                bulgu.insert(0, (f"{cy_} hücre", f"Hem tehlike göstergesi hem nüfusu yüksek; saha incelemesine buradan başlanmalı.", GUVEN["turev"]))
            if len(kt):
                B.alt("Öneriler")
                ozt = kt.groupby("kod").agg(n=("hex_no", "nunique"), nf=("nufus", "sum"), karar=("karar", "first"), g=("gerekce", "first"), d=("dayanak", "first")).reset_index()
                B.cizelge("Hücre göstergelerinden çıkan öneriler.", ["Konu", "Koşul ve öneri", "Hücre", "Nüfus", "Dayanak"],
                          [[f"<b>{e(r.karar)}</b>", e(r.g), s(r.n), s(round(r.nf, -2)) if np.isfinite(r.nf) else "–", e(r.d)] for r in ozt.itertuples()], (2, 3))
                B.p(f"Hücre bazında tam liste <i>{e(alan)}_{dist}_rehber.csv</i>, haritalar için <i>{e(alan)}_{dist}_sentez.geojson</i> dosyasındadır.", "not")
        else:
            yok("birleşik değerlendirme")

    # sınırlar + yöntem
    B.bolum("Raporun sınırları")
    B.p("Bu rapor açık verilerle hazırlanmış bir ön değerlendirmedir. İmar planına esas jeolojik-jeoteknik etüt, zemin ve temel etüdü ya da taşkın etüdü yerine geçmez; "
        "parsel ölçeğinde tasarım kararı için kullanılamaz.")
    m_ = ["<b>Arazi:</b> Yükseklik modeli 30 m çözünürlüktedir ve bina, ağaç üstlerini de ölçer. Kentte eğim ve kot yerel olarak sapar.",
          "<b>Zemin:</b> V<sub>S30</sub> eğimden kestirilmiştir. Zemin sınıfı sondaj, SPT ya da sismik ölçümle kesinleşir.",
          "<b>Kent verisi:</b> OpenStreetMap gönüllü katkıyla oluşur; eksik okul, sağlık birimi ve bina bulunabilir.",
          *([f"<b>Bina yüksekliği:</b> Binaların {y(100 - kayitli, 0, 'de')} kat bilgisi yoktur ve taban alanından tahmin edilmiştir."] if kayitli < 99.5 else []),
          "<b>Nüfus:</b> Uydu görüntüsünden modellenmiş dağılımdır; TÜİK ADNKS kaydının yerine geçmez."]
    if tam:
        m_ += ["<b>Taşkın:</b> Dere seviyesi varsayımıdır; debi ve tekerrür içermez.",
               "<b>Fay:</b> İz konumlarında yüzlerce metreden kilometrelere varan belirsizlik vardır. Tasarım için AFAD Türkiye Deprem Tehlike Haritası esastır."]
    B.liste(m_)
    if eksik:
        B.alt("Bu çalıştırmada üretilemeyen kısımlar")
        B.liste([f"{e(a)}: {e(sade(h))}" for a, h in eksik])
    ky = [["Kent öğeleri, yol ağı", "OpenStreetMap katkıcıları (ODbL)", "Doğrudan"],
         ["Kot, eğim", "Copernicus DEM GLO-30, © DLR e.V., Airbus DS; AB ve ESA", "30 m"],
         ["Zemin sınıfı kestirimi", "Wald ve Allen (2007); TBDY 2018 Tablo 16.1", "Topoğrafik eğim"],
         ["Jeoloji", "Macrostrat (CC BY 4.0)", "1/1.000.000 ve daha küçük"],
         ["Nüfus", "Meta/CIESIN HRSL ya da WorldPop (CC BY 4.0)", "Yaklaşık 30 m"]]
    if snd is not None:
        ky += [["Sıvılaşma", "TBDY 2018 Ek 16B; LPI: Iwasaki ve diğ. (1982)", "Sondaj, SPT"]]
    if tam:
        ky += [["Yer şekli", "Weiss (2001); Zhang ve diğ. (2003) süzgeci", "300 m komşuluk"],
              ["Aktif faylar", "GEM, Styron ve Pagani (2020), CC BY-SA; Wells ve Coppersmith (1994)", "İz haritası"],
              ["Taşkın senaryosu", "HAND: Rennó ve diğ. (2008), Nobre ve diğ. (2016)", "30 m"],
              ["Bitki, arazi örtüsü", "Sentinel-2 L2A © Copernicus; ESA WorldCover 2021 (CC BY 4.0)", "10 m"],
              ["Yüzey sıcaklığı", "Landsat 8/9 C2 L2, USGS", "100 m (30 m'ye örneklenmiş)"],
              ["Güneşlenme", "NOAA güneş konumu; BRE 209 (2022)", f"{max(4, int(round(dist / 600)))} m"],
              ["Yerel iklim bölgeleri", "Stewart ve Oke (2012)", f"{boyut} m kenarlı hücre"],
              ["Donatı mesafeleri", "Mekânsal Planlar Yapım Yönetmeliği, Madde 12 (RG 14.06.2014, 29030)", "Sokak ağı"],
              ["Öneri başlıkları", "ÇŞB İmar Planına Esas Etüt Esasları (2015) ile ilişkilendirildi", "Ön gösterge"]]
    B.cizelge("Veri ve yöntem kaynakları.", ["Konu", "Kaynak", "Ölçek ya da yöntem"], ky, sinif="kay")
    B.p(f"Hesaplar kentanalizi {ka.SURUM} ile {e(crs_ad.name)} (EPSG:{crs_ad.to_epsg()}) koordinat sisteminde yapılmıştır. Ara değerler ve uyarılar hesap günlüğündedir.", "not")

    # ---- özet (başa)
    O = Belge()
    O.bolum("Özet", yeni=True)
    O.p(f"{e(yer_ad)} merkezli {s(km2, 1)} km²'lik alan; arazi, zemin, deprem, su, iklim, yapılaşma ve donatı bakımından açık verilerle incelenmiştir. " if tam else
        f"{e(yer_ad)} merkezli {s(km2, 1)} km²'lik alanın arazi ve zemin koşulları açık verilerle incelenmiştir. ")
    if sz is not None and len(sz[2]):
        n_ = sz[2].groupby("karar")["hex_no"].nunique().sort_values(ascending=False)
        O.p(f"Amaç, ayrıntılı etüdün nereden başlaması gerektiğini göstermektir. En sık çıkan öneri başlıkları şunlardır: "
            + ", ".join(f"{e(k[0].lower() + k[1:])} ({v} hücre)" for k, v in n_.head(3).items()) + ".")
    O.g.append("<table class=oz><tbody>" + "".join(f"<tr><td>{a}</td><td>{b_}</td><td class=not style='width:38mm'>{c}</td></tr>" for a, b_, c in bulgu) + "</tbody></table>")
    O.p("Sağdaki sütun bulgunun dayanağını gösterir. “Kaba tahmin” yazanlar yalnız yön gösterir ve ölçümle doğrulanmadan kullanılmamalıdır.", "not")
    O.alt("Sonraki adımlar")
    ad_ = ["Öncelikli hücrelerin ve listelenen yamaçların yerinde görülmesi."] if tam else ["Listelenen yamaçların yerinde görülmesi."]
    if snd is None:
        ad_.append("Alandaki mevcut zemin etüt raporlarından sondaj ve SPT verisinin eklenmesi.")
    if spk is None:
        ad_.append("Parsel ya da mahalle için AFAD Türkiye Deprem Tehlike Haritası'ndan S<sub>S</sub> ve S<sub>1</sub> değerlerinin alınması.")
    if tam:
        ad_ += ["DSİ'den taşkın tehlike haritasının istenmesi ve bu rapordaki senaryoyla karşılaştırılması.",
                "Okul ve sağlık tesisi listelerinin ilgili müdürlüklerden alınarak donatı bölümünün güncellenmesi."]
    O.liste(ad_)

    # ---- kapak
    fig, ax = M.ac(8.27)
    for k in ax.spines.values():
        k.set_visible(False)
    fig.set_facecolor(VURGU)
    ax.set_facecolor(VURGU)
    M.poligon(ax, M.bina, "#f3efe4", 3)
    M.poligon(ax, M.su, "#0f3f3a", 2)
    M.yollar(ax, "#5d9890", 0.9, 0.9, ("sokak",), 2)
    M.yollar(ax, "#e2c548", 1.0, 1.3, ("arter",), 4)
    b_ = io.BytesIO()
    fig.savefig(b_, format="png", dpi=230, facecolor=VURGU)
    from PIL import Image
    c_ = io.BytesIO()
    Image.open(b_).convert("RGB").save(c_, "JPEG", quality=88, subsampling=0)
    kapak = "data:image/jpeg;base64," + base64.b64encode(c_.getvalue()).decode()
    kunye = [("Merkez", f"{s(lat, 4)}° K<br>{s(lon, 4)}° D"), ("Alan", f"{s(km2, 1)} km²"), ("Tarih", tarih),
             ("Hazırlayan", e(hazirlayan) if hazirlayan else "Belirtilmedi")]
    govde = (f"<div class=belge>{e(baslik)}</div><div class=kapak><img src='{kapak}' alt=''><div class=alt><h1>{e(baslik)}</h1>"
             f"<p>Açık verilerle hazırlanmış ön inceleme. Etüt raporu yerine geçmez.</p><table class=kunye style='border:0'><tr>"
             + "".join(f"<td><b>{a}</b>{b}</td>" for a, b in kunye) + "</tr></table></div>"
             "<div class=kay>Kapak: bina ve yollar, © OpenStreetMap katkıcıları</div></div>" + O.html() + B.html())
    metin = (f"<!DOCTYPE html><html lang=tr><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{e(baslik)}</title>"
             f"<style>{_font_css()}{CSS}</style></head><body>{govde}</body></html>")
    kok = f"{ka._ck(alan, 'rapor')}/{alan}_{dist}_rapor"
    with open(kok + ".html", "w", encoding="utf-8") as f:
        f.write(metin)
    with open(kok + "_hesap_gunlugu.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(gunluk))
    print("Rapor (HTML):", kok + ".html")
    if pdf:
        try:
            try:
                from weasyprint import HTML
            except ImportError:                      # Colab'da ilk kullanımda kurulur
                import importlib
                import subprocess
                import sys
                print("PDF için weasyprint kuruluyor…")
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "weasyprint"], check=False)
                importlib.invalidate_caches()
                from weasyprint import HTML
            HTML(string=metin).write_pdf(kok + ".pdf")
            print("Rapor (PDF): ", kok + ".pdf")
        except Exception as ex:
            print(f"PDF üretilemedi ({type(ex).__name__}: {ex}). `!pip install weasyprint -q` sonrası yeniden deneyin; HTML hazır.")
    print("Hesap günlüğü:", kok + "_hesap_gunlugu.txt")
    if eksik:
        print("Üretilemeyen kısımlar:", "; ".join(f"{a} ({h})" for a, h in eksik))
    return kok + ".html"


def sade(h):
    if any(k in h for k in ("Connection", "HTTP", "Timeout", "Proxy", "APIError")):
        return "veri sunucusuna ulaşılamadı; hücre daha sonra yeniden çalıştırılmalı"
    return h if len(h) < 160 else h[:157] + "…"


def temiz(x, d=1):
    if isinstance(x, (float, np.floating)):
        return s(x, 0 if float(x).is_integer() else d)
    return e("–" if x is None else str(x).replace(" — ", ", ").replace("_", " "))


SUTUN = {"kuyu": "Kuyu", "deney": "Deney", "yass_m": "YASS (m)", "son_derinlik_m": "Son derinlik (m)", "N60_min": "N₆₀ en az", "N60_ort": "N₆₀ ort.",
         "tbdy_spt": "Sınıf", "degerlendirilen": "İncelenen", "FS_min": "FS en az", "FS_min_derinlik_m": "Derinliği (m)",
         "sivilasan_kalinlik_m": "Sıvılaşan kalınlık (m)", "LPI_sinifi": "LPI sınıfı", "FS_vs_min": "FS (Vs) en az", "sonuc": "Sonuç",
         "oncelik": "Öncelik", "alan_ha": "Alan (ha)", "derinlik_m": "Derinlik (m)"}


def sutun_ad(c):
    if c in SUTUN:
        return SUTUN[c]
    c = str(c)
    if "60" in c and "30" in c:
        return "(N₆₀)₃₀"
    return e(c.replace("_", " "))


def MPY(ka, c):
    return s(ka.MPYY_MESAFE.get(c, 500))
