"""Kontrol penceresi: canlı LCD, sayfalar, ses, ışık, çizim, sayaç, oyun geçmişi, kulaklık pili, G tuşları ve ayarlar (g510_panel.py'den açılır).

Ölçüler mantıksal birimdir: LCD görüntüsü tam 548 birim, bir LCD pikseli tam sayı ekran pikseli olacak şekilde ölçeklenir.
Tk nesneleri başka iş parçacığında silinirse uygulamayı çökertir: pencere kapatılınca yalnız gizlenir, hiç yok edilmez.
"""
import colorsys
import ctypes
import os
import re
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

ZEMIN, TUS, TUS_USTU, CIZGI = "#151515", "#242322", "#33312f", "#2d2c2a"
YAZI, SOLUK, ALARM = "#eceae6", "#97938c", "#ff5a4f"
KENAR, EN, BOY = 32, 548, 812  # kenar boşluğu, içerik (LCD) genişliği, pencere boyu
LCD_Y, TUS_Y, PIL_Y, SEKME_Y, IC_Y = 26, 189, 240, 314, 362
SEKMELER = ("Durum", "Sayfalar", "Ses", "Işık", "Çizim", "Sayaç", "Oyunlar", "Kulaklık", "Tuşlar", "Ayarlar")
CIZIM = SEKMELER.index("Çizim")
GECMIS = 90  # grafikte saklanan ölçüm (sn)


def onaltilik(rgb):
    return "#%02x%02x%02x" % tuple(round(min(max(v, 0), 100) * 2.55) for v in rgb)


def vurgu_rengi(rgb):
    """Klavye ışığının ekrandaki karşılığı: koyu zeminde okunacak parlaklığa çekilir, ışık kapalıysa kırık beyaz."""
    if max(rgb) < 3:
        return YAZI
    h, s, _ = colorsys.rgb_to_hsv(*(v / 100 for v in rgb))
    r, g, b = colorsys.hsv_to_rgb(h, s, 1)
    isik = 0.2126 * r + 0.7152 * g + 0.0722 * b
    pay = max(0, 0.42 - isik)  # koyu mavi/kırmızı beyaza doğru açılır
    return onaltilik([(v + (1 - v) * pay) * 100 for v in (r, g, b)])


def tus_adlari(ipucu):
    """"3: yenile   4: 3 günlük" -> ("Yenile", "3 günlük")"""
    adlar = dict(re.findall(r"([34]): (.+?)(?=\s{2,}|$)", ipucu))
    return tuple((a[:1].replace("i", "İ").upper() + a[1:]) if (a := adlar.get(n, "")) else "" for n in "34")


