# kentanalizi

Bir yerin haritasını **sayıya ve ürüne** çeviren açık kaynak araç.

Koordinat ya da yer adı verilir; araç OpenStreetMap'ten kent katmanlarını indirir, Google Drive'a önbelleğe alır, ölçer ve çıktı üretir. Bulutta (Google Colab) çalışır, kurulum gerektirmez.

## Ne verir

- **Sayı:** katman başına adet, alan (ha), uzunluk (km), yoğunluk; otomatik veri güvenilirliği uyarıları
- **Harita:** katmanlı, etkileşimli harita (açık gri / uydu altlık)
- **Dosya:** QGIS için tek GeoPackage

## Katmanlar

`yol` (arter, cadde, sokak, servis, yaya olarak sınıflanır), `okul`, `saglik`, `yesil`, `su`, `toplanma`, `demiryolu`, `sanayi`, `tarim`, `ibadet`, `kapali`, `bina`

## Colab'da kullanım

```python
# Başlat
from google.colab import drive
drive.mount('/content/drive')
!pip install osmnx -q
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
| `ozet(alan, yer, dist)` | Ölçüm tablosu ve uyarılar |
| `harita(alan, yer, dist)` | Etkileşimli harita |
| `disa_aktar(alan, yer, dist)` | QGIS GeoPackage |
| `yenile(alan, dist, katmanlar)` | Önbelleği silip güncel veriyi indirir |
| `durum()` | Sürüm ve önbellekteki katmanlar |

`yer`: `(enlem, boylam)` ya da `"Hasankeyf, Batman"` gibi yer adı. `dist`: merkezden metre; çalışma alanı kenarı `2×dist` olan karedir.

## Sınırlar

- Veri OSM'nin doluluğu kadar doğrudur; eksik katmanlar uyarı olarak raporlanır.
- Kapalı kurumsal yerleşkeler (ör. tek parça büyük sanayi poligonları) ayrıca işaretlenir; sahada doğrulanmalıdır.

## Atıf

Veri © OpenStreetMap katkıcıları (ODbL). Üretilen görsellerde bu atıf zorunludur.
