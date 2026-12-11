# Pusula YKS v10.0.1 - Windows PowerShell Flutter hazirlama / test / APK
# Windows PowerShell 5.1+ (veya PowerShell 7+) icin.
# Bu dosyayi pubspec.yaml dosyasinin bulundugu mobile klasorunde calistirin.

[CmdletBinding()]
param(
    [ValidateSet('Setup', 'Emulator', 'DebugApk', 'Device', 'ReleaseApk')]
    [string]$Mode = 'Setup',
    [string]$ApiBase = '',
    [string]$FlutterSdkPath = '',
    [string]$JdkPath = '',
    [switch]$Obfuscate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Write-Step([string]$Message) {
    Write-Host ("`n== " + $Message + ' ==') -ForegroundColor Cyan
}

function Get-FlutterExecutable {
    param([string]$SdkPath)

    if (-not [string]::IsNullOrWhiteSpace($SdkPath)) {
        $sdkRoot = $SdkPath.Trim('"')
        $candidate = Join-Path $sdkRoot 'bin\flutter.bat'
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            throw "Flutter SDK bulunamadi: $candidate"
        }
        return (Resolve-Path -LiteralPath $candidate).Path
    }

    $found = Get-Command flutter.bat -ErrorAction SilentlyContinue
    if ($null -eq $found) {
        $found = Get-Command flutter -ErrorAction SilentlyContinue
    }
    if ($null -ne $found) {
        return $found.Source
    }
    if (-not [string]::IsNullOrWhiteSpace($env:FLUTTER_ROOT)) {
        $candidate = Join-Path $env:FLUTTER_ROOT 'bin\flutter.bat'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    throw @'
Flutter PATH uzerinde bulunamadi.
1) Flutter SDK ve Android Studio/Android SDK kurun.
2) Flutter SDK'nin bin klasorunu PATH'e ekleyin ve PowerShell'i yeniden acin.
   Ornek: C:\src\flutter\bin
3) Alternatif: -FlutterSdkPath "C:\src\flutter" parametresini verin.
Resmi kilavuz: https://docs.flutter.dev/platform-integration/android/setup
'@
}

