# G510 LCD Panel

**Türkçe** | [English](README.en.md)

**Logitech G510 / G510s** klavyenin 160×43 tek renkli LCD ekranını ve RGB arka ışığını canlandıran Windows
uygulaması. Sistem durumu, çalan medya, hava ve piyasa, haberler, oyun FPS'i, Windows bildirimleri ve boştayken
ekran koruyucu animasyonlar: hepsi tek bir `.exe` içinde, canlı bir kontrol penceresiyle.

<p align="center">
  <img src="docs/animasyonlar.gif" width="480" alt="LCD animasyonları">
</p>

> Görseller LCD'nin gerçek 160×43 piksel çıktısının büyütülmüş hâlidir. Ekrandaki veriler örnektir.

## Özellikler

- **Kontrol penceresi:** LCD'nin canlı görüntüsü, ekrana fareyle çizim, ışık rengi, sayfa yönetimi, grafikler
- **Ses:** her uygulamanın sesi ayrı ayrı (LCD tuşlarıyla da), çıkış cihazı seçimi
- **Uygulamaya göre ışık:** öne gelen oyun ya da uygulama klavyenin rengini belirler
- **Oyun özeti:** oyundan çıkınca süre, FPS ve en yüksek sıcaklıklar; geçmişi saklanır
- **Kendi animasyonun:** kare kare çiz ya da GIF yükle
- **Sayaç** ve 25/5 çalışma-mola döngüsü
- **10 sayfa:** sistem, ses, medya, RGB, hava & piyasa, haberler, internet, oyun, sayaç, animasyon
- **Otomatik geçişler:** oyun açılınca oyun sayfası, medya başlayınca medya sayfası, boştayken animasyonlar
- **Windows bildirimleri** (WhatsApp, Discord, e-posta…) ekranda gösterilir; klavye uygulamanın renginde yanıp söner
- **Ses seviyesi** göstergesi ve **mikrofon sessiz** uyarısı
- **G533 kulaklık pili:** yüzde, tahmini kalan süre, şarj geçmişi, düşük pil uyarısı (LGS ya da G HUB gerekmeden)
- **18 RGB ışık modu:** kendi rengin, gökkuşağı, nefes, sistem yüküne ya da GPU sıcaklığına göre renk, izlenen platformun rengi…
- **Oyun modu:** oyunun logosu, FPS, %1 düşük, kare süresi, GPU/CPU yük ve sıcaklıkları (RTSS ve MSI Afterburner ile)
- **Tepsi simgesi** menüsü ve **otomatik güncelleme**
- Türkçe arayüz; yönetici izni istemez

## Kontrol penceresi

Tepsi simgesine tıklayınca ya da exe yeniden açılınca gelir. Üstteki ekran klavyedeki LCD'nin aynısıdır ve klavye
ışığının renginde görünür; altındaki 4 tuşa fareyle basılabilir.

<p>
  <img src="docs/pencere-durum.png" width="400" alt="Durum sekmesi">
  <img src="docs/pencere-cizim.png" width="400" alt="Çizim sekmesi">
</p>
<p>
  <img src="docs/pencere-isik.png" width="400" alt="Işık sekmesi">
  <img src="docs/pencere-ses.png" width="400" alt="Ses sekmesi">
</p>
<p>
  <img src="docs/pencere-oyunlar.png" width="400" alt="Oyunlar sekmesi">
  <img src="docs/pencere-kulaklik.png" width="400" alt="Kulaklık sekmesi">
</p>
<p>
  <img src="docs/pencere-sayfalar.png" width="400" alt="Sayfalar sekmesi">
</p>

