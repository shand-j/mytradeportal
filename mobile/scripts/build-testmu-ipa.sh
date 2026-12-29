#!/usr/bin/env bash
set -euo pipefail

# Build a staging-pointed iOS .ipa from current main for TestMu real-device
# exploratory QA. Produces an internal-distribution artifact; credentials are
# never uploaded by this script.
#
# Usage:
#   mobile/scripts/build-testmu-ipa.sh [--local] [--unsigned]
#
# Modes:
#   --local     Quota-free EAS build on this Mac via fastlane (default).
#   --unsigned  Skip EAS and build an unsigned .ipa locally with xcodebuild,
#               suitable for cloud re-signing. Requires Xcode + cocoapods.
#
# Env (used at build/bundle time):
#   EXPO_PUBLIC_API_BASE_URL   Staging API origin (default from eas.json profile).
#   EXPO_PUBLIC_SETUP_TOKEN    Optional: enables seeded-tenant registration flow.
#   EAS_LOCAL_BUILD_ARTIFACTS  Override output directory (default mobile/build/testmu).

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MOBILE_DIR="$REPO_ROOT/mobile"
BUILD_DIR="${EAS_LOCAL_BUILD_ARTIFACTS:-$MOBILE_DIR/build/testmu}"
PROFILE="testmu"
LOCAL_FLAG=""
UNSIGNED_FLAG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --local)
      LOCAL_FLAG="--local"
      shift
      ;;
    --unsigned)
      UNSIGNED_FLAG="1"
      shift
      ;;
    --help | -h)
      sed -n '1,/^$/p' "$0" | tail -n +2
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

mkdir -p "$BUILD_DIR"

cd "$MOBILE_DIR"

if [[ -n "$UNSIGNED_FLAG" ]]; then
  echo "==> Building unsigned .ipa with xcodebuild (TestMu will re-sign)."
  echo "    Staging API is baked into the JS bundle from the testmu EAS profile."

  npx expo prebuild -p ios --clean

  xcodebuild \
    -workspace ios/MyTradePortal.xcworkspace \
    -scheme MyTradePortal \
    -configuration Release \
    -destination 'generic/platform=iOS' \
    -archivePath "$BUILD_DIR/MyTradePortal.xcarchive" \
    CODE_SIGN_IDENTITY="" \
    CODE_SIGNING_REQUIRED=NO \
    CODE_SIGNING_ALLOWED=NO \
    archive

  # Package the unsigned .app into an .ipa structure. TestMu/LambdaTest
  # re-signs the payload with its own enterprise certificate before install.
  APP_BUNDLE="$BUILD_DIR/MyTradePortal.xcarchive/Products/Applications/MyTradePortal.app"
  IPA_DST="$BUILD_DIR/MyTradePortal-staging-unsigned.ipa"

  if [[ ! -d "$APP_BUNDLE" ]]; then
    echo "ERROR: expected unsigned app bundle not found at $APP_BUNDLE" >&2
    exit 1
  fi

  rm -rf "$BUILD_DIR/Payload"
  mkdir -p "$BUILD_DIR/Payload"
  cp -R "$APP_BUNDLE" "$BUILD_DIR/Payload/"
  (cd "$BUILD_DIR" && zip -rq "$(basename "$IPA_DST")" Payload)
  rm -rf "$BUILD_DIR/Payload"

  echo
  echo "==> Unsigned .ipa ready:"
  echo "    $IPA_DST"
  echo "    Upload this to TestMu/LambdaTest; the cloud service re-signs it."
  exit 0
fi

# Default: EAS internal distribution build (signed with your Apple team).
# --local consumes no EAS build minutes.
echo "==> Running EAS build for profile '$PROFILE' ${LOCAL_FLAG:+(--local) }."
echo "    Artefacts will be collected under: $BUILD_DIR"

# EXPO_PUBLIC_* values in eas.json are inlined at bundle time. Additional
# runtime env can be supplied via EAS project environment variables.
npx eas-cli build \
  --platform ios \
  --profile "$PROFILE" \
  ${LOCAL_FLAG:-} \
  --non-interactive

# For --local, EAS prints the .ipa path. For cloud builds, download it from the
# URL printed above into BUILD_DIR before uploading to TestMu.
echo
if [[ -n "$LOCAL_FLAG" ]]; then
  echo "==> Look for the .ipa path in the EAS output above."
  echo "    Copy it to $BUILD_DIR for a predictable upload location."
else
  echo "==> Cloud build submitted. Download the .ipa from the EAS dashboard"
  echo "    and place it in $BUILD_DIR before uploading to TestMu."
fi
