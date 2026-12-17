# Doğrulama kayıtları

kentanalizi'ye giren her mühendislik modülü üç şeyle birlikte gelir: **genel yöntem** (yönetmelik ya da hakemli yayın),
**yayımlanmış bir kıyas vakası** (modül o vakanın sonuçlarını üretmek zorunda) ve **sınır etiketi** (çıktıda yazılı).
Tekil vakalar sistemi doğrulamaz; kıyas vakası, yöntemin koda doğru aktarıldığını gösterir.

Kaynak kabul ölçütü: yöntem doğru (yönetmelik/yayınla karşılaştırıldı), veri izlenebilir, sayılar kendi içinde tutarlı.

| Modül | Yöntem | Kıyas | Sonuç | Test |
|---|---|---|---|---|
| Sıvılaşma `sivilasma` | TBDY 2018 16.6 + Ek 16B; Vs: Andrus ve Stokoe (2000) | E. Alpaslan (2025), Batman | 19/19 kontrol | `testler/kiyas_alpaslan2025.py` |
| Şişme `sisme` | 7 niteliksel sınıflama + 5 ampirik bağıntı | Tutuş, Akgül, Alpaslan (2021), Batman | sınıflar birebir | `testler/uctan_uca.py` |
| SPT zemin sınıfı `sondaj` | TBDY 2018 Tablo 16.1, (N60)30 harmonik ortalama | örnek etüt raporu SK-1 | (N60)30 = 14,8 → ZE/ZD sınırı | `testler/uctan_uca.py` |
| Vs30 tahmini `vs30` | Wald ve Allen (2007), aktif tektonik eşikler (USGS) | Can (2021), Şekho (2023) MASW, 14 mahalle | Colab'da `vs30_kiyas` | `testler/uctan_uca.py` |

---

## 1. Sıvılaşma — E. Alpaslan (2025)

**Kaynak:** Evin Alpaslan, *Zeminlerin sıvılaşma potansiyelinin SPT ve Vs temelinde analiz edilmesi, örnek bir uygulama*,
Yüksek Lisans Tezi, Batman Üniversitesi, Ağustos 2025 (danışman Doç. Dr. Nuray Alpaslan).
Saha: Batman kent merkezi alüvyonu; SK-1…SK-4 (20 m), 6,50–11,45 m siltli kum (SM), YASS 5 / 3 m, CE = 0,75,
SDS = 0,485, Mw = 6,5 ve 7,5.

