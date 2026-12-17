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
!pip install osmnx rasterio -q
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
| `rapor(alan, yer, dist, SDS=None, vs30_olcum=False)` | **Tüm analizler tek HTML raporda** (SDS verilirse sıvılaşma bölümü) |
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
| `dem(alan, yer, dist)` | Copernicus 30 m yükseklik modeli (UTM, önbellekli) |

### Poster

```python
ka.poster(ALAN, YER, R, tema="pafta", format="ig", vurgu=["saglik"])
ka.poster(ALAN, YER, R, tema="monokrom", format="A3", renk="#1d4e89", kenar=0.05, ust_bosluk=0.25)
ka.poster(ALAN, YER, 1500, tema="nolli", format="kare")
```

- **tema:** `zemin` (TBDY ön zemin sınıfı alanları + kent ağı) · `eskiz` (kalem eskizi; `bina=True` ile bina konturları) · `topo` (rölyef gölgesi + eş yükselti eğrileri; `renk` ile palet) · `pafta` (analitik, tarama desenli) · `monokrom` (tek renk zemin, beyaz ana ağ) · `gece` (koyu zemin, parlak tek renk, km ızgarası) · `nolli` (figür-zemin, binalar siyah)
- **format:** `ig` 3:4 · `kare` · `dikey` 9:16 · `A4` · `A3` · `A2` (300 dpi)
- **renk**, **vurgu**, **vurgu_renk**, **bina**, **izgara**, **kenar**, **ust_bosluk** ile ayarlanır
- Çıktı: Drive'da `kentanalizi/cikti/poster/`. SVG'de her katman ayrı grup (`yol_arter`, `su`, `vurgu_saglik_nokta`, `atif` …)
- `nolli` ve `gece` bina katmanı kullanır; geniş alanda indirme uzun sürer — 1000–1500 m ile başlayın

`yer`: `(enlem, boylam)` ya da `"Hasankeyf, Batman"` gibi yer adı. `dist`: merkezden metre; çalışma alanı kenarı `2×dist` olan karedir.

## Test ve doğrulama

```
python testler/uctan_uca.py            # sahte kent verisiyle tüm fonksiyonlar (ağ gerekmez)
python testler/kiyas_alpaslan2025.py   # sıvılaşma modülü ↔ yayımlanmış Batman vakası
```
Her mühendislik modülü yöntem + yayımlanmış kıyas vakası + sınır etiketiyle gelir. Kayıtlar: [KIYAS.md](KIYAS.md).

## Drive klasör düzeni

```
kentanalizi/
  veri/<alan>/          indirilen katmanlar (önbellek)
  cikti/<alan>/tablo    özet ve eğim tabloları (CSV)
  cikti/<alan>/qgis     GeoPackage
  cikti/<alan>/poster   SVG, PDF, PNG
  cikti/<alan>/rapor    HTML raporlar
```

## Sınırlar

- Jeolojik bağlam bölge ölçeğidir (Macrostrat 1/1M–1/5M, NASA 1 km); ayrıntı için MTA 1/25.000 verisi gerekir.
- Vs30 ve zemin sınıfı topoğrafik eğimden türetilmiş birinci derece tahmindir; TBDY 2018 kapsamında zemin sınıfı yerinde ölçümle belirlenir.
- Sıvılaşma deney noktalarında tetiklenme kontrolüdür; sıvılaşma sonrası oturma ve yanal yayılma hesaplanmaz. SDS AFAD TDTH'den alınır.
- Yükseklik modeli 30 m çözünürlüklüdür: bölge ve mahalle ölçeği içindir; parsel/proje hesabında halihazır harita veya yerinde ölçüm gerekir.

- Veri OSM'nin doluluğu kadar doğrudur; eksik katmanlar uyarı olarak raporlanır.
- Kapalı kurumsal yerleşkeler (ör. tek parça büyük sanayi poligonları) ayrıca işaretlenir; sahada doğrulanmalıdır.

## Atıf

Veri © OpenStreetMap katkıcıları (ODbL). Yükseklik: Copernicus DEM GLO-30 © DLR e.V., Airbus DS; AB ve ESA. Jeoloji: Macrostrat (CC BY 4.0). Nüfus: Meta/CIESIN HRSL veya WorldPop (CC BY 4.0). Heyelan duyarlılığı: NASA GSFC, Stanley ve Kirschbaum (2017). Üretilen görsellerde atıf zorunludur; poster motoru otomatik ekler.
