"""Kontrol penceresi: canlı LCD, sayfa yönetimi, ışık, LCD'ye çizim ve ayarlar (g510_panel.py'den açılır).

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

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

ZEMIN, TUS, TUS_USTU, CIZGI = "#151515", "#242322", "#33312f", "#2d2c2a"
YAZI, SOLUK, ALARM = "#eceae6", "#97938c", "#ff5a4f"
KENAR, EN, BOY = 32, 548, 694  # kenar boşluğu, içerik (LCD) genişliği, pencere boyu
LCD_Y, TUS_Y, PIL_Y, SEKME_Y, IC_Y = 26, 189, 240, 314, 362
SEKMELER = ("Durum", "Sayfalar", "Işık", "Çizim", "Ayarlar")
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
        self.yenileyiciler = []  # saniyede bir çalışan güncellemeler
        self.ust_kisim()
        for i, kur in enumerate((self.durum, self.sayfalar, self.isik, self.cizim, self.ayarlar)):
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
        self.yenileyiciler.append(yenile)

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
        self.c.tag_bind(lcd, "<Enter>", lambda e: self.c.configure(cursor="pencil" if self.sekme == 3 else ""))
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
            m = self.yaz(x, SEKME_Y + 14, ad, 15, kalin=True)
            sol, _, sag, _ = self.c.bbox(m)
            self.sekme_yazi.append(m)
            self.sekme_yer.append((sol, sag))
            self.tikla((m,), lambda i=i: self.sekme_sec(i))
            x = sag / self.olcek + 26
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
            self.yenileyiciler.append(yenile)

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
            self.yenileyiciler.append(yenile)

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
            self.yenileyiciler.append(lambda i=i, s=secili: self.c.itemconfigure(
                s, fill=YAZI if g.ayarlar["rgb_mod"] == i else ZEMIN))
        self.yaz(KENAR, IC_Y + 196, "Canlı modlar", 13, SOLUK)
        for n, i in enumerate(etkiler):
            x, y = KENAR + n % 2 * (EN / 2 + 8), IC_Y + 220 + n // 2 * 27
            kutu, m = self.dik(x, y - 5, 10, 10, ZEMIN, SOLUK), self.yaz(x + 22, y, g.RGB_MODLAR[i][0], 14)
            self.tikla((kutu, m), lambda i=i: self.ayarla(rgb_mod=i))
            self.yenileyiciler.append(lambda i=i, k=kutu: self.c.itemconfigure(
                k, fill=YAZI if g.ayarlar["rgb_mod"] == i else ZEMIN))

        def nisan_yenile():
            t, d, _ = colorsys.rgb_to_hsv(*(v / 100 for v in g.ayarlar["ozel_renk"]))
            x, y, r = self.o(KENAR) + t * w, self.o(IC_Y + 20) + d * h, self.o(6)
            self.c.coords(nisan, x - r, y - r, x + r, y + r)
            self.c.itemconfigure(nisan, width=self.o(2) if g.ayarlar["rgb_mod"] == ozel else self.o(1))
        self.yenileyiciler.append(nisan_yenile)

    def cizim(self):
        g = self.g
        self.yaz(KENAR, IC_Y + 8, "Ekrana çiz", 14, kalin=True)
        self.yaz(KENAR, IC_Y + 32, "Yukarıdaki ekrana fareyle çiz, klavyende aynı anda görünsün. Sağ tuş siler.", 13, SOLUK)
        w = (EN - 16) / 3
        self.cizim_dugme = self.dugme(KENAR, IC_Y + 54, w, "", self.cizim_ac_kapa)
        self.dugme(KENAR + w + 8, IC_Y + 54, w, "Bu sayfanın üstüne çiz", lambda: self.cizim_baslat(True))
        self.dugme(KENAR + 2 * (w + 8), IC_Y + 54, w, "Temizle", lambda: self.cizim_baslat(False))
        self.yaz(KENAR, IC_Y + 108, "Çizim, klavyedeki bir LCD tuşuna basınca ya da burada bitirince kapanır.", 13, SOLUK)
        self.cizgi(IC_Y + 136)
        self.yaz(KENAR, IC_Y + 164, "Not gönder", 14, kalin=True)
        self.yaz(KENAR, IC_Y + 188, "Klavye ekranında 12 saniye görünür, ışık yanıp söner.", 13, SOLUK)
        self.not_kutusu = self.giris(KENAR, IC_Y + 210, EN - 108, self.not_gonder)
        self.dugme(KENAR + EN - 100, IC_Y + 210, 100, "Gönder", self.not_gonder)
        self.yenileyiciler.append(lambda: self.c.itemconfigure(
            self.cizim_dugme, text="Çizimi bitir" if g.gorunum["cizim"] is not None else "Boş ekrana çiz"))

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
        if yeni and self.sekme == 3 and self.g.gorunum["cizim"] is None:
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
            self.yenileyiciler.append(lambda m=m, dk=dk: self.c.itemconfigure(
                m, fill=self.vurgu if g.ayarlar["bosta_dk"] == dk else SOLUK))
        self.cizgi(y + 20)
        y += 46
        self.yaz(KENAR, y, "Şehir", 14)
        su_an = self.yaz(KENAR + 56, y, "", 13, SOLUK)
        self.sehir_kutusu = self.giris(KENAR + EN - 268, y - 16, 180, self.sehir_kaydet)
        self.sehir_kutusu.insert(0, g.ayarlar["sehir"])
        self.dugme(KENAR + EN - 80, y - 16, 80, "Kaydet", self.sehir_kaydet)
        self.yenileyiciler.append(lambda: self.c.itemconfigure(su_an, text=f"şu an {g.veri['konum'] or 'bilinmiyor'}"))
        self.cizgi(y + 26)
        y += 42
        w = (EN - 16) / 3
        gun = self.dugme(KENAR, y, w, "", g.guncelleme_tikla)
        self.dugme(KENAR + w + 8, y, w, "Kayıt dosyasını aç", self.kaydi_ac)
        self.dugme(KENAR + 2 * (w + 8), y, w, "Yeniden başlat", lambda: (g.yeniden_baslat.set(), g.cikis.set()))
        self.yaz(KENAR, y + 52, f"Sürüm {g.SURUM}. Güncelleme sonucu LCD'de görünür. Şehri boş bırakırsan konum Windows'tan alınır.",
                 12, SOLUK)
        self.yenileyiciler.append(lambda: self.c.itemconfigure(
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
        for f in self.yenileyiciler:
            f()
        for m, ad in zip(self.tuslar, ("Önceki sayfa", "Sonraki sayfa", *tus_adlari(g.SAYFALAR[g.gorunum["sayfa"]][3]))):
            self.c.itemconfigure(m, text=ad)
        yuzde = pil[0] if pil else 0
        renk = ALARM if pil and not pil[1] and yuzde <= g.PIL_UYARI[0] else YAZI
        self.c.itemconfigure(self.pil_yuzde, text=f"%{yuzde}" if pil else "–", fill=renk if pil else SOLUK)
        self.c.itemconfigure(self.pil_durum, text="kapalı ya da takılı değil" if not pil else "şarj oluyor" if pil[1]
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
            if self.kok.state() == "normal":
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
