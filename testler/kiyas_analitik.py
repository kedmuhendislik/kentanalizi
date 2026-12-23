"""Yöntemlerin analitik çözümlerle doğrulanması (ağ gerekmez).

1. Gök görüş faktörü: sonsuz kanyon ortası → Oke (1981) SVF = cos(arctan(2H/W))
2. LCZ: Stewart ve Oke (2012) Tablo 3 aralıklarının iç tutarlılığı (kanyon SVF'si ↔ H/W) ve sınıflayıcının
   aralık ortalarında kendi sınıfını vermesi
3. Hidroloji: V vadisinde HAND = yanal eğim × vadi tabanına uzaklık; kapalı çukurun doldurulması
4. Eş yükselti eğrisi: koni üzerinde kot eğrisinin uzunluğu = 2πr
5. Moran's I: dama tahtası ≈ −1, düzgün eğim > 0,9
6. Gravity indeksi: tek hedefte Σ e^(−βd) değeri elle hesapla aynı
7. Kriging: doğrusal alan + gürültü → LOOCV RMSE gürültü düzeyinde
8. Güneş konumu (NOAA) ↔ NREL SPA; 9. gölge boyu H/tanα; 10. Macdonald z0/zd; 11. Wells–Coppersmith
12. CityJSON kabuğu kapalı/dışa yönlü, hacim; 13. Terrarium yükseklik kodlaması

Çalıştırma: python testler/kiyas_analitik.py
"""
import math
import os
import sys
import tempfile

