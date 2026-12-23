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
| Gök görüş faktörü `gok_gorus` | Zakšek ve diğ. (2011) ufuk açısı, kosinüs ağırlıklı | sonsuz kanyon: Oke (1981) cos(arctan 2H/W) | 3 geometride ±0,015 | `testler/kiyas_analitik.py` |
| LCZ `lcz` | Stewart ve Oke (2012) Tablo 3 | tablo iç tutarlılığı + aralık ortaları | 15/15 | `testler/kiyas_analitik.py` |
| HAND / taşkın `su` | Priority-Flood+ε, D8, HAND | V vadisi: HAND = eğim × uzaklık; çukur dolgusu | sapma 0,00 m | `testler/kiyas_analitik.py` |
| Eş yükselti `egriler` | contourpy | koni: eğri uzunluğu = 2πr | %0,0 | `testler/kiyas_analitik.py` |
| Mekânsal istatistik | Moran, LISA, Gi* (esda) | dama ≈ 0, şerit ≈ −0,5, eğim > 0,9 (kraliçe) | uyumlu | `testler/kiyas_analitik.py` |
| Erişim `erisim` | UNA Gravity (Sevtsuk ve Mekonnen 2012), MPYY Md. 12 | e^(−βd) elle hesap | birebir | `testler/kiyas_analitik.py` |
| YASS `yeraltisuyu` | OK / RK / IDW, LOOCV | sentetik alan; ortak değişkenli alan | RK < 0,7×OK | `testler/kiyas_analitik.py` |
| Tasarım spektrumu `tasarim_spektrumu` | TBDY 2018 Tablo 2.1–2.2, Denk. 2.1–2.6, Tablo 3.2 | Verizem örnek raporu (Manisa, ZD); Jeo_Tasima örnek raporu (Muğla, ZD, DD-1…DD-4) | 26/26; SDS/SD1 7 basamak birebir | `testler/kiyas_tbdy_spektrum.py` |
| Güneş konumu `gunes_konumu` | NOAA (Meeus) | NREL SPA (pvlib 0.16) | yükseklik farkı 0,004°, azimut 0,003° | `testler/kiyas_analitik.py` |
| Gölge `golge` | kaydırmalı ışın yürütme (Ratti ve Richens 2004) | düz zeminde blok: boy = H/tanα | 34 / 34,64 m (1 m ızgara) | `testler/kiyas_analitik.py` |
| Pürüzlülük `puruzluluk` | Macdonald ve diğ. (1998) | λp 0,25, λf 0,20 elle hesap | zd/H 0,483, z0/H 0,104 birebir | `testler/kiyas_analitik.py` |
| Fay büyüklüğü `faylar` | Wells ve Coppersmith (1994) Tablo 2A | SRL 100 km → Mw 7,40 | birebir | `testler/kiyas_analitik.py` |
| 3B model `kent3d` | CityJSON 2.0 Solid, OBJ, DXF | avlulu L bina: kapalı kabuk, dışa yönlü, hacim = alan × H; deck.gl 9.4 başsız Chrome görüntüsü | birebir; doku yönü ve binaların zemine oturması görsel olarak doğru | `testler/kiyas_analitik.py` |
| Görünürlük `gorunurluk` | görüş hattı örneklemesi (hücre merkezi uzaklığı) | düz zemin + 10 m duvar: hedef tepesi D ≤ (h − hg)·D_duvar/(H − hg) | 68 / 68,2 m (1 m ızgara) | `testler/kiyas_analitik.py` |
| Güneş yörüngesi `gunes_yolu` | NOAA | 21 Haziran / 21 Aralık öğle yüksekliği = 90 − φ ± 23,44° (Batman) | 75,56° / 28,68° birebir | `testler/kiyas_analitik.py` |
| Ağ mesafesi `ag_mesafe` | Dijkstra (networkx), kesişimlerde düğümlenmiş ağ | 100 m ızgara: r = 500 m içinde sokak uzunluğu 4r²/a = 10 km | 10,0 km | `testler/uctan_uca.py` |
| Görsel ürünler | gölge posteri, animasyon, sırt çizgileri, yönelim gülü, iki değişkenli harita, A2 levha | sentetik kentte görsel denetim: gölge yönü sabah KB, öğleden sonra KD (21 Aralık); SVG katman adları | uyumlu | `testler/uctan_uca.py` |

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


## 6. Aralık 2026 kaynak seti (11 PDF) — değerlendirme

