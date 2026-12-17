"""Sıvılaşma modülünün yayımlanmış kıyas vakasıyla doğrulanması.

Kaynak: Evin Alpaslan (2025), "Zeminlerin sıvılaşma potansiyelinin SPT ve Vs temelinde analiz edilmesi,
örnek bir uygulama", Yüksek Lisans Tezi, Batman Üniversitesi (danışman Doç. Dr. Nuray Alpaslan).
Saha: Batman kent merkezi alüvyonu; SK-1…SK-4 (20 m), 6,50–11,45 m siltli kum (SM), CE = 0,75, SDS = 0,485.

Tezin hesap zinciri TBDY 2018 Ek 16B ile birebir aynıdır. Tez σvo'yu tüm derinlikte γ = 18,3 kN/m³ ile
hesaplamıştır (Çizelge'de γd = 21,1 yazılı ama kullanılmamış); kıyasta aynı kabul kullanılır.

Çalıştırma: KENTANALIZI_KOK=/tmp/ka python testler/kiyas_alpaslan2025.py
"""
import os
import sys

os.environ.setdefault("KENTANALIZI_KOK", "/tmp/ka_kiyas")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import io
import contextlib

import numpy as np
import pandas as pd

import kentanalizi as ka

YASS = {"SK-1": 5, "SK-2": 3, "SK-3": 5, "SK-4": 3}
# kuyu, derinlik, N, IDI | tez: N1,60  N1,60f  σ'vo  CRR  τR  rd  τdeprem  FS(Mw6,5)  FS(Mw7,5)
TEZ = [
    ("SK-1", 6.5, 9, 7.1, 6.15, 6.34, 104.23, .08, 12.01, .95, 14.25, .84, .59),
    ("SK-1", 8.0, 13, 8.3, 8.33, 8.78, 116.97, .10, 16.84, .94, 17.35, .97, .67),
    ("SK-1", 9.5, 12, 6.4, 7.35, 7.48, 129.71, .09, 16.81, .92, 20.17, .83, .58),
    ("SK-1", 11.0, 11, 5.2, 6.76, 6.77, 142.44, .09, 18.46, .88, 22.34, .83, .57),
    ("SK-2", 6.5, 12, 6.1, 9.06, 9.31, 84.62, .11, 13.40, .95, 14.25, .94, .65),
    ("SK-2", 8.0, 17, 7.3, 11.90, 12.27, 97.35, .13, 18.22, .94, 17.35, 1.05, .73),
    ("SK-2", 9.5, 10, 5.7, 6.64, 7.03, 110.08, .09, 14.27, .92, 20.17, .71, .49),
    ("SK-2", 11.0, 11, 5.6, 7.26, 7.30, 122.82, .09, 15.92, .88, 22.34, .71, .49),
    ("SK-3", 6.5, 10, 7.6, 6.84, 7.13, 104.24, .08, 12.01, .95, 14.25, .84, .59),
    ("SK-3", 8.0, 11, 6.1, 7.06, 7.17, 116.97, .09, 15.16, .94, 17.35, .87, .61),
    ("SK-3", 9.5, 12, 5.8, 7.35, 7.37, 129.71, .09, 16.81, .92, 20.17, .83, .58),
    ("SK-3", 11.0, 10, 7.2, 6.15, 6.36, 142.44, .08, 16.41, .88, 22.34, .73, .51),
    ("SK-4", 6.5, 10, 7.8, 7.55, 7.89, 84.62, .10, 11.58, .95, 14.25, .81, .59),
    ("SK-4", 8.0, 12, 6.5, 8.46, 8.60, 97.35, .10, 14.02, .94, 17.35, .81, .56),
    ("SK-4", 9.5, 13, 5.2, 8.61, 8.62, 110.09, .10, 15.85, .92, 20.17, .79, .55),
    ("SK-4", 11.0, 16, 6.7, 10.56, 10.75, 122.82, .12, 19.50, .88, 22.34, .87, .66),
]
SUT = ["kuyu", "derinlik_m", "N", "IDI", "t_N160", "t_N160f", "t_sige", "t_CRR", "t_tauR", "t_rd", "t_taud",
       "t_FS65", "t_FS75"]
# Tezde saptanan hesap hataları (ayrıntı: KIYAS.md)
# FS'i yuvarlamanın açıklayamayacağı kadar değiştiren hatalar
BILINEN = {("SK-3", 6.5): "CRR 0,0887 → 0,08'e kesilmiş (yuvarlama 0,09) → FS 0,84 yerine 0,93",
           ("SK-4", 11.0): "τR hatalı (19,5; CRR·CM·σ'vo = 21,2) → FS 0,87 yerine 0,95"}
