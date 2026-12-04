"""Türkiye 5Y CDS ve USD/TRY günlük toplayıcı (investing.com).

Ana seri YALNIZ investing.com'dur (USD/TRY için investing engellenirse Yahoo/stooq yalnız boş günleri doldurur).
Başka sağlayıcının CDS değeri ana seriye yazılmaz; kontrol serisi ayrı dosyadadır (kontrol_gedik.py).

Çıktılar (data/ klasörü):
  cds.csv / usdtry.csv      tarih,kapanis,kaynak,durum,as_of_utc,alinma_utc  -> yalnız bugünden ÖNCEKİ iş günleri
      kaynak: investing | investing_api | yahoo | stooq | manuel
      durum : investing | yedek | manuel | manuel_dogrulandi | ayrisma
  gun_ici.csv / usdtry_gun_ici.csv   zaman_utc,tarih,deger,as_of_utc     -> sayfadaki son değer (kapanış değildir)
  manuel.csv                varlik,tarih,deger,not                       -> elle giriş (CDS / USDTRY), tr.investing.com'dan
  spx_aylik.csv             ay,kapanis                                   -> S&P 500 tamamlanmış ay sonları (stooq, yedek Yahoo)
  log.csv                   her denemenin kaydı (adres, HTTP, satır, son tarih/değer, beklenen tarih, as_of, sayfa özeti)
  raw/                      son 30 ham sayfa (sıkıştırılmış)

Kurallar:
  - Manuel değer otomatik çekimle ezilmez. investing aynı günü %0,5 içinde verirse durum=manuel_dogrulandi,
    %3'ten fazla farklıysa durum=ayrisma (log'a UYARI).
  - investing kendi değerini revize ederse kayıt güncellenir; değer aynıysa satıra dokunulmaz.
"""
import csv, datetime as dt, gzip, hashlib, json, os, random, re, sys, time

DATA = "data"
TR = dt.timezone(dt.timedelta(hours=3))
JITTER = (float(os.environ.get("JITTER_MIN", 15)), float(os.environ.get("JITTER_MAX", 45)))

VARLIKLAR = [
    # ad, kapanış dosyası, gün içi dosyası, geçerli aralık, ondalık, investing instrument id, sayfa adresleri
    ("CDS", "cds.csv", "gun_ici.csv", (30, 3000), 2, 1096486, [
        "https://www.investing.com/rates-bonds/turkey-cds-5-year-usd-historical-data",
        "https://uk.investing.com/rates-bonds/turkey-cds-5-year-usd-historical-data",
        "https://tr.investing.com/rates-bonds/turkey-cds-5-year-usd-historical-data",
    ]),
    ("USDTRY", "usdtry.csv", "usdtry_gun_ici.csv", (1, 1000), 4, 18, [
        "https://www.investing.com/currencies/usd-try-historical-data",
        "https://uk.investing.com/currencies/usd-try-historical-data",
        "https://tr.investing.com/currencies/usd-try-historical-data",
    ]),
]
SERI_ALANLAR = ["tarih", "kapanis", "kaynak", "durum", "as_of_utc", "alinma_utc"]
LOG_ALANLAR = ["zaman_utc", "adres", "http", "satir", "son_tarih", "son_deger", "sayfa_ozeti", "beklenen_tarih", "as_of_utc"]
AYLAR = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
         "sep": 9, "oct": 10, "nov": 11, "dec": 12,
         "oca": 1, "şub": 2, "sub": 2, "nis": 4, "haz": 6, "tem": 7, "ağu": 8, "agu": 8,
         "eyl": 9, "eki": 10, "kas": 11, "ara": 12}

_oturum = {}


def bekle():
    time.sleep(random.uniform(*JITTER))


def get(url, ek_baslik=None):
    """curl_cffi tarayıcı taklidi (UA başlığı verilmez – parmak iziyle uyumlu kalsın), oturum korunur; olmazsa requests."""
    kod, txt = 0, ""
    baslik = {"Accept-Language": "en-GB,en;q=0.9,tr;q=0.8"}
    if ek_baslik:
        baslik.update(ek_baslik)
    try:
        from curl_cffi import requests as cr
        for imp in ("chrome", "safari"):
            s = _oturum.get(imp)
            if s is None:
                s = _oturum[imp] = cr.Session(impersonate=imp)
            r = s.get(url, headers=baslik, timeout=30)
            kod, txt = r.status_code, r.text
            if kod == 200:
                return kod, txt
            time.sleep(random.uniform(3, 8))
    except Exception as e:  # noqa
        print("curl_cffi olmadı:", e)
    try:
        import requests
        r = requests.get(url, headers={**baslik, "User-Agent": "Mozilla/5.0"}, timeout=30)
        if r.status_code == 200 or not txt:
            return r.status_code, r.text
    except Exception as e:  # noqa
        print("requests olmadı:", e)
    return kod, txt