- **Durum:** işlemci, ekran kartı, bellek ve internet; son 90 saniyenin grafikleri
- **Sayfalar:** satıra tıklayınca sayfa LCD'de açılır, anahtarla gizlenir
- **Ses:** genel ses, uygulamaların sesi, sessize alma, çıkış cihazı
- **Işık:** bütün RGB modları, seçtiğin herhangi bir renk ve uygulamaya göre renk kuralları
- **Çizim:** fareyle çizdiğin klavyede aynı anda görünür; LCD'ye not gönderilir, boştayken oynayan animasyon yapılır
- **Sayaç:** geri sayım; süre dolunca LCD'de yazar, klavye yanıp söner
- **Oyunlar:** 5 dakikadan uzun oynanan oyunların süresi, FPS'i ve sıcaklıkları
- **Kulaklık:** G533'ün tahmini kalan süresi, son şarjdan beri kullanımı, 7 günlük pil grafiği, şarj geçmişi ve
  altı kullanımdan sonra pil sağlığı; şarj yükselmiyorsa ya da kesilip geliyorsa uyarır
- **Tuşlar:** LGS profilindeki G1–G18 × M1–M3 atamaları, klavyedeki dizilişiyle
- **Ayarlar:** otomatik geçiş, oyun modu, bildirimler, boşta animasyon, şehir, güncelleme

## Sayfalar

### Sistem
CPU yükü, anlık frekans ve sıcaklık, çekirdek başına çubuklar; NVIDIA GPU sıcaklık/yük/VRAM; saat, RAM, disk ve (açıksa) G533 kulaklığın pili.
4. tuş en çok CPU kullanan işlemleri gösterir, 3. tuş Görev Yöneticisi'ni açar.

<p>
  <img src="docs/1-sistem.png" width="400" alt="Sistem sayfası">
  <img src="docs/1b-islemler.png" width="400" alt="En çok CPU kullanan işlemler">
</p>

### Medya
Windows'un medya oturumundan çalan parça, sanatçı ve ilerleme. Kaynak simgesi otomatik seçilir: Spotify,
YouTube, Netflix, Twitch, Kick, X, Instagram, TikTok, Prime Video, Disney+, SoundCloud…
3. tuş oynat/duraklat, 4. tuş sonraki parça.

<p>
  <img src="docs/2-medya.png" width="400" alt="Medya: Spotify">
  <img src="docs/2b-medya-youtube.png" width="400" alt="Medya: YouTube">
</p>

### Hava & Piyasa
Konum Windows'tan otomatik bulunur. Anlık hava, en yüksek/en düşük sıcaklık, rüzgâr; dolar, euro ve gram altın.
4. tuş 3 günlük tahmini açar.

<p>
  <img src="docs/4-hava.png" width="400" alt="Hava ve piyasa">
  <img src="docs/4b-tahmin.png" width="400" alt="3 günlük tahmin">
</p>

### Haberler ve RGB
Türkiye ve teknoloji RSS başlıkları sırayla kayar; 4. tuş haberi tarayıcıda açar.
RGB sayfasında ışık modu LCD tuşlarıyla seçilir; anlık R/G/B değerleri sağda görünür.

<p>
  <img src="docs/5-haberler.png" width="400" alt="Haberler">
  <img src="docs/3-rgb.png" width="400" alt="RGB modları">
</p>

### Oyun
Tam ekran bir oyun öndeyken açılır. Bilinen oyunlar (PUBG, CS2, Dota 2, LoL, Valorant, Onimusha…) ve
yayıncılar (Steam, Epic, Rockstar, EA, Ubisoft, Battle.net, Xbox…) için LCD'ye özel çizilmiş net logolar;
diğer oyunlarda exe simgesi küçültülüp titreştirilir.

4. tuş ayrıntıları açar: %1 düşük FPS, kare süresi, VRAM, GPU gücü ve oyunda geçen süre.

<p>
  <img src="docs/6-oyun.png" width="400" alt="Oyun sayfası">
  <img src="docs/6b-oyun-ayrinti.png" width="400" alt="Oyun ayrıntıları">
</p>

Oyun kapanınca özeti LCD'de görünür:

<img src="docs/12-oyun-ozeti.png" width="400" alt="Oyun özeti">

