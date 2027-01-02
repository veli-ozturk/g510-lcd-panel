"""Logitech G510 LCD paneli ve RGB ışığı: sistem, medya, RGB, hava+kur, animasyon.

Tuşlar: 1 = önceki sayfa, 2 = sonraki sayfa, 3/4 = sayfaya özel
  medya:     3 = oynat/duraklat, 4 = sonraki parça
  RGB:       3 = mod değiştir, 4 = renk değiştir (sabit modda)
  animasyon: 3 = yeniden başlat, 4 = animasyonu değiştir
Çalıştır:  python g510_panel.py   (konsolsuz: pythonw g510_panel.py)
Önizleme:  python g510_panel.py --onizleme   (LCD'siz ve ışığa dokunmadan sayfaları PNG olarak kaydeder)
"""
import asyncio, base64, colorsys, ctypes, datetime as dt, email.utils, functools, html, io, json, math, os, queue
import random, re
import shutil, socket, struct, subprocess, sys, tempfile, threading, time, unicodedata, urllib.parse, urllib.request, webbrowser
import winreg
import xml.etree.ElementTree as ET
from collections import deque
from itertools import zip_longest

import psutil
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageSequence

SURUM = "2.2.1"
GITHUB_DEPO = "veli-ozturk/g510-lcd-panel"
DLL = r"C:\Program Files\Logitech Gaming Software\SDK\LCD\x64\LogitechLcd.dll"
LED_DLL = r"C:\Program Files\Logitech Gaming Software\SDK\LED\x64\LogitechLed.dll"
# exe olarak paketlendiğinde __file__ geçici açılma klasörünü gösterir; ayarlar ve kayıt exe'nin yanında durmalı
KLASOR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
AYAR_DOSYASI = os.path.join(KLASOR, "ayarlar.json")
KAYIT_DOSYASI = os.path.join(KLASOR, "g510_panel.log")
OYUN_DOSYASI = os.path.join(KLASOR, "oyunlar.json")  # biten oyunların özetleri
PIL_DOSYASI = os.path.join(KLASOR, "pil.json")  # kulaklık pilinin geçmişi
ANIM_DOSYASI = os.path.join(KLASOR, "animasyonum.gif")
OPENVPN = r"C:\Program Files\OpenVPN Connect\OpenVPNConnect.exe"
HABER_KAYNAKLARI = [("TÜRKİYE", "BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml"),
                    ("TEKNOLOJİ", "Techolay", "https://techolay.net/feed/"),
                    ("TEKNOLOJİ", "Webtekno", "https://www.webtekno.com/rss.xml")]
HABER_SN = 10      # haberler sayfasında bir başlığın ekranda kalma süresi
ARA_SN = 10        # medya yokken ana sayfa Haberler; her dakikanın sonunda bu kadar Hava, sonra Sistem
BOSTA_SN = 180     # varsayılan: klavye-fare bu kadar dokunulmazsa ve medya yoksa animasyona geç (tepsiden değişir)
MANUEL_SN = 60     # LCD tuşuna basıldıktan sonra otomatik geçişlerin bekleme süresi
MEDYA_BEKLE_SN = 5   # medya durunca dönüşe başlamadan önce Medya sayfasında kalma süresi
ANIM_DEGISIM_SN = 60  # boştayken animasyonların değişme aralığı
W, H = 160, 43
BTN = (0x1, 0x2, 0x4, 0x8)

class _TekRenkFont(ImageFont.FreeTypeFont):
    """Genişliği ekrana çizildiği gibi (kenar yumuşatmasız, fontmode "1") ölçer;
    varsayılan ölçüm küçük puntoda %20'ye kadar dar çıkıp yazıları üst üste bindiriyordu."""

    def getlength(self, text, mode="1", *args, **kwargs):
        return super().getlength(text, mode, *args, **kwargs)


FONT = _TekRenkFont(r"C:\Windows\Fonts\tahoma.ttf", 11)
FONT_KUCUK = _TekRenkFont(r"C:\Windows\Fonts\tahoma.ttf", 9)
FONT_BUYUK = _TekRenkFont(r"C:\Windows\Fonts\tahomabd.ttf", 22)
FONT_KALIN = _TekRenkFont(r"C:\Windows\Fonts\tahomabd.ttf", 12)
BILDIRIM_SN = 12  # bildirimin ekranda kalma süresi (LCD tuşuyla erken kapanır)
GUNLER = "Pzt Sal Çrş Prş Cum Cmt Paz".split()
AYLAR = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()

# medya kaynağı: uygulama kimliğinde ya da tarayıcı pencere başlığında (küçük harf) aranan metin -> ikon.
# Sıra önemli: "… / X" geçen bir YouTube başlığı önce YouTube'a eşleşsin.
SITELER = (("youtube", "youtube"), ("netflix", "netflix"), ("twitch", "twitch"), ("spotify", "spotify"),
           ("instagram", "instagram"), ("facebook", "facebook"), ("tiktok", "tiktok"),
           ("prime video", "prime"), ("primevideo", "prime"), ("disney", "disney"), ("soundcloud", "soundcloud"),
           (" - kick", "kick"), (" / x", "x"), (" on x:", "x"))  # X'in sekme başlıkları "… / X" ile biter
# tarayıcının medya uygulama kimliği -> pencere başlığındaki adı (308046...: Firefox'un kimliği)
TARAYICILAR = {"chrome": "chrome", "msedge": "edge", "firefox": "firefox", "308046b0af4a39cb": "firefox",
               "opera": "opera", "brave": "brave", "vivaldi": "vivaldi"}

# hazır RGB modları: (ad, tür, parametre); renkler yüzde (0-100)
RGB_MODLAR = [("Gökkuşağı", "dongu", 30), ("Yavaş gökkuşağı", "dongu", 120),
              ("Nefes: Mavi", "nefes", (0, 20, 100)), ("Nefes: Kırmızı", "nefes", (100, 0, 0)),
              ("Sistem yükü", "yuk", None), ("GPU sıcaklığı", "gpu_isi", None), ("Medya", "medya", None),
              ("Beyaz", "sabit", (100, 100, 100)), ("Kırmızı", "sabit", (100, 0, 0)), ("Turuncu", "sabit", (100, 35, 0)),
              ("Sarı", "sabit", (100, 85, 0)), ("Yeşil", "sabit", (0, 100, 0)), ("Camgöbeği", "sabit", (0, 100, 100)),
              ("Mavi", "sabit", (0, 20, 100)), ("Mor", "sabit", (55, 0, 100)), ("Pembe", "sabit", (100, 10, 50)),
              ("Kapalı (LGS)", "kapali", None), ("Kendi rengim", "ozel", None)]  # sona ekle: sıra ayarlarda saklanıyor
MARKA_RENKLERI = {"youtube": (100, 0, 0), "netflix": (100, 5, 5), "twitch": (57, 27, 100), "spotify": (11, 84, 38),
                  "x": (100, 100, 100), "instagram": (90, 10, 60), "facebook": (10, 47, 95), "tiktok": (0, 95, 93),
                  "kick": (33, 99, 9), "prime": (0, 66, 88), "disney": (7, 30, 90), "soundcloud": (100, 33, 0),
                  "tarayici": (100, 100, 100), "muzik": (60, 30, 100)}  # yüzde (0-100)
# bildirim gönderen uygulamanın adında aranan metin -> klavyenin yanıp söneceği renk
BILDIRIM_RENKLERI = {"whatsapp": (15, 85, 35), "discord": (35, 40, 100), "telegram": (15, 65, 95),
                     "outlook": (0, 45, 100), "posta": (0, 45, 100), "mail": (0, 45, 100), "teams": (35, 35, 80),
                     "slack": (90, 15, 60), "g510": (100, 60, 0), "sayaç": (100, 60, 0)}
# tam ekran olsa da oyun sayılmayan işlemler (masaüstü, tarayıcıda tam ekran video, oynatıcılar)
OYUN_DEGIL = {"explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe",
              "vlc.exe", "mpc-hc64.exe", "mpc-be64.exe", "applicationframehost.exe", "searchhost.exe",
              "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe", "textinputhost.exe"}

veri = {"cpu": 0, "cekirdek": [], "mhz": None, "gpu": None, "ram": 0, "disk": 0, "islemler": [], "medya": None,
        "konum": None, "hava": None, "tahmin": None, "kur": None, "haberler": [], "oyun": None, "oyun_ikon": None,
        "ses": None,
        "mik_sessiz": False, "guncelleme": None, "cpu_isi": None, "kare": None, "oyun_basi": None,
        "ag_hiz": None, "gecikme": None, "ag_ip": None, "vpn": False, "pil": None, "pil_dolu": False, "sarj_sorunu": None,
        "sesler": [], "cihazlar": [], "on": None}  # sesler: (ad, %, sessiz mi); cihazlar: (kimlik, ad, varsayılan mı); on: öndeki exe
VARSAYILAN_AYARLAR = {"rgb_mod": 0, "otomatik": True, "oyun_modu": True, "bildirim": True, "bosta_dk": BOSTA_SN // 60,
                     "ozel_renk": [100, 40, 0], "gizli_sayfalar": [], "isik_kurallari": [],  # kural: [exe adı, [r, g, b]]
                     "sehir": ""}  # sehir boş: konum Windows'tan otomatik; elle vermek için örn. "İzmir"
ayarlar = dict(VARSAYILAN_AYARLAR)
rgb = {"renk": [0.0, 0.0, 0.0], "led": None, "aktif": False, "flas": None, "alarm": 0.0}  # alarm: bu ana kadar ışık kapalı moddayken de yanar
gorunum = {"rgb_imlec": None, "sistem_detay": False, "hava_tahmin": False, "oyun_detay": False,  # sayfa içi durumlar (kaydedilmez)
           "haber_i": 0, "haber_t": 0.0, "haber_son": 0.0, "ses_bitis": 0.0, "bildirim": None,
           "kulaklik": None, "sayfa": 0, "lcd": None, "cizim": None, "pencere": False,
           "ses_i": 0, "ozet": None, "son_uygulamalar": []}  # lcd: son kare; cizim: pencereden çizilen kare
pencere_istek = queue.SimpleQueue()  # pencereden gelen ("tus", 0-3), ("sayfa", sıra) ya da ("anim", None)
ses_istek = queue.SimpleQueue()  # ("seviye", ad, 0-100), ("sessiz", ad, None), ("cihaz", kimlik, None); ad None: genel ses
tepsi = None
bildirimler = deque(maxlen=5)  # gösterilmeyi bekleyen (uygulama, başlık, metin)
komutlar = queue.SimpleQueue()
yenile = threading.Event()
cikis = threading.Event()  # tepsi menüsünden çıkış / yeniden başlatma
yeniden_baslat = threading.Event()


def ayar_yukle():
    try:
        with open(AYAR_DOSYASI, encoding="utf-8") as f:
            ayarlar.update(json.load(f))
    except (OSError, ValueError):
        pass
    for anahtar, varsayilan in VARSAYILAN_AYARLAR.items():  # elle bozulmuş dosyaya karşı
        if type(ayarlar.get(anahtar)) is not type(varsayilan):
            ayarlar[anahtar] = varsayilan
    ayarlar["rgb_mod"] %= len(RGB_MODLAR)
    if len(ayarlar["ozel_renk"]) != 3 or not all(type(v) in (int, float) and 0 <= v <= 100 for v in ayarlar["ozel_renk"]):
        ayarlar["ozel_renk"] = VARSAYILAN_AYARLAR["ozel_renk"]
    ayarlar["isik_kurallari"] = [k for k in ayarlar["isik_kurallari"] if type(k) is list and len(k) == 2 and type(k[0]) is str
                                 and type(k[1]) is list and len(k[1]) == 3 and all(type(v) in (int, float) for v in k[1])]
    if all(sayfa[1] in ayarlar["gizli_sayfalar"] for sayfa in SAYFALAR):  # en az bir sayfa açık kalmalı
        ayarlar["gizli_sayfalar"] = []


def ayar_kaydet():
    try:
        with open(AYAR_DOSYASI, "w", encoding="utf-8") as f:
            json.dump(ayarlar, f)
    except OSError as e:
        print("ayar kaydedilemedi:", e)


# ---------- arka plan veri toplayıcıları ----------

class CpuFrekans:
    """Anlık CPU frekansı: Windows performans sayacı (% taban frekans) x taban frekans.
    psutil.cpu_freq() Windows'ta hep taban frekansı döndürüyor."""

    class _Deger(ctypes.Structure):
        _fields_ = [("durum", ctypes.c_ulong), ("deger", ctypes.c_double)]

    def __init__(self):
        self.pdh = ctypes.windll.pdh
        self.sorgu, self.sayac = ctypes.c_void_p(), ctypes.c_void_p()
        self.taban = psutil.cpu_freq().max
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.sorgu)) or self.pdh.PdhAddEnglishCounterW(
                self.sorgu, "\\Processor Information(_Total)\\% Processor Performance", None, ctypes.byref(self.sayac)):
            raise OSError("CPU frekans sayacı açılamadı")
        self.pdh.PdhCollectQueryData(self.sorgu)

    def oku(self):
        self.pdh.PdhCollectQueryData(self.sorgu)
        d = self._Deger()
        if self.pdh.PdhGetFormattedCounterValue(self.sayac, 0x200, None, ctypes.byref(d)):  # 0x200 = PDH_FMT_DOUBLE
            return None
        return d.deger / 100 * self.taban


def gpu_oku():
    """NVIDIA: (sıcaklık °C, yük %, VRAM kullanılan MB, VRAM toplam MB, güç W ya da None); yoksa None."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                           creationflags=subprocess.CREATE_NO_WINDOW)  # pythonw altında konsol penceresi açılmasın
        *temel, guc = r.stdout.splitlines()[0].split(",")
        return (*(float(v) for v in temel), float(guc) if "N/A" not in guc else None)
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


_surecler = {}


def en_yogun_islemler(adet=3):
    """CPU'yu en çok kullanan işlemler: [(ad, yüzde)]; yüzde tüm çekirdeklere göre."""
    goruldu, liste = set(), []
    for p in psutil.process_iter(["name"]):
        if p.pid == 0:  # System Idle Process
            continue
        goruldu.add(p.pid)
        p = _surecler.setdefault(p.pid, p)  # cpu_percent önceki çağrıya göre ölçer: aynı nesne tutulmalı
        try:
            liste.append((p.cpu_percent() / psutil.cpu_count(), p.info["name"] or "?"))
        except psutil.Error:
            pass
    for pid in set(_surecler) - goruldu:
        del _surecler[pid]
    return [(ad.removesuffix(".exe"), y) for y, ad in sorted(liste, key=lambda s: s[0], reverse=True)[:adet]]


def olcum_dongusu():
    try:
        frekans = CpuFrekans()
    except Exception as e:
        print("frekans:", e)
        frekans = None
    tur = 0
    while True:
        time.sleep(1)
        veri["cpu"] = psutil.cpu_percent()
        c = psutil.cpu_percent(percpu=True)
        veri["cekirdek"] = [sum(c[i:i + 2]) / len(c[i:i + 2]) for i in range(0, len(c), 2)]  # SMT ikizleri yan yana
        veri["ram"] = psutil.virtual_memory().percent
        veri["disk"] = psutil.disk_usage("C:\\").percent
        if frekans:
            veri["mhz"] = frekans.oku()
        if tur % 2 == 0:
            veri["gpu"] = gpu_oku()
        ab = afterburner_oku()
        veri["cpu_isi"] = ab.get("CPU temperature")
        veri["ag_hiz"] = ag_hizi()
        if gorunum["sistem_detay"]:
            veri["islemler"] = en_yogun_islemler()
        try:
            oyun = tam_ekran_oyun()
            anahtar = oyun_anahtari(*oyun[:2]) if oyun else None
            veri["kare"] = rtss_oku(oyun[2]) if oyun else None
            veri["oyun_basi"] = oyun[3] if oyun else None
            veri["oyun_ikon"] = (gomulu_ikon(anahtar) if anahtar else oyun_ikonu(oyun[1]) if oyun[1] else None
                                 ) if oyun else None
            veri["oyun"] = OYUN_ADLARI.get(anahtar, oyun[0]) if oyun else None
            on_uygulama()
            oyun_takip(oyun and oyun[2], veri["oyun"], time.monotonic())
        except Exception as e:
            print("oyun:", e)
        tur += 1


class _Dikdortgen(ctypes.Structure):
    _fields_ = [("sol", ctypes.c_long), ("ust", ctypes.c_long), ("sag", ctypes.c_long), ("alt", ctypes.c_long)]


class _MonitorBilgi(ctypes.Structure):
    _fields_ = [("boyut", ctypes.c_ulong), ("ekran", _Dikdortgen), ("calisma", _Dikdortgen), ("bayrak", ctypes.c_ulong)]


_u32 = ctypes.windll.user32
_u32.GetForegroundWindow.restype = ctypes.c_void_p  # 64 bit pencere tutamaçları int'e sığmaz
_u32.MonitorFromWindow.restype = ctypes.c_void_p
_u32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
_u32.GetWindowRect.argtypes = _u32.GetMonitorInfoW.argtypes = _u32.GetWindowThreadProcessId.argtypes = \
    [ctypes.c_void_p, ctypes.c_void_p]


def tam_ekran_oyun():
    """Öndeki pencere bulunduğu ekranı tamamen kaplıyorsa ve OYUN_DEGIL'de değilse
    (ad, exe yolu ya da None, pid, açılış zamanı), yoksa None. Hile korumalı oyunlar exe yolunu okumaya izin vermeyebilir."""
    h = _u32.GetForegroundWindow()
    p, m = _Dikdortgen(), _MonitorBilgi()
    m.boyut = ctypes.sizeof(m)
    if not h or not _u32.GetWindowRect(h, ctypes.byref(p)) or not _u32.GetMonitorInfoW(
            _u32.MonitorFromWindow(h, 2), ctypes.byref(m)):  # 2 = MONITOR_DEFAULTTONEAREST
        return None
    e = m.ekran
    if not (p.sol <= e.sol and p.ust <= e.ust and p.sag >= e.sag and p.alt >= e.alt):
        return None
    pid = ctypes.c_ulong()
    _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    try:
        islem = psutil.Process(pid.value)
        ad, acilis = islem.name(), islem.create_time()
    except psutil.Error:
        return None
    if ad.lower() in OYUN_DEGIL or pid.value == os.getpid():
        return None
    try:
        exe = islem.exe()
    except psutil.Error:
        exe = None
    return os.path.splitext(ad)[0], exe, pid.value, acilis


_oyun_ikonlari = {}  # exe yolu -> 32x32 tek renkli ikon ya da None (çıkarılamadı); her oyun için bir kez


# 256 px ikon (SHDefExtractIcon); olmazsa 32 px ExtractAssociatedIcon. Yol ortam değişkeniyle: tırnak sorunu olmasın
_IKON_BETIGI = (
    "Add-Type -AssemblyName System.Drawing; Add-Type -TypeDefinition 'using System;using System.Runtime.InteropServices;"
    "public static class G510Ikon{[DllImport(\"shell32.dll\",CharSet=CharSet.Unicode)]public static extern int "
    "SHDefExtractIcon(string p,int i,uint f,out IntPtr b,out IntPtr k,uint s);}'; $b=[IntPtr]::Zero; $k=[IntPtr]::Zero; "
    "if ([G510Ikon]::SHDefExtractIcon($env:G510_EXE,0,0,[ref]$b,[ref]$k,1048832) -eq 0 -and $b -ne [IntPtr]::Zero) "
    "{ [System.Drawing.Icon]::FromHandle($b).ToBitmap().Save($env:G510_PNG) } "
    "else { [System.Drawing.Icon]::ExtractAssociatedIcon($env:G510_EXE).ToBitmap().Save($env:G510_PNG) }")