def sayi(s):
    s = str(s).strip().replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})*,\d+", s) or re.fullmatch(r"-?\d+,\d+", s):
        s = s.replace(".", "").replace(",", ".")      # Türkçe biçim
    else:
        s = s.replace(",", "")                        # İngilizce biçim
    return float(s)


def tarih(s):
    s = str(s).strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"([A-Za-zÇĞİÖŞÜçğıöşü]{3})[a-zçğıöşü]* (\d{1,2}), (\d{4})", s)   # Nov 24, 2026
    if m:
        return dt.date(int(m[3]), AYLAR[m[1].lower()], int(m[2]))
    m = re.match(r"(\d{1,2})[ .]([A-Za-zÇĞİÖŞÜçğıöşü]{3})[a-zçğıöşü]*[ .](\d{4})", s)  # 24 Kas 2026
    if m:
        return dt.date(int(m[3]), AYLAR[m[2].lower()], int(m[1]))
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        return dt.date(int(m[3]), int(m[2]), int(m[1]))
    raise ValueError(s)


def ms_utc(ms):
    try:
        return dt.datetime.fromtimestamp(int(str(ms)) / 1000, dt.timezone.utc)
    except Exception:
        return None


def satir_al(o):
    d = o.get("rowDateTimestamp") or o.get("rowDate") or o.get("date")
    v = o.get("last_closeRaw", o.get("last_close", o.get("price")))
    return tarih(d), sayi(v)


