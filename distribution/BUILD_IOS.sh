#!/usr/bin/env bash
set -euo pipefail
[[ $(uname -s) == Darwin ]] || { echo 'iOS IPA requires macOS, Xcode and Apple signing.'; exit 1; }
for cmd in flutter xcodebuild python3 codesign unzip; do command -v "$cmd" >/dev/null; done
source_dir=$(cd -- "$(dirname -- "$0")/.." && pwd)
release=$(dirname -- "$source_dir")
: "${PUSULA_API_BASE:?Set the real HTTPS server address}"
: "${PUSULA_EXPORT_OPTIONS:?Set absolute path to the Apple ExportOptions.plist}"
[[ "$PUSULA_EXPORT_OPTIONS" = /* && -f "$PUSULA_EXPORT_OPTIONS" ]] || { echo 'ExportOptions.plist missing'; exit 1; }
python3 - "$PUSULA_API_BASE" <<'PY'
from urllib.parse import urlsplit
import sys
s=urlsplit(sys.argv[1]);assert s.scheme=='https' and s.hostname and not s.username and not s.password and s.path in ('','/') and not s.query and not s.fragment and not s.hostname.endswith('.invalid')
PY
cd "$source_dir/mobile"
# First run the simulator acceptance, which generates a real Xcode project if absent.
bash KUR_FLUTTER_MACOS.sh
# Configure Signing & Capabilities in Xcode before running this producer script.
rm -rf -- build/ios/ipa
flutter build ipa --release --no-pub --obfuscate --split-debug-info=build/symbols/ios --export-options-plist="$PUSULA_EXPORT_OPTIONS" --dart-define=PUSULA_API_BASE="$PUSULA_API_BASE"
shopt -s nullglob
ipas=(build/ios/ipa/*.ipa)
[[ ${#ipas[@]} -eq 1 ]] || { echo 'Exactly one signed IPA expected.'; exit 1; }
tmp=$(mktemp -d);trap 'rm -rf -- "$tmp"' EXIT
unzip -q "${ipas[0]}" -d "$tmp"
apps=("$tmp"/Payload/*.app)
[[ ${#apps[@]} -eq 1 ]] || { echo 'Invalid IPA payload.'; exit 1; }
codesign --verify --deep --strict "${apps[0]}"
mkdir -p "$release/IOS"
cp -- "${ipas[0]}" "$release/IOS/ios_mobil_uygulama.ipa"
shasum -a 256 "$release/IOS/ios_mobil_uygulama.ipa"
echo 'Signed IPA generated. TestFlight/App Store or eligible provisioned device acceptance still required.'
