# cds-veri

Türkiye 5 yıllık CDS ve USD/TRY günlük kapanış arşivi (kaynak: investing.com). Erken uyarı taramaları bu dosyaları
`raw.githubusercontent.com` üzerinden okur; **depo herkese açık kalmalıdır**.

## Dosyalar (`data/`)
| Dosya | İçerik |
|---|---|
| `cds.csv`, `usdtry.csv` | `tarih,kapanis,kaynak,durum,as_of_utc,alinma_utc` – yalnız tamamlanmış iş günleri. İlk iki sütun eski biçimle aynı. |
| `gun_ici.csv`, `usdtry_gun_ici.csv` | Sayfadaki son değer ve investing'in güncelleme zamanı (`as_of_utc`) – kapanış değildir. |
| `manuel.csv` | Elle giriş: `varlik,tarih,deger,not` (varlik = `CDS` veya `USDTRY`). Değer tr.investing.com'dan alınır. |
| `cds_kontrol.csv` | Kontrol serisi (Gedik bülteni, kaynak Bloomberg). **Ana seriye ve alarma girmez.** |
| `spx_aylik.csv` | S&P 500 tamamlanmış ay sonu kapanışları. |
| `log.csv` | Her deneme: adres, HTTP, satır, son tarih/değer, beklenen tarih, investing `as_of`. |
| `son_calisma.txt` | Son çalışmanın zamanı ve sonucu. |

**durum:** `investing` · `yedek` (yalnız USD/TRY, Yahoo/stooq boş günü doldurdu) · `manuel` · `manuel_dogrulandi`
(investing aynı günü %0,5 içinde verdi) · `ayrisma` (investing ile >%3 fark; teyitsiz say).
Manuel değer otomatik çekimle ezilmez; investing kendi değerini revize ederse güncellenir.

## Elle giriş
1. **Issue ile (telefondan kolay):** yeni issue aç, başlık `CDS 2026-12-03 283.10` (veya `USDTRY 2026-12-03 50.8845`).
   İş akışı değeri ekler, işler, sonucu yorum olarak yazar ve issue'yu kapatır. Yalnız depo sahibinin issue'su kabul edilir.
2. **Dosya ile:** `data/manuel.csv`'ye satır ekle; kaydetme iş akışını tetikler.

## Çalışma
`.github/workflows/cds.yml` – hafta içi 8 zamanlanmış çalışma (UTC 03:17, 05:23, 12:37, 13:07, 18:47, 20:13, 22:07, 23:37),
Cumartesi 07:17, elle/dış tetik (`workflow_dispatch`) ve `manuel.csv` değişikliği. GitHub zamanlamaları atlayabildiği için
dış tetikleyici (cron-job.org → `workflow_dispatch`) önerilir.

Not: investing.com CDS günlük kapanışını D+1 akşamı – D+2 sabahı yayımlıyor; 09:41 İstanbul'da D-1 kapanışı yapısal olarak bulunmayabilir.
