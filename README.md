# Pusula YKS v10.0.1 PREMIUM
## Professional Distribution Edition — üretici kaynak ve derleme paketi

**S002-RC01 — Formal QA altyapısı (kabul bekliyor).** Uygulama sürümü 10.0.1 ve şema 10015 korunmuştur. Bu kaynak pakette doğrulanmış lock dosyaları yoktur; formal kurulum ve derleme, önce gerçek hedef ortamda lock adayları üretilip incelenene kadar bilinçli olarak durur. Adımlar: `docs/S002_FORMAL_QA.md` ve `backend/locks/README.md`.

Bu ZIP üretici içindir. Hazır dağıtım ikilileri **henüz üretilmemiştir**. Dört dağıtım klasörü bilerek boştur. Derleme betikleri gerçek imzalı ikili üretilmeden bunlara dosya yerleştirmez. ZIP'i eski bir proje üzerine çıkarmayın.

### Hedef klasörler

| Klasör | Derleme sonrası hedef | Dağıtım |
|---|---|---|
| `OFFLine` | `Pusula_YKS_Offline_Setup.exe` | Windows x64 yerel, internet gerektirmeyen uygulama |
| `ONLine` | `Pusula_YKS_Online_Setup.exe` | Windows x64, HTTPS merkezi sunucu başlatıcısı |
| `Android` | `android_mobil_uygulama.apk` | Üretici imzalı Android Release |
| `IOS` | `ios_mobil_uygulama.ipa` | Apple imzalı ve uygun dağıtım kanalı |
| `Kaynak Kodlar` | backend, mobile, distribution, docs, test ve CI | Sadece üretici |

Windows başlatıcıları mevcut web arayüzünü varsayılan tarayıcıda açar; ayrı bir native masaüstü akademik arayüz değildir. Offline sürüm yerel FastAPI sunucusu ve SQLite ile internet olmadan temel akademik işlevleri sunmayı hedefler. Sunucu sadece `127.0.0.1:8765` üzerinde dinler; telefon ve uzak öğrenci erişimi sağlamaz. Online istemci sunucuyu içermez. İki modun veri alanları ayrıdır. Offline sürümde tutulan veri merkezi sunucuya kendiliğinden taşınmaz.

### Üretici için Windows

1. 64 bit Windows 11, Python 3.13 x64 (Python Launcher dahil), Inno Setup 6.3+ ve internet bağlantısı hazırlayın. Inno Setup kurulumunda Türkçe dil dosyası bulunmalıdır.
2. `distribution/URETICI_WINDOWS.bat` çalıştırın. Seçenek 1 imzasız **pilot** kurulumları `Kaynak Kodlar/LOCAL_TEST_OUTPUT` içine üretir. Seçenek 2 imzalama sertifikasının parmak izini ve Windows SDK `signtool.exe` yolunu ister; başarılı üretim ve imza doğrulamasından sonra hedef klasörlere kopyalar.
3. Python/PyInstaller ve uygulama bağımlılıkları yalnızca üretim aşamasında kurulur. Kullanıcıya kaynak veya BAT vermeyin. Temiz Windows cihazında ağ kapalı offline kurulum, yerel giriş, görev, deneme, yedekleme, kaldırma ve yeniden kurma testlerini yapın. Online sürümü gerçek HTTPS sunucusunda sınayın.

### Üretici için Android

Flutter/Android SDK/JDK hazır olmalı. `mobile/android/key.properties.example` dosyasını örnek alarak özel anahtarınızı **paketin dışında** güvenli tutun; gerçek `key.properties` dosyasını kaynak dizininde sadece yerel derleme sırasında kullanın. `distribution/URETICI_ANDROID.bat` çalıştırın, HTTPS v10.0.1 sunucusunu girin. Flutter analiz/test, Release derleme ve `apksigner verify` geçmeden dağıtım APK'sı kopyalanmaz. Debug testleri için `mobile/android_mobil_uygulama.bat` korunur. Debug APK'yı ticari dağıtmayın. Android imza anahtarı sürüm güncellemelerinde aynı olmalıdır.

### Üretici için iOS

Mac, Xcode, Flutter, Apple Developer hesabı, uygun Bundle ID ve imzalama/provisioning yapılandırması gerekir. `mobile/KUR_FLUTTER_MACOS.sh` simülatör projesini hazırlar. Önce Xcode'da Signing & Capabilities ayarlarını yapın. Üretim için:

