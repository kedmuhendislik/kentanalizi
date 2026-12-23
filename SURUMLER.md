# Sürümler

## 0.41.0 — ürün hattı
- `urun_paketi`: satışa hazır dijital baskı. Beş çerçeve oranında 300 dpi JPG (her biri 20 MB altında), üç vitrin görseli, İngilizce ilan metni, düzenlenebilir PDF.
- Yeni tasarım `tur="yil"`: seçilen yılda (1985–2015) var olan kent parlak, o yıl açılan yerler vurgulu, sonrası soluk. `tur="yas"`: büyüme dönemleri.
- `urun_uygun`: bina haritası eksik ya da karşıtlığı zayıf kent üretilmez. `urun_denetimi`: boyut, oran, çözünürlük, atıf, ilan sınırları ve marka riski.
- `urun_hatti`: çok kenti sırayla üretir, kaldığı yerden sürer, ortak kataloğa yazar.
- Yalnız ticari kullanıma açık veri kullanılır (OpenStreetMap, WSF Evolution); atıf baskıda ve ilanda vardır.

## 0.40.1 — verinin kökeni
- Durum tablosu sondaj ve laboratuvar dosyasının kimden geldiğini söyler: doldurulmamış şablon veri sayılmaz, yayımlanmış tez verisi resmî rapor sayılmaz.

## 0.40.0 — sağlam veri katmanı
- `veri_hazirla(alan, yer)`: bütün açık veriyi en geniş alan için bir kez indirir, küçük alanları ondan keser. Yarıda kesilirse yeniden çalıştırmak yeter.
- `veri_durumu(alan, yer, dist)`: hazır, boş, eksik, bozuk; etkilenen analiz ve resmî verinin nereden alınacağı. Bina haritasının tamlığını uyduyla ölçer.
- `resmi_deger(alan, Ss=...)`: AFAD değeri bir kez yazılır, deprem hesabı kendiliğinden kullanır; olağan dışı değer reddedilir.
- Meşgul Overpass sunucusunda sonsuz bekleme kalktı, sıradaki sunucuya geçilir. "Kayıt yok" ile "indirilemedi" ayrıldı.
- Dosyalar önce geçici ada yazılır; bozuk önbellek silinmeden kenara alınır ve yeniden iner.

## 0.39.0 — analiz haritaları ve hız
- `analiz_paftasi`: bütün analiz haritaları ortak paftada. Kabartma dokusu, su, yol ve bina altlığı; başlık, lejant, renk ölçeği, ölçek çubuğu, kuzey, kaynak.
- `kalite("ekran" | "yuksek" | "baski")`: varsayılan posterler 2160 px, analiz haritaları 2838 px; baskıda PDF de yazılır.
- Havza hesabının döngüleri derlenir (numba varsa); sonuç Python yoluyla bire bir aynıdır, testle denetlenir.
- Katman, raster ve bina verisi oturum boyunca bellekte tutulur; dosya değişirse yeniden okunur. `bellek_temizle()` boşaltır.
- Renkler renk körlüğüne göre denetlendi; bitki örtüsü kırmızı–yeşil yerine tek renkli, öncelik ve hizmet haritalarının tonları ayrıştırıldı.
- Deprem haritası bina sayısını değil ağır hasar payını gösterir.

## 0.38.1
- Aynı yerin daha geniş önbelleği varsa OSM katmanları ondan kesilir; küçük alan için yeniden indirme beklenmez.
- Geniş alanlı posterler (desen, odak, büyüme, hizmet) kadrajı kente kurar, köyler dışarıda kalır; `kadraj="kare"` eski görünümü verir.

## 0.38.0 — altı yeni görsel dil
- `desen_poster`: her büyüme dönemi ayrı bir işaretle dokunur (çizgi, nokta, artı); sanayi taralı, taşkın dolu.
- `kabartma_poster`: il ya da ilçe, gerçek yükseklikle kabarır ve gölgesi kâğıda düşer.
- `ufuk_poster`: dağın önünde kent; gerçek binalar ve gerçek yükseklik profilleri, bakış yönü kendiliğinden bulunur, abartma yazılır.
- `odak_poster`: park, okul ya da sağlık yerleri düğüm; Gabriel komşuluğu, daire büyüklüğü en yakın nüfus.
- `iki_olcek`: aynı yer geniş ve yakın ölçekte, tek mürekkep.
- `kutle(veri="donem" | "taskin")`: beyaz kütleler yerine veriye göre renklenen kütleler.