# Ara değer hataları/tutarsızlıkları (FS'e etkisi yuvarlama düzeyinde)
ARA = {("SK-2", 9.5): "α hatalı (0,36; IDI=5,7 için doğrusu 0,017) → N1,60f 7,03 yerine 6,68",
       ("SK-2", 6.5): "N1,60f = 0,03 + 1,01·9,06 = 9,18 olmalı; tabloda 9,31",
       ("SK-2", 8.0): "N1,60 = 11,99; tabloda 11,9 yazılmış (sonraki adımlarda 11,99 kullanılmış)"}

# Çizelge 4.11 (MASW-1, SK-1, Mw 6,5): derinlik, Vs, IDI | tez Vs1, CRR, FS — tez PGA = 0,32 g kullanmış
TEZ_VS = [(6.5, 180, 7.1, 178.2, .13, .85), (8.0, 182, 8.3, 174.72, .12, .72),
          (9.5, 194, 6.4, 182.36, .15, .84), (11.0, 185, 5.2, 170.2, .11, .75)]
BILINEN_VS = {11.0: "σvo/σ'vo = 1,41 yerine 1,14 yazılmış → CSR düşük, FS yüksek"}


def sessiz(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


def calistir():
    tz = pd.DataFrame(TEZ, columns=SUT)
    girdi = tz[["kuyu", "derinlik_m", "N", "IDI"]].assign(zemin="SM", CE=0.75, CS=1.0, CB=1.0,
                                                             yass_m=tz["kuyu"].map(YASS))
    sonuc = {}
    for mw, kol in ((6.5, "t_FS65"), (7.5, "t_FS75")):
        d, k = sessiz(ka.sivilasma, veri=girdi, SDS=0.485, Mw=mw, gamma=18.3)
        d = d.reset_index(drop=True)
        m = tz.merge(d, on=["kuyu", "derinlik_m"])
        if mw == 7.5:
            m["t_FS"] = m[kol]
            # tez Mw 7,5'te CM = 1 almış (TBDY: 0,996) — yuvarlama
        else:
            m["t_FS"] = m[kol]
        sonuc[mw] = (m, k)
    return sonuc


def denetle():
    sonuc = calistir()
    m, k = sonuc[6.5]
    satir = []
    hatalar = []

    def kontrol(ad, ok):
        satir.append((ad, ok))
        if not ok:
            hatalar.append(ad)

    bilinen = m.apply(lambda r: (r["kuyu"], r["derinlik_m"]) in BILINEN, axis=1)
    ara = m.apply(lambda r: (r["kuyu"], r["derinlik_m"]) in ARA, axis=1)
    kontrol("N1,60 (tez CN'yi 2 haneye yuvarlamış, ±0,12)", (m["N1_60"] - m["t_N160"]).abs().max() <= 0.12)
    kontrol("N1,60f (hata/tutarsızlık satırları dışında, ±0,10)",
            (m.loc[~bilinen & ~ara, "N1_60f"] - m.loc[~bilinen & ~ara, "t_N160f"]).abs().max() <= 0.10)
    kontrol("α hatası saptandı (SK-2 9,5 m: N1,60f farkı > 0,3)",
            float((m.loc[(m["kuyu"] == "SK-2") & (m["derinlik_m"] == 9.5), "N1_60f"]
                   - m.loc[(m["kuyu"] == "SK-2") & (m["derinlik_m"] == 9.5), "t_N160f"]).abs().iloc[0]) > 0.3)
    kontrol("σ'vo (±0,05 kPa)", (m["sigma_vo_e"] - m["t_sige"]).abs().max() <= 0.05)
    kontrol("rd (±0,006)", (m["rd"] - m["t_rd"]).abs().max() <= 0.006)
    kontrol("τdeprem (±0,05 kPa)", (m["tau_deprem"] - m["t_taud"]).abs().max() <= 0.05)
    kontrol("CM Mw 6,5 = 1,44", abs(m["CM"].iloc[0] - 1.44) <= 0.005)
    kontrol("CRR7,5 (tez 2 haneye yuvarlamış/kesmiş, ±0,01)", (m["CRR75"] - m["t_CRR"]).abs().max() <= 0.01)
    kontrol("Tezin kendi FS = τR/τdeprem tutarlılığı (±0,01)",
            ((m["t_tauR"] / m["t_taud"]).round(2) - m["t_FS"]).abs().max() <= 0.011)
    # izin verilen FS farkı = CRR'nin 2 haneye yuvarlanmasının etkisi (±0,005/CRR) + 0,015
    izin = m["FS"] * 0.0051 / m["CRR75"] + 0.015
    fark = (m["FS"] - m["t_FS"]).abs()
    kontrol("FS Mw 6,5: 14 satır yuvarlama sınırında", (fark[~bilinen] <= izin[~bilinen]).all())
    kontrol("FS Mw 6,5: 2 hatalı satır yuvarlamayla açıklanamıyor", (fark[bilinen] > izin[bilinen]).all())
    kontrol("Karar Mw 6,5: 16/16 aynı (FS < 1,10)", ((m["FS"] < 1.10) == (m["t_FS"] < 1.10)).all())
    m75, k75 = sonuc[7.5]
    b75 = m75.apply(lambda r: (r["kuyu"], r["derinlik_m"]) in BILINEN, axis=1)
    izin75 = m75["FS"] * 0.0051 / m75["CRR75"] + 0.015
    kontrol("FS Mw 7,5: hatalı satırlar dışında yuvarlama sınırında",
            ((m75["FS"] - m75["t_FS"]).abs()[~b75] <= izin75[~b75]).all())
    kontrol("Karar Mw 7,5: 16/16 aynı", ((m75["FS"] < 1.10) == (m75["t_FS"] < 1.10)).all())
    kontrol("LPI hesaplandı (4 kuyu > 0)", (k["LPI"] > 0).all())

    # Vs (Andrus ve Stokoe) — tezin PGA = 0,32 g kabulüyle formül zinciri
    vz = pd.DataFrame([(r[0], r[1], r[2]) for r in TEZ_VS], columns=["derinlik_m", "Vs", "IDI"])
    vz = vz.assign(kuyu="SK-1", N=[9, 13, 12, 11], zemin="SM", CE=0.75, yass_m=5)
    dv, _ = sessiz(ka.sivilasma, veri=vz, SDS=0.485, Mw=6.5, gamma=18.3, pga_g=0.32)
    dv = dv.reset_index(drop=True)
    tv = pd.DataFrame(TEZ_VS, columns=["derinlik_m", "Vs", "IDI", "t_Vs1", "t_CRR", "t_FS"])
    mv = tv.merge(dv[["derinlik_m", "Vs1", "CRR75_vs", "FS_vs"]], on="derinlik_m")
    bv = mv["derinlik_m"].isin(BILINEN_VS)
    kontrol("Vs1 (tez CV'yi 2 haneye yuvarlamış, ±1,5 m/s)", (mv["Vs1"] - mv["t_Vs1"]).abs().max() <= 1.5)
    kontrol("CRR7,5 Vs (±0,01)", (mv["CRR75_vs"] - mv["t_CRR"]).abs().max() <= 0.01)
    izv = mv["FS_vs"] * 0.0051 / mv["CRR75_vs"] + 0.02
    kontrol("FS Vs (bilinen hata dışında, yuvarlama sınırında)", ((mv["FS_vs"] - mv["t_FS"]).abs()[~bv] <= izv[~bv]).all())
    kontrol("FS Vs 11,0 m: oran hatası yuvarlamayla açıklanamıyor", ((mv["FS_vs"] - mv["t_FS"]).abs()[bv] > izv[bv]).all())

    print("Kıyas: E. Alpaslan (2025), Batman Üniv. YL tezi — TBDY 2018 Ek 16B")
    for ad, ok in satir:
        print(("  ✓ " if ok else "  ✗ ") + ad)
    tablo = m[["kuyu", "derinlik_m", "N1_60", "t_N160", "N1_60f", "t_N160f", "CRR75", "t_CRR", "FS", "t_FS"]]
    tablo = tablo.assign(not_=[BILINEN.get((a, b), ARA.get((a, b), "")) for a, b in zip(m["kuyu"], m["derinlik_m"])])
    print(tablo.to_string(index=False))
    print(f"\nVs satırları:\n{mv.to_string(index=False)}")
    print(f"\n{len(satir) - len(hatalar)}/{len(satir)} kontrol başarılı")
    return not hatalar, m, mv


if __name__ == "__main__":
    ok, _, _ = denetle()
    sys.exit(0 if ok else 1)