| Kaynak | Tür | Karar | Kullanım |
|---|---|---|---|
| Stewart ve Oke (2012), BAMS 93(12) — LCZ | hakemli makale | **kabul** | `lcz()` Tablo 3 aralıkları birebir; tablo kendi içinde tutarlı (kanyon SVF ↔ H/W, test) |
| Sevtsuk ve Mekonnen (2012), RIG 22(2) — UNA | hakemli makale | **kabul** | `erisim()` Reach ve Gravity tanımları, β = 0,00217 /m |
| Fleischmann ve diğ. (2020), EPB:UAC 47(5) | hakemli makale | **kabul** | `morfoloji()` ölçülerinin altı karakter sınıflaması |
| Boeing (2025), arXiv:2505.00736 — OSMnx | ön baskı (yazılımın yazarı) | **kabul (yöntem)** | yönelim düzeni φ (Boeing 2019), ağ ölçüleri |
| OSMnx 2.2 belgeleri | yazılım belgesi | **kabul (API)** | fonksiyon imzaları |
| Rey, Arribas-Bel, Wolf — PySAL ile coğrafi veri bilimi (atölye) | ders notu, PySAL 1.11 | **kabul (kavram)** | kraliçe komşuluk, satır standardizasyonu, Moran; API eski olduğu için kod esda 2.x'e göre yazıldı |
| Eren (2019) YL tezi, Batman Üniv. — riskli binalar, Tılmerç | tez, ölçülmüş veri | **kabul** | Batman vaka paketi yeraltı suyu notu: sınırlı hacimli, mevsimsel askıda kum akiferi. 8 sondaj koordinatı ED50/TM42; AÇ-1 satırında X/Y yer değiştirmiş — `koordinat_cevir()` bunu satır bazında tanır (test) |
| Aydın (2019), YYÜ Tar. Bil. Derg. 29(1) | derleme makale | **bilgi** | Batman Çayı alüvyonunda YASS 9–10 m, Lahti alanlarında 25–30 m (DSİ'ye dayalı) — vaka paketi notu |
| Karaaslan (2024) YL tezi — Sason kaynak suları | tez, ölçülmüş veri | **bilgi** | kent dışında (Sason); su kalitesi kapsam dışı |
| Dinç ve Keskin (2017) — Hasankeyf petrografisi | hakemli makale | **bilgi** | bölgesel stratigrafi (Germav, Gercüş, Hoya, Şelmo) |
| Kumar ve Swami (2021) — Python for Geospatial Analysis and GIS | düşük nitelikli dergi | **ret** | yazım ve içerik hataları ("GeoPandus", "Shapley"), yöntem içermiyor |
| TBDY 2018 Ek 16A (16A.1.4, 16A.2, 16A.3) | yönetmelik metni | **kabul** | sondaj önerisi: en az 20 m (16A.1.4d), 1,5 m'de bir SPT (16A.2.1), YASS ölçümü (16A.2.6), sınıflandırma (16A.3.2) |
| Zheng ve diğ. (2018) JAWRA 54(4) — HAND'den anahtar eğrisi | hakemli makale | **kabul** | `_anahtar_egrisi`; üçgen kesitte analitik Manning ile kıyaslandı |
| TR-55 (USDA) eğri numarası ve örnek | resmî kılavuz | **kabul** | P 6 in, CN 70 → 2,81 in testte |
| NWSA 4A (2010), İluh Deresi taşkın riski (dergipark 112003) | hakemli makale, HEC-RAS | **kıyas vakası** | havza 316 km², 2006 debisi ≈ 450 m³/s, 150 ha, > 4.000 bina, > 40.000 kişi; `VAKALAR["batman"]["taskin_olay"]` |
| dergipark 70302 — İluh kanalı proje debisi 151 m³/s | hakemli makale | **kabul (tek kaynak)** | kanal kapasitesi olarak düşülür; tekerrürü yayında yok |
| MGM "Maksimum Yağışlar" eşik tablosu; Batman günlük rekoru 69,5 mm (1952–2025) | resmî | **kabul** | yağışın süreye dağıtımı; ERA5 ölçeği |
| Lagomarsino ve Giovinazzi (2006); arXiv 1901.04335 Denk. 1 ve Tablo 1 | hakemli yöntem | **kabul** | μD bağıntısı, betonarme V aralıkları; kat sayısı düzeltmesi doğrulanamadığı için kullanılmadı |
| Bilal ve Askan (2014) BSSA 104 / Wald ve diğ. (1999) | hakemli | **kabul (aralık uçları)** | aynı ivmede ~2 derece ayrılıyor; gözlem arada |
| Bilal (2013) ODTÜ YL tezi — 1999 betonarme hasar matrisleri | tez, gözlem | **kıyas** | Kocaeli, Sakarya makul; Bolu'da yöntem ağır hasarı düşük veriyor (bilinen sınır) |
| Gülsever (2024) YL tezi, Dicle Üniv. — İluh Deresi | tez, belediye etüdü | **kabul (çekinceli)** | 10 kuyu, 15 SPT, 28 numune; SPT ≤ 6,5 m. Tablo 3.9'da N60 16,5 "ZC" yazılmış (doğrusu ZD); 20 m'lik kuyudan üst 30 m sınıfı çıkmaz; yeraltı suyu için iki çelişen ifade |
| Aynı tez, Tablo 3.1 — 2006 seli resmî hasar | resmî kayıt | **ana kıyas** | 1.075 ağır + 164 orta hasarlı yapı, 22 mahalle; HEC-RAS'ın 4.000 bina sonucundan daha güçlü ölçüt |
| Demirel, Demirhan ve Erçetin (2026) OKÜ FBE Derg. 9(2):696–724 | hakemli makale | **kıyas** | 6 Şubat 2023: şiddet ~V, 3.521 bina incelendi, 164 ağır + 5 yıkık; inceleme başvuruya bağlı, örneklem değil |
| GEDTM30 v1.2 — Ho ve diğ. (2025), OpenGeoHub | açık veri (CC BY 4.0) | **kabul (GLO-30 ile birlikte)** | `arazi="gedtm30"`; dosyanın birimi iki kaynakta farklı yazıyor (m / dm), araç GLO-30 ile kıyaslayıp karar verir |
| GHS-AGE R2025A — JRC | açık veri (CC BY 4.0) | **ret (Batman)** | binaların %73'ü 1980 öncesi çıktı; kent nüfusu 1980'de 86.172, 2010'da 325.020 |
| GHS-BUILT-H R2023A — JRC | açık veri (CC BY 4.0) | **kabul (çekinceli)** | 100 m hücre ortalaması |
| WSF Evolution — DLR | açık veri (CC BY 4.0) | **kabul (Batman'da sınandı)** | alan oranı 0,34 / yayın 0,37; mahalle sırası 0,78, eşik 0,75; 1985 öncesi ayrılamaz, 2015 sonrası yok |
| Batman merkez okul sayısı (97 ilkokul, 77 ortaokul) | İl MEM açıklaması, yerel gazete 2025 | **kıyas** | köyler dahil; OSM okul eksikliğinin üst sınırı olarak kullanılır |
| dergipark 556266 — Batman kentsel alanı 1985: 1.033 ha, 2016: 2.763 ha | hakemli makale (Landsat) | **kıyas** | doğruluk oranı yayımlanmamış; çalışma sınırı koordinatsız, oran kullanılır |
| Sunkar ve Tonbul (2010) — Batman'ın kuruluşu ve gelişmesi | hakemli makale | **kıyas** | mahallelerin kuruluş dönemleri; 1990 ve 2000 nüfusu diğer makaleden farklı |
| Dönem → hasar görebilirlik (0,66 / 0,58 / 0,50) | kabul | **varsayım** | sınıf değerleri Lagomarsino–Giovinazzi betonarme aralığından; döneme atama aracın kabulü |
| NOAA-OWP inundation-mapping | açık kod (Apache-2.0) | **fikir** | kol ağzındaki yapay göllenme sorunu; kod alınmadı, çukur eşiği ayrıca yazıldı |
| GEM küresel maruziyet ve kırılganlık modeli | CC BY-NC-SA | **kullanılmadı** | ticari kullanıma kapalı |

Ek doğrulamalar (web): Planetary Computer varlık adları ve ölçek katsayıları (Landsat lwir11: 0,00341802 / 149,0 K;
yansıma 0,0000275 / −0,2), Landsat QA_PIXEL bitleri (USGS), Sentinel-2 işlem temeli 04.00 ofseti (−1000, ESA),
ESA WorldCover sınıf kodları, JRC GSW varlıkları, MPYY Madde 12 yürüme mesafeleri, kişi başı 10 m² yeşil alan
(MPYY Ek-2; birden çok hakemli ikincil kaynakta; Ek-2 tablosunun kendisi okunamadı), TUREF/TM EPSG kodları (pyproj).