function Resolve-Jdk {
    param([string]$PreferredPath)

    $candidates = New-Object System.Collections.Generic.List[string]
    if (-not [string]::IsNullOrWhiteSpace($PreferredPath)) {
        $candidates.Add($PreferredPath.Trim('"'))
    } else {
        if (-not [string]::IsNullOrWhiteSpace($env:JAVA_HOME)) {
            $candidates.Add($env:JAVA_HOME)
        }
        if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) {
            $candidates.Add((Join-Path $env:ProgramFiles 'Android\Android Studio\jbr'))
            foreach ($vendor in @('Eclipse Adoptium', 'Microsoft', 'Java')) {
                $vendorRoot = Join-Path $env:ProgramFiles $vendor
                if (Test-Path -LiteralPath $vendorRoot -PathType Container) {
                    Get-ChildItem -LiteralPath $vendorRoot -Directory -ErrorAction SilentlyContinue | ForEach-Object {
                        $candidates.Add($_.FullName)
                    }
                }
            }
        }
        $javac = Get-Command javac.exe -ErrorAction SilentlyContinue
        if ($null -ne $javac) {
            $candidates.Add((Split-Path -Parent (Split-Path -Parent $javac.Source)))
        }
    }
    foreach ($candidate in $candidates) {
        if ([string]::IsNullOrWhiteSpace($candidate)) { continue }
        $root = $candidate.TrimEnd('\', '/')
        $java = Join-Path $root 'bin\java.exe'
        $compiler = Join-Path $root 'bin\javac.exe'
        if ((Test-Path -LiteralPath $java -PathType Leaf) -and
            (Test-Path -LiteralPath $compiler -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $root).Path
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($PreferredPath)) {
        throw "Gecersiz JDK yolu: $PreferredPath (bin\java.exe ve bin\javac.exe bulunmali)"
    }
    return $null
}

function Set-JavaForFlutter {
    param([string]$PreferredPath)
    $jdk = Resolve-Jdk -PreferredPath $PreferredPath
    if ($null -eq $jdk) {
        Write-Warning 'JDK bulunamadi. Flutter kaynak analizi yapilabilir, Android APK/emulator derlemesi yapilamaz.'
        Write-Host 'Android Studio kuruluysa JDK genellikle su konumdadir:'
        Write-Host 'C:\Program Files\Android\Android Studio\jbr'
        Write-Host 'JDK kurup bu betigi -JdkPath "C:\JDK_KLASORUNUZ" ile yeniden calistirin.'
        return $false
    }
    Write-Host "JDK: $jdk" -ForegroundColor Green
    $env:JAVA_HOME = $jdk
    $env:PATH = (Join-Path $jdk 'bin') + ';' + $env:PATH
    return $true
}

function Invoke-Flutter {
    param([string[]]$Arguments)
    Write-Host ('flutter ' + ($Arguments -join ' ')) -ForegroundColor DarkGray
    & $script:FlutterExe --suppress-analytics @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Flutter komutu basarisiz (cikis kodu: $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

function Assert-ReleaseUrl([string]$Url) {
    if ([string]::IsNullOrWhiteSpace($Url)) {
        throw 'ReleaseApk icin -ApiBase https://sunucunuz.example.org seklinde GERCEK HTTPS URL belirtin.'
    }
    $uri = $null
    if (-not [System.Uri]::TryCreate($Url, [System.UriKind]::Absolute, [ref]$uri)) {
        throw 'ApiBase gecerli mutlak URL olmali.'
    }
    if ($uri.Scheme -ne 'https' -or [string]::IsNullOrWhiteSpace($uri.Host)) {
        throw 'Release APK yalnizca HTTPS API adresiyle derlenebilir.'
    }
    if ($uri.Host -match '(\.example|\.invalid|localhost)$' -or $uri.Host -eq '127.0.0.1' -or $uri.Host -eq '10.0.2.2') {
        throw 'Ornek adres veya localhost yerine gercek HTTPS sunucu adresinizi kullanin.'
    }
    if (-not [string]::IsNullOrWhiteSpace($uri.Query) -or -not [string]::IsNullOrWhiteSpace($uri.Fragment) -or -not [string]::IsNullOrWhiteSpace($uri.UserInfo) -or $uri.AbsolutePath -ne '/') {
        throw 'API URL icinde sorgu veya # bolumu bulunmamali.'
    }
}

$originalLocation = Get-Location
$originalPubCache = $env:PUB_CACHE
$originalJava = $env:JAVA_HOME
$originalPath = $env:PATH
$temporaryDrive = $null
$projectRoot = $PSScriptRoot

try {
    if ($PSScriptRoot -match '[^\x00-\x7F]|\s') {
        $available = 90..68 | ForEach-Object { [string][char]$_ + ':' } |
            Where-Object { -not (Test-Path -LiteralPath "$_\") } | Select-Object -First 1
        if (-not $available) { throw 'Bos surucu harfi yok. Projeyi ASCII karakterli yerel bir yola cikarin.' }
        & subst.exe $available $PSScriptRoot
        if ($LASTEXITCODE -ne 0) { throw 'Gecici proje surucusu olusturulamadi.' }
        $temporaryDrive = $available
        $projectRoot = "$temporaryDrive\"
        Write-Host "Flutter icin gecici proje yolu: $projectRoot"
    }
    # SUBST aliases count as separate drive roots for Kotlin.
    $projectDrive = [System.IO.Path]::GetPathRoot($projectRoot)
    $cacheDrive = ''
    if (-not [string]::IsNullOrWhiteSpace($env:PUB_CACHE) -and
        $env:PUB_CACHE -match '^[A-Za-z]:[\\/]' -and
        $env:PUB_CACHE -notmatch '[^\x00-\x7F]|\s') {
        $cacheDrive = [System.IO.Path]::GetPathRoot($env:PUB_CACHE)
    }
    if ($cacheDrive -ne $projectDrive) {
        $env:PUB_CACHE = Join-Path $projectRoot '.pub-cache'
    }
    Write-Host "Flutter proje yolu: $projectRoot"
    Write-Host "Flutter PUB_CACHE: $env:PUB_CACHE"
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'pubspec.yaml')) -or
        -not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'lib\main.dart'))) {
        throw 'Betiği pubspec.yaml ve lib\main.dart dosyalarinin bulundugu Flutter proje klasorunde calistirin.'
    }

    Set-Location -LiteralPath $projectRoot
    Write-Step 'Pusula Flutter v10.0.1 - Windows Android hazirlama'
    $script:FlutterExe = Get-FlutterExecutable -SdkPath $FlutterSdkPath
    Write-Host "Flutter: $script:FlutterExe"

    Write-Step 'Flutter, Java ve Android ortam kontrolu'
    $sdkInfo = & $script:FlutterExe --suppress-analytics --version --machine
    if ($LASTEXITCODE -ne 0) { throw 'Flutter SDK version probe failed.' }
    if (($sdkInfo | Out-String | ConvertFrom-Json).frameworkVersion -ne '3.47.9') { throw 'Flutter SDK 3.47.9 required for acceptance.' }
    $jdkReady = Set-JavaForFlutter -PreferredPath $JdkPath
    # Doctor uyari verebilir; Android toolchain satirini mutlaka inceleyin.
    & $script:FlutterExe --suppress-analytics doctor
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'flutter doctor sorun bildirdi. Android SDK / Android licenses eksikse once duzeltin.'
    }

    if (-not (Test-Path -LiteralPath 'android\app\src\main\AndroidManifest.xml' -PathType Leaf)) {
        throw 'Android proje dosyalari eksik. ZIP dosyasini bos bir klasore yeniden cikarin.'
    }
    if ($Mode -in @('Device', 'ReleaseApk')) {
        Assert-ReleaseUrl -Url $ApiBase
        if (-not (Test-Path -LiteralPath 'android\key.properties' -PathType Leaf)) {
            throw 'Android release imzasi icin key.properties gerekli (docs/CIHAZ_VE_TLS_KABUL.md).'
        }
    }
    if ($Mode -ne 'Setup') {
        Write-Step 'Eski proje derleme onbellegini temizle'
        Invoke-Flutter -Arguments @('clean')
    }
    Write-Step 'Kilitli paketler, analiz ve testler'
    if (-not (Test-Path -LiteralPath 'pubspec.lock' -PathType Leaf)) { throw 'Reviewed pubspec.lock required. Generate explicitly with flutter pub get on SDK 3.47.9.' }
    $lockBefore = (Get-FileHash -LiteralPath 'pubspec.lock' -Algorithm SHA256).Hash
    Invoke-Flutter -Arguments @('pub', 'get', '--enforce-lockfile')
    if ((Get-FileHash -LiteralPath 'pubspec.lock' -Algorithm SHA256).Hash -ne $lockBefore) { throw 'pubspec.lock changed during acceptance.' }
    Invoke-Flutter -Arguments @('analyze', '--no-pub')
    Invoke-Flutter -Arguments @('test', '--no-pub')

    switch ($Mode) {
        'Setup' {
            Write-Step 'Kaynak kodu hazirlama ve testler tamamlandi'
            if (-not $jdkReady) {
                throw 'JDK bulunamadi: Android setup tamamlanmis sayilmaz. JDK 17+ kurup -JdkPath ile yeniden calistirin.'
            }
            Write-Host 'Android emulator testi icin:' -ForegroundColor Green
            Write-Host '.\KUR_FLUTTER_WINDOWS.ps1 -Mode Emulator'
            Write-Host 'Lokal test APK icin: .\KUR_FLUTTER_WINDOWS.ps1 -Mode DebugApk'
            Write-Host 'Gercek HTTPS sunucuya bagli APK icin:'
            Write-Host '.\KUR_FLUTTER_WINDOWS.ps1 -Mode ReleaseApk -ApiBase https://SUNUCUNUZUN-ADRESI'
        }
        'Emulator' {
            if (-not $jdkReady) { throw 'Android emulator icin JDK gerekli. -JdkPath ile JDK klasorunu belirtin.' }
            # Android emulatoru, bilgisayarin yerel sunucusuna 10.0.2.2 ile erisir.
            # Gercek Android telefonda 10.0.2.2 calismaz.
            if ([string]::IsNullOrWhiteSpace($ApiBase)) { $ApiBase = 'http://10.0.2.2:8000' }
            $target = [System.Uri]$ApiBase
            if ($target.Scheme -ne 'http' -or $target.Host -ne '10.0.2.2' -or $target.Port -ne 8000) {
                throw 'Emulator modunda Pusula yerel test adresi http://10.0.2.2:8000 olmali.'
            }
            Write-Step 'Android emulator testini baslat'
            Write-Host 'FastAPI sunucunuzun bilgisayarinizda http://127.0.0.1:8000 adresinde calistigindan emin olun.'
            Invoke-Flutter -Arguments @('devices')
            Invoke-Flutter -Arguments @('run', "--dart-define=PUSULA_API_BASE=$ApiBase")
        }
        'DebugApk' {
            if (-not $jdkReady) { throw 'Android Debug APK icin JDK gerekli. -JdkPath ile belirtin.' }
            if ([string]::IsNullOrWhiteSpace($ApiBase)) { $ApiBase = 'http://10.0.2.2:8000' }
            # DEBUG ONLY: emulator, RFC1918 LAN or Tailscale CGNAT (100.64.0.0/10).
            # A CGNAT address alone does NOT prove Tailscale membership or reachability.
            $debugUri = $null
            if (-not [System.Uri]::TryCreate($ApiBase, [System.UriKind]::Absolute, [ref]$debugUri)) {
                throw 'DebugApk -ApiBase mutlak bir URL olmali (orn. http://192.168.1.20:8000).'
            }
            $isPrivate = $false
            $hostPart = $debugUri.Host
            if ($hostPart -match '^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$') {
                $a = [int]$Matches[1]
                $b = [int]$Matches[2]
                $c = [int]$Matches[3]
                $d = [int]$Matches[4]
                if ($a -le 255 -and $b -le 255 -and $c -le 255 -and $d -le 255) {
                    $isPrivate = ($a -eq 10 -or
                        ($a -eq 172 -and $b -ge 16 -and $b -le 31) -or
                        ($a -eq 192 -and $b -eq 168) -or
                        ($a -eq 100 -and $b -ge 64 -and $b -le 127))
                }
            }
            if ($debugUri.Scheme -eq 'https') {
                Assert-ReleaseUrl -Url $ApiBase
            } elseif ($debugUri.Scheme -ne 'http' -or $debugUri.Port -ne 8000 -or -not $isPrivate -or
                $debugUri.AbsolutePath -ne '/' -or $debugUri.Query -ne '' -or $debugUri.Fragment -ne '' -or
                -not [string]::IsNullOrWhiteSpace($debugUri.UserInfo)) {
                throw 'DebugApk icin yalnizca RFC1918 LAN, Tailscale 100.64.0.0/10 veya emulator 10.0.2.2 adresi, http ve port 8000 kabul edilir.'
            }
            Write-Step 'Dinamik sunuculu debug APK olustur'
            Invoke-Flutter -Arguments @('build', 'apk', '--debug', '--no-pub', "--dart-define=PUSULA_API_BASE=$ApiBase")
            $apk = Join-Path $PSScriptRoot 'build\app\outputs\flutter-apk\app-debug.apk'
            if (-not (Test-Path -LiteralPath $apk -PathType Leaf)) { throw "APK dosyasi bulunamadi: $apk" }
            Write-Host "Debug APK: $apk" -ForegroundColor Green
            Write-Warning 'Bu APK yalnizca guvenilir LAN / yetkili Tailscale aginda TEST icindir. Gercek ogrenci verisi girmeyin. Uretimde HTTPS zorunludur.'
        }
        'Device' {
            if (-not $jdkReady) { throw 'Android cihaz derlemesi icin JDK gerekli.' }
            Assert-ReleaseUrl -Url $ApiBase
            Write-Step 'Gercek Android cihazda HTTPS API ile uygula'
            Invoke-Flutter -Arguments @('devices')
            Invoke-Flutter -Arguments @('run', '--release', "--dart-define=PUSULA_API_BASE=$ApiBase")
        }
        'ReleaseApk' {
            if (-not $jdkReady) { throw 'Release APK icin JDK gerekli. -JdkPath ile JDK klasorunu belirtin.' }
            Assert-ReleaseUrl -Url $ApiBase
            Write-Step 'HTTPS sunucu icin release APK derle (release imzasi ayarlanmis olmali)'
            
            $releaseArgs=@('build','apk','--release','--no-pub',"--dart-define=PUSULA_API_BASE=$ApiBase")
            if($Obfuscate){$releaseArgs+=@('--obfuscate','--split-debug-info=build/symbols/android')}
            Invoke-Flutter -Arguments $releaseArgs
            $apk = Join-Path $PSScriptRoot 'build\app\outputs\flutter-apk\app-release.apk'
            if (-not (Test-Path -LiteralPath $apk -PathType Leaf)) {
                throw "Derleme komutu tamamlandi ancak APK bulunamadi: $apk"
            }
            Write-Host "APK dosyasi: $apk" -ForegroundColor Green
            Write-Warning 'Gercek cihaza dagitmadan once HTTPS, guvenlik, test ve release imzalama islemlerini tamamlayin.'
        }
    }
}
catch {
    Write-Host "`nHATA: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    Set-Location -LiteralPath $originalLocation.Path
    $env:PUB_CACHE = $originalPubCache
    $env:JAVA_HOME = $originalJava
    $env:PATH = $originalPath
    if ($temporaryDrive) { & subst.exe $temporaryDrive /d }
}
