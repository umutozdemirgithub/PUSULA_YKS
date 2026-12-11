# v10.0.1 — Dağıtım ve kabul planı

**Bu paket bir üretici kaynak paketidir, hazır ticari dağıtım değildir.** OFFLine, ONLine, Android ve IOS boş olarak teslim edilir. Kurulum dosyaları ancak ilgili platformda gerçek derleme gerçekleştiğinde oluşturulur.

## Windows (iki ayrı kurulum)

- Inno Setup 6.3+ sihirbazı: Türkçe/İngilizce, kullanıcı başına kurulum, ayrı ürün kimlikleri, Başlat menüsü ve isteğe bağlı masaüstü kısayolu, kaldırma kaydı. Kurulum dosyası PyInstaller onedir çıktısını tek EXE içinde paketler. Python, geliştirici SDK veya pip son kullanıcı için gerekli olmayacak şekilde tasarlanmıştır.
- Offline uygulama: `127.0.0.1:8765`, ilk açılışta yerel koç oluşturma, yerel yedek alma; `%LOCALAPPDATA%\PusulaYKS\Offline\data\pusula.sqlite3`. Kurulum kaldırılması veri dizinini silmez. Port meşgulse açılış başarısız olur; kullanıcıya bildirilir. Başlatıcı kapatılınca yerel sunucu durur. Veritabanı yedeği şifrelenmemiştir; güvenli depoya alınmalıdır.
- Online uygulama: yerel backend içermez. Kullanıcının HTTPS adresi sağlık testi sonrası `%LOCALAPPDATA%\PusulaYKS\Online\connection.json` içine yazılır. Kimlik bilgileri başlatıcıda saklanmaz. Oturumlar ve PWA önbelleği tarayıcı tarafından yönetilir. Sunucu değiştirmeden önce bekleyen işlemler eski sunucuda eşitlenmelidir; Online başlatıcı bu kuyruğu kendisi denetlemez.
- Windows imzası: `signtool` ile üretici sertifikası ve zaman damgası. Sertifika özel anahtarı paketlenmez. İmzasız kurulum çıktıları yalnızca üretici pilot dizinine gider. Üretim sertifikası yoksa imzalı çıktı üretilemez.

### Kabul adımları

1. Temiz Windows 11 x64 VM veya gerçek test cihazında Python/SDK bulunmadığını doğrula.
2. Offline kurulum EXE'sini ağ kapalıyken çalıştır. İlk koç hesabı oluştur; öğrenci oluştur, görev ata ve test hesabıyla sonucu gönder, koç onayı ve rapor üret. Yedek al, uygulamayı kapat, tekrar aç. Kaldırıp yeniden kurduğunda yerel kayıtların korunmasını doğrula.
3. Online kurulum EXE'sini yükle; geçersiz HTTP, yanlış sürüm ve ulaşılmaz adres reddini; geçerli HTTPS bağlantısını, adres saklama ve oturum davranışını doğrula. Offline ve Online verilerinin karışmadığını kontrol et.
4. `signtool verify /pa` ile imzaları doğrula; temiz cihaz güvenlik taramasını tamamla. Kurulum ve kaldırma kabulü başarılı olmadan kullanıcıya gönderme.

## Android

Önce `flutter analyze --no-pub`, `flutter test --no-pub`, sonra HTTPS Release APK; Dart obfuscation ve sembol arşivi (semboller üreticide kalır). `apksigner verify --verbose --print-certs` ile doğrulama. APK imzalama anahtarını güvenli ve yedekli tut. Kurulum, davet, görev formu, kamera, bildirim, bağlantı kaybı/eşitleme, adres değişimi ve eski sürümden güncelleme kabulü gerçek cihazda yapılır. APK dosyası Android içindir; iOS veya Windows'ta çalışmaz.

## iOS

Mac/Xcode olmadan IPA oluşturulmaz. Apple Developer imzası, doğru export seçenekleri ve provisioning gereklidir. Simülatör testi gerçek cihaz kabulü değildir. `codesign --verify --deep --strict` üretim betiğinde kontrol edilir. TestFlight/App Store veya kayıtlı cihazlara Ad Hoc dağıtım seçilir. Fiziksel cihaz, Apple inceleme ve sunucu bağlantısı ayrı kabul kapılarıdır.

## Açık ürün gereksinimleri

- Tam web–mobil eşitliği ve her modülde offline çalışma henüz doğrulanmamıştır.
- Windows başlatıcıları tarayıcı tabanlıdır. Gerçek kurulum, kaldırma ve veri koruma kabulü açık.
- Ürün lisanslama/aktivasyon, imzalı güncelleme akışı, kod gizliliği sertifikasyonu ve merkezi ödeme entegrasyonu tamamlanmamıştır.
- Gerçek push, üretim TLS/işletim, yedek geri dönüşü ve bağımsız güvenlik denetimi açık.
- Offline ile merkezi sunucu arasında otomatik akademik veri göçü yoktur; ayrı çalışma modelleridir.

Derlenmiş ürünlerin SHA-256 özetleri derleme betiklerinde gösterilir. İmzaları doğrulamadan yayınlamayın. Üretici ZIP'ini veya imzalama anahtarlarını kullanıcıya vermeyin.


## Windows derleme duzeltmesi

Windows PowerShell 5.1 native arguman aktariminda `struct.calcsize("P")` icindeki tirnaklar kaybolabiliyordu. 64-bit kontrolu tirnak gerektirmeyen `sys.maxsize.bit_length()` ile degistirildi. Yeni kontrol 32-bit icin 1, 64-bit icin 0 doner. Python kontrolu Linux ortaminda sinandi; Windows EXE derlemesi yeniden dogrulanmadi. Onceki kabul raporlari bu degisikligin Windows derleme kabulunu temsil etmez.

## Windows UTF-8 ve staging yolu düzeltmesi

Windows üretim betiği `PYTHONUTF8=1` kullanır. Kaynak sözleşme testlerinde ve ilgili QA araçlarında UTF-8 açık olarak belirtilmiştir. PyInstaller giriş dosyaları staging altında `distribution/windows` dizininden okunur. Test kapıları korunmuştur. Yeni temiz ZIP içinden `URETICI_WINDOWS.bat` ile seçenek 1 yeniden çalıştırılmalıdır.
