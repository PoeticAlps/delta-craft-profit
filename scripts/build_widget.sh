#!/bin/bash
# 打包桌面挂件（PyObjC 原生小窗，无需编译）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/widget/特勤收益.app"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>特勤收益</string>
  <key>CFBundleDisplayName</key><string>特勤收益挂件</string>
  <key>CFBundleExecutable</key><string>launch</string>
  <key>CFBundleIdentifier</key><string>local.delta.manufacture.widget</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$APP/Contents/MacOS/launch" <<LAUNCH
#!/bin/bash
export DELTA_ROOT="$ROOT"
exec /usr/bin/python3 "$ROOT/scripts/widget_app.py" >> /tmp/delta_widget.log 2>&1
LAUNCH
chmod +x "$APP/Contents/MacOS/launch"

codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "已生成 $APP"