## 0.37.0 — hizmet büyümeye yetişti mi?
- `hizmet_buyume`: her dönemde açılan yerde bugün yaşayanların okul, sağlık, park ve camiye sokak ağı mesafesi.
- Dayanıklılık sınaması: OSM'de eksik tesisler (resmî sayı − OSM) rastgele eklenir; eski–yeni farkı ayakta kalmazsa "belirsiz" yazılır.
- `hizmet_poster`: ışığı yanan sokaklar; her sokak yakınındaki hizmet sayısı kadar parlar, yazısız.

## 0.36.1
- `kent_buyumesi`: kent, çevresindeki köy ve tesislerden ayrıldı (bitişik en büyük yerleşim). 0.36.0'da köyler yüzünden "yakın çevre" bütün kareyi
  kaplıyordu; o sürümün seçicilik sayıları kullanılmamalı.

## 0.36.0 — kent nereye büyüdü?
- WSF Evolution Batman'da sınamayı geçti: 1985 alanı 1.074 ha (yayın 1.033), alan oranı 0,34 (yayın 0,37), mahalle sırası 0,78 (eşik 0,75; sınıra yakın).
- `kent_buyumesi`: her dönemde yerleşime açılan yerin taşkın, zemin ve eğim payı, yönü, bugünkü nüfusu ve seçiciliği (kent o koşula yönelmiş mi,
  kaçınmış mı). Tarihleme sınamayı geçmezse hesap durur.
- `buyume_poster`: büyüme halkaları, yazısız.

## 0.35.0 — taşkında güven düzeyi, tarihleme kaynağı değişti
Batman çalıştırmasının sonucu: binasız arazi (GEDTM30) suyun yerini (çok hasarlı mahallelerde ρ 0,61 → 0,83), yüzey modeli miktarını daha iyi
tutturdu. Çukur eşiği fark yaratmadı. Yan dereler eksik üç mahalleyi yakaladı, ama az hasarlı 7 mahallenin 5–6'sını da ıslattı.
- `taskin_guven`: güçlü (ana dere, iki arazide de), olası (yalnız birinde), uyarı (yalnız yan dere). Uygunluk gerekçesine düzey yazılır.
- GHS-AGE bırakıldı: binaların %73'ünü 1980 öncesi gösteriyordu, nüfus geçmişiyle bağdaşmıyor. Yerine WSF Evolution (DLR, 1985–2015, 30 m).
  Değer yerin yerleşime dönüştüğü yıldır, binanın yapım yılı değildir.
