"""TBDY 2018 tasarım spektrumu — yayımlanmış rapor değerleriyle kıyas (ağ gerekmez).

Kaynaklar (proje arşivindeki örnek geoteknik raporlar; değerler AFAD TDTH çıktısıdır):
  A) Verizem örnek raporu, Manisa (Tablo 24): Ss 1,164, S1 0,286, ZD → Fs 1,034, F1 2,028, SDS 1,204, SD1 0,58,
     TA 0,096, TB 0,482, TL 6; düşey TAD 0,032, TBD 0,161, TLD 3
  B) Jeo_Tasima örnek raporu, Muğla (s. 22): ZD; DD-1…DD-4 için Ss/S1 → SDS/SD1 (7 basamak); DTS tablosu
Çalıştırma: python testler/kiyas_tbdy_spektrum.py
"""
import os
import sys
import tempfile

os.environ.setdefault("KENTANALIZI_KOK", tempfile.mkdtemp(prefix="ka_spektrum_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np

import kentanalizi as ka

sonuc = []


def kontrol(ad, ok, ayrinti=""):
    sonuc.append(bool(ok))
    print(("✓ " if ok else "✗ ") + ad + (f"  [{ayrinti}]" if ayrinti else ""))


# A) Verizem — rapor 3 basamak yuvarlar
p, sp = ka.tasarim_spektrumu(1.164, 0.286, "ZD", duzey="DD-0")
for k, v in {"Fs": 1.034, "F1": 2.028, "SDS": 1.204, "SD1": 0.58, "TA": 0.096, "TB": 0.482, "TAD": 0.032,
             "TBD": 0.161, "TLD": 3}.items():
    kontrol(f"Verizem {k} = {v}", abs(p[k] - v) <= 0.0006 if k != "SD1" else abs(p[k] - v) <= 0.005,
            f"hesap {p[k]:.4f}")

# B) Jeo_Tasima — rapor tam değeri yazar
B = {"DD-1": (1.664, 1.664, 0.414, 0.780804), "DD-2": (0.868, 1.0006304, 0.218, 0.471752),
     "DD-3": (0.347, 0.5282728, 0.092, 0.2208), "DD-4": (0.26, 0.41392, 0.07, 0.168)}
for dd, (ss, sds, s1, sd1) in B.items():
    p, _ = ka.tasarim_spektrumu(ss, s1, "ZD", duzey=dd)
    kontrol(f"Jeo_Tasima {dd} SDS {sds}", abs(p["SDS"] - sds) < 1e-9, f"hesap {p['SDS']:.7f}")
    kontrol(f"Jeo_Tasima {dd} SD1 {sd1}", abs(p["SD1"] - sd1) < 1e-9, f"hesap {p['SD1']:.7f}")
p2, _ = ka.tasarim_spektrumu(0.868, 0.218, "ZD", bks=2)
p1, _ = ka.tasarim_spektrumu(0.868, 0.218, "ZD", bks=1)
kontrol("DTS (DD-2 SDS 1,0006 ≥ 0,75): BKS=2 → 1, BKS=1 → 1a", p2["DTS"] == "1" and p1["DTS"] == "1a",
        f"{p2['DTS']}, {p1['DTS']}")
kontrol("DTS sınırları (0,33 / 0,50 / 0,75)", [ka.deprem_tasarim_sinifi(v) for v in (0.32, 0.33, 0.49, 0.5, 0.74, 0.75)]
        == ["4", "3", "3", "2", "2", "1"])

# C) Denklem 2.2 / 2.5 süreklilik ve uç değerler
SDS, SD1 = 1.204, 0.58
TA, TB = 0.2 * SD1 / SDS, SD1 / SDS
s, d, de = ka.spektrum_ordinat([0, TA, TB, 6.0, 8.0, TA / 3, TB / 3, 3.0, 3.5], SDS, SD1)
kontrol("Sae(0) = 0,4·SDS, Sae(TA) = Sae(TB) = SDS", np.allclose([s[0], s[1], s[2]], [0.4 * SDS, SDS, SDS]))
kontrol("Sae(TL) = SD1/TL ve T > TL'de SD1·TL/T²", np.isclose(s[3], SD1 / 6) and np.isclose(s[4], SD1 * 6 / 64))
kontrol("SaeD(0) = 0,32·SDS, SaeD(TAD) = SaeD(TBD) = 0,8·SDS, SaeD(TLD) = 0,8·SDS·TBD/TLD",
        np.allclose([d[0], d[5], d[6], d[7]], [0.32 * SDS, 0.8 * SDS, 0.8 * SDS, 0.8 * SDS * (TB / 3) / 3.0]))
kontrol("Düşey spektrum TLD'den sonra tanımsız (TBDY 2.3.5)", np.isnan(d[8]))
kontrol("Sde(T) = T²/(4π²)·g·Sae(T) (Denk. 2.4)", np.isclose(de[2], TB ** 2 / (4 * np.pi ** 2) * 9.81 * SDS))
kontrol("Tablo uçları sabit (Ss ≤ 0,25, Ss ≥ 1,50)", ka.zemin_katsayilari(0.1, 0.05, "ZE") == (2.4, 4.2)
        and ka.zemin_katsayilari(2.0, 0.9, "ZE") == (0.8, 2.0))
try:
    ka.zemin_katsayilari(0.5, 0.2, "ZF")
    kontrol("ZF için sahaya özel analiz uyarısı", False)
except ValueError:
    kontrol("ZF için sahaya özel analiz uyarısı", True)

print(f"\n{sum(sonuc)}/{len(sonuc)} spektrum kıyası başarılı")
sys.exit(0 if all(sonuc) else 1)