def atkinson(gri):
    """Atkinson titreştirmesi: hatanın 6/8'ini dağıtır; küçük ikonlarda Floyd-Steinberg'den az gürültülü."""
    w, h = gri.size
    p = list(gri.getdata())
    for y in range(h):
        for x in range(w):
            i = y * w + x
            eski, p[i] = p[i], 255 if p[i] >= 128 else 0
            hata = (eski - p[i]) >> 3
            for dx, dy in ((1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (0, 2)):
                if hata and 0 <= x + dx < w and y + dy < h:
                    p[(y + dy) * w + x + dx] += hata
    sonuc = Image.new("L", (w, h))
    sonuc.putdata([min(255, max(0, v)) for v in p])
    return sonuc


# gömülü ikonu olan oyunların ekranda görünecek adı (exe adı yerine: PUBG'nin exe'si TslGame)
OYUN_ADLARI = {"pubg": "PUBG: Battlegrounds", "oni": "Onimusha", "counterstrike": "Counter-Strike 2",
               "dota2": "Dota 2", "leagueoflegends": "League of Legends", "valorant": "VALORANT", "roblox": "Roblox"}


def oyun_anahtari(ad, exe):
    """Exe adı ya da yolundan gömülü ikon anahtarı (oyun_ikonlari.ESLESMELER); yoksa None."""
    import oyun_ikonlari
    metin = f"{ad}.exe {exe or ''}".lower()
    return next((i for a, i in oyun_ikonlari.ESLESMELER if a in metin), None)


def gomulu_ikon(anahtar):
    """Gömülü net logo (oyun_ikonlari.py), 32x32."""
    import oyun_ikonlari
    if anahtar not in _oyun_ikonlari:
        with Image.open(io.BytesIO(base64.b64decode(oyun_ikonlari.IKONLAR[anahtar]))) as r:
            _oyun_ikonlari[anahtar] = r.convert("L")
    return _oyun_ikonlari[anahtar]


def on_uygulama():
    """Öndeki uygulamanın exe adı -> veri["on"]; pencerede kural eklemek için son kullanılanları da tutar."""
    pid = ctypes.c_ulong()
    _u32.GetWindowThreadProcessId(_u32.GetForegroundWindow(), ctypes.byref(pid))
    try:
        ad = psutil.Process(pid.value).name().lower()
    except psutil.Error:
        ad = None
    veri["on"] = ad
    if ad and pid.value != os.getpid() and ad not in ("explorer.exe", "lockapp.exe", "searchhost.exe", "g510 panel.exe"):
        gorunum["son_uygulamalar"] = [ad] + [a for a in gorunum["son_uygulamalar"] if a != ad][:9]


def kural_rengi():
    return next((tuple(renk) for exe, renk in ayarlar["isik_kurallari"] if exe == veri["on"]), None)


oturum = None  # izlenen oyun
OYUN_EN_AZ_SN = 300  # daha kısa oturum özetlenmez


def oyun_takip(pid, ad, simdi):
    """Tam ekran oyunu kapanana kadar izler, kapanınca özetini kaydedip LCD'de gösterir."""
    # shortcut: panel oyun sürerken kapanırsa o oturum kaydedilmez, gerekirse oturumu diske yaz
    global oturum
    if oturum and oturum["pid"] != pid and not psutil.pid_exists(oturum["pid"]):
        o, oturum = oturum, None
        if simdi - o["bas"] >= OYUN_EN_AZ_SN:
            kayit = {"ad": o["ad"], "tarih": f"{dt.datetime.now():%Y-%m-%d %H:%M}", "sure": round(simdi - o["bas"]),
                     "fps": round(sum(o["fps"]) / len(o["fps"])) if o["fps"] else None,
                     "dusuk": round(sum(o["dusuk"]) / len(o["dusuk"])) if o["dusuk"] else None,
                     "gpu": o["gpu"], "cpu": o["cpu"]}
            oyun_kaydet(kayit)
            gorunum["ozet"] = (kayit, simdi + 20)
    if pid and oturum is None:
        oturum = {"pid": pid, "ad": ad, "bas": simdi, "fps": [], "dusuk": [], "gpu": None, "cpu": None}
    if oturum and oturum["pid"] == pid:
        if veri["kare"]:
            oturum["fps"].append(veri["kare"][0])
            oturum["dusuk"].append(veri["kare"][1])
        for anahtar, isi in (("gpu", veri["gpu"] and veri["gpu"][0]), ("cpu", veri["cpu_isi"])):
            if isi is not None:
                oturum[anahtar] = max(oturum[anahtar] or 0, round(isi))


def json_oku(yol, bos):
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return bos


def json_yaz(yol, icerik):
    try:
        with open(yol + ".yeni", "w", encoding="utf-8") as f:  # yarım yazma geçmişi silmesin
            json.dump(icerik, f, ensure_ascii=False)
        os.replace(yol + ".yeni", yol)
    except OSError as e:
        print("kaydedilemedi:", yol, e)


def oyunlari_oku():
    return json_oku(OYUN_DOSYASI, [])


def oyun_kaydet(kayit):
    json_yaz(OYUN_DOSYASI, oyunlari_oku()[-499:] + [kayit])


def sure_metni(sn):
    dk = int(sn) // 60
    return f"{dk // 60} sa {dk % 60} dk" if dk >= 60 else f"{dk} dk"


# ---------- sayaç ----------
SAYACLAR = (("5 dk", 5, 0), ("10 dk", 10, 0), ("15 dk", 15, 0), ("30 dk", 30, 0), ("45 dk", 45, 0),
            ("25 dk çalış, 5 dk mola", 25, 5))  # (ad, dakika, mola dakikası; mola varsa döngü sürer)
sayac = {"sec": 0, "bitis": None, "kalan": SAYACLAR[0][1] * 60.0, "mola": False}


def sayac_sec(i):
    sayac.update(sec=i, bitis=None, kalan=SAYACLAR[i][1] * 60.0, mola=False)


def sayac_kalan(simdi):
    return max(sayac["bitis"] - simdi, 0) if sayac["bitis"] else sayac["kalan"]


def sayac_baslat_durdur(simdi):
    if sayac["bitis"]:
        sayac.update(kalan=sayac_kalan(simdi), bitis=None)
    else:
        sayac["bitis"] = simdi + sayac["kalan"]


def sayac_tik(simdi):
    """Süre dolduysa bildirimi ve ışığı tetikler; mola döngüsünde sıradaki süreyi başlatır."""
    if not sayac["bitis"] or simdi < sayac["bitis"]:
        return
    ad, calis, mola = SAYACLAR[sayac["sec"]]
    if mola:
        sayac["mola"] = not sayac["mola"]
        sayac["bitis"] = simdi + (mola if sayac["mola"] else calis) * 60
        mesaj = f"Mola zamanı, {mola} dakika" if sayac["mola"] else f"Çalışma zamanı, {calis} dakika"
    else:
        sayac_sec(sayac["sec"])
        mesaj = f"Süre doldu ({ad})"
    bildirimler.appendleft(("Sayaç", mesaj, ""))
    rgb["alarm"] = simdi + 8


def oyun_ikonu(exe):
    """Exe'nin ikonu, tek renkli ekrana titreştirilmiş 32x32 (256 px'ten küçültülür, Atkinson)."""
    if exe in _oyun_ikonlari:
        return _oyun_ikonlari[exe]
    resim = None
    try:
        hedef = os.path.join(tempfile.gettempdir(), "g510_oyun_ikonu.png")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _IKON_BETIGI],
                       env={**os.environ, "G510_EXE": exe, "G510_PNG": hedef},
                       capture_output=True, timeout=20, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        with Image.open(hedef) as ham:
            rgba = ham.convert("RGBA")
        zemin = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        zemin.alpha_composite(rgba)
        resim = atkinson(ImageOps.autocontrast(zemin.convert("L"), cutoff=1).resize((32, 32), Image.LANCZOS))
    except Exception as e:
        print("oyun ikonu çıkarılamadı:", exe, e)
    _oyun_ikonlari[exe] = resim
    return resim


_k32 = ctypes.windll.kernel32
_k32.OpenFileMappingW.restype = _k32.MapViewOfFile.restype = ctypes.c_void_p
_k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
_k32.UnmapViewOfFile.argtypes = _k32.CloseHandle.argtypes = [ctypes.c_void_p]
_k32.CreateEventW.restype = ctypes.c_void_p
_k32.SetEvent.argtypes = [ctypes.c_void_p]
_k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]


def afterburner_oku():
    """MSI Afterburner'ın paylaşılan belleğindeki ölçümler {ad: değer}; Afterburner kapalıysa {}.
    Ryzen sıcaklığı sürücü ister: Afterburner yönetici olarak okur, biz yönetici olmadan buradan alırız.
    Düzen: SDK/Include/MAHMSharedMemory.h (başlık: imza 'MAHM', sürüm, başlık boyu, kayıt sayısı, kayıt boyu;
    kayıtta ad 260 bayt ilk alan, değer 1300. bayttaki float)."""
    h = _k32.OpenFileMappingW(0x0004, False, "MAHMSharedMemory")  # FILE_MAP_READ
    if not h:
        return {}
    try:
        adres = _k32.MapViewOfFile(h, 0x0004, 0, 0, 0)
        if not adres:
            return {}
        try:
            imza, _, baslik, sayi, boyut = struct.unpack("<5I", ctypes.string_at(adres, 20))
            if imza != 0x4D41484D or boyut < 1304:  # 'MAHM'; Afterburner kapanırken imza silinir
                return {}
            olcumler = {}
            for i in range(min(sayi, 512)):
                kayit = ctypes.string_at(adres + baslik + i * boyut, 1304)
                deger, = struct.unpack("<f", kayit[1300:1304])
                if deger < 1e30:  # geçersiz değer FLT_MAX olarak yazılıyor
                    olcumler[kayit[:260].split(b"\0")[0].decode("latin-1")] = deger
            return olcumler
        finally:
            _k32.UnmapViewOfFile(adres)
    finally:
        _k32.CloseHandle(h)