- `yas_sinama`: tarihlemeyi yayımlanmış kentsel alan (1985, 2016) ve mahalle kuruluş sırasıyla sınar; eşikler sonuç görülmeden kondu.
- GHSL yükseklik verisinin yolu düzeltildi (0.34.0'da bulunamıyordu).
- Deprem: en yüksek değerde eşit hücre çoksa sıralama yapılamayacağı yazılır.
- WSF Evolution okuma yolu yapay dosyalarla sınandı; gerçek sunucuyla ilk sınama Colab'da yapılacak.

## 0.34.0 — binasız arazi modeli, yan dereler, bina yaşı
- `taskin(..., arazi="gedtm30")`: binası ve ağacı ayıklanmış 30 m arazi modeli (GEDTM30). `esik_m`: su, çukura ancak yolu üzerindeki
  en yüksek kotu aşınca girer. Varsayılan değişmedi (`glo30`, eşiksiz); seçim gerçek sonuç görüldükten sonra yapılacak.
- `taskin_sinama`: iki arazi modeli × eşikli/eşiksiz dört düzeni resmî hasar kaydıyla kıyaslar. Dört düzenden en iyisini az sayıda
  mahalleyle seçmek bir tür ayarlamadır; bağımsız doğrulama sayılmaz.
- Yeni senaryo `olay_yan`: gözlenmiş olay yan derelerle birlikte. Olayın yağışı, ana deredeki debiden geri hesaplanır (yağış havzada eşit kabul edilir).
- `taskin_kiyas` ölçütleri genişledi: yakalanan, yanlış alarm, çok hasarlılar arasında sıra uyumu, tipik sapma.
- `bina_yasi`, `yas_poster`: GHSL'den 100 m'lik baskın yapım dönemi ve bina yüksekliği; kentin büyüme katmanları.
- `deprem_hasar`: hasar görebilirlik bina dönemine göre değişir (kabul değerleri); hücreler bina sayısına göre değil ağır hasar payına göre
  sıralanır ve fark küçükse sıralamanın bilgi taşımadığı yazılır.
- GEDTM30 ve GHSL okuma yolu yapay dosyalarla sınandı; gerçek sunucuyla ilk sınama Colab'da yapılacak.

## 0.33.0 — Batman'ın gerçek verisi
- `vaka_verisi_yukle`: Gülsever (2024) tezindeki 8 kuyunun SPT ve laboratuvar sonuçları tek komutla `sondaj.csv` ve `lab.csv` olur.
- `taskin_kiyas`: taşkın hesabı artık 2006 selinin mahalle bazındaki resmî hasar kaydıyla (22 mahalle, 1.239 yapı) sınanır.
- Deprem: Batman 2023 gözlemi (şiddet V, 169 ağır hasarlı/yıkık) kıyasa eklendi; yöntem düşük şiddette hasarı az gösteriyor.

## 0.32.0 — taşkın derinliği düzeltmesi
Gerçek Batman çalıştırması 2006 kıyasını tutturamadı (alan 0,75; bina 0,14; nüfus 0,13). Debi ve dere yeri doğruydu, yayılım dardı.
- Ana dereler (havza ≥ 50 km²) yan derelerden bağımsız hesaplanır; suyu yan dere sınırlarını aşabilir.
- Yüzey modelinden kentsel alandaki bina kabarıklığı ayıklanır; kentte pürüzlülük artar (0,10'a kadar, kabul).
- Kapasitesi düşülen kanalın çukuru derinliğe ikinci kez sayılmaz. Olay kıyası "kanal tam açık–tıkalı" aralığıyla verilir.
- Sentez ve uygunluk, hesap doğrulanana kadar debi hesabı ile dere yükselme senaryosunun elverişsizini kullanır.

## 0.31.0 — deprem hasar ön tahmini
- `deprem_hasar(alan, yer, dist, Ss=…)`: zemin sınıfına göre yer ivmesi (TBDY), ivmeden şiddet, şiddetten stok hasar dağılımı.
  Sonuç 25–75 varsayım bileşiminin %10–%90 aralığıyla verilir; hücre sırasının kararlılığı ayrıca yazılır. Tek bina hükmü yoktur.
- Yağış arşivi yanıt vermezse yeniden denenir; olmazsa istasyon rekoruyla, açık uyarıyla devam edilir.
- 1999 gözlemleriyle kıyas testte: Kocaeli ve Sakarya makul, Bolu düşük kalıyor (bilinen sınır).

## 0.30.0 — dere taşkın hesabı, sondaj önerisi düzeltmesi, yeni posterler
- `sondaj_onerisi`: taşkın ve fay uzaklığı ağırlıktan çıktı (sondaj bu soruları çözmez); yerine sıvılaşma, zemin, şev ve çökme
  soruları. Noktaların %30'u (`homojen`) en boş kalan bölgelere ayrılır; `amac` sütunu risk/temsil ayrımını gösterir.
- `taskin()`, `taskin_harita()`, `yagis_tekerrur()`: yağış → debi → su derinliği; havza kareyle sınırlı değil (30 km'ye kadar aranır).
  100/500 yıl, normal/doygun zemin; kanal kapasitesi; gözlenmiş taşkınla kıyas (Batman 2006). Sentez ve uygunluk, hesap varsa
  HAND senaryosu yerine 500 yıllık doygun zemin sonucunu kullanır.
- Yazısız posterler: `taskin_poster`, `sondaj_poster`, `konum_haritasi` (posterin kapsadığı alanı çevresiyle gösterir).

## 0.29.0 — sondaj yeri önerisi
- `sondaj_onerisi(alan, yer, dist, n)`, `sondaj_onerisi_harita()`: n sondajın en çok belirsizlik gidereceği yerler; nüfus × tehlike
  ağırlığı, mevcut kuyular, zemin/topoğrafya birimi. Bina, yol, su ve demiryolundan uzak nokta; derinlik ve deneyler TBDY Ek 16A.
  9 varsayım bileşiminde kararlılık puanı, rastgele yerleşimle kıyas, KML çıktısı.
- Uygunluk: yeraltı suyu bilinmeyen gevşek zeminde sıvılaşma sorusu açık kalır (önceden "uygun" denebiliyordu).
- Eğim gerekçesine hücrenin dik payı (`dik_pay`) eklendi. Etkileşimli haritalarda çok yaklaşınca kaybolan altlık düzeltildi.

## 0.28.0 — yerleşime uygunluk ön sınıflaması
- `uygunluk()`, `uygunluk_harita()`: hücre bazında UA / ÖA / AJE / UOA ön sınıfı, gerekçe ve kesinleşmesi için gereken veri listesi.
  Kodlar Etüt Esasları'ndan (30.01.2015); dayanak MPYY Madde 21(6)–(7). Resmî metin sayısal eşik vermediği için eşikler `UYG_ESIK`'te
  aracın eleme ölçütü olarak durur. Sondaj ve DSİ verisi olmayan hücreye "uygun" denmez.
- Onaylı etüt haritası (`<alan>_etut.geojson`) verilirse resmî sınıf esas alınır; araçla çeliştiği yer gerekçeye yazılır.

## 0.27.0 — tehlike düzeyi ve ısı
- `sentez()`: HAND taşkın senaryosu tek başına en fazla düzey 2 verir. Düzey 3 için DSİ taşkın sınırı (`veri/<alan>/<alan>_dsi_taskin.geojson`),
  kendi başına 3 veren bir gösterge (sondajla sıvılaşma, eğim ≥ 30°, çökme) ya da aynı hücrede iki ayrı gösterge (≥ 2) gerekir. `belirleyen` sütunu eklendi.
- Isı–bitki ilişkisi ve R4, sıcaklıkla aynı mevsimin (haziran–ağustos) NDVI'ını kullanır.

## 0.26.0 — yeni teknik rapor
- `rapor()` baştan yazıldı (`rapor_sunum.py`): kapak, özet, numaralı şekil/çizelge, lejantlı ve ölçekli haritalar, A4 PDF (weasyprint) ve HTML.
  Ham hesap çıktısı rapordan çıkarıldı, `*_hesap_gunlugu.txt` dosyasına yazılır. Fontlar `fontlar/` (Literata, Schibsted Grotesk; OFL).
- NDVI: sahneler Mart–Haziran aylarına dengeli dağıtılır; aylık medyanların en büyüğü (eski yöntem bulutsuz ayların ağırlığını artırıyordu).
- Yer şekli: TPI öncesi 150 m gri açılım; bina tümsekleri sırt sayılmaz.
- R5 donatı açığı: brüt yoğunluk > 100 kişi/ha (MPYY 12(4)) ve üç donatıdan en az ikisinde kapsam < %50 (ikinci koşul aracın eleme ölçütüdür).
- 6 kat ve üstü bina bulgusu yalnız kat bilgisi kayıtlı binalarla hesaplanır. Rapor ve sentezde güneşlenme çözünürlüğü dist/600 m.

## 0.25.1
- `golge_matrisi()`: gölge etüdü paftası (3 tarih × 3 saat, aynı ölçek) ve gölge boyu tablosu.
- `sirt_cizgileri(renk_skala=...)`: yükseltiye göre renk geçişli sırt çizgileri.
- 3B görüntüleyicide saat kaydırıcısıyla gölge çalışması.
- `rapor(kapsam="tam")`: 11g Görsel ürünler (güneş yörüngesi, yönelim gülü, ağ mesafesi, gölge etüdü) ve 12c iki
  değişkenli haritalar (yüzey sıcaklığı × bina taban oranı / NDVI).

## 0.25.0 — görselleştirme
- `golge_poster()`: vektörel gölgeler (ayak izi + güneşin tersine kaydırılmış ayak izinin dışbükey zarfı), beş palet
  (maket, kiremit, gece, mürekkep, okyanus); `poster(tema="golge")`.
- `golge_animasyon()`: gün boyu gölge animasyonu, MP4 H.264 (ffmpeg yoksa GIF), 2× çizimle kenar yumuşatma, güneş yayı.
- `sirt_cizgileri()`: yükselti profillerinden örtmeli sırt çizgisi posteri; `poster(tema="sirt")`.
- `yonelim_gulu()`, `yonelim_seri()`: sokak yönelim gülü ve çok yerli ızgara (Boeing 2019 φ).
- `gunes_yolu()`: güneş yörünge diyagramı (gündönümleri, ekinoks, saat analemmaları).
- `iki_degiskenli()`: tertil × tertil iki değişkenli harita, döndürülmüş kare lejant (Stevens 2015 paletleri).
- `ag_mesafe()`: sokak ağında yürüme mesafesi bantları. Yedek ağ kurulumu artık çizgileri kesişimlerden düğümlüyor
  (düğümsüz yol verisinde `erisim()` ağı kopuk kalıyordu).
- `poster(tema="gunes")`; `kutle(gunes=...)` zemin gölgeleri ve güneşe göre cephe aydınlatması; `levha()` güneşlenme
  ve gölge panelleri (uydusuz durumda tekrar eden panel yok); `kent3d(renk="gunes")` çatı güneşlenmesi;
  3B görüntüleyicide saat kaydırıcısıyla gölge çalışması (gölgeler tarayıcıda hesaplanır).
- Testler: analitik 45/45 (gündönümü öğle yükseklikleri eklendi), uçtan uca 84/84 (ızgarada 500 m ağ mesafesi
  içindeki sokak uzunluğu = 4r²/a = 10 km).

## 0.24.0 — TBDY spektrumu, aktif faylar ve 3B analizler
- `tasarim_spektrumu()`: TBDY 2018 Tablo 2.1/2.2 (doğrusal enterpolasyon, uçlarda sabit), SDS/SD1, TA/TB/TL,
  yatay (Denk. 2.2), düşey (Denk. 2.5–2.6, T ≤ TLD) ve yerdeğiştirme (Denk. 2.4) spektrumu, DTS (Tablo 3.2); ZF için
  sahaya özel analiz uyarısı. `sivilasma()` ve `rapor()` `Ss` + `zemin_sinifi` kabul eder.
- `faylar()`: GEM Global Active Faults (CC BY-SA) bir kez Drive'a iner; uzaklık, kayma türü/hızı, eğim, iz uzunluğu,
  Wells ve Coppersmith (1994) senaryo Mw. `sentez()` fay uzaklığını ekler (≤ 1 km: R8 fay zonu etüdü).
- 3B: `golge()` güneşlenme süresi (NOAA güneş konumu + kaydırmalı ışın yürütme, bina + yaklaşık zemin), BRE 209
  açık alan ölçütü; `puruzluluk()` λp, λf, zd, z0 (Macdonald 1998), Davenport sınıfları; `kent3d()` LoD1 model:
  deck.gl HTML görüntüleyici (arazi ağı + dokulu zemin + binalar), CityJSON 2.0, OBJ, DXF; `gorunurluk()` görüş
  alanı (çok gözlemcili, karşılıklı kullanım). `sentez()` güneşlenme payını (R9) ve z0'ı ekler.
- `denetim()`: paket, Drive ve uç nokta denetimi.
- Testler: TBDY spektrumu 26/26 (Verizem ve Jeo_Tasima raporlarıyla birebir), analitik 43/43 (NREL SPA, gölge boyu,
  Macdonald, Wells–Coppersmith, CityJSON kapalı kabuk ve hacim, Terrarium, duvar arkası görünürlük), uçtan uca 72/72.

## 0.23.0 — çevre, kentsel morfometri, sentez ve editoryal ürünler
- **Ulusal metrik koordinat:** Türkiye'de tüm ölçümler TUREF/TM3'te (EPSG:5253–5259), dışında UTM. Yükseklik
  modeli önbelleği otomatik yeniden hazırlanır. Web Mercator (EPSG:3857) ile yapılan iki tampon hatası düzeltildi
  (Batman enleminde %27 kısa çıkıyordu).
- `koordinat_cevir()`: ED50/ITRF96, 3° TM ve UTM rapor koordinatları; X=kuzey geleneği satır bazında tanınır.
  `sondaj()`, `sivilasma()`, `vs30_kiyas()`, `yeraltisuyu()` x/y + `sistem=` kabul eder.
- **Vaka paketleri** (`VAKALAR`, `vaka()`): şehre özgü sabitler koddan çıktı. Batman paketi: Vs30 ölçümleri,
  çökme doğrultusu, yeraltı suyu notu, kaynaklar. Paketsiz konumda `obruk()` doğrultusuz çalışır,
  `vs30_kiyas()` kendi ölçümünü ister.
- Arazi: `egriler()` (GPKG + DXF), `arazi()` (Weiss 2001 TPI yer şekli, bakı), `profil()`.
- Su: `su()` — Priority-Flood+ε, D8, HAND, OSM dere/ırmak yakma (sulama kanalları hariç), drenaj ağı,
  HAND ≤ h taşkın senaryoları ve maruz bina/nüfus, JRC yüzey suyu geçiş sınıfları.
- `yeraltisuyu()`: IDW / sıradan kriging / regresyon kriging (HAND), LOOCV ile seçim, kriging std, güven bölgesi.
- Uydu (Planetary Computer, hesap gerektirmez): `bitki()` Sentinel-2 NDVI (işlem temeli 04.00 ofseti, SCL maskesi),
  ESA WorldCover; `sicaklik()` Landsat 8/9 yüzey sıcaklığı (QA_PIXEL maskesi), yüzey ısı adası farkı.
- Kent: `morfoloji()` (momepy; Fleischmann ve diğ. 2020 altı karakter), `gok_gorus()` (SVF), `lcz()`
  (Stewart ve Oke 2012), `donatilar()`/`erisim()` (MPYY Madde 12 mesafeleri, UNA Reach/Gravity),
  `mekansal_istatistik()` (Moran, LISA, Gi*), `iliski()` (Spearman).
- `sentez()`: ÖA/UOA ön etiketleri, tehlike × maruziyet öncelik matrisi, R1–R7 kentsel rehber kararları
  (dayanaklarıyla), zemin–yapı kesişim bulguları; `sentez_harita()`.
- Ürün: `kesit()` kentsel kesit, `levha()` editoryal A2 pafta, poster temaları `isi`, `bitki`, `su`.
- `rapor(kapsam="tam")`: yeni modüllerin bölümleri.
- Testler: uçtan uca 64/64 (sahte uydu verisi dahil), analitik kıyaslar 28/28 (`testler/kiyas_analitik.py`).

## 0.22.0 — sıvılaşma (ÖA-1.1) ve Vs30 ölçüm kıyası
- `sivilasma()`: TBDY 2018 16.6 eleme sırası (YASS, 20 m, PI ≥ 12, zemin türü, N1,60 ≥ 30, DTS = 4 muafiyetleri) ve
  Ek 16B SPT yöntemi; Vs varsa Andrus ve Stokoe (2000) aynı deprem yüküyle (amax = 0,4·SDS); deney başına FS,
  kuyu başına FSmin, sıvılaşabilir kalınlık, LPI (Iwasaki 1982); iki yöntemin kararı ayrışırsa uyarı
- Sondaj şablonuna isteğe bağlı sütunlar: `IDI`, `PI`, `kil_yuzde`, `gamma`, `Vs`; `vs_profil` ile MASW katmanları
- FS–derinlik grafiği (SVG/PNG), `sivilasma_harita()`, rapora "Sıvılaşma" bölümü (`rapor(..., SDS=...)`)
- `sivilasma_ornek()`: Alpaslan (2025) Batman kent merkezi vakasının girdileri
- Kıyas testi `testler/kiyas_alpaslan2025.py`: 19/19 kontrol; tezde 2 FS hatası ve 3 ara değer hatası saptandı
- `vs30_kiyas()` / `vs30_kiyas_harita()`: Vs30 tahmini, Batman'da yayımlanmış 14 mahalle MASW ölçümüyle
  (Can 2021; Şekho 2023) mahalle sınırında kıyaslanır; başka şehir için `olcum=` tablosu
- Davranış değişikliği: CE verilmeyen SPT deneylerinde 1,0 yerine 0,75 alınır (güvenli tokmak, güvenli yanda); uyarı yazılır
- Doğrulama kayıtları tek dosyada: `KIYAS.md`

## 0.21.3 — sağlamlaştırma
- OSMnx 1.x yüklüyse açık uyarı (sistem 2.x API'sine göre yazıldı)

## 0.21.2 — sağlamlaştırma
- Sondaj, laboratuvar ve çökme tabloları Türkçe Excel CSV'lerini okur (; ayırıcı, virgüllü ondalık, Windows-1254); Excel (.xlsx) da desteklenir
- Zemin haritasında eksik Vs30 değeri hata vermez

## 0.21.1 — sağlamlaştırma
- Geçersiz geometriler (OSM'de kendini kesen poligonlar) okumada otomatik onarılır; kırpma/kesişim hataları önlenir
- `vs30()` sonucu önbelleğe alınır (rapor, adaylar, sondaj ve zemin teması tekrar hesaplamaz); `yeniden=True` ile zorlanır
- Yer adı bulunamazsa açık hata mesajı
- Teste geçersiz poligon ve Vs30 önbellek adımı eklendi

## 0.21
- Çökme (obruk) inceleme önceliği: `obruk_sablon()`, `obruk()`, `obruk_harita()`; OSM `natural=sinkhole` katmanı
- Yöntem: bilinen çökme noktalarından geçen KB (315°) doğrultulu koridor; su yapılarına yakın kesimler "yüksek" öncelik. Tespit değil inceleme önceliği (obruk ağızları 1–1,5 m, 30 m DEM ile görülmez)
- Kaynaklar: Eren ve diğ. (2012); Törk, Kürçer ve Akgöz (2012, MTA); Alpaslan ve diğ. (2017)

## 0.20
- Şişme potansiyeli modülü: `sisme()` (7 niteliksel sınıflama, 5 ampirik bağıntı, uzlaşı; ödometre ölçümü varsa esas), `lab_sablon()` (örnek: Batman kent merkezi 6 kuyu); rapora bölüm
- Kaynak ve doğrulama: Tutuş, Akgül ve Alpaslan (2021). Makalenin ortalama parametreleriyle niteliksel sınıflar Çizelge 8 ile birebir; ampirik aralık %2,1–7,0 (makale %1,90–6,68)
- Nayak–Christensen bağıntısı özgün biçimiyle; makaledeki dizgi %0,16 verir (makalenin kendi alt sınırının altında)
- Uyarı: aktiviteden türetilen kil yüzdesi #200'den geçene çok yakınsa (makale verisinde %95/%95) aktivitenin #200 ile hesaplanmış olabileceği bildirilir

## 0.19
- Sondaj modülü: `sondaj_sablon()` (Drive'a doldurulacak CSV), `sondaj()` (N60 düzeltmesi, TBDY 2018 (N60)30 harmonik ortalama ve ZC/ZD/ZE sınıfı, YASS, sınıf sınırına yakınlık uyarısı, Vs30 ön tahminiyle uyum), SPT derinlik–N60 profil grafiği, `sondaj_harita()`; rapora "Sondaj verisi" bölümü
- Örnek etüt raporu (SK-1) ile doğrulandı: (N60)30 = 14,8 → ZE/ZD sınırında; rapor Vs30 = 325 m/s ile ZD vermiş — iki yöntemin birlikte kullanılması gereğinin örneği

## 0.18
- `zemin` poster teması: TBDY ön zemin sınıfı (Vs30) alanları zemin, kent ağı ve su üstte; `renk` ile tek renk tonlu palet

## 0.17
- `vs30()`: Wald ve Allen (2007) topoğrafik eğim yöntemiyle Vs30 tahmini (aktif tektonik eşikler, ~900 m eğim ölçeği) ve TBDY 2018 Tablo 16.1'e göre ön zemin sınıfı (ZA–ZE); sınıf poligonları (QGIS) ve alan tablosu
- `zemin_harita()`: ön zemin sınıfı haritası
- `adaylar()`: `tbdy_on` sütunu; rapora "Zemin sınıfı ön tahmini" bölümü

## 0.16
- Poster çizimi panel yapısına ayrıldı; `seri()`: birden çok yerin aynı ölçekte yan yana dokuları
- `poster(..., vurgu=["aday"])`: geoteknik inceleme adayları posterde; isteğe bağlı ölçek çubuğu ve kuzey oku

## 0.15
- `kutle()`: 3D bina kütlesi posteri (izometrik prizmalar, ışıklı cepheler, zemin yolları, adla vurgulama); yükseklik OSM height > kat sayısı > taban alanından tahmin; kaynak oranı raporlanır
- Bina katmanı artık `building:levels` ve `height` etiketlerini de saklar

## 0.14
- Nüfus: önce Meta/CIESIN HRSL (AWS, bulut-optimize, yalnız alan penceresi), olmazsa WorldPop ülke dosyası — Colab'dan WorldPop erişim sorununa çözüm
- `hex_harita()`: boş/sabit sütunlarda hata vermez
- `testler/uctan_uca.py`: 21 adımlı çevrimdışı uçtan uca test
- `kentanalizi.ipynb`: tek tıkla Colab'da açılan hazır not defteri (README'de bağlantı)

## 0.13.2
- `rapor()` raporu Colab'da kendiliğinden gösterir

## 0.13.1
- Nüfus: ülke dosyası (constrained) bir kez Drive'a indirilir (`veri/_kuresel/`), birden çok adres denenir; uzaktan pencere okuma kaldırıldı

## 0.13
- `eskiz` poster teması: düşük frekanslı titreşimli, çift geçişli kalem çizgileri; taramalı dokular; bina konturları (`bina=True` ile)

## 0.12
- `rapor()`: tüm analizleri tek bağımsız HTML raporda toplar (alan özeti, uyarılar, topografya, jeolojik bağlam, inceleme adayları, hekzagon göstergeleri ve hizmet eksikliği özeti, posterler, atıflar, sınırlar) → `cikti/<alan>/rapor/`

## 0.11
- `nufus()`: WorldPop nüfus rasterı (~100 m, CC BY 4.0), yalnızca alan penceresi
- `hekzagon()`: bağımlılıksız altıgen ızgara; hücre başına nüfus, okul/sağlık/ibadet/toplanma adedi, taşıt yolu km, yeşil ha, ortalama eğim, aday alanı; kişi başı yeşil m², 1000 kişi başına okul/sağlık. GeoJSON + CSV
- `hex_harita()`: gösterge haritası

## 0.10
- `katmanli()`: patlatılmış (izometrik) katman posteri; katmanlar alttan üste ayrı düzlemlerde, kesikli kılavuzlar; `aday` katmanı son adaylar() sonucunu kullanır
- Pafta teması: arter/cadde inceltildi, vurgu noktaları büyütüldü

## 0.9.1
- `adaylar()`: `olasi_neden` sütunu (su yapısıyla kesişme → kanal/dere yatağı şevi; yapıya bitişik → kazı/dolgu şevi); tablo geometrisiz gösterilir
- `harita(..., aday=a)`: adaylar() sonucunu doğrudan alır (aynı ayarlarla tutarlı gösterim)

## 0.9 — 16.12.2026
- Bölgesel jeolojik bağlam: `jeoloji()` (Macrostrat API, CC BY 4.0), `duyarlilik()` (NASA küresel heyelan duyarlılığı, yalnızca alan penceresi indirilir), `baglam()`
- `adaylar()` tablosuna `litoloji_bolgesel` ve `nasa_duyarlilik` sütunları

## 0.8 — 16.12.2026
- `adaylar()`: geoteknik inceleme adayı bölgeler — eğim > eşik, su yapısına ve yapılaşmaya yakın; komşu hücreler bölgelere birleştirilir (alan, ortalama/en fazla eğim, kot, su ve yapı mesafesi). CSV + GeoJSON
- `harita(..., aday=True)`: adaylar turuncu bölgeler olarak
- Eğim/kot açılır pencerede yuvarlanmış gösterilir

## 0.7.2
- `harita(..., egim_esik=15)`: dik eğimli hücreler haritada; `dik_alanlar()`

## 0.7.1
- Topografya uyarısı: Copernicus yüzey modelidir (DSM), kentte bina/dolgu etkisi

## 0.7 — 16.12.2026
- Drive klasör düzeni: `veri/<alan>/`, `cikti/<alan>/{tablo,qgis,poster}`; eski dosyalar otomatik taşınır, BENIOKU.txt
- Özet tablosu CSV olarak kaydedilir
- `dem()`: Copernicus GLO-30 yükseklik modeli (UTM, 30 m, önbellekli)
- `topografya()`: yükseklik/eğim istatistikleri, eğim sınıfı yüzdeleri, eğim haritası
- `topo` poster teması: rölyef gölgesi + ince/ana eş yükselti eğrileri (SVG'de vektör)
- Renkli posterlerde dosya adına renk kodu eklenir

## 0.6 — 16.12.2026
- `poster()` motoru: pafta, monokrom, gece, nolli temaları
- Formatlar: ig (3:4), kare, dikey (9:16), A4, A3, A2 — 300 dpi
- SVG'de katmanlar ayrı gruplar (Corel'de düzenlenebilir), yazılar yazı olarak kalır
- Vurgu katmanları, km ızgarası, kenar ve üst tipografi boşluğu
- OSM atfı otomatik

## 0.5.1
- Drive'daki eski modül dosyası otomatik silinir

## 0.5 — 16.12.2026
- GitHub'a taşındı; Colab her açılışta güncel kodu çeker
- Yol ağı sınıflandı: arter, cadde, sokak, servis, yaya (`km_km2` yoğunluk sütunu)
- Yeni katman: `kapali` (askeri, cezaevi vb.)
- Otomatik uyarılar: boş katman, nokta ağırlıklı katmanda alan güvenilmezliği, 50 ha üstü tek parça sanayi/kapalı poligon (yerleşke şüphesi)
- Haritaya ve dışa aktarıma OSM atfı eklendi
- `durum()` fonksiyonu

## 0.4.1
- Çalışma alanı daire değil kare (36 km² @ 3000 m); poligonlar alana kırpılıyor

## 0.4
- Yer adıyla arama, 4 yeni katman, `ozet()`, `disa_aktar()`, `yenile()`

## 0.3
- Esri altlıkları (açık gri, uydu); CartoDB ve OSM karoları kaldırıldı

## 0.2
- Sunucu zaman aşımı ve hız sınırı ayarları

## 0.1
- İlk sürüm: katman indirme, Drive önbelleği, etkileşimli harita
