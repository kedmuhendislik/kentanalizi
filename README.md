# kentanalizi

Bir yerin haritasını **sayıya ve ürüne** çeviren açık kaynak araç.

**[▶ Colab'da aç](https://colab.research.google.com/github/kedmuhendislik/kentanalizi/blob/main/kentanalizi.ipynb)** — hazır not defteri, tüm adımlar sırayla.

Koordinat ya da yer adı verilir; araç OpenStreetMap'ten kent katmanlarını indirir, Google Drive'a önbelleğe alır, ölçer ve çıktı üretir. Bulutta (Google Colab) çalışır, kurulum gerektirmez.

## Ne verir

- **Sayı:** katman başına adet, alan (ha), uzunluk (km), yoğunluk; otomatik veri güvenilirliği uyarıları
- **Harita:** katmanlı, etkileşimli harita (açık gri / uydu altlık)
- **Dosya:** QGIS için tek GeoPackage
- **Rapor:** tek dosyalık HTML rapor (tablolar, uyarılar, görseller, atıflar, sınırlar)
- **Poster:** yazısız, katmanlı estetik harita (SVG + PDF + PNG); Corel'de katman katman düzenlenir

## Katmanlar

`yol` (arter, cadde, sokak, servis, yaya olarak sınıflanır), `okul`, `saglik`, `yesil`, `su`, `toplanma`, `demiryolu`, `sanayi`, `tarim`, `ibadet`, `kapali`, `bina`

## Colab'da kullanım

```python
# Başlat
from google.colab import drive
drive.mount('/content/drive')
!pip install osmnx rasterio momepy esda pykrige ezdxf pystac-client planetary-computer weasyprint -q
!rm -rf /content/kod && git clone -q --depth 1 https://github.com/kedmuhendislik/kentanalizi /content/kod
import sys, importlib
sys.path.insert(0, '/content/kod')
import kentanalizi as ka
importlib.reload(ka)
ka.durum()
```

```python
# Çalıştır
YER, ALAN, R = (37.8812, 41.1351), "batman", 3000
display(ka.ozet(ALAN, YER, R))
ka.harita(ALAN, YER, R)
```

| Fonksiyon | İş |
|---|---|
| `rapor(alan, yer, dist, kapsam="tam", SDS=None, Ss=None, S1=None, zemin_sinifi=None)` | **Tüm analizler tek HTML raporda**; `kapsam="tam"` çevre, kentsel morfometri, erişim ve sentez bölümlerini ekler |
| `ozet(alan, yer, dist)` | Ölçüm tablosu ve uyarılar |
| `harita(alan, yer, dist)` | Etkileşimli harita |
| `disa_aktar(alan, yer, dist)` | QGIS GeoPackage |
| `yenile(alan, dist, katmanlar)` | Önbelleği silip güncel veriyi indirir |
| `durum()` | Sürüm ve önbellekteki katmanlar |
| `poster(alan, yer, dist, tema, format)` | Estetik harita |
| `katmanli(alan, yer, dist, katmanlar)` | Patlatılmış izometrik katman posteri |
| `seri({ad: yer, ...}, dist, tema)` | Birden çok yerin aynı ölçekte yan yana dokuları |
| `kutle(alan, yer, dist, format, vurgu)` | 3D bina kütlesi posteri (400–1000 m yarıçap önerilir) |
| `topografya(alan, yer, dist)` | Yükseklik, eğim istatistikleri ve eğim sınıfları |
| `vs30(alan, yer, dist)` | Vs30 tahmini ve TBDY 2018 ön zemin sınıfı (ZA–ZE) |
| `zemin_harita(alan, yer, dist)` | Ön zemin sınıfı haritası |
| `vs30_kiyas(alan, yer, dist, olcum)` | Vs30 tahminini yayımlanmış MASW ölçümleriyle kıyaslar (Batman: 14 mahalle hazır) |
| `sondaj_sablon(alan)` | Doldurulacak sondaj tablosu (Drive'a CSV) |
| `sondaj(alan, yer, dist)` | SPT → (N60)30, TBDY sınıfı, YASS, Vs30 tahminiyle karşılaştırma, profil grafiği |
| `sondaj_harita(alan, yer, dist)` | Kuyular zemin sınıfı haritası üstünde |
| `sivilasma(alan, SDS, Mw)` | **Sıvılaşma** — TBDY 2018 16.6 eleme + Ek 16B (SPT) + Andrus–Stokoe (Vs): deney başına FS, kuyu başına FSmin, sıvılaşabilir kalınlık, LPI, FS–derinlik grafiği |
| `tasarim_spektrumu(Ss, S1, zemin, bks)` | **TBDY 2018 tasarım spektrumu**: Tablo 2.1/2.2 enterpolasyonu, SDS, SD1, TA, TB, yatay + düşey + yerdeğiştirme spektrumu, DTS (Tablo 3.2); CSV + grafik. `sivilasma(alan, Ss=…, zemin_sinifi=…)` SDS'yi buradan alır |
| `faylar(alan, yer, dist)` / `fay_harita(...)` | Aktif faylar (GEM küresel veritabanı): uzaklık, kayma türü/hızı, iz uzunluğu, Wells–Coppersmith (1994) senaryo Mw |
| `sivilasma_harita(alan, yer, dist, SDS)` | Kuyular LPI sınıfına göre harita üstünde |
| `sivilasma_ornek()` | Kıyas vakasının girdileri (Alpaslan 2025, Batman kent merkezi) |
| `lab_sablon(alan)` / `sisme(veri)` | Kil şişme potansiyeli: 7 sınıflama + 5 ampirik bağıntı + uzlaşı (Tutuş ve diğ. 2021) |
| `obruk_sablon(alan)` / `obruk(...)` / `obruk_harita(...)` | Çökme inceleme önceliği (bilinen noktalar + KB doğrultulu koridor + su yakınlığı) |
| `adaylar(alan, yer, dist, esik, su_m, yapi_m)` | Geoteknik inceleme adayı bölgeler (eğimli + su yapısına ve yapılaşmaya yakın) |
| `hekzagon(alan, yer, dist, boyut)` | Altıgen hücre başına nüfus, hizmet, yeşil, eğim, aday göstergeleri |
| `hex_harita(hx, sutun)` | Gösterge haritası |
| `nufus(alan, yer, dist)` | Nüfus rasterı (Meta HRSL, yedek WorldPop) |
| `baglam(alan, yer, dist)` | Bölgesel jeoloji (Macrostrat) ve NASA heyelan duyarlılığı dağılımı |
| `jeoloji(yer)` | Noktadaki jeolojik birimler, ayrıntılıdan kabaya |
| `dik_alanlar(alan, yer, dist, esik)` | Eşikten dik DEM hücreleri |
| `dem(alan, yer, dist)` | Copernicus 30 m yükseklik modeli (TUREF/TM3, önbellekli) |

### Çevre: arazi, su, bitki örtüsü, ısı

| Fonksiyon | İş |
|---|---|
| `egriler(alan, yer, dist, aralik)` | Eş yükselti eğrileri → GeoPackage + **DXF (CAD, ulusal koordinat)** |
| `arazi(alan, yer, dist)` | Yer şekli (Weiss 2001 TPI: vadi…sırt), bakı dağılımı |
| `profil(alan, yer, dist, a, b)` | Yükseklik profili tablosu |
| `su(alan, yer, dist, senaryolar)` | Drenaj ağı, HAND, **taşkın senaryoları** (HAND ≤ h) ve maruz bina/nüfus; JRC yüzey suyu |
| `yeraltisuyu(alan, yer, dist)` | YASS haritası: IDW / sıradan kriging / regresyon kriging (HAND), LOOCV ile seçim |
| `bitki(alan, yer, dist, yil)` | Sentinel-2 medyan NDVI (10 m) + ESA WorldCover 2021 sınıfları |
| `sicaklik(alan, yer, dist, yillar)` | Landsat 8/9 yaz yüzey sıcaklığı, yüzey ısı adası farkı |

### Kent: morfometri, iklim, erişim, istatistik

| Fonksiyon | İş |
|---|---|
| `morfoloji(alan, yer, dist)` | Fleischmann ve diğ. (2020) altı karakter: boyut, biçim, dağılım, yoğunluk (BSF, emsal), bağlantı (H/W, kavşak, yönelim düzeni φ), çeşitlilik |
| `gok_gorus(alan, yer, dist)` | Sokak düzeyinde gök görüş faktörü (SVF) |
| `lcz(alan, yer, dist)` | Yerel iklim bölgeleri (Stewart ve Oke 2012) |
| `donatilar(alan, yer, dist)` / `erisim(...)` | MPYY Madde 12 yürüme mesafeleriyle donatı kapsamı (nüfus %), UNA Reach/Gravity |
| `mekansal_istatistik(hx, sutun)` | Moran's I, LISA, Getis-Ord Gi* sıcak/soğuk noktalar |
| `iliski(hx)` | Göstergeler arası Spearman korelasyonu |

### 3B: güneş, gölge, rüzgâr, kent modeli

| Fonksiyon | Ne yapar |
|---|---|
| `golge(alan, yer, dist, tarih)` | Bina + arazi gölgesiyle **güneşlenme süresi** (NOAA güneş konumu, ışın yürütme); 21 Mart varsayılan, açık alanlar için BRE 209 (≥ 2 saat, alanın ≥ %50'si) sonucu |
| `puruzluluk(alan, yer, dist, ruzgar)` | λp, λf (cephe alanı), zd, z0 (Macdonald 1998), Davenport sınıfı; havalandırma koridoru adayları |
| `kent3d(alan, yer, dist, renk)` | **LoD1 3B kent modeli**: binalar arazi kotuna oturur; telefonda döndürülebilen HTML görüntüleyici + CityJSON 2.0 + OBJ + DXF (kalınlıklı polyline + arazi ağı). Renk: yükseklik / zemin / öncelik / taşkın / çatı güneşlenmesi. Görüntüleyicide saat kaydırıcısıyla gölge çalışması (varsayılan 21 Aralık) |
| `gorunurluk(alan, yer, dist, gozlemciler)` | Görünürlük (viewshed): gözlemcilerden görülen alan; bir yapının nereden görüldüğü (karşılıklı) |
| `gunes_konumu(lat, lon, zaman)` | Güneş yükseklik ve azimutu (NREL SPA ile fark < 0,01°) |
| `denetim()` | Kurulum ve veri uç noktası denetimi (ilk çalıştırmada) |

### Görselleştirme (yazısız, atıf otomatik)

| Fonksiyon | Ne yapar |
|---|---|
| `golge_poster(alan, yer, dist, tarih, saat, palet)` | Gölge posteri: binalar + verilen andaki gölgeler (mimari gölge etüdü); paletler maket, kiremit, gece, murekkep, okyanus. `poster(tema="golge")` ile de çağrılır |
| `golge_matrisi(alan, yer, dist)` | Gölge etüdü paftası: 21 Mart / 21 Haziran / 21 Aralık × 09:00 / 12:00 / 15:00, aynı ölçekte 9 panel; gölge boyları tablosu |
| `golge_animasyon(alan, yer, dist, tarih)` | Gün doğumundan batımına gölge animasyonu (MP4, Reels 9:16), köşede güneş yayı |
| `sirt_cizgileri(alan, yer, dist, palet, renk_skala)` | Yükselti profillerinden sırt çizgisi posteri (geniş alanda en iyi); çizgiler tek renk ya da yükseltiye göre renk geçişli; `poster(tema="sirt")` |
| `yonelim_gulu(alan, yer, dist)` / `yonelim_seri({ad: yer})` | Sokak yönelim gülü ve çok yerli karşılaştırma ızgarası (φ düzen göstergesi) |
| `ag_mesafe(alan, yer, dist, kaynak)` | Sokak ağında yürüme mesafesi bantları (250/500/1000/1500/2500 m; MPYY Madde 12 ile uyumlu) |
| `gunes_yolu(yer)` | Güneş yörünge diyagramı: 21'lerin gün yolları, gündönümleri, saat eğrileri (analemma) |
| `iki_degiskenli(hx, x, y)` | İki göstergeli harita (3×3 renk, döndürülmüş kare lejant), ör. yüzey sıcaklığı × bina yoğunluğu |
| `poster(tema="gunes")` | 21 Mart güneşlenme saati zemini üstünde kent ağı |
| `kutle(..., gunes=True)` | 3B kütle posterinde zemine düşen gölgeler ve güneşe göre aydınlanan cepheler |
| `levha(...)` | A2 pafta artık güneşlenme ve gölge panelleriyle (uydusuz durumda da 6 farklı panel) |

### Sentez ve ürünler

| Fonksiyon | İş |
|---|---|
| `uygunluk(alan, yer, dist)` / `uygunluk_harita(hx)` | **Yerleşime uygunluk ön sınıflaması** (UA/ÖA/AJE/UOA): gerekçe, madde ve gereken veri; onaylı etüt ve DSİ sınırı eklenebilir |
| `deprem_hasar(alan, yer, dist, Ss)` | **Deprem hasar ön tahmini**: hücre bazında beklenen orta/ağır hasar, %10–%90 aralığı ve sıra kararlılığı; stok düzeyinde |
| `taskin(alan, yer, dist)` / `taskin_harita(kat, kollar)` | **Dere taşkın ön hesabı**: tüm havzadan 100/500 yıllık debi, su derinliği, etkilenen bina ve nüfus; MGM tablosu (`<alan>_yagis_idf.csv`) eklenebilir |
| `taskin_kiyas(alan, yer, dist, kat)` | Taşkını mahalle bazında resmî hasar kaydıyla sınar |
| `taskin_sinama(alan, yer, dist)` | İki arazi modeli ve çukur eşiğiyle dört düzeni resmî hasar kaydına göre kıyaslar |
| `taskin_guven(alan, yer, dist)` | Taşkını iki arazi modeliyle hesaplar: güçlü, olası, yan dere uyarısı |
| `yas_sinama(alan, yer)` | Yerleşim yılını yayımlanmış alan ve mahalle kuruluş sırasıyla sınar (geçti / geçmedi) |
| `bina_yasi(alan, yer, dist)`, `yas_poster` | Yerin yerleşim yılı (WSF Evolution, 30 m, 1985–2015) ve bina yüksekliği: tablo, harita, yazısız poster |
| `kent_buyumesi(alan, yer, dist)`, `buyume_poster` | Kentin hangi dönemde hangi yöne, hangi zemine ve taşkın alanına büyüdüğü; büyüme halkaları posteri |
| `hizmet_buyume(alan, yer, dist)`, `hizmet_poster` | Yeni yerler okula, sağlığa, parka eskiler kadar yakın mı? Eksik harita verisine karşı sınanır |
| `veri_hazirla(alan, yer)`, `veri_durumu`, `resmi_deger(alan, Ss=...)` | Bütün veriyi bir kez indirir ve denetler; eksik olanı ve resmî verinin nereden alınacağını söyler |
| `desen_poster`, `kabartma_poster(alan, "Batman, Türkiye")`, `ufuk_poster`, `odak_poster`, `iki_olcek`, `kutle(veri="donem")` | Yazısız görsel diller: desen, kabartma, dağ–kent ufku, odak ağı, iki ölçek, veriyle renklenen kütle |
| `urun_paketi(alan, yer, kent, tur="yil", yil=1990)`, `urun_hatti(kentler)`, `urun_uygun`, `urun_denetimi` | Satışa hazır dijital baskı paketi: beş ölçü, vitrin görselleri, ilan metni; çok kentli üretim ve yayın öncesi denetim |
| `kalite("baski")`, `analiz_paftasi`, `bellek_temizle` | Çıktı niteliği, analiz haritalarının ortak paftası, oturum belleği |
| `vaka_verisi_yukle(alan, yer)` | Yayımlanmış sondaj ve laboratuvar verisini klasöre yazar (Batman: 8 kuyu) |
| `taskin_poster`, `sondaj_poster`, `konum_haritasi` | Yazısız posterler: su derinliği, sondaj halkaları, posterin konumu |
| `sondaj_onerisi(alan, yer, dist, n=10)` / `sondaj_onerisi_harita(t, hx)` | **Sondaj yeri önerisi**: yer, derinlik, deney ve kararlılık; KML ve GeoJSON |
| `sentez(alan, yer, dist)` | Zemin–su–topoğrafya–kent–fay–güneş birleşimi: ÖA/UOA ön etiketleri, tehlike × maruziyet matrisi, **kentsel rehber kararları** (R1–R7) |
| `sentez_harita(hx)` | Öncelik haritası (etiket ve kararlar üstünde) |
| `kesit(alan, yer, dist, aci)` | Kentsel kesit: zemin çizgisi, binalar, sokaklar, 30 m zemin sınıfı bandı, YASS, taşkın derinliği |
| `levha(alan, yer, dist)` | Editoryal A2 pafta: 7 panel + tüm genişlikte kesit (yazısız, SVG katmanlı) |
| `koordinat_cevir(tablo, "ED50/TM42")` | Rapor koordinatlarını (ED50/ITRF96, TM/UTM) enlem-boylama çevirir |
| `vaka(yer)` | Konumun vaka paketi (yayımlanmış yerel ölçümler, bölgesel parametreler) |

### Poster

```python
ka.poster(ALAN, YER, R, tema="pafta", format="ig", vurgu=["saglik"])
ka.poster(ALAN, YER, R, tema="monokrom", format="A3", renk="#1d4e89", kenar=0.05, ust_bosluk=0.25)
ka.poster(ALAN, YER, 1500, tema="nolli", format="kare")
```

- **tema:** `isi` (yaz yüzey sıcaklığı) · `bitki` (NDVI) · `su` (drenaja göre yükseklik) · `zemin` (TBDY ön zemin sınıfı alanları + kent ağı) · `eskiz` (kalem eskizi; `bina=True` ile bina konturları) · `topo` (rölyef gölgesi + eş yükselti eğrileri; `renk` ile palet) · `pafta` (analitik, tarama desenli) · `monokrom` (tek renk zemin, beyaz ana ağ) · `gece` (koyu zemin, parlak tek renk, km ızgarası) · `nolli` (figür-zemin, binalar siyah)
- **format:** `ig` 3:4 · `kare` · `dikey` 9:16 · `A4` · `A3` · `A2` (300 dpi)
- **renk**, **vurgu**, **vurgu_renk**, **bina**, **izgara**, **kenar**, **ust_bosluk** ile ayarlanır
- Çıktı: Drive'da `kentanalizi/cikti/poster/`. SVG'de her katman ayrı grup (`yol_arter`, `su`, `vurgu_saglik_nokta`, `atif` …)
- `nolli` ve `gece` bina katmanı kullanır; geniş alanda indirme uzun sürer — 1000–1500 m ile başlayın

`yer`: `(enlem, boylam)` ya da `"Hasankeyf, Batman"` gibi yer adı. `dist`: merkezden metre; çalışma alanı kenarı `2×dist` olan karedir.

## Test ve doğrulama

```
python testler/uctan_uca.py            # sahte kent ve sahte uydu verisiyle tüm fonksiyonlar (ağ gerekmez)
python testler/kiyas_alpaslan2025.py   # sıvılaşma modülü ↔ yayımlanmış Batman vakası
python testler/kiyas_analitik.py       # SVF, LCZ, HAND, eğri, Moran, Gravity, kriging ↔ analitik çözümler
```
Her mühendislik modülü yöntem + yayımlanmış kıyas vakası + sınır etiketiyle gelir. Kayıtlar: [KIYAS.md](KIYAS.md).

## Koordinat sistemi

Türkiye içinde tüm mesafe, alan, eğim ve tampon hesapları ulusal sistemde yapılır: **TUREF (ITRF96) / 3° TM**
(EPSG:5253–5259; Batman TM42 = EPSG:5258). Dışında UTM. DXF ve GeoPackage çıktıları bu sistemdedir; belediye
halihazır haritalarıyla doğrudan üst üste gelir. Haritalar yalnız görüntülemede EPSG:4326'ya çevrilir.

## Drive klasör düzeni

```
kentanalizi/
  veri/<alan>/          indirilen katmanlar (önbellek)
  cikti/<alan>/tablo    özet ve eğim tabloları (CSV)
  cikti/<alan>/qgis     GeoPackage
  cikti/<alan>/poster   SVG, PDF, PNG
  cikti/<alan>/rapor    HTML raporlar
  cikti/<alan>/raster   hızlı görünümler (NDVI, yüzey sıcaklığı, HAND, LCZ, öncelik)
  cikti/<alan>/cad      DXF (eş yükselti eğrileri)
```

## Sınırlar

- Jeolojik bağlam bölge ölçeğidir (Macrostrat 1/1M–1/5M, NASA 1 km); ayrıntı için MTA 1/25.000 verisi gerekir.
- Vs30 ve zemin sınıfı topoğrafik eğimden türetilmiş birinci derece tahmindir; TBDY 2018 kapsamında zemin sınıfı yerinde ölçümle belirlenir.
- Taşkın senaryosu (HAND ≤ h) kanal seviyesinin h m yükselme varsayımıdır; debi/tekerrür hesabı değildir.
- Yüzey sıcaklığı uydu ölçümüdür (yüzey, ~10:30), hava sıcaklığı değildir; termal bant özgün çözünürlüğü 100 m'dir.
- Sentez ve rehber kararları ön değerlendirmedir; ÖA/UOA sınıfı imar planına esas etütle kesinleşir.
- Sıvılaşma deney noktalarında tetiklenme kontrolüdür; sıvılaşma sonrası oturma ve yanal yayılma hesaplanmaz. SDS AFAD TDTH'den alınır.
- 3B analizler (gölge, görünürlük, LoD1 model) OSM bina yükseklik/kat bilgisine dayanır; eksikse taban alanından tahmin edilir ve oranı raporlanır. Ağaçlar ve kare dışındaki engeller yoktur.
- Aktif fay izleri derleme ölçeğindedir (yüzlerce m–km belirsizlik); fay yakınlığı yalnız "fay zonu etüdü gerekir" göstergesidir. Tasarım yükü AFAD TDTH'den alınır.
- Yükseklik modeli 30 m çözünürlüklüdür: bölge ve mahalle ölçeği içindir; parsel/proje hesabında halihazır harita veya yerinde ölçüm gerekir.

- Veri OSM'nin doluluğu kadar doğrudur; eksik katmanlar uyarı olarak raporlanır.
- Kapalı kurumsal yerleşkeler (ör. tek parça büyük sanayi poligonları) ayrıca işaretlenir; sahada doğrulanmalıdır.

## Atıf

Veri © OpenStreetMap katkıcıları (ODbL). Uydu: Sentinel-2 L2A © Copernicus/ESA; Landsat 8/9 C2 L2 (USGS); ESA WorldCover 2021 (CC BY 4.0); JRC Global Surface Water (Pekel ve diğ. 2016) — Microsoft Planetary Computer üzerinden. Yükseklik: Copernicus DEM GLO-30 © DLR e.V., Airbus DS; AB ve ESA. Jeoloji: Macrostrat (CC BY 4.0). Nüfus: Meta/CIESIN HRSL veya WorldPop (CC BY 4.0). Heyelan duyarlılığı: NASA GSFC, Stanley ve Kirschbaum (2017). Aktif faylar: GEM Global Active Faults Database, Styron ve Pagani (2020), CC BY-SA. 3B görüntüleyici: deck.gl (MIT). Üretilen görsellerde atıf zorunludur; poster motoru otomatik ekler.