**Yöntem denetimi:** Tezin denklemleri TBDY 2018 Ek 16B ile birebir aynı:
CN = 9,78·√(1/σ'vo) ≤ 1,70 · N1,60 = N·CN·CR·CS·CB·CE · N1,60f = α + β·N1,60 ·
CRR7,5 = 1/(34−N) + N/135 + 50/(10N+45)² − 1/200 · CM = 10^2,24/Mw^2,56 ·
τR = CRR7,5·CM·σ'vo · τdeprem = 0,65·σvo·(0,4·SDS)·rd · FS = τR/τdeprem ≥ 1,10.
Tezin 3.16 denkleminde τR için σvo yazıyor; hesapta doğru olarak σ'vo kullanılmış (dizgi hatası).

**Sayısal kıyas (16 deney, Mw 6,5 ve 7,5):**
- N1,60, σ'vo, rd, τdeprem, CM: tolerans içinde (tez CN'yi iki haneye yuvarlamış).
- CRR7,5: ±0,01 içinde (tez CRR'yi iki haneye yuvarlamış, bazı satırlarda kesmiş).
- FS: 14 satır CRR yuvarlamasının açıkladığı sınır içinde; karar (FS < 1,10) Mw 6,5 ve 7,5'te 16/16 aynı.

**Tezde saptanan hatalar** (modülün kendisi değil, kıyas bunları ortaya çıkardı):

| Kuyu | Derinlik | Hata | Etki |
|---|---|---|---|
| SK-3 | 6,50 m | CRR 0,0887 → 0,08'e kesilmiş (SK-1 satırıyla aynı τR) | FS 0,84 yazılmış, doğrusu 0,93 |
| SK-4 | 11,00 m | τR 19,5 yazılmış; CRR·CM·σ'vo = 21,2 | FS 0,87 yazılmış, doğrusu 0,95 |
| SK-2 | 9,50 m | α = 0,36 (IDI 5,7 için doğrusu 0,017) | N1,60f 7,03 yerine 6,68; FS'e etkisi yuvarlama düzeyinde |
| SK-2 | 6,50 m | N1,60f = 0,03 + 1,01·9,06 = 9,18 olmalı; 9,31 yazılmış | yuvarlama düzeyinde |
| SK-2 | 8,00 m | N1,60 11,99 yerine 11,9 yazılmış | yok (sonraki adımda 11,99 kullanılmış) |

Hiçbiri sonucu değiştirmiyor: tüm deneylerde FS < 1,10.

**Birim hacim ağırlık:** Tez σvo'yu tüm derinlikte γ = 18,3 kN/m³ ile hesaplamış; çizelgede doygun γ = 21,1 yazılı
ama kullanılmamış. Doygun değer kullanılsaydı FS ortalama −0,006 değişirdi (en çok 0,02): sonuca etkisiz.

**Vs yöntemi (Andrus ve Stokoe 2000):** Formül zinciri (Vs1 = Vs·(100/σ'vo)^0,25; Vs1* = 215 − 0,5·(IDI−5);
CRR = 0,022·(Vs1/100)² + 2,8·(1/(Vs1*−Vs1) − 1/Vs1*)) tezle tutarlı. Ancak:
- Vs çizelgelerinde amax = **0,32 g** kullanılmış; SPT analizi ise TBDY gereği 0,4·SDS = **0,194 g** ile yapılmış.
  Metinde ayrıca "maksimum yüzey ivmesi 0,139 g" geçiyor. İki yöntem farklı deprem yüküyle hesaplanmış.
- 11,00 m satırlarında σvo/σ'vo = 1,41 yerine 1,14 yazılmış (CSR düşük, FS yüksek çıkmış).
- SK-2…SK-4 Vs çizelgelerinde IDI ve Vs1* sütunları SK-1'den kopyalanmış görünüyor.

**Bulgu:** Aynı deprem yüküyle (TBDY, amax = 0,194 g) SPT yöntemi 16/16 deneyde sıvılaşma beklerken, tezin MASW
hızlarıyla Vs yöntemi yalnız 3–4/16 deneyde bekliyor (FS_vs 0,99–2,29). Tezdeki iki yöntemin uyumu, Vs analizindeki
daha yüksek ivmeden (0,32 g) kaynaklanıyor. Bu yüzden modül iki yöntemi aynı deprem yüküyle hesaplar, kararlar
ayrıştığında uyarır ve TBDY Ek 16B'yi (SPT) esas alır.

**Kaynak kararı:** Kabul — SPT bölümü sıvılaşma modülünün kıyas vakası. Vs bölümü yalnız formül denetimi için.

## 2. Şişme — Tutuş, Akgül ve Alpaslan (2021)

**Kaynak:** Konya Mühendislik Bilimleri Dergisi 9(1):216–231, doi:10.36306/konjes.754959. Batman kent merkezi kil numuneleri.
- Niteliksel sınıflamalar makalenin Çizelge 8'i ile birebir aynı sınıfı veriyor.
- Ampirik bağıntılar: modül %2,1–7,0, makale %1,90–6,68 (makalede aktivite büyük olasılıkla #200 geçen yüzdeyle hesaplanmış).
- Nayak ve Christensen bağıntısı makalede yanlış dizilmiş (yazıldığı gibi %0,16 veriyor); özgün biçim kullanıldı:
  0,00229·PI^1,45·C/w + 6,38.

## 3. SPT zemin sınıfı — örnek etüt raporu

Örnek raporun SK-1 kuyusu: modül (N60)30 = 14,8 → ZE/ZD sınırı (±%10 içinde, "sınıra yakın" uyarısı). Rapor Vs30 = 325 m/s
ile ZD vermiş. Sınıra yakın kuyuda SPT tek başına karar vermez; modül bu durumda Vs ölçümü ister.

## 4. Vs30 tahmini — Batman MASW ölçümleri

**Yöntem:** Wald ve Allen (2007) eğim–Vs30 eşikleri (aktif tektonik bölge), USGS'den doğrulandı: eğim 0,000032 /
0,0022 / 0,0063 / 0,018 / 0,05 / 0,1 / 0,138 → Vs30 180 / 240 / 300 / 360 / 490 / 620 / 760 m/s; ~900 m yumuşatma.
Kurtuluş ve diğ. (2020) AFAD istasyon derlemesinde Batman istasyonu yok; kıyas yerel tezlerle yapılır.

**Ölçümler (mahalle düzeyi, `VS30_OLCUM_BATMAN`):**
- Can (2021), Batman Üniv. YL tezi, MASW: Gültepe 300, Tilmerç 330, Fatih 360 m/s. Ölçüm noktası koordinatı ve ölçüm
  derinliği verilmemiş → güven "orta".
- Şekho (2023), Dicle Üniv. YL tezi, Tablo 3.3: 11 mahallede 39 profil (firma raporlarından). Profiller 10–14 m
  derinliğe kadar; Vs30 bu derinlikten uzatılmış. Tabloda tutarsızlıklar var (Kültür 4. profilde temel hızı 0,
  Yenişehir 2. profilde Vs30 sığ hızdan düşük) → güven "düşük", mahalle ortancası kullanılır.

**Sonuç:** Colab'da `ka.vs30_kiyas("batman", YER, R)` ile alınacak (mahalle sınırları çevrimiçi aranır).
Beklenti: düz alüvyonda (Gap, Kültür, Bahçelievler, Hilal) ZD uyumu; kireçtaşı/yüksek kesimlerde (Kardelen,
Yenişehir, Bayındır, Çalıtepe) ölçüm ZC iken tahminin ZD kalması.

## 5. Değerlendirilip kaynak alınmayanlar

- **Batman İl Çevre Durum Raporları 2022–2025** (ÇŞİD İl Müdürlüğü): heyelan, deprem, çökme bilgisi yok; jeoloji bölümü
  yıldan yıla birebir aynı. Bilimsel kaynak değil; idari bağlam (nüfus, su, arazi kullanımı) için.
- **Şekho (2023) SPT veritabanı** (45 kuyu, koordinatlı): başlıkta N1,60 yazıyor ama bazı kuyularda değerler tam sayı
  (ham N mi N1,60 mı belirsiz); refü (R) değerleri ortalamaya farklı katılmış; SK18 enlemi iki çizelgede farklı (37,9023 / 37,8923);
  çoğu kuyu 10 m'de bitiyor. TBDY (N60)30 hesabına uygun değil; kıyasta kullanılmadı.