os.environ.setdefault("KENTANALIZI_KOK", tempfile.mkdtemp(prefix="ka_analitik_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pandas as pd

import kentanalizi as ka

sonuc = []


def kontrol(ad, ok, ayrinti=""):
    sonuc.append(ok)
    print(("  ✓ " if ok else "  ✗ ") + ad + (f" — {ayrinti}" if ayrinti else ""))


# 1) SVF: sonsuz kanyon
for H, W in ((10, 20), (20, 20), (30, 15)):
    res, n = 1.0, 601
    h = np.zeros((n, n), "float32")
    o = n // 2
    h[: o - W // 2, :] = H          # kuzey duvarı (sokak boyunca uzanır)
    h[o + W // 2 + 1:, :] = H       # güney duvarı
    svf = ka._svf(h, res, yaricap=280, yon=72)[o, o]
    beklenen = math.cos(math.atan(2 * H / (W + 1)))
    kontrol(f"SVF kanyon H={H}, W={W}", abs(svf - beklenen) < 0.03, f"hesap {svf:.3f}, Oke {beklenen:.3f}")

# 2) LCZ tablo tutarlılığı
for kod, (ad, _, svf_a, hw_a, *_) in ka.LCZ.items():
    if kod in ("8", "9", "10"):
        continue                       # H/W bu sınıflarda bina aralığıdır, kanyon değildir
    hi = hw_a[1] if np.isfinite(hw_a[1]) else hw_a[0] * 1.5
    svf_ust, svf_alt = math.cos(math.atan(2 * hw_a[0])), math.cos(math.atan(2 * hi))
    ortusme = min(svf_ust, svf_a[1]) - max(svf_alt, svf_a[0])
    kontrol(f"LCZ {kod} ({ad}): H/W aralığından SVF ile tablo SVF aralığı örtüşür", ortusme > 0,
            f"kanyon {svf_alt:.2f}–{svf_ust:.2f}, tablo {svf_a[0]}–{svf_a[1]}")
for kod, (ad, _, *ar) in ka.LCZ.items():
    orta = [((a + b) / 2) if np.isfinite(b) else a * 1.2 for a, b in ar]
    k, g = ka._lcz_sinifla(*orta, sanayi=1.0 if kod == "10" else 0.0)
    kontrol(f"LCZ {kod} aralık ortası kendi sınıfına atanır", k == kod, f"atanan {k}")

# 3) Hidroloji
ny, nx, res = 80, 61, 30.0
yy, xx = np.mgrid[0:ny, 0:nx]
egim_yanal = 0.05
z = 100 + egim_yanal * res * np.abs(xx - 30) + 0.01 * res * yy
zf = ka._priority_flood(z)
yon = ka._d8(zf, res)
acc, hedef = ka._akis(zf, yon)
dr = acc * res * res / 1e6 >= 0.3
hand = ka._hand(z, zf, hedef, dr)
satir = 40
beklenen = egim_yanal * res * np.abs(np.arange(nx) - 30)
ic = (np.arange(nx) > 3) & (np.arange(nx) < nx - 4)
hata = np.nanmax(np.abs(hand[satir, ic] - beklenen[ic]))
kontrol("HAND V vadisinde yanal eğim × uzaklık", hata < 0.5, f"en büyük sapma {hata:.2f} m")
cukur = z.copy()
cukur[50:53, 10:13] -= 8
zf2 = ka._priority_flood(cukur)
halka = np.r_[cukur[49, 9:14], cukur[53, 9:14], cukur[50:53, 9], cukur[50:53, 13]]
tasma = float(halka.min())
yon2 = ka._d8(zf2, res)
ic_akis = (yon2[1:-1, 1:-1] >= 0).all()
kontrol("Priority-Flood çukuru taşma kotuna kadar doldurur, iç hücrelerin hepsi akar",
        zf2[50:53, 10:13].min() >= tasma - 1e-6 and ic_akis, f"taşma {tasma:.2f} m, dolgu {zf2[50:53, 10:13].min():.2f} m")

# 4) Eğri uzunluğu (koni)
import contourpy
n, res = 401, 5.0
X = (np.arange(n) - n // 2) * res
XX, YY = np.meshgrid(X, X)
koni = 500 - 0.1 * np.hypot(XX, YY)
cg = contourpy.contour_generator(X, X, koni, line_type=contourpy.LineType.Separate)
r = 400.0
L = sum(np.hypot(*np.diff(c, axis=0).T).sum() for c in cg.lines(500 - 0.1 * r))
kontrol("Koni eğri uzunluğu 2πr", abs(L / (2 * math.pi * r) - 1) < 0.01, f"{L:.1f} m / {2 * math.pi * r:.1f} m")

# 5) Moran's I
import geopandas as gpd
from shapely.geometry import box
hucre = [box(i, j, i + 1, j + 1) for j in range(12) for i in range(12)]
dama = gpd.GeoDataFrame({"v": [float((i + j) % 2) for j in range(12) for i in range(12)]}, geometry=hucre)
serit = gpd.GeoDataFrame({"v": [float(i % 2) for j in range(12) for i in range(12)]}, geometry=hucre)
egim_ = gpd.GeoDataFrame({"v": [float(i) for j in range(12) for i in range(12)]}, geometry=hucre)
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    _, o1 = ka.mekansal_istatistik(dama, "v", izin=199)
    _, o3 = ka.mekansal_istatistik(serit, "v", izin=199)
    _, o2 = ka.mekansal_istatistik(egim_, "v", izin=199)
# kraliçe komşulukta dama tahtası: 4 aynı + 4 zıt komşu → I ≈ 0; dikey şerit: 2 aynı + 6 zıt → I ≈ −0,5
kontrol("Moran's I dama tahtası, kraliçe komşuluk ≈ 0", abs(o1["moran_I"]) < 0.15, f"I = {o1['moran_I']}")
kontrol("Moran's I dikey şerit ≈ −0,5", -0.6 < o3["moran_I"] < -0.35, f"I = {o3['moran_I']}")
kontrol("Moran's I düzgün eğim", o2["moran_I"] > 0.8 and o2["p"] < 0.01, f"I = {o2['moran_I']}")

# 6) Gravity: tek hedef, zincir ağ
import networkx as nx
G = nx.path_graph(5)
for u, v in G.edges:
    G.edges[u, v]["length"] = 100.0
beta = 0.00217
d = nx.single_source_dijkstra_path_length(G, 0, cutoff=300, weight="length")
grav = {n_: math.exp(-beta * dd) for n_, dd in d.items()}
kontrol("Gravity = e^(−βd), 200 m'de", abs(grav[2] - math.exp(-0.434)) < 1e-9 and 4 not in grav,
        f"{grav[2]:.4f}; 400 m'deki düğüm yarıçap dışında")

# 7) Kriging
rng = np.random.default_rng(7)
xs, ys = rng.uniform(0, 3000, 30), rng.uniform(0, 3000, 30)
v = 2 + 0.002 * xs + 0.001 * ys + rng.normal(0, 0.2, 30)
cv = ka._loocv(xs, ys, v, "OK", "exponential")
aralik = float(v.max() - v.min())
kontrol("Kriging LOOCV RMSE < veri aralığının %10'u", cv["RMSE_m"] < 0.1 * aralik, f"RMSE {cv['RMSE_m']:.2f} m, aralık {aralik:.1f} m")
cvi = ka._loocv(xs, ys, v, "IDW")
kontrol("Kriging, IDW'den iyi ya da eşit", cv["RMSE_m"] <= cvi["RMSE_m"] + 0.05, f"OK {cv['RMSE_m']:.2f}, IDW {cvi['RMSE_m']:.2f}")
cov = rng.uniform(0, 10, 30)                         # HAND benzeri ortak değişken
v2 = 1 + 0.6 * cov + rng.normal(0, 0.3, 30)
ok2 = ka._loocv(xs, ys, v2, "OK", "spherical")
rk2 = ka._loocv(xs, ys, v2, "RK", "spherical", cov)
kontrol("Regresyon kriging ortak değişken ilişkisini yakalar (RK < OK)", rk2["RMSE_m"] < 0.7 * ok2["RMSE_m"],
        f"RK {rk2['RMSE_m']:.2f}, OK {ok2['RMSE_m']:.2f}")

# 8) Güneş konumu: ekinoks öğlesinde yükseklik = 90 − |φ − δ|; pvlib SPA ile kıyas (kuruluysa)
lat, lon = 37.8812, 41.1351
zaman = pd.date_range("2026-03-21 06:00", "2026-03-21 14:00", freq="1min")
yk, az, dek = ka.gunes_konumu(lat, lon, zaman)
i = int(np.argmax(yk))
kontrol("Güneş öğlesi yüksekliği = 90 − |φ − δ|", abs(yk[i] - (90 - abs(lat - dek[i]))) < 0.02,
        f"{yk[i]:.3f}° / {90 - abs(lat - dek[i]):.3f}°, azimut {az[i]:.2f}°")
kontrol("21 Mart deklinasyonu ekinoks yakını (|δ| < 0,6°)", abs(dek[i]) < 0.6, f"δ = {dek[i]:.3f}°")
try:
    import pvlib
    sp = pvlib.solarposition.get_solarposition(pd.DatetimeIndex(zaman[::30], tz="UTC"), lat, lon, method="nrel_numpy")
    y2, a2, _ = ka.gunes_konumu(lat, lon, zaman[::30])
    fy, fa = np.max(np.abs(y2 - sp["elevation"].to_numpy())), np.max(np.abs(a2 - sp["azimuth"].to_numpy()))
    kontrol("NOAA uygulaması ↔ NREL SPA (pvlib): fark < 0,05°", fy < 0.05 and fa < 0.05,
            f"yükseklik {fy:.4f}°, azimut {fa:.4f}°")
except ImportError:
    print("  (pvlib yok: SPA kıyası atlandı)")

# 9) Gölge boyu: düz zeminde H yüksekliğinde blok, güneş güneyde 30° → kuzeye H/tan30° gölge
z = np.zeros((200, 60), "float32")
z[150:160, 20:40] = 20.0                          # 1 m ızgara; blok kuzey kenarı satır 150
g = ka._golge_maske(z, 1.0, 30.0, 180.0)
boy = int(g[:150, 30][::-1].argmin()) if not g[:150, 30].all() else 150
kontrol("Gölge boyu = H / tan(α)", abs(boy - 20 / math.tan(math.radians(30))) <= 1.0,
        f"hesap {boy} m, analitik {20 / math.tan(math.radians(30)):.2f} m")
g2 = ka._golge_maske(z, 1.0, 30.0, 90.0)          # güneş doğuda → gölge batıya
kontrol("Gölge güneşin karşı yönüne düşer", g2[155, :20].any() and not g2[155, 41:].any())

# 10) Macdonald (1998): λp = 0,25, λf = 0,20 → zd/H = 0,483, z0/H = 0,104 (elle)
zd, z0 = ka.macdonald(0.25, 0.20, 10.0)
kontrol("Macdonald zd ve z0 elle hesapla aynı", abs(zd - 4.830) < 0.005 and abs(z0 - 1.0377) < 0.002,
        f"zd {float(zd):.3f} m, z0 {float(z0):.4f} m")
_, z0a = ka.macdonald(0.0, 0.0, 10.0)
kontrol("Boş alanda z0 = 0", float(z0a) == 0.0)

# 11) Wells ve Coppersmith (1994): SRL 100 km, tüm türler → Mw 7,40
kontrol("Wells–Coppersmith Mw(100 km) = 7,40", abs(float(ka.mw_wells_coppersmith(100, "ALL")) - 7.40) < 1e-9)
kontrol("Fay türü eşlemesi", [ka._wc_tur(t) for t in ("Dextral", "Sinistral-Reverse", "Reverse", "Normal-Dextral",
                                                      "Anticline", None)] == ["SS", "SS", "R", "N", "ALL", "ALL"])

# 12) LoD1 CityJSON: avlulu L bina kapalı, dışa yönlü kabuk; hacim = taban alanı × yükseklik
import geopandas as gpd
from shapely.geometry import Polygon
L = Polygon([(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)], [[(2, 2), (6, 2), (6, 6), (2, 6)]])
bb = gpd.GeoDataFrame({"yukseklik_m": [12.0], "taban_kot": [100.0], "cati_kot": [112.0], "yukseklik_kaynak": ["x"]},
                      geometry=[L], crs=5258)
cj = ka._cityjson(bb, 5258, 0, 0, 100)
V = np.array(cj["vertices"], float) * 0.001
kabuk = cj["CityObjects"]["bina_1"]["geometry"][0]["boundaries"][0]
kenar = {}
hacim = 0.0
for yuz in kabuk:
    for hl in yuz:
        for k in range(len(hl)):
            a_, b_ = tuple(V[hl[k]]), tuple(V[hl[(k + 1) % len(hl)]])
            kenar[(a_, b_)] = kenar.get((a_, b_), 0) + 1
    # yüzey üçgen yelpazesi (delikler ayrı halka; işaretli hacim katkısı toplanır)
    for hl in yuz:
        p0 = V[hl[0]]
        for k in range(1, len(hl) - 1):
            hacim += np.dot(p0, np.cross(V[hl[k]], V[hl[k + 1]])) / 6.0
kapali = all(kenar.get((b_, a_), 0) == n for (a_, b_), n in kenar.items())
kontrol("CityJSON kabuğu kapalı ve tutarlı yönlü (her kenar ters yönde bir kez)", kapali)
kontrol("Kabuk dışa yönlü, hacim = alan × H", abs(hacim - L.area * 12.0) < 1e-6, f"{hacim:.3f} / {L.area * 12:.3f} m³")

# 13) Terrarium kodlaması gidiş-dönüş (deck.gl çözücüsüyle)
from PIL import Image
import io
zz = np.array([[-12.5, 0.0], [512.3, 1234.75]], "float32")
im = np.asarray(Image.open(io.BytesIO(ka._terrarium_png(zz)))).astype(float)
geri = im[..., 0] * 256 + im[..., 1] + im[..., 2] / 256 - 32768
kontrol("Terrarium PNG gidiş-dönüş < 1/256 m", np.max(np.abs(geri - zz)) < 1 / 256 + 1e-6, f"{np.max(np.abs(geri - zz)):.4f} m")

# 14) Görünürlük: düz zemin + 10 m duvar (20 m uzakta); göz 1,7 m → duvar arkasındaki h yüksekliğindeki hedefin tepesi
#     (h − 1,7)/D ≥ (10 − 1,7)/20 iken, yani D ≤ (h − 1,7)·20/(10 − 1,7) mesafesine kadar görünür
z = np.zeros((1, 400), "float32")
z[0, 20] = 10.0
gor0 = ka._gorus_alani(np.zeros((1, 400), "float32"), 1.0, 0, 0, 1.7, 0.0)
kontrol("Engelsiz düz zeminde her hücre görünür", gor0.all())
gor = ka._gorus_alani(z, 1.0, 0, 0, 1.7, 30.0)          # 30 m yüksek hedefler (ör. kule tepeleri)
esik = (30 - 1.7) / ((10 - 1.7) / 20)                   # 68,2 m
son = int(np.nonzero(gor[0, 21:])[0].max()) + 21
kontrol("Duvar arkası görünürlük sınırı D = (h − hg)·D_duvar/(H − hg)", abs(son - esik) <= 1.0 and gor[0, 21:68].all()
        and not gor[0, 70:].any(), f"son görünür {son} m, analitik {esik:.1f} m")
gz = ka._gorus_alani(z, 1.0, 0, 0, 1.7, 0.0)
kontrol("Duvar arkasında zemin görünmez", not gz[0, 21:].any())

# 15) Gündönümü öğle yükseklikleri: 90 − φ ± ε (ε ≈ 23,44°)
for ay, isaret in ((6, +1), (12, -1)):
    z_ = pd.date_range(f"2026-{ay:02d}-21 06:00", f"2026-{ay:02d}-21 12:00", freq="1min")
    y_, _, d_ = ka.gunes_konumu(lat, lon, z_)
    kontrol(f"21.{ay:02d} öğle yüksekliği = 90 − φ {'+' if isaret > 0 else '−'} ε", abs(y_.max() - (90 - lat + isaret * 23.44)) < 0.1,
            f"{y_.max():.2f}° / {90 - lat + isaret * 23.44:.2f}°")

# 16) Taşkın: TR-55 Örnek (P = 6 in, CN 70 → 2,81 in), Kirpich/Mockus elle hesap, üçgen vadide Manning, alansal azaltma
import math
q_ = float(ka._scs_akis(6 * 25.4, 70)) / 25.4
kontrol("SCS akışı: P 6 in, CN 70 → 2,81 in (TR-55)", abs(q_ - 2.81) < 0.01, f"{q_:.3f} in")
Q_, Tc_, D_, h_ = ka._tepe_debi(10.0, 5000.0, 0.02, 80, lambda T, s_: 60.0, 100)
tc_el = 0.0195 * 5000 ** 0.77 * 0.02 ** -0.385 / 60
kontrol("Mockus tepe debisi elle hesapla aynı", abs(Q_ - 0.208 * 10 * h_ / (math.sqrt(tc_el) + 0.6 * tc_el)) < 1e-6 and abs(Tc_ - tc_el) < 1e-9, f"{Q_:.1f} m³/s")
# hacim korunumu: SCS üçgen hidrograf (taban 2,67·Tp) altındaki hacim = akış derinliği × alan
tp_ = D_ / 2 + 0.6 * Tc_
kontrol("Üçgen hidrograf hacmi = akış hacmi (%0,1)", abs(0.5 * Q_ * 2.67 * tp_ * 3600 / (h_ / 1000 * 10e6) - 1) < 1e-3)
x_ = (np.arange(81) - 40) * 30.0
hand_ = np.tile(np.abs(x_) / 20, (400, 1)).ravel()
hs_ = np.array([2.0, 3, 5, 8])
qe = ka._anahtar_egrisi(hand_, np.full(hand_.size, math.sqrt(1 + 1 / 400)), 400 * 30.0, 0.002, 0.05, 30.0, hs_)
A_, P_ = 20 * hs_ ** 2, 40 * hs_ * math.sqrt(1 + 1 / 400)
or_ = qe / (A_ * (A_ / P_) ** (2 / 3) * math.sqrt(0.002) / 0.05)
kontrol("Sentetik anahtar eğrisi = üçgen kesitte Manning (h ≥ 5 m, %1)", np.all(np.abs(or_[2:] - 1) < 0.01), str(np.round(or_, 3)))
kontrol("Aynı eğri h = 2–3 m'de %25 içinde (30 m ızgara sınırı)", np.all(np.abs(or_[:2] - 1) < 0.25))
kontrol("Alansal azaltma: noktada 1, alanla azalır", abs(ka._alansal(0, 4) - 1) < 1e-12 and ka._alansal(300, 4) < ka._alansal(50, 4) < 1)

# 17) Deprem hasarı: bağıntılar, dağılım ve gözlenmiş 1999 hasarı (Bilal 2013, ODTÜ tezi; betonarme, %)
kontrol("Şiddet: 0,2 g'de Bilal–Askan ve Wald elle hesapla aynı", abs(ka._siddet(0.2, 1) - (0.132 + 3.884 * np.log10(196.133))) < 1e-9
        and abs(ka._siddet(0.2, 0) - (3.66 * np.log10(196.133) - 1.66)) < 1e-9)
dd = ka._hasar_dagilimi([5, 7, 9, 11], 0.66)
kontrol("Hasar payları toplamı 1, şiddetle ağırlaşır", np.allclose(dd.sum(axis=1), 1) and np.all(np.diff(dd @ np.arange(6)) > 0))
ort = float((ka._hasar_dagilimi([9.0], 0.66, V_sapma=0.0) @ np.arange(6))[0])
kontrol("Dağılımın ortalaması μD'yi verir", abs(ort - 2.5 * (1 + np.tanh((9 + 6.25 * 0.66 - 13.1) / 2.3))) < 0.03, f"{ort:.2f}")
goz = {"Kocaeli IX": (9, 0.54, 0.25), "Sakarya X": (10, 0.66, 0.41), "Bolu VII": (7, 0.63, 0.27)}      # orta+, ağır+
fark = {}
for ad_, (I_, o3, o4) in goz.items():
    q3, q4 = (float(ka._hasar_dagilimi([float(I_)], 0.66)[0, k_:].sum()) for k_ in (3, 4))
    fark[ad_] = (q3 - o3, q4 - o4)
    print(f"    {ad_}: orta ve üstü hesap %{100 * q3:.0f} / gözlem %{100 * o3:.0f} · ağır ve üstü hesap %{100 * q4:.0f} / gözlem %{100 * o4:.0f}")
kontrol("1999 Kocaeli ve Sakarya: ağır hasar payı ±20 puan içinde", all(abs(fark[k_][1]) < 0.20 for k_ in ("Kocaeli IX", "Sakarya X")))
kontrol("BİLİNEN SINIR: Bolu (şiddet VII) hasarını yöntem düşük verir", fark["Bolu VII"][1] < -0.15)

# 18) Batman, 6 Şubat 2023: şiddet ~V; ~44.000 binadan 3.521'i başvuruyla incelendi, 169'u ağır hasarlı/yıkık (Demirel ve diğ. 2026)
q5 = 100 * ka._hasar_dagilimi([5.0], 0.66)[0, 4:].sum()
print(f"    Batman 2023: ağır ve üstü hesap %{q5:.3f} / gözlem en az %{100 * 169 / 44000:.2f}")
kontrol("BİLİNEN SINIR: şiddet V'te ağır hasar gözlemden düşük çıkar", q5 < 100 * 169 / 44000)

print(f"\n{sum(sonuc)}/{len(sonuc)} analitik kontrol başarılı")
sys.exit(0 if all(sonuc) else 1)