def kare_ozeti(sureler):
    """Kare süreleri (µs) -> (%1 düşük FPS, son kare süresi ms). %1 düşük: en yavaş %1'lik karelerin ortalaması."""
    en_yavas = sorted(sureler, reverse=True)[:max(len(sureler) // 100, 1)]
    return 1e6 * len(en_yavas) / sum(en_yavas), sureler[-1] / 1000


def rtss_oku(pid):
    """RTSS'in pid için ölçtüğü (FPS, %1 düşük FPS, kare süresi ms); izlemiyorsa ya da 2 sn'dir kare yoksa None.
    Afterburner'ın 'Framerate' kaydı her kurulumda paylaşılmıyor, o yüzden doğrudan RTSS'ten okunur.
    Düzen: RTSS SDK/Include/RTSSSharedMemory.h (v2.5+: 924. baytta son 1024 karenin süresi, ardından yazma konumu)."""
    h = _k32.OpenFileMappingW(0x0004, False, "RTSSSharedMemoryV2")
    if not h:
        return None
    try:
        adres = _k32.MapViewOfFile(h, 0x0004, 0, 0, 0)
        if not adres:
            return None
        try:
            imza, surum, boyut, bas, sayi = struct.unpack("<5I", ctypes.string_at(adres, 20))
            if imza != 0x52545353 or surum < 0x20005 or boyut < 5024:  # 'RTSS'
                return None
            for i in range(min(sayi, 256)):
                yer = adres + bas + i * boyut
                if struct.unpack("<I", ctypes.string_at(yer, 4))[0] != pid:
                    continue
                kayit = ctypes.string_at(yer, 5024)
                t0, t1, kare = struct.unpack_from("<3I", kayit, 268)
                if t1 <= t0 or not kare or (_k32.GetTickCount() - t1) & 0xFFFFFFFF > 2000:
                    return None
                *tampon, konum = struct.unpack_from("<1025I", kayit, 924)
                konum %= 1024
                sureler = [v for v in tampon[konum:] + tampon[:konum] if v]  # eskiden yeniye
                if not sureler:
                    return None
                return (kare * 1000 / (t1 - t0), *kare_ozeti(sureler))
            return None
        finally:
            _k32.UnmapViewOfFile(adres)
    finally:
        _k32.CloseHandle(h)


def ag_adaptorleri():
    """Açık ağ adaptörleri [(ad, VPN mi)]. psutil açıklamayı vermiyor; OpenVPN adaptörü adından tanınmayabilir."""
    boy = ctypes.c_ulong(65536)
    tampon = ctypes.create_string_buffer(boy.value)
    # 0 = AF_UNSPEC, 0xF = yalnız ad/açıklama (adres listeleri atlanır)
    if ctypes.windll.iphlpapi.GetAdaptersAddresses(0, 0xF, None, tampon, ctypes.byref(boy)):
        return []
    liste, adres = [], ctypes.addressof(tampon)
    while adres:  # IP_ADAPTER_ADDRESSES_LH (x64) alan konumları
        aciklama, ad = (ctypes.wstring_at(ctypes.c_void_p.from_address(adres + k).value) for k in (64, 72))
        tur, durum = (ctypes.c_ulong.from_address(adres + k).value for k in (100, 104))
        if durum == 1 and tur != 24:  # açık ve loopback değil
            liste.append((ad, vpn_mi(f"{ad} {aciklama}", tur)))
        adres = ctypes.c_void_p.from_address(adres + 8).value
    return liste


def vpn_mi(metin, tur=6):
    metin = metin.lower()
    return tur == 23 or any(a in metin for a in ("vpn", "tap-", "wintun", "wireguard", "tailscale", "zerotier"))  # 23 = PPP


_ag_onceki = {}


def ag_hizi():
    """(indirme, yükleme) bayt/sn. VPN trafiği fiziksel adaptörden de geçtiği için VPN adaptörleri sayılmaz."""
    adaptorler, simdi = ag_adaptorleri(), time.monotonic()
    veri["vpn"] = any(vpn for _, vpn in adaptorler)
    sayac = psutil.net_io_counters(pernic=True)
    yeni = {ad: (simdi, sayac[ad].bytes_recv, sayac[ad].bytes_sent) for ad, vpn in adaptorler if not vpn and ad in sayac}
    inen = giden = 0
    for ad, (t, a, g) in yeni.items():
        if ad in _ag_onceki and t > _ag_onceki[ad][0]:
            t0, a0, g0 = _ag_onceki[ad]
            inen += max(a - a0, 0) / (t - t0)  # sayaç adaptör yeniden açılınca sıfırlanır
            giden += max(g - g0, 0) / (t - t0)
    _ag_onceki.clear()
    _ag_onceki.update(yeni)
    return inen, giden


def gecikme_dongusu():
    """Sunucuya TCP bağlanma süresi (ms). ICMP ping bazı ağlarda engelli olduğu için kullanılmıyor."""
    while True:
        sureler = []
        for sunucu in ("1.1.1.1", "1.1.1.1", "1.1.1.1", "8.8.8.8"):
            if sunucu == "8.8.8.8" and sureler:  # yedek: tek sunucunun yanıt vermemesi kopma sayılmasın
                break
            try:
                bas = time.perf_counter()
                with socket.create_connection((sunucu, 443), 2) as s:
                    sureler.append((time.perf_counter() - bas) * 1000)
                    veri["ag_ip"] = s.getsockname()[0]
            except OSError:
                pass
        veri["gecikme"] = min(sureler) if sureler else None
        time.sleep(5)


def hiz_metni(bayt):
    if bayt >= 1e6:
        return f"{bayt / 1e6:.1f} MB/s".replace(".", ",")
    return f"{bayt / 1e3:.0f} KB/s"


def bildirim_rengi(uygulama):
    return next((r for ad, r in BILDIRIM_RENKLERI.items() if ad in uygulama.lower()), (100, 100, 100))


async def _bildirim_async():
    from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winrt.windows.ui.notifications.management import UserNotificationListener
    dinleyici = UserNotificationListener.current
    if await dinleyici.request_access_async() != 1:  # 1 = ALLOWED
        print("bildirim erişimi yok: Ayarlar > Gizlilik ve güvenlik > Bildirimler'den izin ver")
        return
    goruldu = None  # ilk turda var olanlar gösterilmez
    while True:
        try:
            liste = await dinleyici.get_notifications_async(NotificationKinds.TOAST)
            if goruldu is not None and ayarlar["bildirim"]:
                for n in liste:
                    if n.id in goruldu:
                        continue
                    uygulama = temizle(n.app_info.display_info.display_name) if n.app_info else "Bildirim"
                    baglama = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                    metinler = [temizle(m.text) for m in baglama.get_text_elements()] if baglama else []
                    bildirimler.append((uygulama, metinler[0] if metinler else "", " ".join(metinler[1:])))
            goruldu = {n.id for n in liste}
        except Exception as e:
            print("bildirim:", e)
        await asyncio.sleep(1)


def bildirim_dongusu():
    asyncio.run(_bildirim_async())


def ses_dongusu():
    """Hoparlör seviyesi/sessiz ve mikrofonun sessizde olup olmadığı; seviye değişince ses göstergesi açılır."""
    # MTA: COM nesnelerini Python'un çöp toplayıcısı başka iş parçacığında (ör. LCD çizerken) bırakabiliyor;
    # varsayılan STA'da bu erişim hatasıyla bütün applet'i çökertiyordu. comtypes bu bayrağı içe aktarılırken okur.
    sys.coinit_flags = 0  # COINIT_MULTITHREADED
    from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
    from pycaw.pycaw import AudioUtilities
    oturumlar = {}  # uygulama adı -> [SimpleAudioVolume]

    def cihazlari_oku():
        varsayilan = AudioUtilities.GetSpeakers().id
        veri["cihazlar"] = [(c.id, c.FriendlyName, c.id == varsayilan)
                            for c in AudioUtilities.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)]

    def sesleri_oku():
        oturumlar.clear()
        for s in AudioUtilities.GetAllSessions():
            if s.State != 2:  # 2 = bitmiş
                oturumlar.setdefault(ses_adi(s.Process and s.Process.name()), []).append(s.SimpleAudioVolume)
        veri["sesler"] = [(ad, round(max(v.GetMasterVolume() for v in liste) * 100), all(v.GetMute() for v in liste))
                          for ad, liste in sorted(oturumlar.items(), key=lambda o: o[0].lower())]

    def istegi_isle(tur, hedef, deger):
        if tur == "cihaz":
            AudioUtilities.SetDefaultDevice(hedef, [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])
        elif hedef is None:
            if tur == "seviye":
                hoparlor.SetMasterVolumeLevelScalar(deger / 100, None)
            else:
                hoparlor.SetMute(not hoparlor.GetMute(), None)
        else:
            sessiz = not all(v.GetMute() for v in oturumlar.get(hedef, []))
            for v in oturumlar.get(hedef, []):
                v.SetMasterVolume(deger / 100, None) if tur == "seviye" else v.SetMute(sessiz, None)

    hoparlor = mikrofon = onceki = None
    tur = 0
    while True:
        try:
            istek = False
            while hoparlor and not ses_istek.empty():
                istek = ses_istek.get()
                istegi_isle(*istek)
                if istek[0] == "cihaz":
                    tur = 0
            if istek or tur % 7 == 0 and (gorunum["pencere"] or SAYFALAR[gorunum["sayfa"]][0] is sayfa_ses):
                sesleri_oku()
            if tur % 60 == 0:  # ~10 sn'de bir: varsayılan aygıt değişmiş olabilir
                cihazlari_oku()
                hoparlor = AudioUtilities.GetSpeakers().EndpointVolume
                m = AudioUtilities.CreateDevice(AudioUtilities.GetMicrophone())
                mikrofon = m.EndpointVolume if m else None
            ses = (round(hoparlor.GetMasterVolumeLevelScalar() * 100), bool(hoparlor.GetMute()))
            if onceki is not None and ses != onceki:
                gorunum["ses_bitis"] = time.monotonic() + 2
            onceki = veri["ses"] = ses
            veri["mik_sessiz"] = bool(mikrofon and mikrofon.GetMute())
            tur += 1
        except Exception as e:
            print("ses:", e)
            tur = 0
            time.sleep(5)
        time.sleep(0.15)


UYGULAMA_ADLARI = {"msedge": "Edge", "vlc": "VLC", "tslgame": "PUBG", "cs2": "Counter-Strike 2", "obs64": "OBS",
                   "steamwebhelper": "Steam", "msedgewebview2": "WebView"}


def ses_adi(exe):
    """Ses oturumunun görünen adı; işlemi olmayan oturum Windows'un sistem sesleridir."""
    if not exe:
        return "Sistem sesleri"
    ad = os.path.splitext(exe)[0]
    return UYGULAMA_ADLARI.get(ad.lower(), ad[:1].upper() + ad[1:])


def ses_satirlari():
    """[(görünen ad, istek adı, %, sessiz mi)]; ilk satır genel ses."""
    seviye, sessiz = veri["ses"] or (0, False)
    return [("Genel ses", None, seviye, sessiz)] + [(ad, ad, y, s) for ad, y, s in veri["sesler"]]


# ---------- G533 kulaklık pili (HID++ ile doğrudan alıcıdan; LGS ya da G HUB gerekmez) ----------
HID_ARAYUZ = "{4d1e55b2-f16f-11cf-88cb-001111000030}"
PIL_EGRISI = ((3500, 0), (3579, 2), (3646, 5), (3671, 10), (3717, 20), (3751, 30), (3778, 40), (3811, 50),
              (3859, 60), (3922, 70), (3989, 80), (4067, 90), (4186, 100))  # mV -> %, lityum pil için yaklaşık

PIL_UYARI = (20, 10)  # % bu değerlere inince birer kez uyarılır
KULAKLIK_SN = 3  # kulaklık göstergesinin ekranda kalma süresi


class _Overlapped(ctypes.Structure):
    _fields_ = [("ic", ctypes.c_size_t * 2), ("konum", ctypes.c_uint64), ("olay", ctypes.c_void_p)]


def pil_coz(y):
    """ADC yanıtı -> (ham yüzde, şarjda mı, doldu mu); ölçüm geçersizse (kulaklık kapalı) None.
    Durum baytı (Linux hid-logitech-hidpp ile aynı): 1 pilde, 3 şarjda, 7 doldu."""
    if not y or not y[6] & 1:
        return None
    mv, durum = y[4] << 8 | y[5], (bool(y[6] & 2), y[6] & 7 == 7)
    for (v0, p0), (v1, p1) in zip(PIL_EGRISI, PIL_EGRISI[1:]):
        if mv <= v1:
            return max(0, round(p0 + (p1 - p0) * (mv - v0) / (v1 - v0))), *durum
    return 100, *durum


def g533_yolu():
    """Takılı G533 alıcısının uzun HID++ arayüzü (MI_03, Col03)."""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Control\DeviceClasses\{HID_ARAYUZ}") as k:
        for i in range(winreg.QueryInfoKey(k)[0]):
            ad = winreg.EnumKey(k, i)
            if "vid_046d&pid_0a66&mi_03&col03" in ad.lower():
                yield "\\\\?\\" + ad[4:]  # "##?#HID#..." -> "\\\\?\\HID#..."


def g533_pili():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = k32.CreateEventW.restype = ctypes.c_void_p
    for yol in g533_yolu():
        h = k32.CreateFileW(yol, 0xC0000000, 3, None, 3, 0x40000000, None)  # okuma+yazma, paylaşımlı, OVERLAPPED
        if h != ctypes.c_void_p(-1).value:
            break
    else:
        return None  # alıcı takılı değil
    h = ctypes.c_void_p(h)
    olay = ctypes.c_void_p(k32.CreateEventW(None, True, False, None))

    def aktar(islev, tampon):  # 1 sn'de bitmezse iptal: kulaklık kapalıyken yanıt gelmeyebilir
        o, n = _Overlapped(olay=olay.value), ctypes.c_ulong()
        if not islev(h, tampon, 20, None, ctypes.byref(o)) and ctypes.get_last_error() != 997:  # ERROR_IO_PENDING
            return False
        if k32.WaitForSingleObject(olay, 1000):
            k32.CancelIoEx(h, ctypes.byref(o))
        return bool(k32.GetOverlappedResult(h, ctypes.byref(o), ctypes.byref(n), True)) and n.value > 0

    def sor(ozellik, islev, *veri_):
        if not aktar(k32.WriteFile, bytes([0x11, 0xFF, ozellik, islev, *veri_]).ljust(20, b"\0")):
            return None
        for _ in range(10):  # araya kulaklığın başka bildirimleri girebilir
            y = ctypes.create_string_buffer(20)
            if not aktar(k32.ReadFile, y):
                return None
            if y.raw[2:4] == bytes([ozellik, islev]):
                return y.raw
            if y.raw[2:5] == bytes([0xFF, ozellik, islev]):  # HID++ hatası
                return None

    try:
        y = sor(0, 0x0A, 0x1F, 0x20)  # 0x1F20 (ADC ölçümü) özelliğinin sırası; 0xA = bizim yanıt etiketimiz
        return pil_coz(sor(y[4], 0x0A)) if y and y[4] else None
    finally:
        k32.CloseHandle(olay)
        k32.CloseHandle(h)


def kulaklik_olayi(durum, pil):
    """Yeni pil okumasını duruma işler; gösterilecek mesajı ya da None döndürür. İlk okumada sessizdir."""
    if not pil:
        durum["kayip"] += 1
        if durum["kayip"] < 2:  # tek yanıtsız okuma kopma sayılmaz
            return None
        onceki, durum["pil"], durum["bagli"] = durum["bagli"], None, False
        return "Bağlantı koptu" if onceki else None
    onceki, sarjdaydi = durum["bagli"], bool(durum["pil"] and durum["pil"][1])
    durum.update(kayip=0, pil=pil, bagli=True)
    yuzde, sarjda = pil
    if sarjda or yuzde > PIL_UYARI[0] + 5:  # sınırda oynayan değer uyarıyı tekrarlamasın
        durum["uyari"] = 101
    esik = min((e for e in PIL_UYARI if yuzde <= e), default=101)
    if not sarjda and esik < durum["uyari"]:
        durum["uyari"] = esik
        return "Pil azaldı"
    if onceki is False:
        return "Kulaklık bağlandı"
    return "Şarj oluyor" if onceki and sarjda and not sarjdaydi else None


# ornekler: [an, %, şarjda mı]; devir: süren kullanım, devirler: şarja takılınca biten kullanımlar
# {"bas": an, "ilk": %, "son": %, "acik": kulaklığın şarjsız açık kaldığı sn, "sarjdan": şarjdan çıkınca mı başladı}
# dolu: pil doluyken okunan ham yüzde; eğrinin %100'ü her pilde tutmuyor (kulaklık 4,19 V yerine 3,99 V'ta doluyor)
pil_gecmisi = {"ornekler": [], "devir": None, "devirler": [], "dolu": None}
PIL_ORNEK_SN = 300
PIL_ORNEK_GUN = 8


def pil_gecmisi_yukle():
    j = json_oku(PIL_DOSYASI, {})
    if type(j) is dict and all(type(j.get(k)) is list for k in ("ornekler", "devirler")):
        pil_gecmisi.update({k: j.get(k) for k in pil_gecmisi})


def pil_olcekle(ham):
    """Ham okuma -> gösterilen (yüzde, şarjda mı): pilin kendi dolu değeri %100 sayılır. Şarjda gerilim yüksek
    çıktığından kulaklık "doldu" demeden 100 yazılmaz."""
    if not ham:
        return None
    yuzde, sarjda, dolu = ham
    return 100 if dolu else min(round(yuzde * 100 / (pil_gecmisi["dolu"] or 100)), 99 if sarjda else 100), sarjda


def pil_dolu_ogren(ham):
    """Dolu pilin ham yüzdesini kaydeder; ilk öğrenişte eski kayıtları da yeni ölçeğe çevirir."""
    g, yeni = pil_gecmisi, max(ham, 60)
    if g["dolu"] is None:
        for kayit, alanlar in [(o, (1,)) for o in g["ornekler"]] + [(d, ("ilk", "son")) for d in (*g["devirler"], g["devir"]) if d]:
            for a in alanlar:
                kayit[a] = min(round(kayit[a] * 100 / yeni), 100)
    g["dolu"] = yeni


def pil_takip(pil, simdi, onceki):
    """Yeni okumayı geçmişe işler. onceki: (an, pil) son okuma ya da None; dosyaya yazılması gerekiyorsa True döner."""
    g = pil_gecmisi
    if not pil:
        return False
    yuzde, sarjda = pil
    devir = g["devir"]
    # panel ya da kulaklık kapalıyken şarj edilmişse yalnız yüzdenin yükseldiği görülür
    doldu = devir and not sarjda and yuzde >= devir["son"] + 10
    degisti = False
    if devir and (sarjda or doldu):
        if devir["ilk"] - devir["son"] >= 5 and devir["acik"] >= 600:  # kısa çıkar-tak kullanım sayılmaz
            g["devirler"] = g["devirler"][-499:] + [devir]
        g["devir"], degisti = None, True
    if not sarjda:
        if g["devir"] is None:
            g["devir"] = {"bas": simdi, "ilk": yuzde, "son": yuzde, "acik": 0,
                          "sarjdan": bool(doldu or onceki and onceki[1] and onceki[1][1])}
            degisti = True
        elif onceki and onceki[1] and not onceki[1][1] and 0 < simdi - onceki[0] < 60:  # kapalı ve uyku süresi sayılmaz
            g["devir"]["acik"] += simdi - onceki[0]
        g["devir"]["son"] = min(g["devir"]["son"], yuzde)  # gerilim oynayınca yüzde bir ileri bir geri gidiyor
    son = g["ornekler"][-1] if g["ornekler"] else None
    if son is None or bool(son[2]) != sarjda or not 0 <= simdi - son[0] < PIL_ORNEK_SN:
        g["ornekler"] = [o for o in g["ornekler"] if o[0] > simdi - PIL_ORNEK_GUN * 86400] + [[round(simdi), yuzde, int(sarjda)]]
        degisti = True
    return degisti


def tahmin_metni(sn):
    """Tahmini süre: ölçümün kaldırmayacağı kesinlik verilmez (3 saatten fazlası tam saat, azı 10 dk'ya yuvarlı)."""
    return f"{round(sn / 3600)} sa" if sn >= 10800 else sure_metni(max(round(sn / 600), 1) * 600)


def pil_tam_sure(devir):
    """Bu kullanımdaki hızla %100 pilin kaç sn gideceği; ölçüm için düşüş azsa None."""
    dusus = devir["ilk"] - devir["son"]
    return devir["acik"] * 100 / dusus if dusus >= 15 and devir["acik"] >= 1800 else None


def pil_kalan():
    """Tahmini kalan süre (sn): bu kullanımın, yeterli değilse son üç kullanımın hızıyla. Veri yoksa ya da şarjdaysa None."""
    if not veri["pil"] or veri["pil"][1]:
        return None
    devir = pil_gecmisi["devir"]
    tam = devir and pil_tam_sure(devir)
    if not tam:
        eski = [t for d in pil_gecmisi["devirler"] if (t := pil_tam_sure(d))][-3:]
        tam = sum(eski) / len(eski) if eski else None
    return tam and tam * veri["pil"][0] / 100


def pil_sagligi():
    """(ilk üç, son üç) ölçülebilir kullanımın tam şarj süresi ortalaması (sn); altıdan az ölçümde None."""
    sureler = [t for d in pil_gecmisi["devirler"] if (t := pil_tam_sure(d))]
    return (sum(sureler[:3]) / 3, sum(sureler[-3:]) / 3) if len(sureler) >= 6 else None


SARJ_BEKLE_SN = 1800  # şarjdayken bu sürede en az %2 yükselmeli
SARJ_UYARILARI = {"yükselmiyor": "Şarj yükselmiyor, kabloyu kontrol et", "kesiliyor": "Şarj kesilip geliyor, kabloyu kontrol et"}


def sarj_izle(durum, pil, simdi):
    """Şarj sorununu döndürür: "yükselmiyor", "kesiliyor" ya da None.
    durum: {"okuma": [(an, %)] kesintisiz şarj okumaları, "cikis": fişin çıktığı an, "kesinti": [anlar], "sorun": son sonuç}"""
    if not pil or not pil[1]:
        if durum["okuma"]:
            durum.update(okuma=[], cikis=simdi)
        if durum["cikis"] and simdi - durum["cikis"] > 120:  # kullanıcı fişi çekti
            durum.update(cikis=None, kesinti=[], sorun=None)
        return durum["sorun"]
    if durum["cikis"]:
        durum["kesinti"].append(simdi)
        durum.update(cikis=None, sorun=None)
    durum["kesinti"] = [t for t in durum["kesinti"] if simdi - t < 900]
    durum["okuma"] = [o for o in durum["okuma"] if simdi - o[0] <= SARJ_BEKLE_SN + 300] + [(simdi, pil[0])]
    if len(durum["kesinti"]) >= 3:
        durum["sorun"] = "kesiliyor"
    else:
        eski = [y for t, y in durum["okuma"] if simdi - t >= SARJ_BEKLE_SN]
        yeni = [y for t, y in durum["okuma"] if simdi - t < 300]
        durum["sorun"] = ("yükselmiyor" if eski and pil[0] < 90  # dolmaya yakın yükseliş zaten yavaşlar
                          and sum(yeni) / len(yeni) - sum(eski) / len(eski) < 2 else None)
    return durum["sorun"]


def pil_dongusu():
    sarj = {"okuma": [], "cikis": None, "kesinti": [], "sorun": None}
    pil_gecmisi_yukle()
    onceki, dolu_okuma = None, 0
    durum = {"bagli": None, "kayip": 0, "pil": None, "uyari": 101}
    while True:
        try:
            ham = g533_pili()
        except Exception as e:
            print("pil:", e)
            ham = None
        pil, dolu = pil_olcekle(ham), ham[2] if ham else veri["pil_dolu"]  # tek yanıtsız okuma durumu değiştirmesin
        if ham:
            dolu_okuma = dolu_okuma + 1 if dolu else 0
        if ham and dolu_okuma >= 24:  # 2 dk: şarj kesilince gerilim biraz düşüp oturuyor
            pil_dolu_ogren(ham[0])
        mesaj = kulaklik_olayi(durum, pil)
        if dolu_okuma == 1 and durum["pil"] and not veri["pil_dolu"] and veri["pil"]:  # açılışta doluysa sessiz
            mesaj = "Kulaklık doldu"
        veri["pil"], veri["pil_dolu"] = durum["pil"], bool(durum["pil"] and dolu)
        simdi = time.time()
        if pil_takip(durum["pil"], simdi, onceki):
            json_yaz(PIL_DOSYASI, pil_gecmisi)
        onceki = simdi, durum["pil"]
        sorun = sarj_izle(sarj, durum["pil"], time.monotonic())
        if sorun and sorun != veri["sarj_sorunu"]:
            bildirimler.append(("Kulaklık", SARJ_UYARILARI[sorun], ""))
        veri["sarj_sorunu"] = sorun
        if mesaj == "Pil azaldı" and (kalan := pil_kalan()):
            mesaj = f"Pil: ~{tahmin_metni(kalan)}"
        if mesaj:
            gorunum["kulaklik"] = (mesaj, durum["pil"], time.monotonic() + KULAKLIK_SN)
        time.sleep(5)


# ---------- güncelleme (GitHub sürümleri) ----------

def github_istek(yol, ikili=False):
    istek = urllib.request.Request(f"https://api.github.com/repos/{GITHUB_DEPO}{yol}", headers={
        "User-Agent": "g510-panel", "Accept": "application/octet-stream" if ikili else "application/vnd.github+json"})
    with urllib.request.urlopen(istek, timeout=120) as r:
        return r.read() if ikili else json.load(r)


def surum_sayi(s):
    return tuple(int(x) for x in re.findall(r"\d+", s))


def guncelleme_denetle():
    son = github_istek("/releases/latest")
    varlik = next((a for a in son["assets"] if a["name"].lower() == "g510-panel.exe"), None)
    if varlik and surum_sayi(son["tag_name"]) > surum_sayi(SURUM) and veri["guncelleme"] is None:
        veri["guncelleme"] = (son["tag_name"], varlik["id"])
        bildirimler.append(("G510 Panel", f"Yeni sürüm: {son['tag_name']}", "Tepsi simgesinden Güncelle'yi seç."))


def guncelleme_dongusu():
    while not cikis.is_set():
        try:
            guncelleme_denetle()
        except Exception as e:
            print("güncelleme denetlenemedi:", e)
        cikis.wait(6 * 3600)


_guncelleme_kilidi = threading.Lock()


def exe_baslat(*komut):
    """Exe'yi bağımsız kopya olarak başlatır. Bu değişken olmadan PyInstaller yeni kopyaya bu kopyanın geçici
    klasörünü kullandırır; biz kapanınca klasör silinir ve sonradan yüklenen modüller (kontrol penceresi) bulunamaz."""
    subprocess.Popen(komut, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def guncelle():
    """Yeni exe'yi indirir, kendini değiştirmesi için onu --guncelleme-bitir ile başlatır ve kapanır."""
    if not getattr(sys, "frozen", False):
        print("güncelleme yalnız exe sürümünde yapılır")
        return
    # indirme ~30 MB sürerken ikinci tık aynı dosyaya yazıp "Permission denied" veriyordu
    if not _guncelleme_kilidi.acquire(blocking=False):
        bildirimler.append(("G510 Panel", "Güncelleme zaten indiriliyor", "Bitince kendiliğinden yeniden başlar."))
        return
    try:
        etiket, varlik = veri["guncelleme"]
        bildirimler.append(("G510 Panel", f"{etiket} indiriliyor…", "Bitince kendiliğinden yeniden başlar."))
        icerik = github_istek(f"/releases/assets/{varlik}", ikili=True)
        if len(icerik) < 1_000_000 or icerik[:2] != b"MZ":
            raise ValueError("indirilen dosya exe değil")
        yeni = os.path.join(KLASOR, "G510 Panel.yeni.exe")
        if os.path.exists(yeni):  # önceki yarım denemeden kalmış olabilir
            os.remove(yeni)
        with open(yeni, "wb") as f:
            f.write(icerik)
        exe_baslat(yeni, "--guncelleme-bitir", sys.executable)
        cikis.set()
    finally:
        _guncelleme_kilidi.release()


def guncellemeyi_bitir(eski):
    """Yeni exe'den çalışır: eski exe kapanınca (dosya kilidi kalkınca) üzerine kopyalanır ve onu başlatır."""
    for _ in range(120):
        try:
            shutil.copyfile(sys.executable, eski)
            break
        except OSError:
            time.sleep(0.5)
    else:
        print("güncelleme: eski exe değiştirilemedi")
        return
    exe_baslat(eski, "--gizli")


def rgb_hedef(t):
    """Öndeki uygulamanın kuralına, yoksa seçili moda göre klavye rengi, yüzde (0-100)."""
    if kural := kural_rengi():
        return kural
    _, tur, p = RGB_MODLAR[ayarlar["rgb_mod"]]
    if tur == "sabit":
        return p
    if tur == "ozel":
        return tuple(ayarlar["ozel_renk"])
    if tur == "nefes":  # 4 saniyelik yavaş nefes, hiç tam sönmeden
        parlaklik = 0.1 + 0.9 * (1 - math.cos(t * math.pi / 2)) / 2
        return tuple(v * parlaklik for v in p)
    if tur == "yuk":  # yeşil -> sarı -> kırmızı
        yuk = max(veri["cpu"], veri["gpu"][1] if veri["gpu"] else 0) / 100
        ton = (1 - min(yuk, 1)) / 3
    elif tur == "gpu_isi":  # 35°C mavi -> 85°C kırmızı
        oran = min(max(((veri["gpu"][0] if veri["gpu"] else 35) - 35) / 50, 0), 1)
        ton = (1 - oran) * 2 / 3
    elif tur == "medya" and veri["medya"] and veri["medya"][4]:
        return MARKA_RENKLERI.get(veri["medya"][5], (100, 100, 100))
    elif tur == "kapali":  # yalnız sayaç alarmı bittiğinde kısa süre
        return 0, 0, 0
    else:  # gökkuşağı; medya modunda çalan bir şey yokken yavaş gökkuşağı
        ton = (t / (p if tur == "dongu" else 120)) % 1
    return tuple(v * 100 for v in colorsys.hsv_to_rgb(ton, 1, 1))


def rgb_dongusu():
    """Klavye ışığını 20 Hz'de yumuşak geçişle günceller; yalnız renk değişince SDK'ya yazar."""
    led = ctypes.WinDLL(LED_DLL)
    led.LogiLedInit.restype = led.LogiLedSetLighting.restype = ctypes.c_bool
    rgb["led"] = led
    son = None
    while True:
        try:
            if (RGB_MODLAR[ayarlar["rgb_mod"]][1] == "kapali" and not kural_rengi()
                    and time.monotonic() >= rgb["alarm"]):
                if rgb["aktif"]:  # ışığı LGS profiline geri ver
                    led.LogiLedRestoreLighting()
                    led.LogiLedShutdown()
                    rgb["aktif"], son = False, None
                rgb["renk"] = [0.0, 0.0, 0.0]
            else:
                if not rgb["aktif"]:
                    if not led.LogiLedInit():  # LGS henüz hazır değil
                        time.sleep(5)
                        continue
                    led.LogiLedSetTargetDevice(2)  # LOGI_DEVICETYPE_RGB
                    led.LogiLedSaveCurrentLighting()
                    rgb["aktif"] = True
                simdi = time.monotonic()
                if rgb["flas"] and simdi < rgb["flas"][1]:  # bildirim: uygulamanın renginde yanıp sön
                    rgb["renk"] = list(rgb["flas"][0] if int(simdi * 4) % 2 == 0 else (0, 0, 0))
                else:
                    rgb["renk"] = [a + (b - a) * 0.15 for a, b in zip(rgb["renk"], rgb_hedef(simdi))]
                yeni = tuple(round(v) for v in rgb["renk"])
                if yeni != son:
                    led.LogiLedSetLighting(*yeni)
                    son = yeni
        except Exception as e:
            print("rgb:", e)
            time.sleep(1)
        time.sleep(0.05)


def rgb_kapat():
    if rgb["aktif"]:
        rgb["led"].LogiLedRestoreLighting()
        rgb["led"].LogiLedShutdown()
        rgb["aktif"] = False


def hava_metni(kod):  # WMO hava kodları
    for sinir, ad in ((0, "Açık"), (1, "Az bulutlu"), (2, "Parçalı bulutlu"), (3, "Kapalı"), (48, "Sisli"),
                      (57, "Çisenti"), (67, "Yağmurlu"), (77, "Karlı"), (82, "Sağanak"), (86, "Kar sağanağı"), (99, "Fırtına")):
        if kod <= sinir:
            return ad
    return "?"


def hava_ikonu(kod, gunduz=True):  # WMO kodu -> HAVA_IKONLARI anahtarı
    for sinir, ad in ((0, "gunes" if gunduz else "ay"), (2, "parcali"), (3, "bulut"), (48, "sis"), (67, "yagmur"),
                      (77, "kar"), (82, "yagmur"), (86, "kar"), (99, "firtina")):
        if kod <= sinir:
            return ad
    return "bulut"


def http_oku(url):
    """Geçici hatada (5xx, kopan bağlantı) 2 sn sonra bir kez daha dener."""
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 g510-panel"})
    for deneme in range(2):
        try:
            with urllib.request.urlopen(istek, timeout=10) as r:
                return r.read()
        except OSError as e:
            if deneme or getattr(e, "code", 500) < 500:
                raise
            time.sleep(2)


def http_json(url):
    return json.loads(http_oku(url))


def rss_oku(url, adet=10):
    """[(başlık, bağlantı, yayın zamanı ya da None)]"""
    haberler = []
    for item in ET.fromstring(http_oku(url)).iter("item"):
        baslik = temizle(html.unescape(item.findtext("title") or ""))
        link = (item.findtext("link") or "").strip()
        try:
            zaman = email.utils.parsedate_to_datetime(item.findtext("pubDate"))
        except (TypeError, ValueError):
            zaman = None
        if baslik:
            haberler.append((baslik, link, zaman))
        if len(haberler) == adet:
            break
    return haberler


def sirayla(listeler):
    return [h for grup in zip_longest(*listeler) for h in grup if h is not None]


def haber_dongusu():
    """Kaynaklar kendi kategorisinde, kategoriler de birbiriyle sırayla karışır:
    TÜRKİYE, TEKNOLOJİ (Techolay), TÜRKİYE, TEKNOLOJİ (Webtekno)... Tek kategori ekranı doldurmaz."""
    while True:
        kategoriler = {}
        for kategori, kaynak, url in HABER_KAYNAKLARI:
            try:
                kategoriler.setdefault(kategori, []).append([(kategori, kaynak, *h) for h in rss_oku(url)])
            except Exception as e:
                print("haber alınamadı:", kaynak, e)
        karisik = sirayla([sirayla(l) for l in kategoriler.values()])
        if karisik:
            veri["haberler"] = karisik
        time.sleep(600)


async def _windows_konumu():
    from winrt.windows.devices.geolocation import Geolocator
    k = (await Geolocator().get_geoposition_async()).coordinate.point.position
    return k.latitude, k.longitude


def konum_bul():
    """(enlem, boylam, ad). Ayarlarda şehir yoksa Windows konum servisinden (Wi-Fi/IP), adı OpenStreetMap'ten."""
    if sehir := ayarlar["sehir"].strip():
        g = http_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=tr&name=" + urllib.parse.quote(sehir))
        return g["results"][0]["latitude"], g["results"][0]["longitude"], sehir
    enlem, boylam = asyncio.run(_windows_konumu())
    a = http_json("https://nominatim.openstreetmap.org/reverse?format=json&zoom=10&accept-language=tr"
                  f"&lat={enlem:.3f}&lon={boylam:.3f}").get("address", {})
    return enlem, boylam, a.get("province") or a.get("city") or a.get("town") or a.get("state") or "Konum"


def kur_oku(metin):
    """(USD, EUR, gram altın) satış. Servis bazen JSON'u sonundan kesik gönderiyor;
    o zaman ihtiyaç duyulan alanlar (dosyanın başında) ham metinden okunur."""
    anahtarlar = ("USD", "EUR", "gram-altin")
    try:
        k = json.loads(metin)
        return tuple(k[a]["Satış"] for a in anahtarlar)
    except ValueError:
        return tuple(re.search(rf'"{a}":\{{[^}}]*?"Satış":"([^"]+)"', metin).group(1) for a in anahtarlar)


def kur_yedek():
    """Truncgil yanıt vermezse dolar ve euro; altın bu kaynakta yok, son bilinen değer kalır."""
    k = http_json("https://open.er-api.com/v6/latest/USD")["rates"]
    altin = veri["kur"][2] if veri["kur"] else "-"
    return tuple(f"{v:.2f}".replace(".", ",") for v in (k["TRY"], k["TRY"] / k["EUR"])) + (altin,)


def hava_open_meteo(enlem, boylam):
    """(veri["hava"], veri["tahmin"])"""
    h = http_json(f"https://api.open-meteo.com/v1/forecast?latitude={enlem}&longitude={boylam}"
                  "&current=temperature_2m,weather_code,wind_speed_10m,is_day"
                  "&daily=temperature_2m_max,temperature_2m_min,weather_code&timezone=auto&forecast_days=4")
    c, d = h["current"], h["daily"]
    return ((round(c["temperature_2m"]), hava_metni(c["weather_code"]), round(d["temperature_2m_max"][0]),
             round(d["temperature_2m_min"][0]), round(c["wind_speed_10m"]), hava_ikonu(c["weather_code"], c.get("is_day", 1))),
            [(GUNLER[dt.date.fromisoformat(g).weekday()], round(mx), round(mn), hava_ikonu(k))
             for g, mx, mn, k in zip(d["time"], d["temperature_2m_max"], d["temperature_2m_min"], d["weather_code"])][1:])


def met_kodu(sembol):  # MET Norway sembolü -> WMO kodu
    for metin, kod in (("thunder", 95), ("snowshowers", 85), ("sleetshowers", 85), ("snow", 73), ("sleet", 73),
                       ("rainshowers", 80), ("rain", 63), ("fog", 45), ("partlycloudy", 2), ("cloudy", 3), ("fair", 1)):
        if metin in sembol:
            return kod
    return 0


def met_coz(j):
    """MET Norway yanıtı -> hava_open_meteo ile aynı biçim."""
    # shortcut: bugünün en yüksek/en düşüğü yalnız kalan saatlerden, gün başı da gerekirse geçmişi sakla
    seri = [(dt.datetime.fromisoformat(z["time"].replace("Z", "+00:00")).astimezone(), z["data"])
            for z in j["properties"]["timeseries"]]
    gunler = {}
    for zaman, v in seri:
        gunler.setdefault(zaman.date(), []).append((zaman, v))

    def sembol(v):
        return next((v[a]["summary"]["symbol_code"] for a in ("next_1_hours", "next_6_hours", "next_12_hours") if a in v), "")

    def ozet(gun):
        isi = [v["instant"]["details"]["air_temperature"] for _, v in gun]
        ogle = min(gun, key=lambda g: abs(g[0].hour - 12))[1]
        return round(max(isi)), round(min(isi)), hava_ikonu(met_kodu(sembol(ogle)))

    an, bugun = seri[0][1], ozet(gunler[seri[0][0].date()])
    ayrinti, kod = an["instant"]["details"], met_kodu(sembol(an))
    return ((round(ayrinti["air_temperature"]), hava_metni(kod), bugun[0], bugun[1], round(ayrinti["wind_speed"] * 3.6),
             hava_ikonu(kod, "night" not in sembol(an))),
            [(GUNLER[g.weekday()], *ozet(gunler[g])) for g in sorted(gunler)[1:4]])


def hava_met(enlem, boylam):
    return met_coz(http_json(f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={enlem:.2f}&lon={boylam:.2f}"))


def ilk_calisan(ad, *kaynaklar):
    """Kaynakları sırayla dener; hepsi hata verirse None."""
    for kaynak in kaynaklar:
        try:
            return kaynak()
        except Exception as e:
            print(f"{ad} alınamadı:", e)
    return None


def internet_dongusu():
    """Hava ve kur 15 dk'da bir; alınamayan 1 dk sonra (yalnız o) yeniden denenir. Hava sayfasında 3. tuş hemen yeniler."""
    konum, hava_vakti, kur_vakti = None, 0, 0
    while True:
        simdi = time.monotonic()
        if simdi >= hava_vakti:
            if konum is None or yenile.is_set():
                if yeni := ilk_calisan("konum", konum_bul):
                    konum = yeni
                    veri["konum"] = konum[2]
            sonuc = konum and ilk_calisan("hava", lambda: hava_open_meteo(*konum[:2]), lambda: hava_met(*konum[:2]))
            if sonuc:
                veri["hava"], veri["tahmin"] = sonuc
            hava_vakti = time.monotonic() + (900 if sonuc else 60)
        if simdi >= kur_vakti:
            kur = ilk_calisan("kur", lambda: kur_oku(http_oku("https://finans.truncgil.com/today.json").decode("utf-8", "replace")),
                              kur_yedek)
            if kur:
                veri["kur"] = kur
            kur_vakti = time.monotonic() + (900 if kur else 60)
        yenile.clear()
        if yenile.wait(max(min(hava_vakti, kur_vakti) - time.monotonic(), 0)):
            hava_vakti = kur_vakti = 0


def pencere_basliklari():
    u = ctypes.windll.user32
    basliklar = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def topla(h, _):
        n = u.GetWindowTextLengthW(h)
        if n and u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            basliklar.append(b.value)
        return True

    u.EnumWindows(topla, 0)
    return basliklar


def site_bul(metin):
    metin = metin.lower()
    return next((ikon for anahtar, ikon in SITELER if anahtar in metin), None)


_kaynaklar = {}  # (uygulama, medya başlığı) -> ikon


def kaynak_bul(uygulama, baslik):
    """Medyanın kaynağı: Spotify gibi uygulamalar kimliğinden, tarayıcıdaki siteler pencere başlığından
    ("Video adı - YouTube - Google Chrome"). Pencere başlığı yalnız öndeki sekmeyi gösterdiği için
    bulunan kaynak medya başlığına göre hatırlanır: başka sekmeye geçince ikon değişmez."""
    tarayici = next((ad for kimlik, ad in TARAYICILAR.items() if kimlik in uygulama.lower()), None)
    if tarayici is None:
        return site_bul(uygulama) or "muzik"
    if (uygulama, baslik) in _kaynaklar:
        return _kaynaklar[uygulama, baslik]
    pencereler = [p for p in pencere_basliklari() if tarayici in p.lower()]
    ikon = next((s for p in pencereler if baslik and baslik in p and (s := site_bul(p))), None)
    if ikon is None:
        # X gibi akışta oynayan videoda sekme başlığı video adını içermez ("Anasayfa / X");
        # o tarayıcıda tanınan tek bir site açıksa kaynak odur
        siteler = {site_bul(p) for p in pencereler} - {None}
        ikon = siteler.pop() if len(siteler) == 1 else "tarayici"
    if ikon != "tarayici":  # emin olunamayanı hatırlama: sekme öne gelince yeniden denensin
        if len(_kaynaklar) > 200:
            _kaynaklar.clear()
        _kaynaklar[uygulama, baslik] = ikon
    return ikon


async def medya_async():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Yonetici
    yonetici = await Yonetici.request_async()
    while True:
        try:
            s = yonetici.get_current_session()
            while not komutlar.empty():
                k = komutlar.get()
                if s:
                    await (s.try_toggle_play_pause_async() if k == "oynat" else s.try_skip_next_async())
            if s is None:
                veri["medya"] = None
            else:
                p = await s.try_get_media_properties_async()
                z = s.get_timeline_properties()
                calan = s.get_playback_info().playback_status == 4  # PLAYING
                konum = z.position.total_seconds()
                if calan:  # konum yalnız son güncellemede yazılıyor, aradan geçen süreyi ekle
                    son = z.last_updated_time
                    if son.tzinfo is None:
                        son = son.replace(tzinfo=dt.timezone.utc)
                    konum += (dt.datetime.now(dt.timezone.utc) - son).total_seconds()
                veri["medya"] = (temizle(p.title), temizle(p.artist), konum, z.end_time.total_seconds(), calan,
                                 kaynak_bul(s.source_app_user_model_id or "", p.title))
        except Exception as e:
            print("medya:", e)
        await asyncio.sleep(0.5)


def medya_dongusu():
    asyncio.run(medya_async())


# ---------- çizim yardımcıları ----------

_KUTU = bytes(FONT.getmask("\ue000", mode="1"))  # fontta olmayan karakterin çizimi (boş kutu)


@functools.lru_cache(maxsize=4096)
def fontta_var(c):
    return bytes(FONT.getmask(c, mode="1")) != _KUTU


def temizle(metin):
    """Fontta olmayan emoji/simgeleri at; ekranda kutu olarak çıkıyorlar."""
    return " ".join("".join(c for c in unicodedata.normalize("NFC", metin or "") if fontta_var(c)).split())


def yazi(d, xy, metin, font=FONT, renk=255):
    d.text(xy, metin, font=font, fill=renk)


def cubuk(d, x, y, w, h, oran):
    d.rectangle((x, y, x + w - 1, y + h - 1), outline=255)
    if oran > 0:
        d.rectangle((x + 1, y + 1, x + 1 + round((w - 3) * min(oran, 1)), y + h - 2), fill=255)


@functools.lru_cache(maxsize=64)
def kaydirma_adimlari(metin, genislik):
    """Sığmayan metnin her adımda bir kelime kaydırılmış başlangıç indeksleri."""
    adimlar = [0]
    for i, c in enumerate(metin):
        if FONT.getlength(metin[adimlar[-1]:]) <= genislik:
            break
        if c == " ":
            adimlar.append(i + 1)
    return adimlar


def kayan(img, x, y, metin, genislik, t):
    """Sığmayan metni kelime kelime atlatarak kaydırır.
    Piksel piksel kaydırma bu LCD'de iz (ghosting) bırakıyor; her adımda metin duruyor."""
    adimlar = kaydirma_adimlari(metin, genislik)
    sureler = [2.0] + [0.8] * (len(adimlar) - 2) + [2.0] if len(adimlar) > 1 else [1.0]
    kalan = t % sum(sureler)
    for bas, sure in zip(adimlar, sureler):
        if kalan < sure:
            break
        kalan -= sure
    parca = Image.new("L", (genislik, 14), 0)
    d = ImageDraw.Draw(parca)
    d.fontmode = "1"
    yazi(d, (1, 0), metin[bas:])  # 1 px içeride: "A" gibi sola taşan harfler kırpılmasın
    img.paste(parca, (x, y))


def dakika(sn):
    sn = max(0, int(sn))
    return f"{sn // 60}:{sn % 60:02d}"


# ---------- 16x16 ikonlar: (d, x, y, renk); oyuklar zıt renkle çizilir ----------

def ikon_youtube(d, x, y, r):
    d.rounded_rectangle((x, y + 2, x + 15, y + 13), radius=3, fill=r)
    d.polygon(((x + 6, y + 5), (x + 6, y + 10), (x + 10, y + 7)), fill=255 - r)


def ikon_netflix(d, x, y, r):
    d.rectangle((x + 3, y + 1, x + 5, y + 14), fill=r)
    d.rectangle((x + 10, y + 1, x + 12, y + 14), fill=r)
    d.polygon(((x + 3, y + 1), (x + 6, y + 1), (x + 12, y + 14), (x + 9, y + 14)), fill=r)


def ikon_twitch(d, x, y, r):
    d.rectangle((x + 1, y + 1, x + 14, y + 11), outline=r)
    d.polygon(((x + 4, y + 11), (x + 4, y + 15), (x + 8, y + 11)), fill=r)
    d.line((x + 6, y + 4, x + 6, y + 7), fill=r)
    d.line((x + 10, y + 4, x + 10, y + 7), fill=r)


def ikon_spotify(d, x, y, r):
    d.ellipse((x, y, x + 15, y + 15), fill=r)
    for i, (ust, sol, sag) in enumerate(((4, 3, 12), (7, 4, 11), (10, 5, 10))):
        d.line((x + sol, y + ust, x + sag, y + ust + (1 if i < 2 else 0)), fill=255 - r)


def ikon_tarayici(d, x, y, r):
    d.ellipse((x + 1, y + 1, x + 14, y + 14), outline=r)
    d.ellipse((x + 5, y + 1, x + 10, y + 14), outline=r)
    d.line((x + 1, y + 7, x + 14, y + 7), fill=r)


def ikon_muzik(d, x, y, r):
    d.ellipse((x + 2, y + 10, x + 7, y + 14), fill=r)
    d.line((x + 7, y + 1, x + 7, y + 12), fill=r)
    d.line((x + 7, y + 1, x + 12, y + 4), fill=r)
    d.line((x + 7, y + 2, x + 12, y + 5), fill=r)


def ikon_sistem(d, x, y, r):
    d.rectangle((x + 3, y + 3, x + 12, y + 12), outline=r)
    d.rectangle((x + 6, y + 6, x + 9, y + 9), fill=r)
    for k in (5, 8, 10):
        d.line((x + k, y, x + k, y + 2), fill=r)
        d.line((x + k, y + 13, x + k, y + 15), fill=r)
        d.line((x, y + k, x + 2, y + k), fill=r)
        d.line((x + 13, y + k, x + 15, y + k), fill=r)


def ikon_rgb(d, x, y, r):
    for kutu in ((x + 3, y, x + 12, y + 9), (x, y + 6, x + 9, y + 15), (x + 6, y + 6, x + 15, y + 15)):
        d.ellipse(kutu, outline=r)


def ikon_ses(d, x, y, r):  # hoparlör
    d.rectangle((x + 1, y + 5, x + 4, y + 10), fill=r)
    d.polygon(((x + 4, y + 5), (x + 8, y + 1), (x + 8, y + 14), (x + 4, y + 10)), fill=r)
    d.arc((x + 6, y + 4, x + 12, y + 11), -60, 60, fill=r)
    d.arc((x + 6, y + 1, x + 15, y + 14), -60, 60, fill=r)


def ikon_sayac(d, x, y, r):  # kronometre
    d.ellipse((x + 1, y + 3, x + 13, y + 15), outline=r)
    d.rectangle((x + 5, y, x + 9, y + 1), fill=r)
    d.line((x + 7, y + 9, x + 7, y + 5), fill=r)
    d.line((x + 7, y + 9, x + 10, y + 9), fill=r)


def ikon_internet(d, x, y, r):  # dünya
    d.ellipse((x + 1, y + 1, x + 14, y + 14), outline=r)
    d.ellipse((x + 5, y + 1, x + 10, y + 14), outline=r)
    d.line((x + 1, y + 7, x + 14, y + 7), fill=r)


def ikon_hava(d, x, y, r):
    d.ellipse((x + 1, y + 6, x + 8, y + 13), fill=r)
    d.ellipse((x + 5, y + 3, x + 13, y + 11), fill=r)
    d.rectangle((x + 4, y + 9, x + 14, y + 13), fill=r)


def ikon_animasyon(d, x, y, r):
    d.polygon(((x + 7, y), (x + 9, y + 6), (x + 15, y + 7), (x + 9, y + 9), (x + 7, y + 15),
               (x + 6, y + 9), (x, y + 7), (x + 6, y + 6)), fill=r)


def ikon_x(d, x, y, r):
    d.line((x + 2, y + 1, x + 13, y + 14), fill=r, width=3)
    d.line((x + 13, y + 1, x + 2, y + 14), fill=r)


def ikon_instagram(d, x, y, r):
    d.rounded_rectangle((x + 1, y + 1, x + 14, y + 14), radius=4, outline=r)
    d.ellipse((x + 4, y + 4, x + 11, y + 11), outline=r)
    d.rectangle((x + 11, y + 3, x + 12, y + 4), fill=r)


def ikon_facebook(d, x, y, r):
    d.ellipse((x, y, x + 15, y + 15), fill=r)
    z = 255 - r
    d.rectangle((x + 7, y + 5, x + 9, y + 15), fill=z)  # f'nin gövdesi
    d.rectangle((x + 8, y + 3, x + 11, y + 4), fill=z)
    d.rectangle((x + 5, y + 7, x + 11, y + 8), fill=z)


def ikon_tiktok(d, x, y, r):
    d.rectangle((x + 7, y + 1, x + 9, y + 11), fill=r)
    d.ellipse((x + 2, y + 8, x + 9, y + 14), fill=r)
    d.ellipse((x + 5, y + 10, x + 7, y + 12), fill=255 - r)
    d.line((x + 9, y + 2, x + 13, y + 5), fill=r, width=2)


def ikon_kick(d, x, y, r):
    d.rectangle((x + 2, y + 1, x + 5, y + 14), fill=r)
    d.line((x + 6, y + 8, x + 13, y + 1), fill=r, width=3)
    d.line((x + 6, y + 7, x + 13, y + 14), fill=r, width=3)


def ikon_prime(d, x, y, r):
    d.arc((x, y - 2, x + 15, y + 12), 30, 150, fill=r, width=2)  # gülümseme oku
    d.polygon(((x + 11, y + 8), (x + 15, y + 7), (x + 14, y + 11)), fill=r)


def ikon_disney(d, x, y, r):
    yazi(d, (x, y + 1), "D+", renk=r)


def ikon_soundcloud(d, x, y, r):
    for i, ust in enumerate((9, 7, 6, 5)):
        d.line((x + i * 2, y + ust, x + i * 2, y + 13), fill=r)
    d.ellipse((x + 7, y + 4, x + 15, y + 13), fill=r)
    d.rectangle((x + 7, y + 9, x + 15, y + 13), fill=r)


def ikon_robot(d, x, y, r):
    """Uygulamanın simgesi: antenli, papyonlu uşak robot."""
    d.rectangle((x + 7, y, x + 8, y + 1), fill=r)  # anten ucu
    d.line((x + 7, y + 2, x + 7, y + 3), fill=r)
    d.rounded_rectangle((x + 2, y + 4, x + 13, y + 10), radius=2, outline=r)
    d.rectangle((x + 5, y + 6, x + 6, y + 7), fill=r)  # gözler
    d.rectangle((x + 9, y + 6, x + 10, y + 7), fill=r)
    d.polygon(((x + 3, y + 12), (x + 3, y + 15), (x + 7, y + 13)), fill=r)  # papyon
    d.polygon(((x + 12, y + 12), (x + 12, y + 15), (x + 8, y + 13)), fill=r)


IKONLAR = {"youtube": ikon_youtube, "netflix": ikon_netflix, "twitch": ikon_twitch, "spotify": ikon_spotify,
           "x": ikon_x, "instagram": ikon_instagram, "facebook": ikon_facebook, "tiktok": ikon_tiktok,
           "kick": ikon_kick, "prime": ikon_prime, "disney": ikon_disney, "soundcloud": ikon_soundcloud,
           "tarayici": ikon_tarayici, "muzik": ikon_muzik}


def ikon_oyun(d, x, y, r):  # oyun kolu
    d.rounded_rectangle((x, y + 4, x + 15, y + 12), radius=3, fill=r)
    z = 255 - r
    d.line((x + 3, y + 8, x + 7, y + 8), fill=z)
    d.line((x + 5, y + 6, x + 5, y + 10), fill=z)
    d.point(((x + 11, y + 7), (x + 13, y + 9)), fill=z)


def ikon_haber(d, x, y, r):  # gazete
    d.rectangle((x + 1, y + 2, x + 14, y + 13), outline=r)
    d.rectangle((x + 3, y + 4, x + 7, y + 8), fill=r)
    for yy in (4, 6, 8):
        d.line((x + 9, y + yy, x + 12, y + yy), fill=r)
    d.line((x + 3, y + 11, x + 12, y + 11), fill=r)


# ---------- hava durumu ikonları (16x16) ----------

def _bulut(d, x, y, r):  # üst yarıya oturan bulut; altına yağış çizilir
    d.ellipse((x + 1, y + 3, x + 8, y + 10), fill=r)
    d.ellipse((x + 5, y, x + 13, y + 8), fill=r)
    d.rectangle((x + 4, y + 6, x + 14, y + 10), fill=r)


def hava_gunes(d, x, y, r):
    d.ellipse((x + 4, y + 4, x + 11, y + 11), fill=r)
    for a in range(8):
        aci = a * math.pi / 4
        d.line((x + 7.5 + 5.5 * math.cos(aci), y + 7.5 + 5.5 * math.sin(aci),
                x + 7.5 + 7.5 * math.cos(aci), y + 7.5 + 7.5 * math.sin(aci)), fill=r)


def hava_ay(d, x, y, r):
    d.ellipse((x + 2, y + 2, x + 13, y + 13), fill=r)
    d.ellipse((x + 6, y, x + 16, y + 10), fill=255 - r)


def hava_parcali(d, x, y, r):
    d.ellipse((x + 8, y + 1, x + 15, y + 8), fill=r)  # bulutun arkasındaki güneş
    d.ellipse((x - 1, y + 6, x + 8, y + 15), fill=255 - r)  # bulutun çevresini aç ki güneşten ayrılsın
    d.ellipse((x + 3, y + 3, x + 12, y + 12), fill=255 - r)
    d.ellipse((x, y + 7, x + 7, y + 14), fill=r)
    d.ellipse((x + 4, y + 4, x + 11, y + 11), fill=r)
    d.rectangle((x + 3, y + 10, x + 13, y + 14), fill=r)


def hava_bulut(d, x, y, r):
    ikon_hava(d, x, y, r)


def hava_yagmur(d, x, y, r):
    _bulut(d, x, y, r)
    for k in (4, 8, 12):
        d.line((x + k, y + 12, x + k - 2, y + 15), fill=r)


def hava_kar(d, x, y, r):
    _bulut(d, x, y, r)
    for k, yy in ((3, 12), (8, 14), (13, 12)):
        d.point(((x + k, y + yy), (x + k - 1, y + yy), (x + k + 1, y + yy), (x + k, y + yy - 1), (x + k, y + yy + 1)),
                fill=r)


def hava_sis(d, x, y, r):
    for i, yy in enumerate((3, 6, 9, 12)):
        d.line((x + (2 if i % 2 else 0), y + yy, x + (15 if i % 2 else 13), y + yy), fill=r)


def hava_firtina(d, x, y, r):
    _bulut(d, x, y, r)
    d.polygon(((x + 8, y + 9), (x + 5, y + 13), (x + 8, y + 13), (x + 6, y + 16), (x + 11, y + 11), (x + 8, y + 11),
               (x + 10, y + 9)), fill=r)


HAVA_IKONLARI = {"gunes": hava_gunes, "ay": hava_ay, "parcali": hava_parcali, "bulut": hava_bulut,
                 "yagmur": hava_yagmur, "kar": hava_kar, "sis": hava_sis, "firtina": hava_firtina}


# ---------- sayfalar ----------

def panel(d, x0, x1, baslik):
    """Çerçeveli sütun ve ters renk başlık bandı."""
    d.rectangle((x0, 0, x1, H - 1), outline=255)
    d.rectangle((x0, 0, x1, 10), fill=255)
    yazi(d, (x0 + 3, 0), baslik, FONT_KUCUK, renk=0)


def olcu_satiri(d, x, y, ad, yuzde, w):
    """Ad solda, yüzde sağda, altında ince çubuk."""
    metin = f"{yuzde:.0f}%"
    if FONT_KUCUK.getlength(ad) + FONT_KUCUK.getlength(metin) + 4 > w:  # "VRAM 100%" gibi sığmayanlarda % düşer
        metin = metin[:-1]
    yazi(d, (x, y), ad, FONT_KUCUK)
    yazi(d, (x + w - FONT_KUCUK.getlength(metin), y), metin, FONT_KUCUK)
    cubuk(d, x, y + 10, w, 4, yuzde / 100)


def sayfa_islemler(d):
    panel(d, 0, W - 1, "En çok CPU kullananlar")
    if not veri["islemler"]:
        yazi(d, (3, 14), "ölçülüyor...", FONT_KUCUK)
    for i, (ad, yuzde) in enumerate(veri["islemler"]):
        y = 12 + i * 10
        while FONT_KUCUK.getlength(ad) > 92:
            ad = ad[:-1]
        yazi(d, (3, y), ad, FONT_KUCUK)
        cubuk(d, 98, y + 2, 30, 5, yuzde / 100)
        metin = f"{yuzde:.1f}%"
        yazi(d, (W - 3 - FONT_KUCUK.getlength(metin), y), metin, FONT_KUCUK)


def sayfa_sistem(img, d, t):
    if gorunum["sistem_detay"]:
        return sayfa_islemler(d)
    # CPU: sıcaklık (Afterburner açıksa) ya da yük, anlık frekans, çekirdek başına dikey çubuklar
    if veri["cpu_isi"] is not None:
        panel(d, 0, 58, f"CPU {veri['cpu_isi']:.0f}°C")
        yazi(d, (3, 12), f"{veri['cpu']:.0f}% {(veri['mhz'] or 0) / 1000:.2f}G", FONT_KUCUK)  # MHz sığmıyor
    else:
        panel(d, 0, 58, f"CPU {veri['cpu']:.0f}%")
        if veri["mhz"]:
            yazi(d, (3, 12), f"{veri['mhz']:.0f} MHz", FONT_KUCUK)
    cekirdek = veri["cekirdek"]
    if cekirdek:
        bw = 55 // len(cekirdek)
        for i, yuk in enumerate(cekirdek):
            x = 3 + i * bw
            d.rectangle((x, 22, x + bw - 3, 40), outline=255)
            h = round(17 * min(yuk, 100) / 100)
            if h:
                d.rectangle((x + 1, 40 - h, x + bw - 4, 39), fill=255)
    # GPU: sıcaklık, yük, VRAM
    g = veri["gpu"]
    panel(d, 60, 112, f"GPU {g[0]:.0f}°C" if g else "GPU")
    if g:
        olcu_satiri(d, 63, 12, "Yük", g[1], 48)
        olcu_satiri(d, 63, 27, "VRAM", g[2] / g[3] * 100, 48)
    else:
        yazi(d, (63, 12), "veri yok", FONT_KUCUK)
    # saat, RAM, disk
    panel(d, 114, W - 1, dt.datetime.now().strftime("%H:%M:%S"))
    olcu_satiri(d, 116, 12, "RAM", veri["ram"], 42)
    if veri["pil"] and t % 10 >= 5:  # kulaklık açıksa disk ile 5'er sn dönüşümlü
        olcu_satiri(d, 116, 27, "Şarj" if veri["pil"][1] else "Pil", veri["pil"][0], 42)
    else:
        olcu_satiri(d, 116, 27, "C:", veri["disk"], 42)


def sayfa_medya(img, d, t):
    m = veri["medya"]
    if not m:
        yazi(d, (0, 14), "Çalan medya yok")
        return
    baslik, sanatci, konum, sure, calan, kaynak = m
    IKONLAR[kaynak](d, 0, 5, 255)
    kayan(img, 20, 0, baslik or "?", W - 20, t)
    kayan(img, 20, 13, sanatci, W - 20, t)
    if calan:
        d.polygon(((0, 30), (0, 40), (6, 35)), fill=255)
    else:
        d.rectangle((0, 30, 1, 40), fill=255)
        d.rectangle((4, 30, 5, 40), fill=255)
    if sure > 0:
        yazi(d, (10, 28), dakika(min(konum, sure)))
        cubuk(d, 38, 31, 90, 8, konum / sure)
        yazi(d, (132, 28), dakika(sure))


def rgb_imleci():
    if gorunum["rgb_imlec"] is None:  # sayfaya her girişte imleç etkin moddan başlar
        gorunum["rgb_imlec"] = ayarlar["rgb_mod"]
    return gorunum["rgb_imlec"]


def sayfa_rgb(img, d, t):
    """Solda kayan mod listesi (imleç ters renk, etkin mod noktalı), sağda anlık R/G/B çubukları."""
    imlec = rgb_imleci()
    bas = min(max(imlec - 1, 0), len(RGB_MODLAR) - 3)  # imleci ortada tutan 3 satırlık pencere
    for i in range(3):
        n, y = bas + i, i * 14
        renk = 0 if n == imlec else 255
        if n == imlec:
            d.rectangle((0, y, 113, y + 13), fill=255)
        if n == ayarlar["rgb_mod"]:
            d.ellipse((3, y + 4, 7, y + 8), fill=renk)
        yazi(d, (11, y), RGB_MODLAR[n][0], renk=renk)
    for i, (harf, deger) in enumerate(zip("RGB", rgb["renk"])):
        x = 120 + i * 14
        d.rectangle((x, 0, x + 9, 32), outline=255)
        h = round(31 * min(deger, 100) / 100)
        if h:
            d.rectangle((x + 1, 32 - h, x + 8, 31), fill=255)
        yazi(d, (x + 2, 33), harf, FONT_KUCUK)


def sayfa_hava(img, d, t):
    if gorunum["hava_tahmin"]:  # 3 sütun: gün, ikon, en yüksek/en düşük
        if not veri["tahmin"]:
            yazi(d, (0, 14), "Tahmin bekleniyor...")
        for i, (gun, en_yuksek, en_dusuk, ikon) in enumerate((veri["tahmin"] or [])[:3]):
            orta = 26 + i * 54
            yazi(d, (orta - FONT.getlength(gun) // 2, -1), gun)
            HAVA_IKONLARI[ikon](d, orta - 8, 13, 255)
            metin = f"{en_yuksek}° / {en_dusuk}°"
            yazi(d, (orta - FONT_KUCUK.getlength(metin) // 2, 32), metin, FONT_KUCUK)
            if i:
                d.line((orta - 27, 2, orta - 27, 40), fill=255)
        return
    h, k = veri["hava"], veri["kur"]
    if h:
        HAVA_IKONLARI[h[5]](d, 0, 5, 255)
        kayan(img, 20, -1, f"{veri['konum'] or 'Konum'} {h[0]}° {h[1]}", W - 20, t)
        yazi(d, (20, 13), f"↑{h[2]}° ↓{h[3]}°  Rüzgar {h[4]} km/s")
    else:
        yazi(d, (0, 0), "Hava durumu bekleniyor...")
    if k:
        usd, eur = (s.split(",")[0] + "," + (s.split(",") + ["00"])[1][:2] for s in k[:2])  # 2 ondalık
        yazi(d, (0, 28), f"${usd}  €{eur}  Au {k[2].split(',')[0]}")


def sar(metin, font, genislik, en_cok):
    """Metni kelime kelime satırlara böler; en_cok satırı aşarsa son satır '…' ile kesilir."""
    satirlar = [""]
    for kelime in metin.split():
        aday = f"{satirlar[-1]} {kelime}".strip()
        if font.getlength(aday) <= genislik or not satirlar[-1]:
            satirlar[-1] = aday
        else:
            satirlar.append(kelime)
    if len(satirlar) > en_cok:
        son = " ".join(satirlar[en_cok - 1:])
        while font.getlength(son + "…") > genislik:
            son = son[:-1]
        satirlar = satirlar[:en_cok - 1] + [son.rstrip() + "…"]
    return satirlar


def once(zaman):
    if zaman is None:
        return ""
    dakika_ = int((dt.datetime.now(dt.timezone.utc) - zaman).total_seconds() // 60)
    return f"{dakika_} dk" if dakika_ < 60 else f"{dakika_ // 60} sa" if dakika_ < 1440 else f"{dakika_ // 1440} gün"


def secili_haber():
    haberler = veri["haberler"]
    return haberler[gorunum["haber_i"] % len(haberler)] if haberler else None


def sayfa_haber(img, d, t):
    """Üstte kategori bandı, kaynak, ne kadar önce ve sıra no; altta başlık (sığmazsa küçük font, 3 satır)."""
    if not veri["haberler"]:
        yazi(d, (0, 14), "Haberler yükleniyor...")
        return
    if t - gorunum["haber_son"] > 1:  # sayfa ekranda değildi: o süre sayılmasın, haber kaldığı yerden sürsün
        gorunum["haber_t"] += t - gorunum["haber_son"]
    gorunum["haber_son"] = t
    if t - gorunum["haber_t"] >= HABER_SN:
        gorunum["haber_i"] += 1
        gorunum["haber_t"] = t
    kategori, kaynak, baslik, _, zaman = secili_haber()
    kw = int(FONT_KUCUK.getlength(kategori)) + 5
    d.rectangle((0, 0, kw, 9), fill=255)
    yazi(d, (3, -1), kategori, FONT_KUCUK, renk=0)
    sira = f"{gorunum['haber_i'] % len(veri['haberler']) + 1}/{len(veri['haberler'])}"
    yazi(d, (W - FONT_KUCUK.getlength(sira), -1), sira, FONT_KUCUK)
    yer = W - FONT_KUCUK.getlength(sira) - kw - 8  # sayaçla çakışmasın: sığmazsa önce zaman düşer
    bilgi = next((b for b in (" · ".join(s for s in (kaynak, once(zaman)) if s), kaynak)
                  if FONT_KUCUK.getlength(b) <= yer), kaynak)
    while bilgi and FONT_KUCUK.getlength(bilgi) > yer:
        bilgi = bilgi[:-1]
    yazi(d, (kw + 4, -1), bilgi, FONT_KUCUK)
    satirlar = sar(baslik, FONT, W, 2)
    if satirlar[-1].endswith("…") and len(sar(baslik, FONT_KUCUK, W, 3)) == 3:  # büyük fontta kesiliyorsa küçüğe geç
        for i, s in enumerate(sar(baslik, FONT_KUCUK, W, 3)):
            yazi(d, (0, 11 + i * 10), s, FONT_KUCUK)
    else:
        for i, s in enumerate(satirlar):
            yazi(d, (0, 12 + i * 14), s)


def sayfa_ses(img, d, t):
    """Genel ses ve uygulamalar; imleçteki satır ters renk."""
    satirlar = ses_satirlari()
    imlec = min(gorunum["ses_i"], len(satirlar) - 1)
    bas = min(max(imlec - 1, 0), max(len(satirlar) - 3, 0))
    for n, (ad, _, yuzde, sessiz) in enumerate(satirlar[bas:bas + 3]):
        y, renk = n * 14, 0 if bas + n == imlec else 255
        if not renk:
            d.rectangle((0, y, W - 1, y + 13), fill=255)
        while FONT.getlength(ad) > 82:
            ad = ad[:-1]
        yazi(d, (3, y), ad, renk=renk)
        if sessiz:
            yazi(d, (W - 4 - FONT.getlength("Sessiz"), y), "Sessiz", renk=renk)
            continue
        d.rectangle((90, y + 4, 130, y + 9), outline=renk)
        if yuzde:
            d.rectangle((91, y + 5, 91 + round(38 * yuzde / 100), y + 8), fill=renk)
        metin = str(yuzde)
        yazi(d, (W - 4 - FONT.getlength(metin), y), metin, renk=renk)


def sayfa_sayac(img, d, t):
    kalan = math.ceil(sayac_kalan(time.monotonic()))
    ad, calis, mola = SAYACLAR[sayac["sec"]]
    baslik = ("Mola" if sayac["mola"] else "Çalışma") if mola else f"Sayaç {ad}"
    panel(d, 0, W - 1, baslik)
    durum = "sürüyor" if sayac["bitis"] else "duruyor"
    yazi(d, (W - 3 - FONT_KUCUK.getlength(durum), 0), durum, FONT_KUCUK, renk=0)
    metin = f"{kalan // 60:02d}:{kalan % 60:02d}"
    yazi(d, ((W - FONT_BUYUK.getlength(metin)) // 2, 8), metin, FONT_BUYUK)
    cubuk(d, 4, 35, W - 8, 5, kalan / ((mola if sayac["mola"] else calis) * 60))


def ozet_ciz(img, d, k):
    """Biten oyunun özeti."""
    ad, sure = k["ad"] or "Oyun", sure_metni(k["sure"])
    while FONT_KUCUK.getlength(ad) > W - FONT_KUCUK.getlength(sure) - 12:
        ad = ad[:-1]
    panel(d, 0, W - 1, ad)
    yazi(d, (W - 3 - FONT_KUCUK.getlength(sure), 0), sure, FONT_KUCUK, renk=0)
    yazi(d, (4, 9), str(k["fps"]) if k["fps"] else "--", FONT_BUYUK)
    yazi(d, (5, 32), "ortalama FPS", FONT_KUCUK)
    for i, (ad, deger) in enumerate((("%1 düşük", k["dusuk"] or "-"), ("En sıcak GPU", f"{k['gpu']}°" if k["gpu"] else "-"),
                                     ("En sıcak CPU", f"{k['cpu']}°" if k["cpu"] else "-"))):
        yazi(d, (78, 11 + i * 10), ad, FONT_KUCUK)
        yazi(d, (W - 4 - FONT_KUCUK.getlength(str(deger)), 11 + i * 10), str(deger), FONT_KUCUK)


def sayfa_internet(img, d, t):
    panel(d, 0, W - 1, "İnternet")
    vpn = "VPN açık" if veri["vpn"] else "VPN kapalı"
    yazi(d, (W - 3 - FONT_KUCUK.getlength(vpn), 0), vpn, FONT_KUCUK, renk=0)
    for x, ok, hiz in zip((4, 84), "↓↑", veri["ag_hiz"] or (0, 0)):
        yazi(d, (x, 11), f"{ok} {hiz_metni(hiz)}")
    if veri["gecikme"] is None:
        yazi(d, (4, 27), "Bağlantı yok")
        return
    yazi(d, (4, 27), f"Ping {veri['gecikme']:.0f} ms")
    yazi(d, (W - 4 - FONT_KUCUK.getlength(veri["ag_ip"]), 29), veri["ag_ip"], FONT_KUCUK)


def oyun_ayrintisi(d):
    """Oyun sayfasının 4. tuşla açılan hali: FPS ve %1 düşük solda; kare süresi, VRAM ve GPU gücü sağda."""
    kare, g = veri["kare"], veri["gpu"]
    yazi(d, (4, 9), f"{kare[0]:.0f}" if kare else "--", FONT_BUYUK)
    yazi(d, (5, 32), f"%1 düşük {kare[1]:.0f}" if kare else "FPS yok", FONT_KUCUK)
    satirlar = (("Kare", f"{kare[2]:.1f} ms".replace(".", ",") if kare else "-"),
                ("VRAM", f"{g[2] / 1024:.1f}/{g[3] / 1024:.0f} GB".replace(".", ",") if g else "-"),
                ("GPU", f"{g[4]:.0f} W" if g and g[4] is not None else "-"))
    for i, (ad, deger) in enumerate(satirlar):
        yazi(d, (72, 11 + i * 10), ad, FONT_KUCUK)
        yazi(d, (W - 4 - FONT_KUCUK.getlength(deger), 11 + i * 10), deger, FONT_KUCUK)


def sayfa_oyun(img, d, t):
    """Tam ekran oyun: solda oyunun ikonu, büyük FPS (yoksa GPU sıcaklığı), GPU ve CPU yükü ile sıcaklıkları."""
    saat = dt.datetime.now().strftime("%H:%M")
    if gorunum["oyun_detay"] and veri["oyun_basi"]:
        dk = int(time.time() - veri["oyun_basi"]) // 60
        saat = f"{dk // 60} sa {dk % 60} dk  {saat}" if dk >= 60 else f"{dk} dk  {saat}"
    ad = veri["oyun"] or "Oyun modu"
    while ad and FONT_KUCUK.getlength(ad) > W - FONT_KUCUK.getlength(saat) - 12:
        ad = ad[:-1]
    panel(d, 0, W - 1, ad)
    yazi(d, (W - 3 - FONT_KUCUK.getlength(saat), 0), saat, FONT_KUCUK, renk=0)
    if gorunum["oyun_detay"]:
        return oyun_ayrintisi(d)
    if veri["oyun_ikon"]:
        img.paste(veri["oyun_ikon"], (2, 11))
    else:
        ikon_oyun(d, 10, 19, 255)
    g, fps, cpu_isi = veri["gpu"], veri["kare"][0] if veri["kare"] else None, veri["cpu_isi"]
    if fps is not None:  # RTSS oyunu izliyor
        yazi(d, (38, 9), f"{fps:.0f}", FONT_BUYUK)
        yazi(d, (40, 33), "FPS", FONT_KUCUK)
    else:
        yazi(d, (38, 9), f"{g[0]:.0f}°" if g else "--°", FONT_BUYUK)
        yazi(d, (40, 33), "GPU", FONT_KUCUK)
    if g:
        olcu_satiri(d, 84, 12, f"GPU {g[0]:.0f}°" if fps is not None else "GPU yük", g[1], 73)
    olcu_satiri(d, 84, 27, f"CPU {cpu_isi:.0f}°" if cpu_isi is not None else "CPU", veri["cpu"], 73)


def bildirim_ciz(img, d, bildirim, t):
    """Tüm ekranı kaplayan bildirim kartı: üstte ortada kalın uygulama adı, altında başlık ve metin;
    sığmayan satır kelime kelime kayar (bildirim açıldığında baştan başlar)."""
    uygulama, baslik, metin = bildirim[:3]
    gecen = t - (bildirim[3] - BILDIRIM_SN) if len(bildirim) > 3 else 0.0
    d.rectangle((0, 0, W - 1, H - 1), fill=0)
    d.rectangle((0, 0, W - 1, 14), fill=255)
    ad = sar(uygulama, FONT_KALIN, W - 6, 1)[0]
    yazi(d, ((W - FONT_KALIN.getlength(ad)) // 2, 0), ad, FONT_KALIN, renk=0)
    satirlar = [s for s in (baslik, metin) if s]
    for i, s in enumerate(satirlar[:2]):
        kayan(img, 0, 15 + i * 14, s, W, gecen)


def ses_ciz(d, ses):
    """Ses seviyesi değişince ortada beliren gösterge."""
    seviye, sessiz = ses
    d.rounded_rectangle((10, 6, 150, 36), radius=5, fill=0)
    d.rounded_rectangle((11, 7, 149, 35), radius=4, fill=255)
    d.rectangle((17, 17, 20, 25), fill=0)  # hoparlör
    d.polygon(((20, 17), (25, 12), (25, 30), (20, 25)), fill=0)
    if sessiz:
        d.line((29, 15, 35, 27), fill=0, width=2)
        d.line((35, 15, 29, 27), fill=0, width=2)
        yazi(d, (44, 14), "Sessiz", renk=0)
        return
    d.rectangle((31, 17, 116, 25), outline=0)
    if seviye:
        d.rectangle((33, 19, 33 + round(81 * seviye / 100), 23), fill=0)
    metin = f"{seviye}%"
    yazi(d, (145 - FONT.getlength(metin), 14), metin, renk=0)


def kulaklik_ciz(d, mesaj, pil):
    """Kulaklık bağlanınca, kopunca, şarja takılınca ya da pili azalınca ortada beliren gösterge."""
    d.rounded_rectangle((10, 6, 150, 36), radius=5, fill=0)
    d.rounded_rectangle((11, 7, 149, 35), radius=4, fill=255)
    d.arc((17, 12, 33, 30), 180, 360, fill=0, width=2)  # kulaklık
    d.rectangle((16, 21, 20, 29), fill=0)
    d.rectangle((30, 21, 34, 29), fill=0)
    yazi(d, (40, 8 if pil else 14), mesaj, renk=0)
    if pil:
        metin = f"{pil[0]}%"
        yazi(d, (146 - FONT_KUCUK.getlength(metin), 22), metin, FONT_KUCUK, renk=0)
        d.rectangle((40, 24, 118, 31), outline=0)
        if pil[0]:
            d.rectangle((42, 26, 42 + round(74 * pil[0] / 100), 29), fill=0)


def mikrofon_isareti(d):
    """Mikrofon sessizdeyken sağ üst köşede üstü çizili mikrofon."""
    x = W - 10
    d.rectangle((x, 0, W - 1, 11), fill=255)
    d.rounded_rectangle((x + 3, 1, x + 6, 6), radius=1, fill=0)
    d.arc((x + 2, 3, x + 7, 8), 0, 180, fill=0)
    d.line((x + 4, 8, x + 4, 10), fill=0)
    d.line((x + 1, 10, x + 8, 1), fill=0)


class Hayat:
    """Conway'in Hayat Oyunu, 2x2 piksellik hücreler."""
    GW, GH = W // 2, (H + 1) // 2

    def __init__(self):
        self.sifirla()

    def sifirla(self):
        self.h = [[random.random() < 0.3 for _ in range(self.GW)] for _ in range(self.GH)]
        self.gecmis = deque(maxlen=4)
        self.nesil = 0

    def ciz(self, img, d, t):
        for y, satir in enumerate(self.h):
            for x, c in enumerate(satir):
                if c:
                    d.rectangle((x * 2, y * 2, x * 2 + 1, y * 2 + 1), fill=255)
        h, gw, gh = self.h, self.GW, self.GH
        self.h = [[(n := sum(h[(y + dy) % gh][(x + dx) % gw] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) - h[y][x]) == 3
                   or (h[y][x] and n == 2) for x in range(gw)] for y in range(gh)]
        anahtar = tuple(map(tuple, self.h))
        self.nesil += 1
        if anahtar in self.gecmis or self.nesil > 1500:  # durağanlaştı ya da yeterince sürdü
            self.sifirla()
        self.gecmis.append(anahtar)


class Yildizlar:
    """Ekrana doğru akan yıldız alanı."""

    def __init__(self):
        self.sifirla()

    def sifirla(self):
        self.y = [[random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(0.1, 1)] for _ in range(70)]

    def ciz(self, img, d, t):
        for s in self.y:
            s[2] -= 0.02
            px, py = W / 2 + s[0] / s[2] * 50, H / 2 + s[1] / s[2] * 25
            if s[2] <= 0.02 or not (0 <= px < W and 0 <= py < H):
                s[:] = [random.uniform(-1, 1), random.uniform(-1, 1), 1]
                continue
            r = 1 if s[2] < 0.3 else 0
            d.rectangle((px, py, px + r, py + r), fill=255)


# 4x4 Bayer eşikleri: gri tonları tek renkli ekranda nokta deseniyle göstermek için
_ESIK = [[(v + 0.5) / 16 for v in satir] for satir in ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))]


def titrek_bas(img, satirlar):
    """satirlar[y][x] (0-1) değerlerini Bayer titreştirmesiyle img'ye basar."""
    buf = bytearray(W * H)
    for y in range(H):
        esik, satir, bas = _ESIK[y & 3], satirlar[y], y * W
        for x in range(W):
            if satir[x] > esik[x & 3]:
                buf[bas + x] = 255
    img.paste(Image.frombytes("L", (W, H), bytes(buf)))


@functools.lru_cache(maxsize=1)
def robot_resmi():
    """Robot simgesi, 2 kat büyütülmüş (32x32)."""
    robot = Image.new("L", (16, 16), 0)
    ikon_robot(ImageDraw.Draw(robot), 0, 0, 255)
    return robot.resize((32, 32), Image.NEAREST)


class AnalogSaat:
    """Ortada analog saat; solda dijital saat ve tarih, sağda hava durumu."""

    def sifirla(self):
        pass

    def ciz(self, img, d, t):
        s = dt.datetime.now()
        cx, cy, r = 80, 21, 20
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=255)
        for i in range(12):
            a, ic = i * math.pi / 6, r - (5 if i % 3 == 0 else 3)
            d.line((cx + ic * math.sin(a), cy - ic * math.cos(a), cx + (r - 1) * math.sin(a), cy - (r - 1) * math.cos(a)),
                   fill=255)
        for oran, boy, kalin in (((s.hour % 12 + s.minute / 60) / 12, 10, 2), ((s.minute + s.second / 60) / 60, 16, 1),
                                 (s.second / 60, 18, 1)):
            a = oran * 2 * math.pi
            d.line((cx, cy, cx + boy * math.sin(a), cy - boy * math.cos(a)), fill=255, width=kalin)
        yazi(d, (0, 4), s.strftime("%H:%M"))
        yazi(d, (0, 19), f"{s.day} {AYLAR[s.month - 1]}", FONT_KUCUK)
        yazi(d, (0, 29), GUNLER[s.weekday()], FONT_KUCUK)
        if veri["hava"]:
            HAVA_IKONLARI[veri["hava"][5]](d, 130, 4, 255)
            metin = f"{veri['hava'][0]}°C"
            yazi(d, (138 - FONT_KUCUK.getlength(metin) // 2, 24), metin, FONT_KUCUK)


class Plazma:
    """Dalgalanan sinüs plazması."""

    def __init__(self):
        self.uzaklik = [[math.hypot(x - W / 2, y - H / 2) / 7 for x in range(W)] for y in range(H)]

    def sifirla(self):
        pass

    def ciz(self, img, d, t):
        s = math.sin
        kolon = [s(x / 9 + t) for x in range(W)]
        satirlar = []
        for y in range(H):
            a, u = s(y / 6 + t * 1.1), self.uzaklik[y]
            satirlar.append([(kolon[x] + a + s((x + y) / 12 + t * 0.7) + s(u[x] - t * 1.5) + 4) / 8 for x in range(W)])
        titrek_bas(img, satirlar)


class Matrix:
    """Filmdeki gibi: karakterler sabit ızgarada durur (aynalı yarım genişlik katakana + rakam), her sütunda
    hücre hücre düşen kalın bir baş ve arkasında titreştirmeyle giderek sönen iz; karakterler ara ara değişir."""
    KARAKTER = "ｦｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾗﾘﾜ0123456789Z:.=*+-<>¦"
    HW, HH = 6, 9  # hücre; 10 px'lik glifin boş üst satırı komşu hücreyle çakışır
    SUTUN, SATIR = W // HW, -(-H // HH)

    def __init__(self):
        font = ImageFont.truetype(r"C:\Windows\Fonts\msgothic.ttc", 10)  # Tahoma'da katakana yok
        self.glifler = []
        for c in self.KARAKTER:
            g = Image.new("L", (self.HW, 12), 0)
            gd = ImageDraw.Draw(g)
            gd.fontmode = "1"
            gd.text((0, -1), c, font=font, fill=255)
            px = ImageOps.mirror(g).load()
            self.glifler.append([(x, y) for y in range(10) for x in range(self.HW) if px[x, y]])
        self.sifirla()

    @staticmethod
    def _damla(bas):  # [baş satırı, hız (hücre/kare), iz uzunluğu]
        return [bas, random.uniform(0.15, 0.55), random.randint(3, 9)]

    def sifirla(self):
        self.izgara = [[random.randrange(len(self.glifler)) for _ in range(self.SATIR)] for _ in range(self.SUTUN)]
        self.damlalar = [[self._damla(random.uniform(-8, self.SATIR))] if random.random() < 0.7 else []
                         for _ in range(self.SUTUN)]

    def ciz(self, img, d, t):
        n = len(self.glifler)
        for _ in range(4):  # ara ara değişen karakterler
            self.izgara[random.randrange(self.SUTUN)][random.randrange(self.SATIR)] = random.randrange(n)
        buf = bytearray(W * H)
        for s, damlalar in enumerate(self.damlalar):
            parlaklik = [0.0] * self.SATIR
            for dm in damlalar:
                dm[0] += dm[1]
                bas = int(dm[0])
                for r in range(max(bas - dm[2], 0), min(bas + 1, self.SATIR)):
                    k = bas - r
                    parlaklik[r] = max(parlaklik[r], 1.0 if k == 0 else 0.95 * (1 - k / (dm[2] + 1)))
                if 0 <= bas < self.SATIR and random.random() < 0.5:  # baştaki karakter hızla değişir
                    self.izgara[s][bas] = random.randrange(n)
            damlalar[:] = [dm for dm in damlalar if dm[0] - dm[2] < self.SATIR]
            if (not damlalar and random.random() < 0.08) or (
                    len(damlalar) == 1 and damlalar[0][0] - damlalar[0][2] > 1 and random.random() < 0.03):
                damlalar.append(self._damla(random.uniform(-3, -1)))
            x0 = s * self.HW
            for r, p in enumerate(parlaklik):
                if p <= 0:
                    continue
                y0 = r * self.HH
                for dx, dy in self.glifler[self.izgara[s][r]]:
                    x, y = x0 + dx, y0 + dy
                    if y < H and (p == 1.0 or p > _ESIK[y & 3][x & 3]):
                        buf[y * W + x] = 255
                        if p == 1.0 and dx + 1 < self.HW:  # baş kalın: "parlak" görünsün
                            buf[y * W + x + 1] = 255
        img.paste(Image.frombytes("L", (W, H), bytes(buf)))


_KUP_KOSE = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
_KUP_KENAR = [(a, b) for a in range(8) for b in range(a + 1, 8)
              if sum(p != q for p, q in zip(_KUP_KOSE[a], _KUP_KOSE[b])) == 1]


class Kupler:
    """Ortada büyük, yanlarda küçük, farklı hızlarda dönen tel kafes küpler."""

    def sifirla(self):
        pass

    @staticmethod
    def kup(d, cx, cy, olcek, ax, ay):
        noktalar = []
        for x, y, z in _KUP_KOSE:
            y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
            x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
            f = olcek / (z + 4)
            noktalar.append((cx + x * f, cy + y * f))
        for a, b in _KUP_KENAR:
            d.line(noktalar[a] + noktalar[b], fill=255)

    def ciz(self, img, d, t):
        self.kup(d, 80, 21, 26, t * 0.8, t * 1.1)
        self.kup(d, 22, 21, 13, -t * 1.3, t * 0.6)
        self.kup(d, 138, 21, 13, t * 0.5, -t * 1.4)


class Ates:
    """Alttan yükselen, titreştirmeyle çizilen alevler."""

    def __init__(self):
        self.sifirla()

    def sifirla(self):
        self.isi = [[0.0] * W for _ in range(H + 2)]

    def ciz(self, img, d, t):
        isi = self.isi
        isi[H + 1] = [random.choice((0.0, 1.0, 1.0)) for _ in range(W)]  # yakıt satırı
        for y in range(H + 1):  # üstten alta: her satır bir önceki karedeki alt satırlardan beslenir
            alt, alt2, satir = isi[y + 1], isi[min(y + 2, H + 1)], isi[y]
            for x in range(W):
                satir[x] = max((alt[x - 1] + alt[x] + alt[(x + 1) % W] + alt2[x]) / 4 - 0.022, 0.0)  # soğuma
        titrek_bas(img, [[min(v * 1.4, 1) for v in satir] for satir in isi[:H]])


class Robot:
    """Ekranda seken robot."""

    def __init__(self):
        self.sifirla()

    def sifirla(self):
        self.x, self.y, self.vx, self.vy = 10.0, 3.0, 1.6, 0.6

    def ciz(self, img, d, t):
        self.x += self.vx
        self.y += self.vy
        if not 0 <= self.x <= W - 32:
            self.vx, self.x = -self.vx, min(max(self.x, 0), W - 32)
        if not 0 <= self.y <= H - 32:
            self.vy, self.y = -self.vy, min(max(self.y, 0), H - 32)
        img.paste(robot_resmi(), (int(self.x), int(self.y)))


class Kendi:
    """Kullanıcının çizdiği ya da GIF'ten yüklediği animasyon (animasyonum.gif); boşsa sıraya girmez."""
    EN_COK = 300  # kare

    def __init__(self):
        self.kareler, self.sureler = [], []
        self.sifirla()

    def sifirla(self):
        self.bas = time.monotonic()

    def yukle(self, yol):
        kareler, sureler = [], []
        with Image.open(yol) as gif:
            for kare in ImageSequence.Iterator(gif):
                sureler.append(max(kare.info.get("duration") or 100, 50) / 1000)
                kare = kare.convert("RGBA")
                zemin = Image.new("RGBA", kare.size, (0, 0, 0, 255))
                zemin.alpha_composite(kare)
                gri = zemin.convert("L")
                if gri.size != (W, H):  # LCD boyundaki kareler zaten tek renkli: titreştirme
                    gri = ImageOps.pad(ImageOps.autocontrast(gri), (W, H), Image.LANCZOS).convert("1").convert("L")
                kareler.append(gri.point(lambda v: 255 if v >= 128 else 0))
                if len(kareler) == self.EN_COK:
                    break
        self.ayarla(kareler, sureler)

    def ayarla(self, kareler, sureler):
        self.kareler, self.sureler = kareler, sureler
        self.sifirla()
        if kareler and self not in animasyonlar:
            animasyonlar.append(self)
        elif not kareler and self in animasyonlar:
            global secili_anim
            secili_anim = 0
            animasyonlar.remove(self)

    def kaydet(self):
        if self.kareler:
            self.kareler[0].save(ANIM_DOSYASI, save_all=True, append_images=self.kareler[1:], loop=0,
                                 duration=[round(s * 1000) for s in self.sureler])
        elif os.path.exists(ANIM_DOSYASI):
            os.remove(ANIM_DOSYASI)

    def ciz(self, img, d, t):
        kareler, sureler = self.kareler, self.sureler
        if not kareler:
            return
        an = (time.monotonic() - self.bas) % sum(sureler)
        for kare, sure in zip(kareler, sureler):
            an -= sure
            if an < 0:
                break
        img.paste(kare)


kendi_anim = Kendi()
animasyonlar = [AnalogSaat(), Plazma(), Matrix(), Kupler(), Ates(), Robot(), Yildizlar(), Hayat()]
secili_anim = 0


def sayfa_animasyon(img, d, t):
    animasyonlar[secili_anim].ciz(img, d, t)


# (çizim, ad, ikon, 3/4 tuşlarının işi)
SAYFALAR = [(sayfa_sistem, "Sistem", ikon_sistem, "3: Görev Yöneticisi   4: işlemler"),
            (sayfa_ses, "Ses", ikon_ses, "3: uygulama seç   4: kıs"),
            (sayfa_medya, "Medya", ikon_muzik, "3: oynat/duraklat   4: sonraki"),
            (sayfa_rgb, "RGB", ikon_rgb, "3: aşağı   4: seç"),
            (sayfa_hava, "Hava & Piyasa", ikon_hava, "3: yenile   4: 3 günlük"),
            (sayfa_haber, "Haberler", ikon_haber, "3: sonraki   4: tarayıcıda aç"),
            (sayfa_internet, "İnternet", ikon_internet, "3: ağ ayarları   4: OpenVPN"),
            (sayfa_oyun, "Oyun", ikon_oyun, "3: oyun modu   4: ayrıntı"),
            (sayfa_sayac, "Sayaç", ikon_sayac, "3: başlat/durdur   4: süre"),
            (sayfa_animasyon, "Animasyon", ikon_animasyon, "3: baştan   4: değiştir")]
SAYFA_NO = {s[0]: i for i, s in enumerate(SAYFALAR)}


def sayfa_acik(sayfa):
    return SAYFALAR[sayfa][1] not in ayarlar["gizli_sayfalar"]


def komsu_sayfa(sayfa, yon):
    """Gizli sayfaları atlayarak önceki (-1) ya da sonraki (1) sayfa."""
    return next(s for k in range(1, len(SAYFALAR) + 1) if sayfa_acik(s := (sayfa + yon * k) % len(SAYFALAR)))


def acik_hedef(hedef, sayfa):
    """Hedef gizlenmişse Haberler, o da gizliyse bulunulan sayfa, o da gizliyse sonraki açık sayfa."""
    return next((s for s in (hedef, SAYFA_NO[sayfa_haber], sayfa) if sayfa_acik(s)), komsu_sayfa(sayfa, 1))


def sayfa_etiketi(d, sayfa):
    """Sayfa değişince ortada beliren ikonlu ad etiketi (ters renk)."""
    _, ad, ikon, ipucu = SAYFALAR[sayfa]
    kw = int(max(FONT.getlength(ad) + 30, FONT_KUCUK.getlength(ipucu) + 12))
    x0 = (W - kw) // 2
    d.rounded_rectangle((x0 - 1, 3, x0 + kw + 1, 39), radius=5, fill=0)  # etiketin çevresini temizle
    d.rounded_rectangle((x0, 4, x0 + kw, 38), radius=4, fill=255)
    ikon(d, x0 + 6, 6, 0)
    yazi(d, (x0 + 25, 7), ad, renk=0)
    yazi(d, (x0 + (kw - FONT_KUCUK.getlength(ipucu)) // 2, 26), ipucu, FONT_KUCUK, renk=0)  # 3/4 tuşlarının işi


def acilis(img, d):
    img.paste(robot_resmi(), (22, 5))
    for metin, font, y in (("G510", FONT_BUYUK, 0), ("P A N E L", FONT, 28)):
        yazi(d, (105 - font.getlength(metin) // 2, y), metin, font)
    d.line((75, 26, 135, 26), fill=255)


def ciz(sayfa, t, etiket=False, acilista=False, bildirim=None, ses=None, kulaklik=None, ozet=None):
    """Sayfa ve üstündeki katmanlar: sayfa etiketi < kulaklık < ses göstergesi < bildirim; mikrofon sessizse köşe işareti."""
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # kenar yumuşatma yok: tek renkli ekranda net görünsün
    if acilista:
        acilis(img, d)
        return img
    if ozet:
        ozet_ciz(img, d, ozet)
    else:
        SAYFALAR[sayfa][0](img, d, t)
    if etiket:
        sayfa_etiketi(d, sayfa)
    if kulaklik:
        kulaklik_ciz(d, *kulaklik)
    if ses:
        ses_ciz(d, ses)
    if bildirim:
        bildirim_ciz(img, d, bildirim, t)
    if veri["mik_sessiz"]:
        mikrofon_isareti(d)
    return img


def sayfa_tusu(sayfa, tus):
    """tus: 2 = ekranın 3. tuşu, 3 = 4. tuşu."""
    global secili_anim
    sf = SAYFALAR[sayfa][0]
    if sf is sayfa_sistem:
        if tus == 2:
            try:
                os.startfile("taskmgr.exe")  # startfile: Görev Yöneticisi yönetici izni isterse Windows sorar
            except OSError as e:
                print("görev yöneticisi:", e)
        else:
            gorunum["sistem_detay"] = not gorunum["sistem_detay"]
            veri["islemler"] = []
    elif sf is sayfa_medya:
        komutlar.put("oynat" if tus == 2 else "sonraki")
    elif sf is sayfa_rgb:
        if tus == 2:
            gorunum["rgb_imlec"] = (rgb_imleci() + 1) % len(RGB_MODLAR)
        else:
            ayarlar["rgb_mod"] = rgb_imleci()
            ayar_kaydet()
    elif sf is sayfa_hava:
        if tus == 2:
            yenile.set()
        else:
            gorunum["hava_tahmin"] = not gorunum["hava_tahmin"]
    elif sf is sayfa_haber:
        if tus == 2:
            gorunum["haber_i"] += 1
            gorunum["haber_t"] = time.monotonic()
        elif (haber := secili_haber()) and haber[3].startswith(("https://", "http://")):
            webbrowser.open(haber[3])
    elif sf is sayfa_ses:
        satirlar = ses_satirlari()
        gorunum["ses_i"] = min(gorunum["ses_i"], len(satirlar) - 1)
        if tus == 2:
            gorunum["ses_i"] = (gorunum["ses_i"] + 1) % len(satirlar)
        else:  # 20'şer kısar, sıfırdan sonra 100'e döner
            _, ad, yuzde, _ = satirlar[gorunum["ses_i"]]
            ses_istek.put(("seviye", ad, 100 if yuzde <= 0 else max((yuzde - 1) // 20 * 20, 0)))
    elif sf is sayfa_sayac:
        if tus == 2:
            sayac_baslat_durdur(time.monotonic())
        else:
            sayac_sec((sayac["sec"] + 1) % len(SAYACLAR))
    elif sf is sayfa_internet:
        try:
            os.startfile("ms-settings:network-status" if tus == 2 else OPENVPN)
        except OSError as e:
            print("internet kısayolu:", e)
    elif sf is sayfa_oyun:
        if tus == 2:
            ayarlar["oyun_modu"] = not ayarlar["oyun_modu"]
            ayar_kaydet()
        else:
            gorunum["oyun_detay"] = not gorunum["oyun_detay"]
    elif sf is sayfa_animasyon:
        if tus == 2:
            animasyonlar[secili_anim].sifirla()
        else:
            animasyon_degistir()


def animasyonumu_goster():
    global secili_anim
    if kendi_anim in animasyonlar:
        secili_anim = animasyonlar.index(kendi_anim)
        kendi_anim.sifirla()


def animasyon_degistir():
    global secili_anim
    secili_anim = (secili_anim + 1) % len(animasyonlar)
    animasyonlar[secili_anim].sifirla()


# ---------- otomatik sayfa geçişleri ----------

class _SonGirdi(ctypes.Structure):
    _fields_ = [("boyut", ctypes.c_uint), ("zaman", ctypes.c_uint)]


def bosta_sure():
    """Klavye ya da fareye en son dokunulmasından bu yana geçen saniye."""
    g = _SonGirdi(ctypes.sizeof(_SonGirdi), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(g))
    return ((ctypes.windll.kernel32.GetTickCount() - g.zaman) & 0xFFFFFFFF) / 1000  # 49 günde bir başa sarar


def yeni_oto():
    return {"calan": False, "medya_son": -1e9, "manuel": -1e9, "anim": 0.0}


def otomatik_sayfa(simdi, sayfa, oto, medya, bosta, saniye, oyun=None):
    """Gösterilecek sayfa. saniye: saatin o anki saniyesi (0-59); oyun: tam ekran oyunun adı ya da None.
    Öncelik: oyun -> Oyun (tuş beklemesi dışında); medya çalmaya başladı -> Medya (tuş beklemesine bakmadan);
    LCD tuşuna yeni basıldıysa dokunma; medya çalıyor -> Medya; kullanıcı boşta -> Animasyon (dakikada bir
    değişir); medya yeni durduysa bekle; yoksa Haberler, her dakikanın sonunda 10 sn Hava ve 10 sn Sistem."""
    calan = bool(medya and medya[4])
    basladi, oto["calan"] = calan and not oto["calan"], calan  # aynı listede parça değişimi sayılmaz
    if calan:
        oto["medya_son"] = simdi
    elle = simdi - oto["manuel"] < MANUEL_SN
    if oyun and not elle:  # oyunda kumanda kullanılınca klavye "boşta" görünür: animasyona geçmesin
        return SAYFA_NO[sayfa_oyun]
    if basladi:
        return SAYFA_NO[sayfa_medya]
    if elle:
        return sayfa
    if calan:
        return SAYFA_NO[sayfa_medya]
    anim = SAYFA_NO[sayfa_animasyon]
    if ayarlar["bosta_dk"] and bosta >= ayarlar["bosta_dk"] * 60:
        if sayfa != anim:
            oto["anim"] = simdi
        elif simdi - oto["anim"] >= ANIM_DEGISIM_SN:
            animasyon_degistir()
            oto["anim"] = simdi
        return anim
    if simdi - oto["medya_son"] < MEDYA_BEKLE_SN:
        return sayfa
    if saniye >= 60 - ARA_SN:
        return SAYFA_NO[sayfa_sistem]
    if saniye >= 60 - 2 * ARA_SN:
        return SAYFA_NO[sayfa_hava]
    return SAYFA_NO[sayfa_haber]


# ---------- ana döngü ----------

def onizleme():
    ayarlar.update(VARSAYILAN_AYARLAR, sehir=ayarlar["sehir"])  # testler kullanıcının ayarlarına bağlı olmasın
    # ölçüm iş parçacığı ilk saniyede uyuyor: oturum ve sayaç testleri onunla yarışmasın diye en başta
    global OYUN_DOSYASI, ANIM_DOSYASI, oturum
    gercek_dosyalar, gecici = (OYUN_DOSYASI, ANIM_DOSYASI), tempfile.mkdtemp()
    OYUN_DOSYASI, ANIM_DOSYASI = os.path.join(gecici, "o.json"), os.path.join(gecici, "a.gif")
    veri.update(kare=(100, 60, 10), gpu=(70, 0, 0, 1, None), cpu_isi=65)
    oyun_takip(os.getpid(), "Deneme", 0)
    veri["kare"] = (50, 40, 20)
    oyun_takip(os.getpid(), "Deneme", 1)
    oyun_takip(None, None, 400)  # simge durumunda: oturum sürer
    assert oturum and not oyunlari_oku()
    oturum["pid"] = 0x7FFFFFF0  # kapandı
    oyun_takip(None, None, 700)
    k = oyunlari_oku()[0]
    assert oturum is None and (k["ad"], k["sure"], k["fps"], k["dusuk"], k["gpu"]) == ("Deneme", 700, 75, 50, 70), k
    oyun_takip(os.getpid(), "Kısa", 0)
    oturum["pid"] = 0x7FFFFFF0
    oyun_takip(None, None, 60)
    assert len(oyunlari_oku()) == 1 and sure_metni(5040) == "1 sa 24 dk"
    gorunum["ozet"] = None
    sayac_sec(0)
    sayac_baslat_durdur(10)
    assert sayac_kalan(70) == 240
    sayac_baslat_durdur(70)
    assert sayac_kalan(500) == 240 and sayac["bitis"] is None  # duraklatıldı
    sayac_baslat_durdur(500)
    sayac_tik(739)
    assert not bildirimler
    sayac_tik(740)
    assert bildirimler.pop()[0] == "Sayaç" and sayac["bitis"] is None and sayac_kalan(0) == 300
    sayac_sec(len(SAYACLAR) - 1)
    sayac_baslat_durdur(0)
    sayac_tik(1500)
    assert sayac["mola"] and sayac_kalan(1500) == 300 and "Mola" in bildirimler.pop()[1]
    sayac_tik(1800)
    assert not sayac["mola"] and sayac_kalan(1800) == 1500 and bildirimler.pop()
    sayac_sec(0)
    rgb["alarm"] = 0.0
    kareler = [Image.new("L", (W, H), 0) for _ in range(3)]
    for i, kare in enumerate(kareler):
        kare.putpixel((i, 0), 255)
    kendi_anim.ayarla(kareler, [0.1, 0.2, 0.3])
    kendi_anim.kaydet()
    kendi_anim.ayarla([], [])
    assert kendi_anim not in animasyonlar
    kendi_anim.yukle(ANIM_DOSYASI)
    assert kendi_anim in animasyonlar and [k.getpixel((i, 0)) for i, k in enumerate(kendi_anim.kareler)] == [255] * 3
    assert [round(s, 1) for s in kendi_anim.sureler] == [0.1, 0.2, 0.3]
    kendi_anim.ayarla([], [])
    kendi_anim.kaydet()
    assert not os.path.exists(ANIM_DOSYASI)
    shutil.rmtree(gecici)
    OYUN_DOSYASI, ANIM_DOSYASI = gercek_dosyalar
    onceki_kural, ayarlar["isik_kurallari"], veri["on"] = ayarlar["isik_kurallari"], [["oyun.exe", [1, 2, 3]]], "oyun.exe"
    assert rgb_hedef(0) == (1, 2, 3)
    veri["on"] = "baska.exe"
    assert kural_rengi() is None
    ayarlar["isik_kurallari"] = onceki_kural
    assert ses_adi("chrome.exe") == "Chrome" and ses_adi(None) == "Sistem sesleri"
    veri.update(ses=(40, False), sesler=[("Chrome", 55, False), ("Spotify", 80, True)])
    gorunum["ses_i"] = 1
    sayfa_tusu(SAYFA_NO[sayfa_ses], 3)
    assert ses_istek.get() == ("seviye", "Chrome", 40)
    assert temizle("Şarkı 😀🎵 ️ 中 ♪ Adı") == "Şarkı ♪ Adı", temizle("Şarkı 😀🎵 ️ 中 ♪ Adı")
    assert kaydirma_adimlari("kısa", W) == [0]
    assert kaynak_bul("Spotify.exe", "x") == "spotify" and kaynak_bul("foobar2000", "x") == "muzik"
    for metin, beklenen in (('Elon on X: "selam" / X - Google Chrome', "x"), ("(3) Ana sayfa / X - Opera", "x"),
                            ("Instagram - Microsoft Edge", "instagram"), ("Bir video / X - YouTube - Chrome", "youtube"),
                            ("xqc - Kick - Brave", "kick"), ("Firefox", None), ("AmazonVideo.PrimeVideo", "prime")):
        assert site_bul(metin) == beklenen, (metin, site_bul(metin))
    assert set(IKONLAR) >= {i for _, i in SITELER}
    gercek = globals()["pencere_basliklari"]
    try:
        globals()["pencere_basliklari"] = lambda: ["(1) Anasayfa / X - Google Chrome", "rapor - Word"]
        assert kaynak_bul("Chrome", "gönderi metni") == "x"
        globals()["pencere_basliklari"] = lambda: ["Anasayfa / X - Google Chrome", "Klip - YouTube - Google Chrome"]
        assert kaynak_bul("Chrome", "Klip") == "youtube" and kaynak_bul("Chrome", "başka") == "tarayici"
        globals()["pencere_basliklari"] = lambda: ["GitHub - Google Chrome"]  # YouTube çalarken başka sekmeye geçildi
        assert kaynak_bul("Chrome", "Klip") == "youtube"
        globals()["pencere_basliklari"] = lambda: ["Ana sayfa / X - Google Chrome"]
        assert kaynak_bul("Chrome", "Klip") == "youtube"  # öndeki X sekmesi ikonu değiştirmez
        _kaynaklar.clear()
    finally:
        globals()["pencere_basliklari"] = gercek
    for i, m in enumerate(RGB_MODLAR):
        if m[1] == "kapali":
            continue
        ayarlar["rgb_mod"] = i
        assert all(0 <= v <= 100 for v in rgb_hedef(12.3)), RGB_MODLAR[i]
    ayarlar["rgb_mod"] = next(i for i, m in enumerate(RGB_MODLAR) if m[1] == "yuk")
    veri["cpu"], veri["gpu"] = 0, None
    assert [round(v) for v in rgb_hedef(0)] == [0, 100, 0]  # boşta yeşil
    veri["cpu"] = 100
    assert [round(v) for v in rgb_hedef(0)] == [100, 0, 0]  # tam yükte kırmızı
    ayarlar["rgb_mod"] = next(i for i, m in enumerate(RGB_MODLAR) if m[1] == "gpu_isi")
    veri["gpu"] = (85, 0, 0, 1, None)
    assert [round(v) for v in rgb_hedef(0)] == [100, 0, 0]  # 85°C kırmızı
    ayarlar["rgb_mod"] = 0
    rgb["renk"] = list(rgb_hedef(4))  # önizlemede ışığa dokunulmaz; RGB sayfası örnek renkle çizilir
    assert hava_ikonu(0) == "gunes" and hava_ikonu(0, False) == "ay" and hava_ikonu(63) == "yagmur"
    assert hava_ikonu(95) == "firtina" and set(HAVA_IKONLARI) >= {hava_ikonu(k) for k in range(100)}
    assert sar("bir iki üç", FONT, W, 2) == ["bir iki üç"]
    uzun = sar("kelime " * 40, FONT, W, 2)
    assert len(uzun) == 2 and uzun[-1].endswith("…") and all(FONT.getlength(s) <= W for s in uzun)
    medya_s, rgb_s, anim_s = SAYFA_NO[sayfa_medya], SAYFA_NO[sayfa_rgb], SAYFA_NO[sayfa_animasyon]
    calan, duran = ("şarkı", "", 0, 100, True, "muzik"), ("şarkı", "", 0, 100, False, "muzik")
    oto = yeni_oto()
    tam = '{"USD":{"Alış":"1","Satış":"49,84"},"EUR":{"Satış":"55,69"},"gram-altin":{"Satış":"6.458,10"},"X":{"a":"b"}}'
    assert kur_oku(tam) == ("49,84", "55,69", "6.458,10")
    assert kur_oku(tam[:-12]) == ("49,84", "55,69", "6.458,10")  # sonu kesik JSON
    assert [met_kodu(m) for m in ("clearsky_night", "fair_day", "partlycloudy_day", "cloudy", "lightrain",
                                  "heavysnowshowers_day", "rainandthunder")] == [0, 1, 2, 3, 63, 85, 95]
    gun = dt.datetime(2026, 1, 5, 12).astimezone()  # pazartesi
    ornek = {"properties": {"timeseries": [
        {"time": (gun + dt.timedelta(hours=6 * k)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "data": {"instant": {"details": {"air_temperature": k, "wind_speed": 10}},
                  "next_6_hours": {"summary": {"symbol_code": "rain"}}}} for k in range(16)]}}
    simdiki, gunler = met_coz(ornek)
    assert simdiki == (0, "Yağmurlu", 1, 0, 36, "yagmur") and gunler[0] == ("Sal", 5, 2, "yagmur") and len(gunler) == 3
    assert ilk_calisan("test", lambda: 1 / 0, lambda: 7) == 7
    assert kare_ozeti([10000] * 99 + [50000]) == (20, 50) and kare_ozeti([10000]) == (100, 10)
    assert rtss_oku(0xFFFFFFF0) is None  # RTSS'in izlemediği işlem
    assert vpn_mi("Ethernet 2 TAP-Windows Adapter V9") and vpn_mi("OpenVPN Data Channel Offload") and not vpn_mi("Ethernet Realtek")
    assert hiz_metni(12_400_000) == "12,4 MB/s" and hiz_metni(3400) == "3 KB/s"
    onceki_gecmis = dict(pil_gecmisi)
    pil_gecmisi.update(ornekler=[[0, 60, 0]], devir={"bas": 0, "ilk": 80, "son": 40, "acik": 0, "sarjdan": True}, devirler=[], dolu=None)
    assert pil_olcekle((60, False, False)) == (60, False) and pil_olcekle((80, True, True)) == (100, True)
    pil_dolu_ogren(80)
    pil_dolu_ogren(80)  # eski kayıtlar yalnız bir kez çevrilir
    assert pil_gecmisi["ornekler"][0][1] == 75 and (pil_gecmisi["devir"]["ilk"], pil_gecmisi["devir"]["son"]) == (100, 50)
    assert pil_olcekle((60, False, False)) == (75, False) and pil_olcekle((93, True, False)) == (99, True) and pil_olcekle(None) is None
    pil_gecmisi.update(ornekler=[], devir=None, devirler=[], dolu=None)
    son, an = None, 1_000_000.0

    def pil_oynat(dakika, bas, bit, sarjda=False):  # 30 sn'de bir okuma
        nonlocal son, an
        for i in range(dakika * 2):
            pil = (round(bas + (bit - bas) * i / (dakika * 2)), sarjda)
            pil_takip(pil, an, son)
            son, an = (an, pil), an + 30
    pil_oynat(300, 80, 30)
    assert round(pil_gecmisi["devir"]["acik"] / 60) == 300 and not pil_gecmisi["devir"]["sarjdan"]
    veri["pil"] = (30, False)
    assert abs(pil_kalan() / 3600 - 3) < 0.1  # 5 saatte %50 -> %30 üç saat
    an += 36000  # kulaklık kapalıydı
    pil_oynat(10, 30, 30)
    assert round(pil_gecmisi["devir"]["acik"] / 60) == 309  # kapalı süre sayılmaz
    pil_oynat(60, 30, 100, True)
    assert len(pil_gecmisi["devirler"]) == 1 and pil_gecmisi["devir"] is None
    veri["pil"] = (100, True)
    assert pil_kalan() is None  # şarjdayken tahmin yok
    pil_oynat(20, 100, 97)
    veri["pil"] = (97, False)
    assert pil_gecmisi["devir"]["sarjdan"] and 9 < pil_kalan() / 3600 < 11  # yeni kullanım kısa: öncekinin hızı
    pil_oynat(300, 97, 47)
    pil_oynat(5, 90, 90)  # panel kapalıyken şarj edilmiş
    assert len(pil_gecmisi["devirler"]) == 2 and pil_gecmisi["devir"]["ilk"] == 90 and pil_gecmisi["devir"]["sarjdan"]
    assert pil_sagligi() is None and len(pil_gecmisi["ornekler"]) < 160
    pil_gecmisi["devirler"] = [{"bas": 0, "ilk": 100, "son": 50, "acik": s * 1800, "sarjdan": True} for s in (14, 14, 14, 12, 11, 10)]
    assert [round(v / 3600) for v in pil_sagligi()] == [14, 11]
    assert [tahmin_metni(v) for v in (60540, 4900, 100)] == ["17 sa", "1 sa 20 dk", "10 dk"]
    pil_gecmisi.update(onceki_gecmis)

    def sarj_oynat(*bolumler):  # (dakika, ilk %, son %, şarjda mı); 5 sn'de bir okuma, çıkan farklı sonuçlar
        durum, an, sonuclar = {"okuma": [], "cikis": None, "kesinti": [], "sorun": None}, 0, [None]
        for dakika, bas, bit, sarjda in bolumler:
            n = round(dakika * 12)
            for i in range(n):
                an += 5
                s = sarj_izle(durum, (round(bas + (bit - bas) * i / n), sarjda), an)
                if s != sonuclar[-1]:
                    sonuclar.append(s)
        return sonuclar
    assert sarj_oynat((120, 30, 95, True), (60, 95, 97, True)) == [None]  # normal şarj
    assert sarj_oynat((29, 57, 57, True)) == [None] and sarj_oynat((60, 57, 58, True)) == [None, "yükselmiyor"]
    assert sarj_oynat((60, 57, 57, True), (0.5, 54, 54, False), (40, 57, 90, True)) == [None, "yükselmiyor", None]  # kablo değişti
    assert sarj_oynat(*[(2, 57, 57, True), (0.2, 54, 54, False)] * 4, (1, 57, 57, True))[1] == "kesiliyor"
    assert sarj_oynat((60, 57, 57, True), (5, 54, 53, False))[-1] is None and sarj_oynat((90, 96, 96, True)) == [None]
    veri["pil"] = None
    import pencere
    assert pencere.tus_adlari("3: yenile   4: 3 günlük") == ("Yenile", "3 günlük") and pencere.tus_adlari("3: işlemler") == ("İşlemler", "")
    assert pencere.vurgu_rengi((0, 0, 0)) == pencere.YAZI and pencere.vurgu_rengi((100, 100, 100)) == "#ffffff"
    p = pencere.Pencere(sys.modules[__name__])  # açılıştaki gibi ölçümler henüz yokken kurulabilmeli
    veri.update(cpu_isi=54.0, mhz=4900.0, gpu=(60, 50, 1, 2, None), ag_hiz=(1e6, 0), gecikme=40, pil=(12, True), konum="İzmir")
    p.yenile()
    veri.update(cpu_isi=None, mhz=None, gpu=None, ag_hiz=None, gecikme=None, pil=None, konum=None)
    p.yenile()
    p.kok.destroy()
    onceki_gizli = ayarlar["gizli_sayfalar"]
    ayarlar["gizli_sayfalar"] = ["RGB", "Haberler"]
    rgb_no, net_s = SAYFA_NO[sayfa_rgb], SAYFA_NO[sayfa_internet]
    assert komsu_sayfa(net_s, -1) == SAYFA_NO[sayfa_hava] and komsu_sayfa(SAYFA_NO[sayfa_medya], 1) == SAYFA_NO[sayfa_hava]
    assert acik_hedef(rgb_no, net_s) == net_s and acik_hedef(rgb_no, rgb_no) == SAYFA_NO[sayfa_hava]
    ayarlar["gizli_sayfalar"] = [x[1] for x in SAYFALAR[1:]]
    assert komsu_sayfa(0, 1) == 0 and acik_hedef(4, 4) == 0  # tek açık sayfa
    ayarlar["gizli_sayfalar"] = onceki_gizli
    haber_s, hava_s, sistem_s = SAYFA_NO[sayfa_haber], SAYFA_NO[sayfa_hava], SAYFA_NO[sayfa_sistem]
    assert otomatik_sayfa(100, rgb_s, oto, None, 0, 5) == haber_s  # medya yok: ana sayfa haberler
    assert otomatik_sayfa(101, haber_s, oto, None, 0, 60 - 2 * ARA_SN - 1) == haber_s
    assert otomatik_sayfa(102, haber_s, oto, None, 0, 60 - 2 * ARA_SN) == hava_s  # dakika sonu: hava
    assert otomatik_sayfa(103, hava_s, oto, None, 0, 60 - ARA_SN) == sistem_s  # sonra sistem
    assert otomatik_sayfa(104, sistem_s, oto, None, 0, 0) == haber_s  # yeni dakika: haberlere dön
    assert otomatik_sayfa(117, haber_s, oto, calan, 0, 5) == medya_s  # medya başladı
    assert otomatik_sayfa(117 + MEDYA_BEKLE_SN - 1, medya_s, oto, duran, 0, 5) == medya_s  # durdu: biraz bekle
    assert otomatik_sayfa(117 + MEDYA_BEKLE_SN, medya_s, oto, duran, 0, 5) == haber_s
    assert otomatik_sayfa(150, haber_s, oto, None, BOSTA_SN, 5) == anim_s  # boşta
    oto["manuel"] = 160
    assert otomatik_sayfa(170, rgb_s, oto, None, 0, 5) == rgb_s  # elle seçim 60 sn korunur...
    assert otomatik_sayfa(171, rgb_s, oto, calan, 0, 5) == medya_s  # ...ama medya başlayınca yine geçer
    assert otomatik_sayfa(172, rgb_s, oto, calan, 0, 5) == rgb_s  # çalarken elle başka sayfaya geçilebilir
    assert otomatik_sayfa(221, rgb_s, oto, calan, 0, 5) == medya_s
    oyun_s = SAYFA_NO[sayfa_oyun]
    assert otomatik_sayfa(230, medya_s, oto, calan, BOSTA_SN, 5, "eldenring") == oyun_s  # oyun her şeyden önce
    oto["manuel"] = 240
    assert otomatik_sayfa(250, rgb_s, oto, None, 0, 5, "eldenring") == rgb_s  # elle seçim oyunda da korunur
    ayarlar["bosta_dk"] = 0
    assert otomatik_sayfa(400, haber_s, oto, None, 10 ** 6, 5) == haber_s  # boşta animasyon kapalı
    ayarlar["bosta_dk"] = VARSAYILAN_AYARLAR["bosta_dk"]
    assert surum_sayi("v1.10") > surum_sayi("1.3.1") > surum_sayi("v1.3") > surum_sayi("v1.2")
    assert surum_sayi("v" + SURUM) == surum_sayi(SURUM)
    assert pil_coz(bytes.fromhex("11ff070a0f4001")) == (67, False, False) and pil_coz(bytes.fromhex("11ff070a106803")) == (100, True, False)
    assert pil_coz(bytes.fromhex("11ff070a0f9807")) == (80, True, True)  # dolu
    durum = {"bagli": None, "kayip": 0, "pil": None, "uyari": 101}
    for pil, beklenen in (((67, False), None), (None, None), ((67, False), None),  # açılış ve tek kayıp sessiz
                          (None, None), (None, "Bağlantı koptu"), (None, None), ((66, False), "Kulaklık bağlandı"),
                          ((20, False), "Pil azaldı"), ((21, False), None), ((19, False), None), ((9, False), "Pil azaldı"),
                          ((9, False), None), ((30, True), "Şarj oluyor"), ((40, True), None), ((18, False), "Pil azaldı")):
        assert kulaklik_olayi(durum, pil) == beklenen, (pil, beklenen, durum)
    durum = {"bagli": None, "kayip": 0, "pil": None, "uyari": 101}
    assert [kulaklik_olayi(durum, p) for p in (None, None, (50, False))] == [None, None, "Kulaklık bağlandı"]
    assert pil_coz(bytes.fromhex("11ff070a0c0001")) == (0, False, False) and pil_coz(bytes(20)) is None and pil_coz(None) is None
    assert bildirim_rengi("WhatsApp") == BILDIRIM_RENKLERI["whatsapp"] and bildirim_rengi("Foo") == (100, 100, 100)
    assert tam_ekran_oyun() is None or isinstance(tam_ekran_oyun()[0], str)
    ikon = oyun_ikonu(r"C:\Windows\System32\notepad.exe")
    assert ikon is not None and ikon.size == (32, 32) and oyun_ikonu(r"C:\Windows\System32\notepad.exe") is ikon
    assert oyun_ikonu(r"C:\yok\olmayan.exe") is None
    assert oyun_anahtari("TslGame", None) == "pubg"  # hile koruması exe yolunu gizlese de adından
    assert oyun_anahtari("Game", r"D:\SteamLibrary\steamapps\common\OnimushaWotS\Game.exe") == "oni"
    assert oyun_anahtari("notepad", r"C:\Windows\System32\notepad.exe") is None
    import oyun_ikonlari
    for anahtar in oyun_ikonlari.IKONLAR:
        assert gomulu_ikon(anahtar).size == (32, 32), anahtar
    assert gomulu_ikon("pubg") is gomulu_ikon("pubg")
    veri["haberler"] = [("T", "K", f"haber {i}", "", None) for i in range(5)]
    gorunum.update(haber_i=0, haber_t=0.0, haber_son=0.0)
    def goster(bas, son):  # ana döngü gibi 0.1 sn'de bir çiz
        for k in range(round((son - bas) * 10) + 1):
            ciz(haber_s, bas + k / 10)

    goster(100, 104)  # 4 sn gösterildi, sonra 20 sn başka sayfa
    goster(124, 129.5)  # döndü: aynı haber ~6 sn daha sürer
    assert gorunum["haber_i"] == 0, gorunum
    goster(129.6, 131)
    assert gorunum["haber_i"] == 1, gorunum
    veri["haberler"] = []
    en_yogun_islemler()
    time.sleep(8)  # ölçüm, internet ve haber verisinin gelmesini bekle
    veri["islemler"] = en_yogun_islemler()
    assert 0 < len(veri["islemler"]) <= 3
    for _ in range(40):
        ciz(len(SAYFALAR) - 1, 0)
    resimler = [(f"{i + 1}_{s[1]}", ciz(i, time.monotonic())) for i, s in enumerate(SAYFALAR)]
    resimler += [(f"etiket_{s[1]}", ciz(i, time.monotonic(), etiket=True)) for i, s in enumerate(SAYFALAR)]
    resimler.append(("acilis", ciz(0, 0, acilista=True)))
    resimler.append(("bildirim", ciz(0, 0, bildirim=("WhatsApp", "Ahmet", "Akşam maça geliyor musun? Saat sekizde "
                                                                      "kapıda buluşalım, biletler bende."))))
    veri.update(ses=(40, False), sesler=[("Chrome", 55, False), ("Spotify", 80, True), ("Uzun adlı bir uygulama", 100, False)])
    resimler.append(("sayfa_ses", ciz(SAYFA_NO[sayfa_ses], 0)))
    gorunum["ses_i"] = 3
    resimler.append(("sayfa_ses2", ciz(SAYFA_NO[sayfa_ses], 0)))
    gorunum["ses_i"] = 0
    resimler.append(("sayac", ciz(SAYFA_NO[sayfa_sayac], 0)))
    resimler.append(("ozet", ciz(0, 0, ozet={"ad": "PUBG: Battlegrounds", "sure": 5040, "fps": 144, "dusuk": 98, "gpu": 71, "cpu": 78})))
    resimler.append(("ses", ciz(0, 0, ses=(63, False))))
    resimler.append(("ses_sessiz", ciz(0, 0, ses=(63, True))))
    for ad, pil in (("pil", (67, False)), ("pil_sarjda", (100, True))):
        veri["pil"] = pil
        resimler.append((ad, ciz(SAYFA_NO[sayfa_sistem], 5)))
    for ad, k in (("koptu", ("Bağlantı koptu", None)), ("baglandi", ("Kulaklık bağlandı", (67, False))),
                  ("azaldi", ("Pil: ~1 sa 20 dk", (9, False))), ("sarj", ("Şarj oluyor", (100, True)))):
        resimler.append((f"kulaklik_{ad}", ciz(SAYFA_NO[sayfa_haber], 0, kulaklik=k)))
    veri["mik_sessiz"] = True
    resimler.append(("mikrofon", ciz(SAYFA_NO[sayfa_haber], 0)))
    veri["mik_sessiz"] = False
    veri["oyun"] = "eldenring"
    resimler.append(("oyun_ikonsuz", ciz(SAYFA_NO[sayfa_oyun], 0)))
    veri["oyun_ikon"] = oyun_ikonu(r"C:\Program Files\Logitech Gaming Software\LCore.exe")
    resimler.append(("oyun_ikonlu", ciz(SAYFA_NO[sayfa_oyun], 0)))
    veri.update(kare=(144.2, 98.7, 6.9), oyun_basi=time.time() - 5040)
    resimler.append(("oyun_fps", ciz(SAYFA_NO[sayfa_oyun], 0)))
    gorunum["oyun_detay"] = True
    resimler.append(("oyun_ayrinti", ciz(SAYFA_NO[sayfa_oyun], 0)))
    veri["kare"] = None
    resimler.append(("oyun_ayrinti_fpssiz", ciz(SAYFA_NO[sayfa_oyun], 0)))
    gorunum["oyun_detay"] = False
    veri.update(ag_hiz=(123_400_000, 88_800_000), vpn=True, gecikme=None)
    resimler.append(("internet_yok", ciz(SAYFA_NO[sayfa_internet], 0)))
    veri["gecikme"], veri["ag_ip"] = 164, "192.168.100.100"
    resimler.append(("internet_dolu", ciz(SAYFA_NO[sayfa_internet], 0)))
    veri["oyun"] = veri["oyun_ikon"] = veri["oyun_basi"] = None
    for anahtar in ("sistem_detay", "hava_tahmin"):
        gorunum[anahtar] = True
        resimler.append((anahtar, ciz(SAYFA_NO[sayfa_sistem if anahtar == "sistem_detay" else sayfa_hava],
                                      time.monotonic())))
    for i, anim in enumerate(animasyonlar):
        anim.sifirla()
        sure = time.perf_counter()
        for kare in range(30):
            img = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(img)
            d.fontmode = "1"
            anim.ciz(img, d, kare * 0.1)
        print(f"{type(anim).__name__}: kare başına {(time.perf_counter() - sure) / 30 * 1000:.0f} ms")
        resimler.append((f"anim_{i + 1}_{type(anim).__name__}", img))
    for ad, sozluk in (("ikonlar", IKONLAR), ("hava_ikonlari", HAVA_IKONLARI)):
        img = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(img)
        d.fontmode = "1"
        for i, f in enumerate(sozluk.values()):
            f(d, (i % 8) * 20, (i // 8) * 22, 255)
        resimler.append((ad, img))
    for ad, img in resimler:
        assert img.size == (W, H) and len(img.tobytes()) == W * H
        img.resize((W * 4, H * 4), Image.NEAREST).save(f"onizleme_{ad}.png")
    print("önizlemeler kaydedildi; konum:", veri["konum"], "| tahmin:", veri["tahmin"], "| işlemler:", veri["islemler"])


def kayda_yonlendir():
    """Konsolsuz çalışırken (pythonw / exe) çıktı ve hatalar kaybolmasın: exe'nin yanındaki kayıt dosyasına yaz."""
    if sys.stdout is not None:
        return
    try:
        if os.path.getsize(KAYIT_DOSYASI) > 1_000_000:  # büyümesin
            os.replace(KAYIT_DOSYASI, KAYIT_DOSYASI + ".eski")
    except OSError:
        pass
    sys.stdout = sys.stderr = open(KAYIT_DOSYASI, "a", encoding="utf-8", buffering=1)
    print(f"--- {dt.datetime.now():%Y-%m-%d %H:%M:%S} başladı ---")


def tepsi_resmi():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, 63, 63), radius=12, fill=(22, 22, 28, 255))
    img.paste((240, 240, 240, 255), (8, 8), robot_resmi().resize((48, 48), Image.NEAREST))
    return img


def guncelleme_tikla():
    def is_():  # indirme uzun sürebilir: menü ve pencere donmasın
        try:
            if veri["guncelleme"]:
                guncelle()
            else:
                guncelleme_denetle()
                if not veri["guncelleme"]:
                    bildirimler.append(("G510 Panel", "Güncelleme yok", f"v{SURUM} en son sürüm."))
            tepsi.update_menu()
        except Exception as e:
            print("güncelleme:", e)
            bildirimler.append(("G510 Panel", "Güncelleme başarısız", str(e)))
    threading.Thread(target=is_, daemon=True).start()


def tepsi_baslat():
    """Bildirim alanı simgesi: ayarlar, güncelleme, kayıt dosyası, yeniden başlatma ve çıkış."""
    import pystray
    from pystray import Menu, MenuItem as Oge

    def kaydet(simge):
        ayar_kaydet()
        simge.update_menu()  # tik işaretleri yenilensin

    def ac_kapa(ad, anahtar):
        def degistir(simge, oge):
            ayarlar[anahtar] = not ayarlar[anahtar]
            kaydet(simge)
        return Oge(ad, degistir, checked=lambda oge: ayarlar[anahtar])

    def secenek(ad, anahtar, deger):
        def sec(simge, oge):
            ayarlar[anahtar] = deger
            kaydet(simge)
        return Oge(ad, sec, checked=lambda oge: ayarlar[anahtar] == deger, radio=True)

    def kaydi_ac(simge, oge):
        if os.path.exists(KAYIT_DOSYASI):
            os.startfile(KAYIT_DOSYASI)

    def kapat(yeniden):
        def f(simge, oge):
            if yeniden:
                yeniden_baslat.set()
            cikis.set()
        return f

    simge = pystray.Icon("G510 Panel", tepsi_resmi(), f"G510 Panel v{SURUM}", Menu(
        Oge(f"G510 Panel v{SURUM}", lambda s, o: None, enabled=False),
        Oge("Kontrol penceresi", pencere_goster, default=True),  # default: simgeye tıklayınca
        Menu.SEPARATOR,
        ac_kapa("Otomatik sayfa geçişi", "otomatik"),
        ac_kapa("Oyun modu", "oyun_modu"),
        ac_kapa("Bildirimler", "bildirim"),
        Oge("Boştayken animasyon", Menu(*(secenek(f"{dk} dk sonra" if dk else "Kapalı", "bosta_dk", dk)
                                          for dk in (0, 1, 3, 5, 10)))),
        Oge("RGB modu", Menu(*(secenek(m[0], "rgb_mod", i) for i, m in enumerate(RGB_MODLAR)))),
        Menu.SEPARATOR,
        Oge(lambda oge: f"Güncelle: {veri['guncelleme'][0]}" if veri["guncelleme"] else "Güncellemeleri denetle",
            lambda simge, oge: guncelleme_tikla()),
        Oge("Kayıt dosyasını aç", kaydi_ac),
        Oge("Yeniden başlat", kapat(True)),
        Oge("Çıkış", kapat(False))))
    threading.Thread(target=simge.run, daemon=True).start()
    return simge


# ---------- kontrol penceresi (pencere.py; tepsi simgesine ya da exe'ye çift tıklayınca) ----------
# adlı olay: ikinci kez başlatılan exe de çalışan kopyanın penceresini açtırabilir
pencere_olayi = _k32.CreateEventW(None, False, False, "G510PanelPencere")


def pencere_goster(*_):
    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # çalışan kopya pencereyi öne getirebilsin
    _k32.SetEvent(pencere_olayi)


def pencere_dongusu():
    """İlk açılışa kadar bekler; Tk o zamana dek yüklenmez. Pencere kurulamazsa sonraki tıklamada yeniden dener."""
    while True:
        _k32.WaitForSingleObject(pencere_olayi, 0xFFFFFFFF)
        try:
            import pencere
            pencere.calistir(sys.modules[__name__])
        except Exception as e:
            print("pencere açılamadı:", type(e).__name__, e)
            bildirimler.append(("G510 Panel", "Pencere açılamadı", str(e)))


def yeni_exe_sil():
    """Güncellemeden kalan indirme dosyası; güncelleyici kapanınca silinebilir."""
    yol = os.path.join(KLASOR, "G510 Panel.yeni.exe")
    for _ in range(60):
        try:
            if os.path.exists(yol):
                os.remove(yol)
            return
        except OSError:
            time.sleep(1)


def main():
    kayda_yonlendir()
    if "--guncelleme-bitir" in sys.argv:
        return guncellemeyi_bitir(sys.argv[sys.argv.index("--guncelleme-bitir") + 1])
    ayar_yukle()
    if os.path.exists(ANIM_DOSYASI):
        try:
            kendi_anim.yukle(ANIM_DOSYASI)
        except Exception as e:  # bozuk dosya açılışı engellemesin
            print("animasyonum.gif okunamadı:", e)
    for f in (olcum_dongusu, internet_dongusu, medya_dongusu, haber_dongusu, gecikme_dongusu):
        threading.Thread(target=f, daemon=True).start()
    if "--onizleme" in sys.argv:
        return onizleme()

    # tek kopya; yeniden başlatma ya da güncellemede eski kopyanın kapanmasını bekler
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    for _ in range(40):
        kilit = k32.CreateMutexW(None, False, "G510PanelTekKopya")
        if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            break
        k32.CloseHandle(kilit)
        if "--gizli" not in sys.argv:  # kullanıcı exe'yi yeniden açtı: çalışan kopyanın penceresini göster
            return pencere_goster()
        time.sleep(0.5)
    else:
        sys.exit("G510 Panel zaten çalışıyor.")
    for f in (rgb_dongusu, bildirim_dongusu, ses_dongusu, pil_dongusu, guncelleme_dongusu, yeni_exe_sil, pencere_dongusu):
        threading.Thread(target=f, daemon=True).start()
    global tepsi
    simge = tepsi = tepsi_baslat()
    if "--gizli" not in sys.argv:  # Windows açılışındaki kısayol --gizli ile başlatır
        pencere_goster()

    lcd = ctypes.WinDLL(DLL)
    lcd.LogiLcdInit.restype = lcd.LogiLcdIsButtonPressed.restype = ctypes.c_bool
    for _ in range(30):  # bilgisayar açılırken LGS henüz hazır olmayabilir
        if lcd.LogiLcdInit(ctypes.c_wchar_p("G510 Panel"), 1):  # 1 = tek renkli LCD
            break
        if cikis.wait(10):
            break
    else:
        simge.stop()
        sys.exit("LCD'ye bağlanılamadı: Logitech Gaming Software açık mı?")
    baslangic, etiket_bitis, menu_guncel = time.monotonic(), 0, False
    sayfa, onceki, oto = 0, [False] * 4, yeni_oto()
    try:
        while not cikis.is_set():
            simdi = time.monotonic()
            basili = [lcd.LogiLcdIsButtonPressed(b) for b in BTN]
            yeni = [b and not o for b, o in zip(basili, onceki)]  # yalnız basıldığı an
            onceki = basili
            while not pencere_istek.empty():  # kontrol penceresinden
                tur, n = pencere_istek.get()
                if tur == "tus":
                    yeni[n] = True
                else:
                    if tur == "anim":
                        animasyonumu_goster()
                        n = SAYFA_NO[sayfa_animasyon]
                    sayfa, oto["manuel"], etiket_bitis = n, simdi, simdi + 2
                    gorunum["cizim"] = None
            if any(yeni):
                oto["manuel"] = simdi
                if gorunum["cizim"] is not None:  # tuş önce çizimi kapatır
                    gorunum["cizim"], yeni = None, [False] * 4
                elif gorunum["ozet"]:
                    gorunum["ozet"], yeni = None, [False] * 4
                elif gorunum["bildirim"]:  # tuş önce bildirimi kapatır
                    gorunum["bildirim"], yeni = None, [False] * 4
            if gorunum["bildirim"] and simdi >= gorunum["bildirim"][3]:
                gorunum["bildirim"] = None
            if gorunum["ozet"] and simdi >= gorunum["ozet"][1]:
                gorunum["ozet"] = None
            sayac_tik(simdi)
            if not gorunum["bildirim"] and bildirimler:
                b = bildirimler.popleft()
                gorunum["bildirim"] = (*b, simdi + BILDIRIM_SN)
                rgb["flas"] = (bildirim_rengi(b[0]), max(simdi + 2.5, rgb["alarm"]))
            if veri["guncelleme"] and not menu_guncel:
                simge.update_menu()
                menu_guncel = True
            if yeni[0] or yeni[1]:
                sayfa = komsu_sayfa(sayfa, 1 if yeni[1] else -1)
                etiket_bitis = simdi + 2  # tuş ipuçları okunabilsin
                gorunum["rgb_imlec"] = None
            for tus in (2, 3):
                if yeni[tus]:
                    sayfa_tusu(sayfa, tus)
            if ayarlar["otomatik"]:
                hedef = otomatik_sayfa(simdi, sayfa, oto, veri["medya"] if sayfa_acik(SAYFA_NO[sayfa_medya]) else None,
                                       bosta_sure() if sayfa_acik(SAYFA_NO[sayfa_animasyon]) else 0, dt.datetime.now().second,
                                       veri["oyun"] if ayarlar["oyun_modu"] and sayfa_acik(SAYFA_NO[sayfa_oyun]) else None)
                hedef = acik_hedef(hedef, sayfa)
                if hedef != sayfa:
                    if hedef in (SAYFA_NO[sayfa_medya], SAYFA_NO[sayfa_oyun]):
                        etiket_bitis = simdi + 2
                    sayfa = hedef
            elif not sayfa_acik(sayfa):
                sayfa = komsu_sayfa(sayfa, 1)
            gorunum["sayfa"] = sayfa
            k = gorunum["kulaklik"]
            img = ciz(sayfa, simdi, etiket=simdi < etiket_bitis, acilista=simdi - baslangic < 2,
                      bildirim=gorunum["bildirim"], ses=veri["ses"] if simdi < gorunum["ses_bitis"] else None,
                      kulaklik=k[:2] if k and simdi < k[2] else None,
                      ozet=gorunum["ozet"] and gorunum["ozet"][0])
            gorunum["lcd"] = img
            if gorunum["cizim"] is not None:
                img = gorunum["cizim"]
            lcd.LogiLcdMonoSetBackground((ctypes.c_ubyte * (W * H)).from_buffer_copy(img.tobytes()))
            lcd.LogiLcdUpdate()
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        lcd.LogiLcdShutdown()
        rgb_kapat()
        simge.stop()
        if yeniden_baslat.is_set():
            exe_baslat(sys.executable, *([] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)]), "--gizli")
    os._exit(0)  # Tk'nin ana iş parçacığında silinmesini önler (pencere_dongusu)


if __name__ == "__main__":
    main()