### Ses ve Sayaç
Ses sayfasında 3. tuş uygulamayı seçer, 4. tuş sesini 20'şer kısar. Sayaçta 3. tuş başlatır ve durdurur, 4. tuş süreyi seçer.

<p>
  <img src="docs/10-ses.png" width="400" alt="Ses sayfası">
  <img src="docs/11-sayac.png" width="400" alt="Sayaç sayfası">
</p>

### İnternet
İndirme ve yükleme hızı, TCP gecikmesi, yerel IP ve VPN durumu.

<img src="docs/5b-internet.png" width="400" alt="İnternet sayfası">

### Ekran üstü katmanlar
Bildirimler 12 saniye ekranda kalır; ses değişince ortada ses çubuğu belirir. Sayfa değiştirince sayfanın adı ve
tuş görevleri kısa süre görünür.

<p>
  <img src="docs/7-bildirim.png" width="400" alt="Bildirim">
  <img src="docs/8-ses.png" width="400" alt="Ses seviyesi">
</p>
<p>
  <img src="docs/9-kulaklik.png" width="400" alt="Kulaklık göstergesi">
  <img src="docs/etiket.png" width="400" alt="Sayfa etiketi">
</p>

### Animasyonlar
Klavye ve fareye bir süre dokunulmazsa (varsayılan 3 dk) dakikada bir değişen animasyonlar başlar:

| | | | |
|---|---|---|---|
| ![Matrix](docs/anim-matrix.gif) Matrix | ![Analog saat](docs/anim-analogsaat.gif) Analog saat | ![Plazma](docs/anim-plazma.gif) Plazma | ![Ateş](docs/anim-ates.gif) Ateş |
| ![3D küpler](docs/anim-kupler.gif) 3D küpler | ![Robot](docs/anim-robot.gif) Robot | ![Yıldızlar](docs/anim-yildizlar.gif) Yıldızlar | ![Hayat Oyunu](docs/anim-hayat.gif) Hayat Oyunu |

## Tuşlar

Ekranın altındaki 4 tuş: **1** önceki sayfa, **2** sonraki sayfa, **3 / 4** sayfaya göre:

| Sayfa | 3. tuş | 4. tuş |
|---|---|---|
| Sistem | Görev Yöneticisi'ni aç | En çok CPU kullanan işlemler |
| Ses | Uygulama seç | Seçileni kıs |
| Medya | Oynat / duraklat | Sonraki parça |
| RGB | İmleç aşağı | Seçili modu uygula |
| Hava & Piyasa | Hemen yenile | 3 günlük tahmin |
| Haberler | Sonraki haber | Haberi tarayıcıda aç |
| İnternet | Ağ ayarlarını aç | OpenVPN Connect'i aç |
| Oyun | Oyun modunu aç/kapat | Ayrıntılı ölçümler |
| Sayaç | Başlat / durdur | Süre seç |
| Animasyon | Baştan başlat | Sonraki animasyon |

Bildirim ekrandayken herhangi bir tuş önce bildirimi kapatır.

## Otomatik geçişler

- Tam ekran oyun öndeyken **Oyun** sayfası açılır (tarayıcıda tam ekran video oyun sayılmaz).
- Medya çalmaya başlayınca **Medya** sayfası açılır.
- Medya yokken ana sayfa **Haberler**'dir; her dakikanın son 20 saniyesinde 10 sn **Hava**, 10 sn **Sistem** gösterilir.
- LCD tuşuna basınca otomatik geçişler 60 saniye bekler (medya başlaması hariç).

Süreler `g510_panel.py` başındaki `ARA_SN`, `HABER_SN`, `MANUEL_SN`, `MEDYA_BEKLE_SN` sabitleriyle değiştirilebilir.

## Kurulum