```bash
cd 'Kaynak Kodlar'
export PUSULA_API_BASE='https://gercek-sunucu-adresiniz'
export PUSULA_EXPORT_OPTIONS='/guvenli/dizin/ExportOptions.plist'
bash distribution/BUILD_IOS.sh
```

IPA yalnızca uygun Apple dağıtım yetkileriyle kullanılabilir. TestFlight/App Store veya kayıtlı cihazlarda Ad Hoc kabulü gereklidir. iOS için Windows EXE oluşturulmaz.

### Merkezi sunucu (üretici/kurum işletimi)

- Geliştirme: `backend/BASLAT_WINDOWS.bat` ilk koçu oluşturur ve `http://127.0.0.1:8000` adresinde çalışır. LAN denemesi için ayrı sentetik veritabanı açan `BASLAT_LAN_TEST_WINDOWS.bat` vardır. Gerçek kişisel verilerle açık HTTP kullanmayın.
- Üretim: `backend/compose.tls.yaml`, `Caddyfile`, kalıcı veri hacmi ve gerçek `PUSULA_DOMAIN` ile HTTPS dağıtımı yapılandırın. Güvenli çerez ve doğru host kısıtları gereklidir. Tailscale kullanılıyorsa üretim konfigürasyonunda yalnızca yetkili cihazlar erişmeli ve HTTPS korunmalıdır. Kullanıcının sunucu adresi hiçbir dağıtım dosyasına zorunlu sabitlenmez.
- Sağlık kontrolü: `/api/health` içinde `status: ok` ve `version: 10.0.1`; hazır oluş kontrolü `/api/ready`.
- Mobil ve Online başlatıcı v10.0.1 sağlık yanıtını bekler; merkezi sunucuyu uyumlu sürüme yükseltin. Eski veriyi yedekleyip kontrollü yükseltin; şema sürümü 10015 olarak yükseltilir. Mobilde adres değişiminden önce kuyrukları eşitleyin.
- `backend/manage.py --help` ilk hesap, bakım ve yedekleme seçeneklerini gösterir. Yedekleri güvenli ortamda tutun; gerçek verileri bu ZIP'e koymayın.

### Mevcut akademik işlevler ve sınırlar

Koç, asistan, öğrenci, veli rol ayrımı; atomik görev–deneme–günlük ilişkileri, ölçümler ve aralıklı tekrar, kaynak matrisi, plan revizyonları, mesajlaşma, karne, mobil görev formları ve dinamik sunucu bağlantısı korunmuştur. Web/mobil tam işlev paritesi, tüm ekranlarda offline çalışma, tam push teslimi, ödeme sağlayıcısı, ulusal referans verileri, tam kurumsal yönetim ve cihaz kabulü açık konulardır. Offline yerel veritabanı diskte SQLite olarak saklanır; cihazın Windows hesabı ve disk şifrelemesi ile korunması gerekir. PyInstaller paketlemesi kaynak gizliliğini garanti etmez. Lisans aktivasyonu ve güvenli otomatik güncelleme ayrı geliştirme konularıdır.

Ayrıntılar: `docs/DAGITIM_VE_KABUL.md`, `docs/TEST_DURUMU.md`, `docs/ISLETIM_VE_GUVENLIK.md`. Gerçek derleme ve kabul tamamlanmadan ticari dağıtım yapmayın. Kaynak bütünlüğü ana paketteki SHA-256 manifesti ile doğrulanabilir.

### v10 yenilikleri
- Offline başlatıcı sunucu hazır olduğunda tarayıcıyı açar ve sistem tepsisi hazırsa kendini gizler. Kapatma düğmesi pencereyi gizler; gerçek kapatma tepsi menüsündeki Tamamen kapat komutudur.
- v9 veritabanını yükseltmeden önce yedekleyin ve eski sunucuyu tamamen kapatın. Aynı yerel veri yolu korunur.
- 12 neon renk, öğrenci fotoğrafı, seçimli güçlü/zayıf dersler, bölümlere ayrılmış görev formu, tıklanabilir haftalık saat planı, konu merkezi ve kaynak sınıflandırması eklendi.

### v10.0.1 stabilizasyonu
Bu paket F-01–F-06 hedefli kaynak düzeltmelerini içerir. Güncel denetim, geçiş talimatları ve kabul sınırları `docs/STABILIZASYON_V10_0_1.md` dosyasındadır. `docs/TEST_DURUMU.md` v10.0.0 tarihsel raporudur; v10.0.1 formal kabulü olarak kullanılmamalıdır.
