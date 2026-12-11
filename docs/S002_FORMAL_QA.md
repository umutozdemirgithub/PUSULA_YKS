# Pusula YKS v10.0.1 — S002-RC01 Formal QA & Dependency Locking

Tarih: 11 Aralık 2026. **Kaynak adayı; formal S002, cihaz ve üretim kabulü verilmedi.**

## Baz ve değişiklik sınırı
- S001 exact ZIP SHA-256: `4834c0433e653c7d1d740bda77a682a62563a0907506a3152b01cb6801ccf1e9`. 209/209 manifest doğrulandı.
- Uygulama sürümü 10.0.1, SQLite şeması 10015, tüm backend akademik kaynakları, web JS/CSS/HTML ve Flutter `lib/` aynen korundu. S001 güvenlik ve akademik bütünlük düzeltmeleri değişmedi. Hedef doğrudan bağımlılık sürümleri değiştirilmedi.
- S002 değişiklikleri: hash'li hedef-platform wheel lock adayı üretimi, manifest/kurulum/ortam kontrolü; Python/Flutter kabulinde otomatik yeniden çözümlemenin kaldırılması; CI aday üretimi ve formal kabulün ayrı workflow'lara bölünmesi; Windows temiz kabul kapsamı; Docker/Windows derleme kapısı; QA venv'lerinin sahneleme dışı tutulması; gerçek v10.0.0 kaynak geçişi denetimi.
- İki eski mobil kaynak sözleşmesi testi kasıtlı yeni kilit politikasına uyarlanmıştır; çapraz sürücü ve diğer regresyon kontrolleri korunmuştur. Yeni testler: 30.

## Windows'ta ilk adım — yalnızca lock adayı üretimi
Temiz kaynak kökünde PowerShell kullanın. Python 3.13 x64 gerekir. Komut gerçek PyPI paket çözümlemesi yapar; kullanıcı veri tabanını açmaz. İlk olarak QA profilini çözümleyin:

```powershell
Set-Location 'C:\PUSULA_S002\Pusula_YKS_v10.0.1_PREMIUM\Kaynak Kodlar'
py -3.13 -m venv .venv-lock
$py = Join-Path (Get-Location) '.venv-lock\Scripts\python.exe'
& $py backend\qa\dependency_lock.py generate qa
if ($LASTEXITCODE -ne 0) { throw 'QA lock resolution failed; preserve the error.' }
& $py backend\qa\dependency_lock.py check qa
if ($LASTEXITCODE -ne 0) { throw 'QA lock check failed.' }
Get-ChildItem backend\locks -File
```

Çıkan `.txt` ve `.json` dosyalarının ikisini ve komut logunu incelemeye gönderin. Bunlar adaydır, imza veya kabul kanıtı değildir. Çözümleme başarısızsa hedef sürümleri kendi kendinize düşürmeyin. QA adayı incelendikten sonra `backend/qa/accept_clean_windows.ps1` ile yeni venv'de hash'li kurulum, tam regresyon, Chromium ve HTTP/TLS testleri yapılabilir. Windows runtime, dev ve desktop profillerini aynı şekilde ayrı üretin. `--replace` yalnızca bilinçli güncellemede kullanılır. Python lock dosyaları OS, mimari ve CPython major/minor için ayrıdır; Python patch/pip bilgisi kayıtlı, tam araç zinciri henüz kilitli değil.

## Uzak CI
Kaynak kökünü yetkili bir GitHub reposunda kullanın. Manuel `Pusula dependency lock candidates (not acceptance)` workflow'u aday lock artifact'leri oluşturur. Üretim runtime adayları Dockerfile'daki sabitlenmiş base image içinde çözülür. Flutter SDK 3.47.9 ile `pubspec.lock` adayı üretilir. Adayları inceleyip ilgili dosyaları repoya commit edin; `Pusula source quality` workflow'u ancak mevcut lock dosyalarını tüketir, otomatik üretmez. Python bağımlılıkları `--require-hashes --only-binary=:all:` ile kurulur. Flutter `--enforce-lockfile` kullanır. Mobil lock yoksa derleme durur. Tam build provenance, OS/toolchain, Gradle/CocoaPods, GitHub action commit SHA, SBOM ve güvenlik taraması açık.

## Yerel sonuçlar
- 206 benzersiz Python testinin tümü PASS; 55 + 55 + 37 + 59 örtüşmeyen gruplar. İlk tam koşum süre sınırına takılmış ve bir eski mobil kaynak testi önceki kilitsiz adımı beklediği için FAIL olmuştur; düzeltilen sözleşmeyle bağımsız gruplar yeniden koşulmuştur.
- 17 JavaScript dosyası, 5 Node test kümesi, eski Chromium DOM, yeni v10 DOM (5 kontrol), UX (11/11), 5 öğrenci (326/326), Uvicorn HTTP, yerel doğrulanmış TLS PASS.
- Gerçek v10.0.0 ZIP kullanılarak `python backend/qa/upgrade_v1000.py ORIGINAL_ZIP`: 74 tablo, 109 satır aynen korunur; iki gerçek eski create-task makbuzu tekrar oynatılır, dört çatışma reddedilir; orijinal sentetik DB değişmez, SQLite integrity/FK PASS. Gerçek v9 kaynak/DB yok; v9 simülasyonu eski regresyonda geçer. Gerçek kullanıcı verisi açılmadı.
- PyPI DNS çözümleme hatası: hedef lock üretilemedi. Önceden kurulu sürümler 3/12 uyumlu; sonuçlar hedef ortam kabulü değil. Flutter, Docker, Windows/PowerShell, iOS, uzak CI koşulmadı. Üç Chromium ağ senaryosu ERR_BLOCKED_BY_ADMINISTRATOR; gerçek tarayıcı ağ/offline kabulü açık. Bu aşamada yük testi yeniden koşulmadı. Kaynak uygulama kodu değişmedi.

## Kabul
Lock mekanizması: yerel negatif testlerle doğrulandı. Gerçek lock dosyaları: OPEN. Hedef ortam: FAIL/OPEN. Gerçek v10.0.0 sentetik kaynak geçişi: PASS (kurulu sürümlerde). v9 gerçek geçişi: OPEN. Uzak CI, SBOM, platform/üretim: OPEN. S002 formal kabul: NO-GO. İlk dış kabul adımı Windows QA lock çözümlemesi, ardından gözden geçirilmiş lock ile temiz koşumdur.
