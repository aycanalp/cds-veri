"""CDS KONTROL serisi: Gedik Yatırım günlük Eurobond bülteni (kaynak Bloomberg).

Yalnız kalite kontrolü içindir: data/cds_kontrol.csv'ye yazar, ana seriye (cds.csv) ve alarm hesabına GİRMEZ.
Bültendeki CDS 2–3 iş günü geride olabilir; değer, bültendeki sütun tarihiyle kaydedilir.
Her hata yutulur; iş akışını düşürmez.
"""
import csv, datetime as dt, io, os, re, sys

LISTE = "https://gedik.com/yurt-disi-piyasa-bultenleri/eurobond-fiyat-bulteni?page=1"
PDF_RE = re.compile(r"(?:https:)?//cdn\.gedik\.com/cdn/bulletin/\d{4}/\d{2}/\d{2}/Eurobond_Bulten_[^\"'\s<>]+\.pdf")
BASLIK_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s+\d{2}/\d{2}/\d{4}\s+De[ğg]i[şs]im\s*\(bps\)")
TR_CDS_RE = re.compile(r"^T[üu]rkiye\s+(\d{2,4}[.,]\d+)\s+(\d{2,4}[.,]\d+)\s+(-?\d+[.,]\d+)(?:\s|$)")  # satır sonunda grafik etiketleri olabilir
YOL = os.path.join("data", "cds_kontrol.csv")
ALANLAR = ["tarih", "deger", "kaynak", "bulten", "alinma_utc"]


def get(url):
    try:
        from curl_cffi import requests as cr
        r = cr.get(url, impersonate="chrome", timeout=40)
        return r.status_code, r.content
    except Exception:
        import requests
        r = requests.get(url, timeout=40, headers={"User-Agent": "Mozilla/5.0"})
        return r.status_code, r.content


def cds_bul(pdf_bayt):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bayt)) as pdf:
        for sayfa in pdf.pages[:3]:
            tarih = None
            for satir in (sayfa.extract_text() or "").splitlines():
                satir = satir.strip()
                m = BASLIK_RE.search(satir)
                if m:
                    tarih = dt.date(int(m[3]), int(m[2]), int(m[1]))
                    continue
                m = TR_CDS_RE.match(satir)
                if m and tarih:
                    v = float(m[1].replace(",", "."))
                    if 30 < v < 3000:
                        return tarih, v
    if os.environ.get("GEDIK_TANI") == "1":                  # tanı: ayrıştırılamayan bültenin ilgili satırları
        with pdfplumber.open(io.BytesIO(pdf_bayt)) as pdf:
            for i, sayfa in enumerate(pdf.pages[:3]):
                for satir in (sayfa.extract_text() or "").splitlines():
                    if re.search(r"rkiye|bps|CDS|De.i.im", satir):
                        print(f"  s{i+1}| {satir}")
    return None, None


def main():
    simdi = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    mevcut = {}
    if os.path.exists(YOL):
        with open(YOL, newline="", encoding="utf-8") as f:
            mevcut = {r["tarih"]: r for r in csv.DictReader(f)}
    islenmis = {r["bulten"] for r in mevcut.values()}
    kod, sayfa = get(LISTE)
    metin = sayfa.decode("utf-8", "ignore").replace("\\/", "/") if kod == 200 else ""
    linkler = sorted({"https:" + u if u.startswith("//") else u for u in PDF_RE.findall(metin)})
    print("gedik liste HTTP", kod, "pdf", len(linkler))
    yeni = 0
    for url in linkler[-5:]:
        ad = url.rsplit("/", 1)[1]
        if ad in islenmis:
            continue
        try:
            k, b = get(url)
            tarih, v = cds_bul(b) if k == 200 else (None, None)
        except Exception as e:
            print("gedik pdf hata", ad, e)
            continue
        print("gedik", ad, "→", tarih, v)
        if tarih and tarih.isoformat() not in mevcut:
            mevcut[tarih.isoformat()] = {"tarih": tarih.isoformat(), "deger": f"{v:.2f}", "kaynak": "gedik_bloomberg",
                                         "bulten": ad, "alinma_utc": simdi}
            yeni += 1
    if yeni:
        with open(YOL, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=ALANLAR)
            w.writeheader()
            for t in sorted(mevcut)[-250:]:
                w.writerow(mevcut[t])
    print("gedik kontrol: yeni", yeni)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # kontrol serisi hiçbir zaman iş akışını düşürmez
        print("gedik kontrol hata:", e)
        sys.exit(0)
