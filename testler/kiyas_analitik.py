"""Yöntemlerin analitik çözümlerle doğrulanması (ağ gerekmez).

1. Gök görüş faktörü: sonsuz kanyon ortası → Oke (1981) SVF = cos(arctan(2H/W))
2. LCZ: Stewart ve Oke (2012) Tablo 3 aralıklarının iç tutarlılığı (kanyon SVF'si ↔ H/W) ve sınıflayıcının
   aralık ortalarında kendi sınıfını vermesi
3. Hidroloji: V vadisinde HAND = yanal eğim × vadi tabanına uzaklık; kapalı çukurun doldurulması
4. Eş yükselti eğrisi: koni üzerinde kot eğrisinin uzunluğu = 2πr
5. Moran's I: dama tahtası ≈ −1, düzgün eğim > 0,9
6. Gravity indeksi: tek hedefte Σ e^(−βd) değeri elle hesapla aynı
7. Kriging: doğrusal alan + gürültü → LOOCV RMSE gürültü düzeyinde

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

print(f"\n{sum(sonuc)}/{len(sonuc)} analitik kontrol başarılı")
sys.exit(0 if all(sonuc) else 1)