1. [Logitech Gaming Software 9.x](https://support.logi.com/) kurulu ve açık olmalı (G HUB değil, LGS).
2. [Releases](../../releases) sayfasından `G510-Panel.exe` dosyasını indirip bir klasöre koy ve çalıştır.
3. Windows açılışında başlaması için exe'nin kısayolunu `shell:startup` klasörüne ekle; pencere
   açılışta görünmesin diye kısayolun hedefinin sonuna ` --gizli` yaz.

Ayarlar (`ayarlar.json`) ve hata kaydı (`g510_panel.log`) exe'nin yanında tutulur.

**Tepsi simgesi:** otomatik sayfa geçişi, oyun modu ve bildirimleri aç/kapat, animasyon bekleme süresi
(kapalı / 1 / 3 / 5 / 10 dk), RGB modu, güncelleme, kayıt dosyası, yeniden başlat, çıkış.

**Güncelleme:** uygulama açılışta ve 6 saatte bir bu deponun son sürümünü denetler; yenisi varsa ekranda bildirir,
tepsi menüsündeki **Güncelle** ile indirip kendini değiştirir.

### İsteğe bağlı
- **[MSI Afterburner](https://www.msi.com/Landing/afterburner/graphics-cards) + RTSS** açıksa CPU sıcaklığı ve oyunda
  FPS gösterilir (paylaşılan bellekten, yönetici izni olmadan okunur).
- **NVIDIA sürücüsü** (`nvidia-smi`) GPU paneli için.
- **Windows konum izni** otomatik şehir için; kapalıysa ya da yanlışsa şehir kontrol penceresinden yazılabilir.
- **Bildirim erişimi** Windows bildirimlerini göstermek için (ilk açılışta Windows sorar).

## Geliştirme

Python 3.11+ gerekir.

```bash
pip install -r requirements.txt
python g510_panel.py              # LCD'de çalıştır
python g510_panel.py --onizleme   # LCD'siz: testleri çalıştırır, sayfaları onizleme_*.png olarak kaydeder
```

Tek exe olarak paketleme:

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --name "G510 Panel" --icon g510_panel.ico --collect-submodules winrt g510_panel.py
```

### Nasıl çalışır?
- Ekran ve tuşlar **Logitech LCD SDK** (`LogitechLcd.dll`), ışık **LED SDK** (`LogitechLed.dll`) ile sürülür;
  ikisi de LGS ile birlikte gelir.
- Her kare Pillow ile 160×43 tek renkli görüntü olarak çizilir; yazılar bitmap modunda, simgeler piksel piksel elle
  çizilmiştir.
- Ölçüm, medya (Windows GlobalSystemMediaTransportControls), bildirim (UserNotificationListener), ses (pycaw),
  hava, haber ve RGB ayrı iş parçacıklarında çalışır.

### Ek araçlar
- `oyun_ikonlari_uret.py`: [Simple Icons](https://simpleicons.org) (CC0) logolarını Chrome'da çizip 32×32 tek
  renkli ikonlara çevirir ve `oyun_ikonlari.py`'ye gömer.
- `gtus_kartlari.py`: LGS profilindeki G1–G18 × M1–M3 atamalarını okuyup yazdırılabilir başvuru kartı ve
  tuşlara yapıştırılacak etiketler (`G-tuslari.html`) üretir; 57 mm termal yazıcılar için PNG çıktısı da verir.

## Veri kaynakları

Hava: [Open-Meteo](https://open-meteo.com), yedek [MET Norway](https://api.met.no) · Konum adı: [OpenStreetMap Nominatim](https://nominatim.org) ·
Kur: [Truncgil Finans](https://finans.truncgil.com), yedek [ExchangeRate-API](https://www.exchangerate-api.com) · Haberler: BBC Türkçe, Techolay, Webtekno RSS ·
Oyun logoları: [Simple Icons](https://simpleicons.org) (CC0)

## Lisans

[MIT](LICENSE). Logitech, G510 ve diğer marka adları sahiplerine aittir; bu proje Logitech ile bağlantılı değildir.