class Pencere:
    def __init__(self, g):
        self.g = g
        u = self.u = ctypes.windll.user32
        u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetThreadDpiAwarenessContext(-2)  # sistem ölçeği: 4K'da net; oyun algılaması (diğer iş parçacıkları) etkilenmez
        self.k = max(round(u.GetDpiForSystem() / 96 * EN / g.W), 2)  # bir LCD pikselinin ekrandaki kenarı
        self.olcek = self.k * g.W / EN
        self.kok = tk.Tk(className="G510Panel")
        self.kok.withdraw()
        self.kok.title("G510 Panel")
        self.kok.configure(bg=ZEMIN)
        self.kok.resizable(False, False)
        self.resimler = [ImageTk.PhotoImage(g.tepsi_resmi(), master=self.kok)]
        self.kok.iconphoto(True, self.resimler[0])
        self.c = tk.Canvas(self.kok, width=self.o(EN + 2 * KENAR), height=self.o(BOY), bg=ZEMIN, highlightthickness=0)
        self.c.pack()
        self.sekme, self.vurgu, self.lcd_son = 0, YAZI, None
        self.gecmis = {ad: deque(maxlen=GECMIS) for ad in ("cpu", "gpu", "ram", "ag")}
        self.vurgulu = []  # rengi klavye ışığını izleyen öğeler
        self.yenileyiciler = {}  # sekme etiketi -> saniyede bir (yalnız sekme açıkken) çalışan güncellemeler
        self.kareler = []  # çizilen animasyonun kareleri
        self.menu = tk.Menu(self.kok, tearoff=0, bg=TUS, fg=YAZI, activebackground=TUS_USTU, activeforeground=YAZI,
                            relief="flat", font=("Segoe UI", -self.o(13)))
        self.ust_kisim()
        for i, kur in enumerate((self.durum, self.sayfalar, self.ses, self.isik, self.cizim, self.sayac, self.oyunlar, self.kulaklik,
                                 self.tuslar_sekmesi, self.ayarlar)):
            self.etiket = f"s{i}"
            kur()
        self.sekme_sec(0)
        self.kok.protocol("WM_DELETE_WINDOW", self.kok.withdraw)
        self.kok.bind("<Escape>", lambda e: self.kok.withdraw())
        alan = g._Dikdortgen()  # winfo_screenwidth ölçekli ekranda yanlış değer veriyor
        u.SystemParametersInfoW(0x30, 0, ctypes.byref(alan), 0)  # SPI_GETWORKAREA
        self.kok.geometry(f"+{(alan.sol + alan.sag - self.o(EN + 2 * KENAR)) // 2}"
                          f"+{max((alan.ust + alan.alt - self.o(BOY + 40)) // 2, alan.ust)}")

    # ---------- çizim yardımcıları ----------
    etiket = "hep"

    def o(self, v):
        return round(v * self.olcek)

    def dik(self, x, y, w, h, renk, cerceve=None):
        return self.c.create_rectangle(self.o(x), self.o(y), self.o(x + w), self.o(y + h), fill=renk,
                                       outline=cerceve or "", width=self.o(1) if cerceve else 0, tags=self.etiket)

    def yaz(self, x, y, metin="", boy=14, renk=YAZI, yon="w", kalin=False, rakam=False):
        # Bahnschrift: Windows'la gelen DIN yazısı, yalnız sayılarda
        yazitipi = ("Bahnschrift" if rakam else "Segoe UI Semibold" if kalin else "Segoe UI", -self.o(boy))
        return self.c.create_text(self.o(x), self.o(y), text=metin, fill=renk, anchor=yon, font=yazitipi, tags=self.etiket)

    def izle(self, f):
        self.yenileyiciler.setdefault(self.etiket, []).append(f)

    def resim(self, x, y, img, yon="nw"):
        self.resimler.append(ImageTk.PhotoImage(img, master=self.kok))
        return self.c.create_image(self.o(x), self.o(y), image=self.resimler[-1], anchor=yon, tags=self.etiket)

    def cizgi(self, y):
        self.dik(KENAR, y, EN, 1, CIZGI)

    def tikla(self, ogeler, is_, zemin=None):
        """Öğelere tıklama; zemin verilirse fare üstündeyken açılır."""
        for i in ogeler:
            self.c.tag_bind(i, "<Button-1>", lambda e: is_())
            self.c.tag_bind(i, "<Enter>", lambda e: (self.c.configure(cursor="hand2"),
                                                     zemin and self.c.itemconfigure(zemin, fill=TUS_USTU)))
            self.c.tag_bind(i, "<Leave>", lambda e: (self.c.configure(cursor=""),
                                                     zemin and self.c.itemconfigure(zemin, fill=TUS)))

    def dugme(self, x, y, w, metin, is_, h=32):
        z = self.dik(x, y, w, h, TUS)
        m = self.yaz(x + w / 2, y + h / 2, metin, 13, yon="center")
        self.tikla((z, m), is_, z)
        return m

    def anahtar(self, y, oku, degistir):
        """Sağda açma/kapama anahtarı."""
        x = KENAR + EN - 38
        yol, top = self.dik(x, y - 9, 38, 18, CIZGI), self.dik(x + 3, y - 6, 12, 12, SOLUK)

        def yenile():
            acik = oku()
            self.c.itemconfigure(yol, fill=self.vurgu if acik else CIZGI)
            self.c.itemconfigure(top, fill=ZEMIN if acik else SOLUK)
            sol = x + (23 if acik else 3)
            self.c.coords(top, self.o(sol), self.o(y - 6), self.o(sol + 12), self.o(y + 6))

        self.tikla((yol, top), lambda: (degistir(), self.yenile()))
        self.izle(yenile)

    def giris(self, x, y, w, is_):
        zemin = self.dik(x, y, w, 32, TUS, TUS)
        kutu = tk.Entry(self.kok, bg=TUS, fg=YAZI, insertbackground=YAZI, relief="flat", font=("Segoe UI", -self.o(14)),
                        highlightthickness=0)
        self.c.create_window(self.o(x + 10), self.o(y + 3), window=kutu, anchor="nw", width=self.o(w - 20),
                             height=self.o(26), tags=self.etiket)
        kutu.bind("<FocusIn>", lambda e: self.c.itemconfigure(zemin, outline=SOLUK))
        kutu.bind("<FocusOut>", lambda e: self.c.itemconfigure(zemin, outline=TUS))
        kutu.bind("<Return>", lambda e: is_())
        return kutu

    def ayarla(self, **yeni):
        self.g.ayarlar.update(yeni)
        self.g.ayar_kaydet()
        if self.g.tepsi:
            self.g.tepsi.update_menu()  # tepsi menüsündeki tikler
        self.yenile()

    # ---------- her sekmede görünen üst kısım ----------
    def ust_kisim(self):
        g = self.g
        self.dik(KENAR - 6, LCD_Y - 6, EN + 12, 159, "#0b0b0b")
        self.lcd_foto = ImageTk.PhotoImage("RGB", (g.W * self.k, g.H * self.k), master=self.kok)
        lcd = self.c.create_image(self.o(KENAR), self.o(LCD_Y), image=self.lcd_foto, anchor="nw")
        izgara = Image.new("L", (g.W * self.k, g.H * self.k), 255)  # LCD pikselleri arasındaki ince boşluk
        d = ImageDraw.Draw(izgara)
        for i in range(max(g.W, g.H)):
            d.line((i * self.k, 0, i * self.k, izgara.height), fill=195)
            d.line((0, i * self.k, izgara.width, i * self.k), fill=195)
        self.izgara = izgara.convert("RGB")
        self.kalem_son = None
        self.c.tag_bind(lcd, "<Enter>", lambda e: self.c.configure(cursor="pencil" if self.sekme == CIZIM else ""))
        self.c.tag_bind(lcd, "<Leave>", lambda e: self.c.configure(cursor=""))
        for dugme, renk in ((1, 255), (3, 0)):
            self.c.tag_bind(lcd, f"<Button-{dugme}>", lambda e, r=renk: self.kalem(e, r, True))
            self.c.tag_bind(lcd, f"<B{dugme}-Motion>", lambda e, r=renk: self.kalem(e, r))
        w = (EN - 24) / 4
        self.tuslar = [self.dugme(KENAR + i * (w + 8), TUS_Y, w, "", lambda i=i: g.pencere_istek.put(("tus", i)), 30)
                       for i in range(4)]
        # kulaklık pili
        self.pil_yuzde = self.yaz(KENAR - 2, PIL_Y + 28, "", 46, rakam=True)
        self.yaz(KENAR + 118, PIL_Y + 15, "G533 kulaklık", 14, kalin=True)
        self.pil_durum = self.yaz(KENAR + EN, PIL_Y + 15, "", 13, SOLUK, "e")
        w = (EN - 118 + 3) / 25
        self.pil_bolme = [self.dik(KENAR + 118 + i * w, PIL_Y + 32, w - 3, 14, CIZGI) for i in range(25)]
        # sekmeler
        x, self.sekme_yazi, self.sekme_yer = KENAR, [], []
        for i, ad in enumerate(SEKMELER):
            m = self.yaz(x, SEKME_Y + 14, ad, 14, kalin=True)
            sol, _, sag, _ = self.c.bbox(m)
            self.sekme_yazi.append(m)
            self.sekme_yer.append((sol, sag))
            self.tikla((m,), lambda i=i: self.sekme_sec(i))
            x = sag / self.olcek
        bosluk = (EN + KENAR - x) / (len(SEKMELER) - 1)  # sekmeler LCD genişliğine yayılır
        for i, m in enumerate(self.sekme_yazi):
            self.c.move(m, self.o(i * bosluk), 0)
            self.sekme_yer[i] = tuple(k + self.o(i * bosluk) for k in self.sekme_yer[i])
        self.cizgi(SEKME_Y + 32)
        self.sekme_alt = self.dik(0, 0, 1, 1, YAZI)
        self.vurgulu.append(self.sekme_alt)

    def sekme_sec(self, i):
        self.sekme = i
        for j, m in enumerate(self.sekme_yazi):
            self.c.itemconfigure(m, fill=YAZI if i == j else SOLUK)
            self.c.itemconfigure(f"s{j}", state="normal" if i == j else "hidden")
        sol, sag = self.sekme_yer[i]
        self.c.coords(self.sekme_alt, sol, self.o(SEKME_Y + 31), sag, self.o(SEKME_Y + 33))
        self.kok.focus_set()
        self.g_atamalar = None  # Tuşlar sekmesi her açılışta profili yeniden okusun
        self.yenile()

    # ---------- sekmeler ----------
    def durum(self):
        g, v = self.g, self.g.veri

        def cpu():
            ek = [f"{v['cpu_isi']:.0f} °C"] if v["cpu_isi"] is not None else []
            if v["mhz"]:
                ek.append(f"{v['mhz'] / 1000:.1f} GHz".replace(".", ","))
            return f"%{v['cpu']:.0f}", " · ".join(ek), v["cpu"] >= 90

        def gpu():
            if not (x := v["gpu"]):
                return "–", "NVIDIA kartı bulunamadı", False
            return f"%{x[1]:.0f}", f"{x[0]:.0f} °C" + (f" · {x[4]:.0f} W" if x[4] is not None else ""), x[0] >= 85

        def ram():
            return f"%{v['ram']:.0f}", f"Disk C: %{v['disk']:.0f} dolu", v["ram"] >= 90 or v["disk"] >= 95

        def ag():
            inen, giden = v["ag_hiz"] or (0, 0)
            ping = f"{v['gecikme']:.0f} ms" if v["gecikme"] is not None else "bağlantı yok"
            return g.hiz_metni(inen), f"↑ {g.hiz_metni(giden)} · {ping}", v["gecikme"] is None

        for i, (ad, anahtar, oku) in enumerate((("İşlemci", "cpu", cpu), ("Ekran kartı", "gpu", gpu), ("Bellek", "ram", ram),
                                                ("İnternet", "ag", ag))):
            y = IC_Y + i * 76
            if i:
                self.cizgi(y - 8)
            self.yaz(KENAR, y + 12, ad, 13, SOLUK)
            deger = self.yaz(KENAR, y + 39, "", 26, rakam=True)
            alt = self.yaz(KENAR + EN, y + 12, "", 13, SOLUK, "e")
            egri = self.c.create_line(0, 0, 1, 1, fill=SOLUK, width=self.o(1.5), tags=self.etiket)

            def yenile(y=y, anahtar=anahtar, oku=oku, deger=deger, alt=alt, egri=egri):
                buyuk, kucuk, alarm = oku()
                self.c.itemconfigure(deger, text=buyuk, fill=ALARM if alarm else YAZI)
                self.c.itemconfigure(alt, text=kucuk)
                d = self.gecmis[anahtar]
                tavan = 100 if anahtar != "ag" else max(max(d, default=0), 100_000)
                noktalar = [(self.o(KENAR + EN - (len(d) - 1 - n) * 340 / (GECMIS - 1)), self.o(y + 56 - 32 * min(x / tavan, 1)))
                            for n, x in enumerate(d)]
                if len(noktalar) > 1:
                    self.c.coords(egri, *(k for nokta in noktalar for k in nokta))
            self.izle(yenile)

    def sayfalar(self):
        g = self.g
        for i, (_, ad, ikon, _) in enumerate(g.SAYFALAR):
            y = IC_Y + i * 34
            if i:
                self.cizgi(y - 1)
            zemin = self.dik(KENAR, y, EN - 60, 33, ZEMIN)  # satırın tıklanan alanı
            r = Image.new("L", (16, 16), 0)
            ikon(ImageDraw.Draw(r), 0, 0, 255)
            kat = max(round(20 * self.olcek / 16), 1)
            oge = self.resim(KENAR, y + 16.5, ImageOps.colorize(r.resize((16 * kat, 16 * kat), Image.NEAREST), ZEMIN, YAZI), "w")
            m = self.yaz(KENAR + 36, y + 16, ad, 14)
            isaret = self.yaz(KENAR + EN - 60, y + 16, "", 13, SOLUK, "e")
            for x in (zemin, oge, m, isaret):
                self.c.tag_bind(x, "<Button-1>", lambda e, i=i: self.sayfa_goster(i))
                self.c.tag_bind(x, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
                self.c.tag_bind(x, "<Leave>", lambda e: self.c.configure(cursor=""))
            self.anahtar(y + 16, lambda i=i: g.sayfa_acik(i), lambda i=i: self.sayfa_ac_kapa(i))

            def yenile(i=i, m=m, isaret=isaret):
                self.c.itemconfigure(m, fill=YAZI if g.sayfa_acik(i) else SOLUK)
                self.c.itemconfigure(isaret, text="ekranda" if g.gorunum["sayfa"] == i else "")
            self.izle(yenile)

    def sayfa_goster(self, i):
        if not self.g.sayfa_acik(i):
            self.sayfa_ac_kapa(i)
        self.g.pencere_istek.put(("sayfa", i))

    def sayfa_ac_kapa(self, i):
        gizli = set(self.g.ayarlar["gizli_sayfalar"]) ^ {self.g.SAYFALAR[i][1]}
        if len(gizli) < len(self.g.SAYFALAR):  # en az bir sayfa açık kalmalı
            self.ayarla(gizli_sayfalar=sorted(gizli))

    def isik(self):
        g = self.g
        self.yaz(KENAR, IC_Y + 6, "Kendi rengin", 13, SOLUK)
        w, h = self.o(EN), self.o(88)
        ton = Image.linear_gradient("L").rotate(90).resize((w, h))  # soldan sağa ton
        doygun = Image.linear_gradient("L").resize((w, h))  # üstte beyaz, altta tam renk
        self.resimler.append(ImageTk.PhotoImage(Image.merge("HSV", (ton, doygun, Image.new("L", (w, h), 255))).convert("RGB"),
                                                master=self.kok))
        alan = self.c.create_image(self.o(KENAR), self.o(IC_Y + 20), image=self.resimler[-1], anchor="nw", tags=self.etiket)
        nisan = self.c.create_rectangle(0, 0, 0, 0, outline="#000000", width=self.o(2), tags=self.etiket)

        def renk_sec(e, kaydet):
            x = min(max((e.x - self.o(KENAR)) / w, 0), 1)
            y = min(max((e.y - self.o(IC_Y + 20)) / h, 0), 1)
            g.ayarlar["ozel_renk"] = [round(v * 100) for v in colorsys.hsv_to_rgb(x, y, 1)]
            g.ayarlar["rgb_mod"] = ozel
            if kaydet:
                self.ayarla()
            else:
                self.yenile()
        self.c.tag_bind(alan, "<Button-1>", lambda e: renk_sec(e, False))
        self.c.tag_bind(alan, "<B1-Motion>", lambda e: renk_sec(e, False))
        self.c.tag_bind(alan, "<ButtonRelease-1>", lambda e: renk_sec(e, True))  # diske yalnız bırakınca yaz
        ozel = next(i for i, m in enumerate(g.RGB_MODLAR) if m[1] == "ozel")
        sabit = [i for i, m in enumerate(g.RGB_MODLAR) if m[1] == "sabit"]
        etkiler = [i for i, m in enumerate(g.RGB_MODLAR) if m[1] not in ("sabit", "ozel")]
        self.yaz(KENAR, IC_Y + 128, "Hazır renkler", 13, SOLUK)
        w1 = (EN + 8) / len(sabit)
        for n, i in enumerate(sabit):
            x, y = KENAR + n * w1, IC_Y + 142
            ornek, secili = self.dik(x, y, w1 - 8, 26, onaltilik(g.RGB_MODLAR[i][2])), self.dik(x, y + 30, w1 - 8, 2, YAZI)
            self.tikla((ornek,), lambda i=i: self.ayarla(rgb_mod=i))
            self.izle(lambda i=i, s=secili: self.c.itemconfigure(
                s, fill=YAZI if g.ayarlar["rgb_mod"] == i else ZEMIN))
        self.yaz(KENAR, IC_Y + 196, "Canlı modlar", 13, SOLUK)
        for n, i in enumerate(etkiler):
            x, y = KENAR + n % 2 * (EN / 2 + 8), IC_Y + 220 + n // 2 * 27
            kutu, m = self.dik(x, y - 5, 10, 10, ZEMIN, SOLUK), self.yaz(x + 22, y, g.RGB_MODLAR[i][0], 14)
            self.tikla((kutu, m), lambda i=i: self.ayarla(rgb_mod=i))
            self.izle(lambda i=i, k=kutu: self.c.itemconfigure(
                k, fill=YAZI if g.ayarlar["rgb_mod"] == i else ZEMIN))

        self.cizgi(IC_Y + 330)
        self.yaz(KENAR, IC_Y + 356, "Uygulamaya göre", 13, SOLUK)
        self.dugme(KENAR + EN - 200, IC_Y + 340, 200, "Bu rengi uygulamaya bağla", self.kural_menusu)
        for n in range(6):
            x, y = KENAR + n % 2 * (EN / 2 + 8), IC_Y + 392 + n // 2 * 22
            ornek, ad, sil = self.dik(x, y - 6, 12, 12, ZEMIN), self.yaz(x + 22, y, "", 13), \
                self.yaz(x + EN / 2 - 32, y, "", 13, SOLUK, "e")
            self.tikla((sil,), lambda n=n: self.ayarla(isik_kurallari=[k for i, k in enumerate(g.ayarlar["isik_kurallari"]) if i != n]))

            def kural_yenile(n=n, ornek=ornek, ad=ad, sil=sil):
                k = g.ayarlar["isik_kurallari"][n:n + 1]
                self.c.itemconfigure(ornek, fill=onaltilik(k[0][1]) if k else ZEMIN)
                self.c.itemconfigure(ad, text=k[0][0] if k else "")
                self.c.itemconfigure(sil, text="sil" if k else "")
            self.izle(kural_yenile)
        bos = self.yaz(KENAR, IC_Y + 392, "Örneğin bir oyun açılınca klavye turuncu olur. Rengi üstten seç, sonra uygulamaya bağla.", 13, SOLUK)
        self.izle(lambda: self.c.itemconfigure(bos, state="hidden" if g.ayarlar["isik_kurallari"] else "normal"))

        def nisan_yenile():
            t, d, _ = colorsys.rgb_to_hsv(*(v / 100 for v in g.ayarlar["ozel_renk"]))
            x, y, r = self.o(KENAR) + t * w, self.o(IC_Y + 20) + d * h, self.o(6)
            self.c.coords(nisan, x - r, y - r, x + r, y + r)
            self.c.itemconfigure(nisan, width=self.o(2) if g.ayarlar["rgb_mod"] == ozel else self.o(1))
        self.izle(nisan_yenile)

    def kural_menusu(self):
        """Son kullanılan uygulamalar; seçilen, "Kendi rengin" alanındaki renge bağlanır."""
        g = self.g
        self.menu.delete(0, "end")
        for exe in g.gorunum["son_uygulamalar"]:
            self.menu.add_command(label=exe, command=lambda exe=exe: self.kural_ekle(exe))
        if not g.gorunum["son_uygulamalar"]:
            self.menu.add_command(label="Önce uygulamayı bir kez öne getir", state="disabled")
        self.menu.tk_popup(self.kok.winfo_pointerx(), self.kok.winfo_pointery())

    def kural_ekle(self, exe):
        kalan = [k for k in self.g.ayarlar["isik_kurallari"] if k[0] != exe]
        self.ayarla(isik_kurallari=([[exe, list(self.g.ayarlar["ozel_renk"])]] + kalan)[:6])

    # ---------- ses ----------
    def ses(self):
        g = self.g
        self.yaz(KENAR, IC_Y + 6, "Çıkış cihazı", 13, SOLUK)
        for n in range(6):
            y = IC_Y + 29 + n * 22
            kutu, ad = self.dik(KENAR, y - 5, 10, 10, ZEMIN, SOLUK), self.yaz(KENAR + 22, y, "", 14)
            self.tikla((kutu, ad), lambda n=n: self.cihaz_sec(n))

            def yenile(n=n, kutu=kutu, ad=ad):
                c = g.veri["cihazlar"][n:n + 1]
                self.c.itemconfigure(kutu, state="normal" if c else "hidden", fill=YAZI if c and c[0][2] else ZEMIN)
                self.c.itemconfigure(ad, text=c[0][1] if c else "")
            self.izle(yenile)
        self.cizgi(IC_Y + 158)
        self.sesler = []  # satırların o an gösterdiği istek adları
        for n in range(8):
            y = IC_Y + 180 + n * 32
            ad = self.yaz(KENAR, y, "", 14, kalin=n == 0)
            x, w = KENAR + 190, 270
            alan = self.dik(x, y - 12, w, 24, ZEMIN)  # tutması kolay olsun diye çubuktan yüksek
            yol, dolu = self.dik(x, y - 3, w, 6, CIZGI), self.dik(x, y - 3, 1, 6, YAZI)
            sap = self.dik(x, y - 8, 6, 16, YAZI)
            deger = self.yaz(KENAR + EN, y, "", 14, yon="e")
            oge = (ad, alan, yol, dolu, sap, deger)

            def yaz_(yuzde, sessiz, oge=oge, x=x, w=w, y=y):
                _, _, _, dolu, sap, deger = oge
                son = x + w * yuzde / 100
                renk = SOLUK if sessiz else YAZI
                self.c.coords(dolu, self.o(x), self.o(y - 3), self.o(son), self.o(y + 3))
                self.c.coords(sap, self.o(son - 3), self.o(y - 8), self.o(son + 3), self.o(y + 8))
                self.c.itemconfigure(dolu, fill=renk)
                self.c.itemconfigure(sap, fill=renk)
                self.c.itemconfigure(deger, text="sessiz" if sessiz else f"%{yuzde}", fill=renk)

            def surukle(e, n=n, x=x, w=w, yaz_=yaz_):
                if n < len(self.sesler):
                    yuzde = round(min(max((e.x / self.olcek - x) / w, 0), 1) * 100)
                    self.ses_tutulan = time.monotonic()  # okunan eski değer sürgüyü geri sıçratmasın
                    yaz_(yuzde, False)
                    g.ses_istek.put(("seviye", self.sesler[n], yuzde))
            for i in (alan, yol, dolu, sap):
                self.c.tag_bind(i, "<Button-1>", surukle)
                self.c.tag_bind(i, "<B1-Motion>", surukle)
                self.c.tag_bind(i, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
                self.c.tag_bind(i, "<Leave>", lambda e: self.c.configure(cursor=""))
            self.tikla((ad, deger), lambda n=n: n < len(self.sesler) and g.ses_istek.put(("sessiz", self.sesler[n], None)))

            def yenile(n=n, oge=oge, yaz_=yaz_):
                if n == 0:
                    self.ses_satir = g.ses_satirlari()
                    self.sesler = [k[1] for k in self.ses_satir]
                k = self.ses_satir[n:n + 1]
                for i in oge:
                    self.c.itemconfigure(i, state="normal" if k else "hidden")
                if k:
                    self.c.itemconfigure(oge[0], text=k[0][0][:24])
                    if time.monotonic() - self.ses_tutulan > 0.8:
                        yaz_(*k[0][2:])
            self.izle(yenile)
        self.ses_tutulan = 0.0
        self.yaz(KENAR, IC_Y + 436, "Ada ya da yüzdeye tıklayınca sessize alınır. Liste, ses çıkaran uygulamalardan oluşur.", 12, SOLUK)

    def cihaz_sec(self, n):
        if n < len(self.g.veri["cihazlar"]):
            self.g.ses_istek.put(("cihaz", self.g.veri["cihazlar"][n][0], None))

    # ---------- çizim ve animasyon ----------
    def cizim(self):
        g = self.g
        self.yaz(KENAR, IC_Y + 8, "Ekrana çiz", 14, kalin=True)
        self.yaz(KENAR, IC_Y + 32, "Yukarıdaki ekrana fareyle çiz, klavyende aynı anda görünsün. Sağ tuş siler.", 13, SOLUK)
        w = (EN - 16) / 3
        self.cizim_dugme = self.dugme(KENAR, IC_Y + 54, w, "", self.cizim_ac_kapa)
        self.dugme(KENAR + w + 8, IC_Y + 54, w, "Bu sayfanın üstüne çiz", lambda: self.cizim_baslat(True))
        self.dugme(KENAR + 2 * (w + 8), IC_Y + 54, w, "Temizle", lambda: self.cizim_baslat(False))
        self.yaz(KENAR, IC_Y + 108, "Çizim, klavyedeki bir LCD tuşuna basınca ya da burada bitirince kapanır.", 13, SOLUK)
        self.cizgi(IC_Y + 130)
        self.yaz(KENAR, IC_Y + 154, "Animasyonun", 14, kalin=True)
        self.anim_durum = self.yaz(KENAR + EN, IC_Y + 154, "", 13, SOLUK, "e")
        self.yaz(KENAR, IC_Y + 178, "Çiz, kareyi ekle, biraz değiştir, yine ekle. Boştayken diğer animasyonlarla sırayla oynar.", 13, SOLUK)
        w4 = (EN - 24) / 4
        for i, (ad, is_) in enumerate((("Kareyi ekle", self.kare_ekle), ("Son kareyi sil", self.kare_sil),
                                       ("Kaydet ve oynat", self.anim_kaydet), ("GIF yükle…", self.gif_yukle))):
            self.dugme(KENAR + i * (w4 + 8), IC_Y + 200, w4, ad, is_)
        self.anim_sil = self.yaz(KENAR, IC_Y + 252, "", 13, SOLUK)
        self.tikla((self.anim_sil,), self.anim_temizle)
        self.cizgi(IC_Y + 274)
        self.yaz(KENAR, IC_Y + 298, "Not gönder", 14, kalin=True)
        self.yaz(KENAR, IC_Y + 322, "Klavye ekranında 12 saniye görünür, ışık yanıp söner.", 13, SOLUK)
        self.not_kutusu = self.giris(KENAR, IC_Y + 342, EN - 108, self.not_gonder)
        self.dugme(KENAR + EN - 100, IC_Y + 342, 100, "Gönder", self.not_gonder)
        self.anim_mesaj = ""

        def anim_yenile():
            kayitli = len(g.kendi_anim.kareler)
            self.c.itemconfigure(self.anim_durum, text=self.anim_mesaj or (f"{len(self.kareler)} kare hazır" if self.kareler
                                 else f"kayıtlı: {kayitli} kare" if kayitli else ""))
            self.c.itemconfigure(self.anim_sil, text="Kayıtlı animasyonu sil" if kayitli else "")
        self.izle(anim_yenile)
        self.izle(lambda: self.c.itemconfigure(
            self.cizim_dugme, text="Çizimi bitir" if g.gorunum["cizim"] is not None else "Boş ekrana çiz"))

    def kare_ekle(self):
        cizim = self.g.gorunum["cizim"]
        self.anim_mesaj = "" if cizim is not None else "önce ekrana bir şey çiz"
        if cizim is not None and len(self.kareler) < self.g.kendi_anim.EN_COK:
            self.kareler.append(cizim.copy())
        self.yenile()

    def kare_sil(self):
        self.anim_mesaj = ""
        if self.kareler:
            self.kareler.pop()
            if self.kareler:  # kaldığı yerden devam edilebilsin
                self.g.gorunum["cizim"] = self.kareler[-1].copy()
        self.yenile()

    def anim_oynat(self):
        self.g.gorunum["cizim"] = None
        self.g.pencere_istek.put(("anim", None))
        self.yenile()

    def anim_kaydet(self):
        if self.kareler:
            self.g.kendi_anim.ayarla(self.kareler, [0.2] * len(self.kareler))
            self.kareler, self.anim_mesaj = [], ""
            self.g.kendi_anim.kaydet()
        if self.g.kendi_anim.kareler:
            self.anim_oynat()
        else:
            self.anim_mesaj = "önce en az bir kare ekle"
            self.yenile()

    def gif_yukle(self):
        yol = filedialog.askopenfilename(parent=self.kok, title="Animasyon seç",
                                         filetypes=[("GIF ve görseller", "*.gif *.png *.webp *.jpg *.jpeg")])
        if not yol:
            return
        try:
            self.g.kendi_anim.yukle(yol)
            self.g.kendi_anim.kaydet()
        except Exception as e:
            print("animasyon yüklenemedi:", yol, e)
            self.anim_mesaj = "bu dosya açılamadı"
            return self.yenile()
        self.anim_mesaj = ""
        self.anim_oynat()

    def anim_temizle(self):
        self.g.kendi_anim.ayarla([], [])
        self.g.kendi_anim.kaydet()
        self.yenile()

    def cizim_baslat(self, ustune):
        g = self.g
        g.gorunum["cizim"] = (g.gorunum["lcd"].copy() if ustune and g.gorunum["lcd"] is not None
                              else Image.new("L", (g.W, g.H), 0))
        self.yenile()

    def cizim_ac_kapa(self):
        if self.g.gorunum["cizim"] is None:
            self.cizim_baslat(False)
        else:
            self.g.gorunum["cizim"] = None
            self.yenile()

    def kalem(self, e, renk, yeni=False):
        if yeni and self.sekme == CIZIM and self.g.gorunum["cizim"] is None:
            self.cizim_baslat(False)
        img = self.g.gorunum["cizim"]
        if img is None:
            return
        nokta = ((e.x - self.o(KENAR)) // self.k, (e.y - self.o(LCD_Y)) // self.k)
        d = ImageDraw.Draw(img)
        kalin = 1 if renk else 5  # silgi geniş
        d.line((*(nokta if yeni or self.kalem_son is None else self.kalem_son), *nokta), fill=renk, width=kalin)
        if not renk:
            d.rectangle((nokta[0] - 2, nokta[1] - 2, nokta[0] + 2, nokta[1] + 2), fill=0)
        self.kalem_son = nokta
        self.lcd_ciz()

    def not_gonder(self):
        metin = self.not_kutusu.get().strip()
        if metin:
            self.g.bildirimler.append(("Not", metin, ""))
            self.not_kutusu.delete(0, "end")

    # ---------- sayaç ----------
    def sayac(self):
        g = self.g
        durum = self.yaz(KENAR, IC_Y + 8, "", 13, SOLUK)
        sure = self.yaz(KENAR - 4, IC_Y + 66, "", 88, rakam=True)
        yol = self.dik(KENAR, IC_Y + 124, EN, 6, CIZGI)
        dolu = self.dik(KENAR, IC_Y + 124, 1, 6, YAZI)
        w = (EN - 16) / 3
        baslat = self.dugme(KENAR, IC_Y + 150, w, "", lambda: (g.sayac_baslat_durdur(time.monotonic()), self.yenile()))
        self.dugme(KENAR + w + 8, IC_Y + 150, w, "Sıfırla", lambda: (g.sayac_sec(g.sayac["sec"]), self.yenile()))
        self.dugme(KENAR + 2 * (w + 8), IC_Y + 150, w, "LCD'de göster", lambda: self.sayfa_goster(g.SAYFA_NO[g.sayfa_sayac]))
        self.yaz(KENAR, IC_Y + 222, "Süre", 13, SOLUK)
        for i, (ad, _, _) in enumerate(g.SAYACLAR):
            x, y = KENAR + i % 2 * (EN / 2 + 8), IC_Y + 248 + i // 2 * 27
            kutu, m = self.dik(x, y - 5, 10, 10, ZEMIN, SOLUK), self.yaz(x + 22, y, ad, 14)
            self.tikla((kutu, m), lambda i=i: (g.sayac_sec(i), self.yenile()))
            self.izle(lambda i=i, k=kutu: self.c.itemconfigure(k, fill=YAZI if g.sayac["sec"] == i else ZEMIN))
        self.yaz(KENAR, IC_Y + 340, "Süre dolunca LCD'de yazar, klavye 8 saniye yanıp söner. Işık kapalı olsa da yanar.", 13, SOLUK)

        def yenile():
            t = time.monotonic()
            kalan, (_, calis, mola) = g.sayac_kalan(t), g.SAYACLAR[g.sayac["sec"]]
            tam = (mola if g.sayac["mola"] else calis) * 60
            sn = int(kalan + 0.999)
            self.c.itemconfigure(sure, text=f"{sn // 60:02d}:{sn % 60:02d}")
            self.c.coords(dolu, self.o(KENAR), self.o(IC_Y + 124), self.o(KENAR + EN * kalan / tam), self.o(IC_Y + 130))
            self.c.itemconfigure(durum, text=("mola" if g.sayac["mola"] else "çalışma") if mola and g.sayac["bitis"]
                                 else "sürüyor" if g.sayac["bitis"] else "duraklatıldı" if kalan < tam else "hazır")
            self.c.itemconfigure(baslat, text="Durdur" if g.sayac["bitis"] else "Sürdür" if kalan < tam else "Başlat")
        self.izle(yenile)

    # ---------- oyun geçmişi ----------
    def oyunlar(self):
        g = self.g
        toplam = self.yaz(KENAR, IC_Y + 8, "", 14, kalin=True)
        for x, ad, yon in ((172, "Tarih", "w"), (356, "Süre", "e"), (440, "FPS (%1)", "e"), (EN, "En sıcak GPU/CPU", "e")):
            self.yaz(KENAR + x, IC_Y + 40, ad, 12, SOLUK, yon)
        self.cizgi(IC_Y + 54)
        satirlar = []
        for n in range(11):
            y = IC_Y + 74 + n * 32
            satirlar.append([self.yaz(KENAR, y, "", 14), self.yaz(KENAR + 172, y, "", 13, SOLUK)]
                            + [self.yaz(KENAR + x, y, "", 13, yon="e") for x in (356, 440, EN)])
        bos = self.yaz(KENAR, IC_Y + 78, "", 13, SOLUK)

        def yenile():
            kayitlar = g.oyunlari_oku()
            self.c.itemconfigure(toplam, text=f"{len(kayitlar)} oturum, toplam {g.sure_metni(sum(k['sure'] for k in kayitlar))}"
                                 if kayitlar else "Henüz oyun yok")
            self.c.itemconfigure(bos, text="" if kayitlar else "Tam ekran bir oyunu en az 5 dakika oynayıp kapatınca özeti burada birikir.")
            for n, satir in enumerate(satirlar):
                k = kayitlar[-1 - n] if n < len(kayitlar) else None
                metinler = ("",) * 5 if k is None else (
                    (k["ad"] or "?")[:22], k["tarih"], g.sure_metni(k["sure"]),
                    f"{k['fps']} ({k['dusuk']})" if k["fps"] else "–",
                    " / ".join(f"{k[a]}°" if k[a] else "–" for a in ("gpu", "cpu")))
                for oge, metin in zip(satir, metinler):
                    self.c.itemconfigure(oge, text=metin)
        self.izle(yenile)

    # ---------- kulaklık pili ----------
    def kulaklik(self):
        g, etiket = self.g, self.etiket
        orta = KENAR + EN / 2 + 8
        baslik = self.yaz(KENAR, IC_Y + 8, "", 13, SOLUK)
        kullanim = self.yaz(KENAR, IC_Y + 38, "", 28, rakam=True)
        self.yaz(orta, IC_Y + 8, "Tahmini kalan", 13, SOLUK)
        kalan_yazi = self.yaz(orta, IC_Y + 38, "", 28, rakam=True)
        self.yaz(KENAR, IC_Y + 82, "Son 7 gün", 13, SOLUK)
        self.yaz(KENAR + EN, IC_Y + 82, "kalın: şarjda", 12, SOLUK, "e")
        ust, boy = IC_Y + 98, 90
        for oran in (0, 0.5, 1):
            self.cizgi(ust + boy * oran)
        for x, ad, yon in ((0, "Başlangıç", "w"), (270, "Pil", "e"), (400, "Kullanım", "e"), (EN, "Tam şarjla", "e")):
            self.yaz(KENAR + x, IC_Y + 236, ad, 12, SOLUK, yon)
        self.cizgi(IC_Y + 250)
        satirlar = [[self.yaz(KENAR + x, IC_Y + 268 + n * 25, "", 13, yon=yon)
                     for x, yon in ((0, "w"), (270, "e"), (400, "e"), (EN, "e"))] for n in range(6)]
        saglik = self.yaz(KENAR, IC_Y + 436, "", 12, SOLUK)
        self.pil_cizilen = None

        def grafik(simdi):
            """Örnekleri 7 günlük eksene çizer; 15 dakikadan uzun boşlukta (kulaklık kapalı) çizgi kesilir."""
            self.c.delete("pil_grafik")
            etiketler, sol = (etiket, "pil_grafik"), simdi - 7 * 86400

            def konum(an):
                return KENAR + EN * (an - sol) / (7 * 86400)
            parca = []
            for o in [*(o for o in g.pil_gecmisi["ornekler"] if o[0] >= sol), None]:
                kopuk = o is None or parca and (o[0] - parca[-1][0] > 900 or o[2] != parca[-1][2])
                if kopuk and parca:
                    if o and o[0] - parca[-1][0] <= 900:  # şarja takma anında çizgi sürsün
                        parca.append([o[0], o[1], parca[-1][2]])
                    if len(parca) == 1:
                        parca.append([parca[0][0] + 600, *parca[0][1:]])
                    noktalar = [k for an, y, _ in parca for k in (self.o(konum(an)), self.o(ust + boy * (1 - y / 100)))]
                    self.c.create_line(*noktalar, fill=YAZI, width=self.o(4 if parca[0][2] else 1.5), tags=etiketler)
                    parca = []
                if o:
                    parca.append(o)
            gun = time.localtime(simdi)
            gece = simdi - gun.tm_hour * 3600 - gun.tm_min * 60 - gun.tm_sec
            for i in range(8):
                ogle = gece - i * 86400 + 43200
                if KENAR + 12 <= konum(ogle) <= KENAR + EN - 12:
                    self.c.create_text(self.o(konum(ogle)), self.o(ust + boy + 14), text=g.GUNLER[time.localtime(ogle).tm_wday],
                                       fill=SOLUK, anchor="center", font=("Segoe UI", -self.o(12)), tags=etiketler)

        def yenile():
            gecmis, simdi = g.pil_gecmisi, time.time()
            devir, kalan = gecmis["devir"], g.pil_kalan()
            self.c.itemconfigure(baslik, text="Son şarjdan beri kullanım" if devir and devir["sarjdan"] else "Takip başladığından beri kullanım")
            self.c.itemconfigure(kullanim, text=g.sure_metni(devir["acik"]) if devir else "–")
            self.c.itemconfigure(kalan_yazi, text=g.tahmin_metni(kalan) if kalan else "doldu" if g.veri["pil_dolu"] else "şarj oluyor" if g.veri["pil"] and g.veri["pil"][1]
                                 else "ölçülüyor" if g.veri["pil"] else "–", fill=YAZI if kalan else SOLUK)
            anahtar = len(gecmis["ornekler"]), gecmis["ornekler"][-1:], int(simdi // 600)
            if anahtar != self.pil_cizilen:
                self.pil_cizilen = anahtar
                grafik(simdi)
            for n, satir in enumerate(satirlar):
                d = gecmis["devirler"][-1 - n] if n < len(gecmis["devirler"]) else None
                tam = d and g.pil_tam_sure(d)
                metinler = ("",) * 4 if d is None else (
                    time.strftime("%d.%m.%Y %H:%M", time.localtime(d["bas"])), f"%{d['ilk']} → %{d['son']}", g.sure_metni(d["acik"]),
                    g.tahmin_metni(tam) if tam else "–")
                for oge, metin in zip(satir, metinler):
                    self.c.itemconfigure(oge, text=metin)
            if not gecmis["devirler"]:
                self.c.itemconfigure(satirlar[0][0], text="Kulaklığı ilk kez şarja taktığında bu kullanımın özeti buraya yazılır.")
            s = g.pil_sagligi()
            self.c.itemconfigure(saglik, text=f"Pil sağlığı: tam şarj ilk ölçümlerde {g.tahmin_metni(s[0])}, son ölçümlerde {g.tahmin_metni(s[1])} gidiyor."
                                 if s else "Pil sağlığı karşılaştırması altı kullanımdan sonra çıkar. Süreler tahminidir.")
        self.izle(yenile)

    # ---------- G tuşları ----------
    def tuslar_sekmesi(self):
        """Tuşlar klavyedeki dizilişiyle: üçer sütunluk ikişer sıra, üç öbek."""
        profil_yazi = self.yaz(KENAR, IC_Y + 8, "", 14, kalin=True)
        self.g_mod, self.g_atamalar, x = "M1", None, KENAR + EN
        for mod in ("M3", "M2", "M1"):
            m = self.yaz(x, IC_Y + 8, mod, 14, yon="e", kalin=True)
            x -= 38
            self.tikla((m,), lambda mod=mod: (setattr(self, "g_mod", mod), self.yenile()))
            self.izle(lambda m=m, mod=mod: self.c.itemconfigure(m, fill=YAZI if self.g_mod == mod else SOLUK))
        w, yazilar = (EN - 12) / 3, []
        for i in range(18):
            x, y = KENAR + i % 3 * (w + 6), IC_Y + 32 + i // 3 * 56 + i // 6 * 16
            self.dik(x, y, w, 50, TUS)
            self.yaz(x + 10, y + 14, f"G{i + 1}", 12, SOLUK)
            yazilar.append(self.yaz(x + 10, y + 33, "", 13))
        self.yaz(KENAR, IC_Y + 420, "LGS'deki profilinden okunur, buradan değiştirilmez. Profil değişince sekmeyi yeniden aç.", 12, SOLUK)

        def yenile():
            if self.g_atamalar is None:
                import gtus_kartlari
                try:
                    profiller = gtus_kartlari.profilleri_oku()
                    ad = gtus_kartlari.profil_sec(profiller)
                    self.g_atamalar = profiller[ad][1]
                    self.c.itemconfigure(profil_yazi, text=f"Profil: {ad}")
                except Exception as e:
                    print("G tuşları okunamadı:", type(e).__name__, e)
                    self.g_atamalar = {}
                    self.c.itemconfigure(profil_yazi, text="LGS profili okunamadı")
            for i, m in enumerate(yazilar):
                makro = self.g_atamalar.get(f"G{i + 1}", {}).get(self.g_mod)
                ad = makro.get("name") or "" if makro is not None else ""
                self.c.itemconfigure(m, text=(ad[:1].replace("i", "İ").upper() + ad[1:])[:26] or "boş", fill=YAZI if ad else SOLUK)
        self.izle(yenile)

    def ayarlar(self):
        g = self.g
        y = IC_Y + 14
        for ad, aciklama, anahtar in (("Otomatik sayfa geçişi", "Medya, hava ve sistem sırası", "otomatik"),
                                      ("Oyun modu", "Tam ekran oyunda Oyun sayfası", "oyun_modu"),
                                      ("Bildirimler", "Windows bildirimleri LCD'de", "bildirim")):
            self.yaz(KENAR, y, ad, 14)
            self.yaz(KENAR + EN - 60, y, aciklama, 13, SOLUK, "e")
            self.anahtar(y, lambda a=anahtar: g.ayarlar[a], lambda a=anahtar: self.ayarla(**{a: not g.ayarlar[a]}))
            self.cizgi(y + 20)
            y += 42
        self.yaz(KENAR, y, "Boştayken animasyon", 14)
        x = KENAR + EN
        for dk in (10, 5, 3, 1, 0):
            m = self.yaz(x, y, f"{dk} dk" if dk else "Kapalı", 14, yon="e")
            x = self.c.bbox(m)[0] / self.olcek - 20
            self.tikla((m,), lambda dk=dk: self.ayarla(bosta_dk=dk))
            self.izle(lambda m=m, dk=dk: self.c.itemconfigure(
                m, fill=self.vurgu if g.ayarlar["bosta_dk"] == dk else SOLUK))
        self.cizgi(y + 20)
        y += 46
        self.yaz(KENAR, y, "Şehir", 14)
        su_an = self.yaz(KENAR + 56, y, "", 13, SOLUK)
        self.sehir_kutusu = self.giris(KENAR + EN - 268, y - 16, 180, self.sehir_kaydet)
        self.sehir_kutusu.insert(0, g.ayarlar["sehir"])
        self.dugme(KENAR + EN - 80, y - 16, 80, "Kaydet", self.sehir_kaydet)
        self.izle(lambda: self.c.itemconfigure(su_an, text=f"şu an {g.veri['konum'] or 'bilinmiyor'}"))
        self.cizgi(y + 26)
        y += 42
        w = (EN - 16) / 3
        gun = self.dugme(KENAR, y, w, "", g.guncelleme_tikla)
        self.dugme(KENAR + w + 8, y, w, "Kayıt dosyasını aç", self.kaydi_ac)
        self.dugme(KENAR + 2 * (w + 8), y, w, "Yeniden başlat", lambda: (g.yeniden_baslat.set(), g.cikis.set()))
        self.yaz(KENAR, y + 52, f"Sürüm {g.SURUM}. Güncelleme sonucu LCD'de görünür. Şehri boş bırakırsan konum Windows'tan alınır.",
                 12, SOLUK)
        self.izle(lambda: self.c.itemconfigure(
            gun, text=f"{g.veri['guncelleme'][0]} sürümünü kur" if g.veri["guncelleme"] else "Güncelleme var mı?"))

    def sehir_kaydet(self):
        self.ayarla(sehir=self.sehir_kutusu.get().strip())
        self.g.yenile.set()

    def kaydi_ac(self):
        if os.path.exists(self.g.KAYIT_DOSYASI):
            os.startfile(self.g.KAYIT_DOSYASI)

    # ---------- canlı güncelleme ----------
    def lcd_ciz(self):
        g = self.g
        img = g.gorunum["cizim"] if g.gorunum["cizim"] is not None else g.gorunum["lcd"]
        if img is None:
            return
        durum = (img.tobytes(), self.vurgu)
        if durum == self.lcd_son:
            return
        self.lcd_son = durum
        buyuk = ImageOps.colorize(img, "#0b0b0b", self.vurgu).resize((g.W * self.k, g.H * self.k), Image.NEAREST)
        self.lcd_foto.paste(ImageChops.multiply(buyuk, self.izgara))

    def yenile(self):
        g, pil = self.g, self.g.veri["pil"]
        for f in self.yenileyiciler.get(f"s{self.sekme}", ()):
            f()
        for m, ad in zip(self.tuslar, ("Önceki sayfa", "Sonraki sayfa", *tus_adlari(g.SAYFALAR[g.gorunum["sayfa"]][3]))):
            self.c.itemconfigure(m, text=ad)
        yuzde = pil[0] if pil else 0
        renk = ALARM if pil and not pil[1] and yuzde <= g.PIL_UYARI[0] else YAZI
        self.c.itemconfigure(self.pil_yuzde, text=f"%{yuzde}" if pil else "–", fill=renk if pil else SOLUK)
        sorun = g.veri["sarj_sorunu"] if pil and pil[1] else None
        self.c.itemconfigure(self.pil_durum, fill=ALARM if sorun else SOLUK, text=g.SARJ_UYARILARI[sorun] if sorun else "kapalı ya da takılı değil" if not pil else "doldu, fişi çekebilirsin" if g.veri["pil_dolu"] else "şarj oluyor" if pil[1]
                             else f"yaklaşık {g.tahmin_metni(kalan)} kaldı" if (kalan := g.pil_kalan())
                             else "şarj et" if renk == ALARM else "bağlı")
        for i, b in enumerate(self.pil_bolme):
            self.c.itemconfigure(b, fill=renk if i < round(yuzde / 4) else CIZGI)

    def goster(self):
        self.yenile()
        self.kok.deiconify()
        self.kok.update_idletasks()
        ust = self.u.GetAncestor(self.kok.winfo_id(), 2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ust, 20, ctypes.byref(ctypes.c_int(1)), 4)  # koyu başlık çubuğu
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ust, 35, ctypes.byref(ctypes.c_int(0x151515)), 4)  # başlık zeminle aynı
        self.kok.attributes("-topmost", True)
        self.kok.lift()
        self.kok.focus_force()
        self.kok.after(200, lambda: self.kok.attributes("-topmost", False))

    def yokla(self, tur=0):
        g, v = self.g, self.g.veri
        try:
            if tur % 10 == 0:  # grafikler pencere gizliyken de birikir
                for ad, x in (("cpu", v["cpu"]), ("gpu", v["gpu"][1] if v["gpu"] else 0), ("ram", v["ram"]),
                              ("ag", v["ag_hiz"][0] if v["ag_hiz"] else 0)):
                    self.gecmis[ad].append(x)
            if not g._k32.WaitForSingleObject(g.pencere_olayi, 0):  # 0 = pencere istendi
                self.goster()
            acik = g.gorunum["pencere"] = self.kok.state() == "normal"
            if acik:
                vurgu = vurgu_rengi(g.rgb["renk"])
                if vurgu != self.vurgu:
                    self.vurgu = vurgu
                    for i in self.vurgulu:
                        self.c.itemconfigure(i, fill=vurgu)
                self.lcd_ciz()
                if tur % 10 == 0:
                    self.yenile()
        except Exception as e:  # tek hatalı kare pencereyi dondurmasın
            print("pencere:", type(e).__name__, e)
        self.kok.after(100, self.yokla, tur + 1)


def calistir(g):
    p = Pencere(g)
    p.goster()
    p.yokla()
    p.kok.mainloop()
