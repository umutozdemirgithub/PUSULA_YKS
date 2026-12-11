# Pusula YKS v10.0.0 — Kaynak kabulü

Bu sürüm v9 Windows UTF-8 düzeltmeli kaynak paketini temel alır. v9'un başarılı Windows kurulumu v10'un yerel cihaz kabulü sayılmaz.

- Python: önceki 160 test ve 2 yeni profil/fotoğraf/kaynak/saat planı/şema regresyon testi. Son koşum sonucu aşağıdaki rapordadır.
- JavaScript: bütün statik JS dosyaları `node --check`; beş mevcut Node test kümesi geçti.
- Chromium DOM: gerçek FastAPI TestClient ve geçici SQLite kullanılarak 12 renk, bordo, fotoğraf yükleme ve kart URL'si; seçimli güçlü/zayıf dersler; saat bloğundan görev oluşturma ve taşıma; kaynak sınıflandırma ve tekrar panelinin kaldırılması; konu KPI ve JS hata kontrolü. Bu test gerçek ağ veya fiziksel cihaz kabulü değildir. Bu ortamda Chromium localhost ağ erişimi yönetici politikasıyla engellenmiştir.
- Windows: v10 PyInstaller/Inno Setup, bildirim alanı, ilk kurulum, güncelleme ve internet kapalı temiz cihaz kabulü açık. Python bağımlılıklarının v9 Windows kabulü v10 yeni pystray bağımlılığının kabulü değildir.
- Android/iOS: v10 Flutter analyze/test, native derleme, imzalama ve gerçek cihaz kabulü açık. Mobilde palet, fotoğraf ve profil seçimleri kaynak düzeyinde eklendi; web saat planı ve kaynak yönetimiyle tam parite iddiası yoktur.
- Lisans/aktivasyon ve güvenli otomatik güncelleme tamamlanmamıştır. Dağıtım klasörleri gerçek imzalı ikili üretilene kadar boştur.

## Kullanıcı kabulü
1. v9 yerel veritabanını yedekle; eski sunucuyu tamamen kapat; v10 pilot EXE'yi üret ve kur. Eski öğrenci kayıtları ve giriş korunmalı.
2. Başlatıcı tarayıcıyı açmalı, sistem tepsisine gizlenmeli; pencere X ile kapanınca yerel API çalışmalı. Tepsi menüsünden tekrar aç, yedek al, tamamen kapat.
3. 12 renk arasından bordo seç; fotoğraf yükle/değiştir/kaldır; kartı ve profil seçimlerini kontrol et.
4. Görev formunda tür bazlı alanları, koç onayı ve doğrulama sınırlarını kontrol et. Boş saat bloğuna tıkla, yeni görev oluştur ve mevcut görevi başka saate taşı; çakışma reddedilmeli.
5. Konu merkezi ve kaynak kütüphanesinde kayıt aç, filtrele ve düzenle. Kaynak sayfasında ayrı Aralıklı tekrar paneli olmamalı.
6. Öğrenci APK'da sonuç girişini, fotoğraf/renk profilini ve oturum yetkilerini gerçek cihazda kontrol et.

## Son kaynak testi sonuçları
```text
........................................................................ [ 44%]
........................................................................ [ 88%]
..................                                                       [100%]
162 passed in 31.39s
PASS 12 colors, burgundy, upload and card image URL
PASS strong/weak multi-select persistence
PASS click-to-create task and click-to-move existing task
PASS resource creation, classification, removal of separate repeats panel
PASS topic dashboard KPI and no browser script exceptions
== qa/offline_milestones_test.cjs ==
PASS WebCrypto AES-GCM/PBKDF2, wrong password, tamper, TTL, future clock, milestone transitions
== qa/outbox_idb_test.cjs ==
PASS simulated IndexedDB migration, rollback and conflicting legacy record preservation
== qa/outbox_test.cjs ==
PASS outbox encrypted persistence, account isolation, role/path/topic validation, duplicate guard, stable replay identity, retry, conflict and ordered drain
== qa/shell_cache_test.cjs ==
PASS version-isolated immutable public shell, offline navigation, API bypass, activation cleanup
== qa/vault_renew_test.cjs ==
PASS encrypted vault renewal, throttle, identity mismatch, lock and deletion protection

```
