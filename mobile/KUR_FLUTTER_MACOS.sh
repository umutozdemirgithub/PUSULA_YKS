#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $(uname -s) == Darwin ]] || { echo 'iOS derlemesi için macOS ve Xcode gerekli.'; exit 1; }
command -v flutter >/dev/null
command -v xcodebuild >/dev/null
command -v python3 >/dev/null
flutter --version --machine | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["frameworkVersion"]=="3.47.9" else "Flutter SDK 3.47.9 required")'
api_base=${PUSULA_API_BASE:-}
[[ "$api_base" == https://* && "$api_base" != *'.invalid'* ]] || { echo 'PUSULA_API_BASE gerçek HTTPS sunucu adresini belirtin.'; exit 1; }
if [[ ! -d ios/Runner.xcodeproj ]]; then
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  flutter create --platforms=ios --org app.pusulayks --project-name pusula_yks_mobile --no-pub "$tmp/pusula_yks_mobile"
  cp -R "$tmp/pusula_yks_mobile/ios" ./ios
fi
python3 ios_config/configure.py
[[ -s pubspec.lock ]] || { echo "Reviewed pubspec.lock required; generate separately on SDK 3.47.9."; exit 1; }
lock_before=$(shasum -a 256 pubspec.lock)
flutter pub get --enforce-lockfile
[[ $(shasum -a 256 pubspec.lock) == "$lock_before" ]] || { echo "pubspec.lock changed"; exit 1; }
flutter analyze --no-pub
flutter test --no-pub
flutter build ios --simulator --debug --no-pub --dart-define=PUSULA_API_BASE="$api_base"
echo 'Simülatör derlemesi geçtiyse fiziksel cihaz için Xcode Signing & Capabilities ayarlarını tamamlayın.'
