# Pusula YKS v10.0.1 — Stabilization & Integrity Edition

Tarih: 11 Aralık 2026. Kaynak adayı; ticari/üretim kabulü değildir.

## Baz ve kapsam
- Orijinal `Pusula_YKS_v10.0.0.zip` SHA-256: `8476a9111d3d7b222c50eaf9edafcdcb800dad407d836b55d6b49ee828bf0908`.
- Önceki denetimin F-01–F-06 bulgularına hedefli düzeltme. F-07 bağımlılık kilitlemesi ayrı formal QA aşamasına bırakıldı; sahte lock veya gevşetilmiş bağımlılık kapısı yok.
- Yeni veri tabanı şeması yok: `10015` korunur. Mevcut kayıtlar otomatik değiştirilmez. Gerçek v9/v10 kullanıcı verisiyle geçiş ve önceden bozulmuş kaynak bağlantılarının onarımı doğrulanmadı.

## Düzeltmeler
| Bulgu | Düzeltme | Durum |
|---|---|---|
| F-01 | Göreve bağlı veya konuya eşleştirilmiş kaynağın adı, dersi, yayınevi, baskısı ve türü değiştirilirse 409; not/seviye güncellenebilir. Konu eşleştirmesi varken birim/kapsam değişikliği de engellenir. | Yeni API işlemleri için doğrulandı |
| F-02 | v10.0.0 kanonik makbuz hash'i korunur; yalnızca startMinute=null olan görev için önceki biçim de kabul edilir. İçeriği veya zamanı değiştiren tekrar 409. | Simüle eski makbuzlar ve yeni makbuz doğrulandı; gerçek v9 veri göçü açık |
| F-03 | Eski görev API, v1 oluşturma/düzenleme, toplu görev ve görüşme kararında ortak metin validasyonu. strip() sonrası en az 2 karakter; geçerli metinler v1 makbuz kimliği korunması için sessizce yeniden yazılmaz. | 4 parametreli çoklu API negatif testleri geçti; tüm alanlar için genel katalog zorunluluğu getirilmedi |
| F-04 | Geçmiş saatsiz görev kayıtlarına izin korunur; geçmiş tarihe yeni saat bloğu ataması 422. Geçmişten geleceğe tampon taşıma korunur. | Test edildi |
| F-05 | Kaynak oluşturma Chromium seçicisi ve yeni ders select alanı düzeltildi. | Tam eski DOM regresyonu geçti |
| F-06 | CI'ya iki v10 Chromium senaryosu, bütün statik JS dosyalarının çapraz platform sözdizimi kontrolü eklendi. | Kaynakta düzeltildi; uzak CI koşulmadı |
| F-07 | Tam transitive Python/Flutter kilidi ve üretim provenance. | Açık; mevcut sürüm koşulları korunuyor |

Kaynak kimliği değişecekse farklı adla yeni baskı/kaynak oluşturun. Eski görevlerin akademik bağlantıları korunur. Önceden var olan tutarsız kaynak kayıtları otomatik düzeltilmez; gerçek veri üzerinde kontrollü inceleme gerekir.

## Sürüm ve geçiş
- Backend health/readiness, Windows başlatıcısı/kurulum metadata, Flutter sürümü `10.0.1+10001`, PWA cache `pusula-shell-v10001` ve asset query `v=10001` birlikte güncellendi.
- Sağlık sürümü tam eşleşme istediğinden eski mobil/Online istemciler ve yeni sunucu birlikte yükseltilmelidir. Eski sunucudaki outbox'ları önce eşitleyin. Yerel veriyi yedekleyin. Eski uygulamayı tamamen durdurun. Yeni ZIP'i eski projenin üzerine açmayın. PWA güncellemesinde tüm sekmeleri kapatıp yeniden açın.
- Üretim verisine müdahale edilmedi; orijinal ZIP değiştirilmedi. Kaynak pakette EXE/APK/IPA yoktur.

## Koşulan testler
Python 3.13.5 / Linux; kurulu bağımlılıklar hedef pinlerle eşleşmiyor (3/12 uyumlu, 9 uyumsuz). Yeni 14 testin baz koşumu 12 FAIL / 2 PASS; toplu görev yolu baz koşumdan sonra doğru `/api/v1/coach/tasks/bulk` olarak düzeltildi (baz koşumdaki başarısız testler bu adıma ulaşmamıştı). Son durumda 14/14 PASS.

- 176 benzersiz Python testi: dört bağımsız, örtüşmeyen dosya grubu (53 + 39 + 55 + 29); 176 PASS, 0 FAIL, 0 SKIP. İki önceki tek parça koşum süre sınırına takıldı; kabul sayımına alınmadı. Bir yanlış çalışma diziniyle yapılan toplama girişimi düzeltilerek yeniden koşuldu.
- 17 JS syntax: PASS. Beş Node.js test kümesi: PASS. Eski sürüm PWA cache anahtarının temizlenmesi ayrıca test edildi.
- Eski Chromium DOM + TestClient: PASS. Yeni v10 Chromium DOM + TestClient: 5/5 kontrol grubu PASS.
- Gerçek Uvicorn HTTP API: PASS. Yerel TLS doğrulaması: PASS.
- Hedef bağımlılık kapısı: FAIL (3/12). Formal temiz hedef ortam, gerçek Chromium HTTP/outbox, UX ve beş öğrenci kabulü, yeni yük testi, Flutter/native Windows/Android/iOS, Docker, uzak CI, üretim güvenliği ve imzalı ikililer bu sürüm için açık. Önceki v10.0.0 sonuçları bu sürümün kanıtı sayılmaz.

## Sonuç
F-01–F-05 için hedefli kaynak regresyonu olumlu. F-06 yerel kaynak ve sözdizimi düzeyinde olumlu. Formal bağımlılık ve üretim kabulü NO-GO. Bir sonraki aşama temiz, hedef sürümlü ortamlarda çözümleme/kilitleme, gerçek v9/v10 göç ve tam platform kabulüdür. Ayrı kanıt paketinde test logları ve değişiklik listesi bulunur.