def sayfa_oku(html):
    """__NEXT_DATA__ → (satırlar, son_deger, as_of). Yalnız historicalDataStore tablosu okunur."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html or "", re.S)
    if not m:
        return tablo_satirlar(html or ""), None, None
    try:
        st = json.loads(m.group(1))["props"]["pageProps"]["state"]
    except Exception:
        return [], None, None
    out = []
    for o in (((st.get("historicalDataStore") or {}).get("historicalData") or {}).get("data") or []):
        try:
            out.append(satir_al(o))
        except Exception:
            pass
    son, as_of = None, None
    for k in ("bondStore", "currencyStore", "instrumentStore", "indexStore"):
        fiyat = (((st.get(k) or {}).get("instrument") or {}).get("price") or {})
        if fiyat.get("last") is not None:
            son, as_of = fiyat.get("last"), ms_utc(fiyat.get("lastUpdateTime"))
            break
    return out, son, as_of


def tablo_satirlar(html):
    """Yedek: HTML tablosundaki 'tarih | kapanış' satırları."""
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        hucre = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(hucre) >= 2:
            try:
                out.append((tarih(hucre[0]), sayi(hucre[1])))
            except Exception:
                pass
    return out


def api_oku(inst_id, bugun):
    """investing JSON API (aynı veri; yalnız sayfalar engellenince yedek)."""
    bas = (bugun - dt.timedelta(days=45)).isoformat()
    url = (f"https://api.investing.com/api/financialdata/historical/{inst_id}"
           f"?start-date={bas}&end-date={bugun.isoformat()}&time-frame=Daily&add-missing-rows=false")
    kod, txt = get(url, {"domain-id": "www", "Accept": "application/json"})
    out = []
    try:
        for o in json.loads(txt).get("data") or []:
            try:
                out.append(satir_al(o))
            except Exception:
                pass
    except Exception:
        pass
    return url, kod, txt, out


def onceki_is_gunu(d):
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def oku_csv(yol, anahtar):
    if not os.path.exists(yol):
        return {}
    with open(yol, newline="", encoding="utf-8") as f:
        return {r[anahtar]: r for r in csv.DictReader(f)}


def log_yaz(satir):
    yol = os.path.join(DATA, "log.csv")
    satirlar = []
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as f:
            satirlar = f.readlines()
    if not satirlar or "as_of_utc" not in satirlar[0]:       # eski başlığı yeni şemaya çevir
        satirlar = [",".join(LOG_ALANLAR) + "\n"] + satirlar[1:]
        with open(yol, "w", encoding="utf-8") as f:
            f.writelines(satirlar)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(satir)


def ham_kaydet(simdi, etiket, txt):
    if txt:
        with gzip.open(os.path.join(DATA, "raw", simdi.strftime("%Y%m%d_%H%M_") + etiket + ".html.gz"), "wt", encoding="utf-8") as g:
            g.write(txt)


def seri_oku(yol):
    kap = oku_csv(yol, "tarih")
    for r in kap.values():                                    # eski iki sütunlu satırlar
        r["kaynak"] = r.get("kaynak") or "investing"
        r["durum"] = r.get("durum") or "investing"
        r["as_of_utc"] = r.get("as_of_utc") or ""
        r["alinma_utc"] = r.get("alinma_utc") or ""
    return kap


def seri_yaz(yol, kap):
    with open(yol, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SERI_ALANLAR)
        w.writeheader()
        for k in sorted(kap):
            if dt.date.fromisoformat(k).weekday() >= 5:
                continue
            w.writerow({a: kap[k].get(a, "") for a in SERI_ALANLAR})


def birlestir(kap, d, v, kaynak, as_of, alinma, ondalik, uyarilar):
    """Tek bir otomatik değeri seriye işle (kurallar modül başında)."""
    k = d.isoformat()
    deger = f"{v:.{ondalik}f}"
    yeni = {"tarih": k, "kapanis": deger, "kaynak": kaynak, "durum": "investing" if kaynak.startswith("investing") else "yedek",
            "as_of_utc": as_of, "alinma_utc": alinma}
    eski = kap.get(k)
    if eski is None:
        kap[k] = yeni
        return "yeni"
    if eski["durum"] in ("manuel", "manuel_dogrulandi", "ayrisma"):
        if not kaynak.startswith("investing"):
            return "aynı"
        fark = abs(v / float(eski["kapanis"]) - 1)
        durum = "manuel_dogrulandi" if fark <= 0.005 else ("ayrisma" if fark > 0.03 else "manuel")
        if durum == "ayrisma" and eski["durum"] != "ayrisma":
            uyarilar.append(f"UYARI ayrışma {k}: manuel {eski['kapanis']} / investing {deger} (%{fark*100:.1f})")
        if durum != eski["durum"]:
            eski["durum"] = durum
            return "durum"
        return "aynı"
    if eski["durum"] == "yedek":
        if kaynak.startswith("investing"):
            kap[k] = yeni
            return "yedek→investing"
        return "aynı"
    # mevcut investing kaydı
    if not kaynak.startswith("investing"):
        return "aynı"
    if eski["kapanis"] != deger:
        kap[k] = yeni
        return "revizyon"
    return "aynı"


def manuel_isle(ad, kap, ondalik, simdi, uyarilar):
    yol = os.path.join(DATA, "manuel.csv")
    if not os.path.exists(yol):
        return
    with open(yol, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r.get("varlik") or "").strip().upper() != ad:
                continue
            try:
                d, v = tarih(r["tarih"]), sayi(r["deger"])
            except Exception:
                uyarilar.append(f"UYARI manuel satır okunamadı: {r}")
                continue
            if d.weekday() >= 5:
                continue
            k = d.isoformat()
            eski = kap.get(k)
            if eski and eski["durum"] in ("investing",):
                fark = abs(v / float(eski["kapanis"]) - 1)
                if fark > 0.03:
                    uyarilar.append(f"UYARI manuel {ad} {k} {v} investing {eski['kapanis']} ile %{fark*100:.1f} farklı – investing korundu")
                continue
            if eski and eski["durum"] in ("manuel", "manuel_dogrulandi", "ayrisma") and eski["kapanis"] == f"{v:.{ondalik}f}":
                continue
            kap[k] = {"tarih": k, "kapanis": f"{v:.{ondalik}f}", "kaynak": "manuel", "durum": "manuel",
                      "as_of_utc": "", "alinma_utc": simdi.strftime("%Y-%m-%d %H:%M")}


def topla(ad, kap_dosya, gi_dosya, aralik, ondalik, inst_id, urls, simdi, bugun):
    beklenen = onceki_is_gunu(bugun)          # en taze tamamlanmış iş günü
    zaman = simdi.strftime("%Y-%m-%d %H:%M")
    adaylar = []                              # (son_tarih, satırlar, kaynak, as_of, son_deger)

    def kaydet(etiket, url, kod, txt, rows, son_deger, as_of):
        rows = sorted({d: v for d, v in rows if aralik[0] < v < aralik[1] and d.weekday() < 5}.items())
        ozet = hashlib.sha256((txt or "").encode("utf-8", "ignore")).hexdigest()[:16]
        son = rows[-1] if rows else (None, None)
        log_yaz([zaman, url, kod, len(rows), son[0], son[1], ozet, beklenen, as_of.strftime("%Y-%m-%d %H:%M") if as_of else ""])
        ham_kaydet(simdi, etiket, txt)
        print(url, "HTTP", kod, "satır", len(rows), "son", son, "as_of", as_of)
        if kod == 200 and rows:
            adaylar.append((rows[-1][0], rows, etiket.split("_")[0], as_of, son_deger))

    for i, url in enumerate(urls):
        if i:
            bekle()
        try:
            kod, html = get(url)
        except Exception as e:
            kod, html = 0, ""
            print("hata", url, e)
        rows, son_deger, as_of = sayfa_oku(html)
        kaydet(url.split("//")[1][:2] + "_" + kap_dosya[:-4], url, kod, html, rows, son_deger, as_of)
        if adaylar and max(a[0] for a in adaylar) >= beklenen:
            break
    if not adaylar or max(a[0] for a in adaylar) < beklenen:
        bekle()
        try:
            url, kod, txt, rows = api_oku(inst_id, bugun)
        except Exception as e:
            url, kod, txt, rows = "api", 0, "", []
            print("api hata", e)
        kaydet("api_" + kap_dosya[:-4], url, kod, txt, rows, None, None)

    uyarilar, kap = [], seri_oku(os.path.join(DATA, kap_dosya))
    manuel_isle(ad, kap, ondalik, simdi, uyarilar)
    sayac = {}
    if adaylar:
        en = max(adaylar, key=lambda a: (a[0], a[3] or dt.datetime.min.replace(tzinfo=dt.timezone.utc)))
        kaynak = "investing_api" if en[2] == "api" else "investing"
        as_of_s = en[3].strftime("%Y-%m-%d %H:%M") if en[3] else ""
        for d, v in en[1]:
            if d < bugun:
                s = birlestir(kap, d, v, kaynak, as_of_s, zaman, ondalik, uyarilar)
                sayac[s] = sayac.get(s, 0) + 1
        # gün içi: sayfanın son değeri (kapanış değil); as_of değişmediyse yazılmaz
        if en[4] is not None and en[3] is not None:
            gi_yol = os.path.join(DATA, gi_dosya)
            onceki = []
            if os.path.exists(gi_yol):
                with open(gi_yol, encoding="utf-8") as f:
                    onceki = list(csv.DictReader(f))
            as_of_tr = en[3].astimezone(TR)
            if not onceki or (onceki[-1].get("as_of_utc") or "") != as_of_s:
                alanlar = ["zaman_utc", "tarih", "deger", "as_of_utc"]
                with open(gi_yol, "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=alanlar)
                    w.writeheader()
                    for r in onceki[-299:]:
                        w.writerow({a: r.get(a, "") for a in alanlar})
                    w.writerow({"zaman_utc": zaman, "tarih": as_of_tr.date().isoformat(),
                                "deger": f"{float(en[4]):.{ondalik}f}", "as_of_utc": as_of_s})
    elif ad == "USDTRY":
        rows, kaynak, kod = yedek_usdtry()
        rows = sorted({d: v for d, v in rows if aralik[0] < v < aralik[1] and d.weekday() < 5}.items())
        log_yaz([zaman, "usdtry_yedek:" + str(kaynak), kod, len(rows), rows[-1][0] if rows else None,
                 rows[-1][1] if rows else None, "", beklenen, ""])
        for d, v in rows:
            if d < bugun and d.isoformat() not in kap:        # yedek yalnız boş günleri doldurur
                birlestir(kap, d, v, kaynak, "", zaman, ondalik, uyarilar)
                sayac["yedek"] = sayac.get("yedek", 0) + 1
    seri_yaz(os.path.join(DATA, kap_dosya), kap)
    log_metni = open(os.path.join(DATA, "log.csv"), encoding="utf-8").read() if os.path.exists(os.path.join(DATA, "log.csv")) else ""
    for u in uyarilar:
        print(u)
        if (ad + ":" + u) not in log_metni:               # aynı uyarı log'a bir kez yazılır
            log_yaz([zaman, ad + ":" + u, "", "", "", "", "", beklenen, ""])
    son_tarih = max(kap) if kap else None
    print(f"{ad}: {sayac} · son kapanış {son_tarih} · beklenen {beklenen}")
    if not adaylar:
        print("VERİ ALINAMADI (investing):", ad)
        return False
    return True


def yedek_usdtry():
    """investing.com engellenirse USD/TRY günlük kapanış: Yahoo (TRY=X), sonra stooq."""
    out = []
    try:
        kod, txt = get("https://query1.finance.yahoo.com/v8/finance/chart/TRY=X?range=3mo&interval=1d")
        js = json.loads(txt)["chart"]["result"][0]
        for ts, c in zip(js["timestamp"], js["indicators"]["quote"][0]["close"]):
            if c:
                out.append((dt.datetime.fromtimestamp(ts, TR).date(), float(c)))
        if out:
            return out, "yahoo", kod
    except Exception as e:
        print("yahoo kur olmadı:", e)
    try:
        kod, txt = get("https://stooq.com/q/d/l/?s=usdtry&i=d")
        for r in csv.DictReader(txt.splitlines()):
            if r.get("Date") and r.get("Close"):
                out.append((tarih(r["Date"]), float(r["Close"])))
        out = out[-70:]
        if out:
            return out, "stooq", kod
    except Exception as e:
        print("stooq kur olmadı:", e)
    return [], None, 0


def spx_aylik(simdi):
    """S&P 500 ay sonu kapanışları (yalnız tamamlanmış aylar)."""
    bu_ay = simdi.astimezone(TR).strftime("%Y-%m")
    aylar, kaynak, kod = {}, None, 0
    try:
        kod, txt = get("https://stooq.com/q/d/l/?s=%5Espx&i=m")
        for r in csv.DictReader(txt.splitlines()):
            if r.get("Date") and r.get("Close"):
                aylar[r["Date"][:7]] = float(r["Close"])
        if aylar: kaynak = "stooq"
    except Exception as e:
        print("stooq olmadı:", e)
    if not aylar:
        try:
            kod, txt = get("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=5y&interval=1mo")
            js = json.loads(txt)["chart"]["result"][0]
            for ts, c in zip(js["timestamp"], js["indicators"]["quote"][0]["close"]):
                if c: aylar[dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m")] = float(c)
            if aylar: kaynak = "yahoo"
        except Exception as e:
            print("yahoo olmadı:", e)
    son = max(aylar) if aylar else None
    log_yaz([simdi.strftime("%Y-%m-%d %H:%M"), "spx_aylik:" + str(kaynak), kod, len(aylar), son, aylar.get(son), "", "", ""])
    if not aylar:
        print("SPX VERİSİ ALINAMADI"); return False
    yol = os.path.join(DATA, "spx_aylik.csv")
    eski = oku_csv(yol, "ay")
    for a, v in aylar.items():
        if a < bu_ay:
            eski[a] = {"ay": a, "kapanis": f"{v:.2f}"}
    with open(yol, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["ay", "kapanis"]); w.writeheader()
        for k in sorted(eski)[-60:]:
            w.writerow(eski[k])
    print("spx tamam:", kaynak, len(eski))
    return True


def main():
    os.makedirs(os.path.join(DATA, "raw"), exist_ok=True)
    simdi = dt.datetime.now(dt.timezone.utc)
    bugun = simdi.astimezone(TR).date()
    sonuc = []
    for i, v in enumerate(VARLIKLAR):
        if i:
            bekle()
        sonuc.append(topla(*v, simdi, bugun))
    if os.environ.get("SPX", "1") == "1":
        spx_aylik(simdi)   # başarısızlığı iş akışını düşürmez
    yol = os.path.join(DATA, "log.csv")
    with open(yol, encoding="utf-8") as f:
        satir = f.readlines()
    if len(satir) > 801:
        with open(yol, "w", encoding="utf-8") as f:
            f.writelines(satir[:1] + satir[-800:])
    raws = sorted(os.listdir(os.path.join(DATA, "raw")))   # ham sayfa arşivi: son 30 dosya
    for x in raws[:-30]:
        os.remove(os.path.join(DATA, "raw", x))
    return 0 if all(sonuc) else 1


if __name__ == "__main__":
    sys.exit(main())
