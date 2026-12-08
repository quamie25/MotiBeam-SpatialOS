#!/bin/sh
# Build tools/adv_timing_scan.swift as a tiny Mac app (CoreBluetooth needs a
# bundle with a Bluetooth usage string). First run: macOS asks for Bluetooth
# permission (System Settings > Privacy & Security > Bluetooth > AdvTimingScan).
#   tools/build_adv_timing_scan.sh [outdir]
#   open -W -n --stdout /tmp/scan.out OUTDIR/AdvTimingScan.app --args 60 "MotiBeam Wall" /tmp/scan.jsonl
set -e
OUT=${1:-"$HOME/Applications"}
A="$OUT/AdvTimingScan.app"
HERE=$(cd "$(dirname "$0")" && pwd)
rm -rf "$A"; mkdir -p "$A/Contents/MacOS"
cat > "$A/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.motibeam.adv-timing-scan</string>
<key>CFBundleName</key><string>AdvTimingScan</string>
<key>CFBundleExecutable</key><string>adv_timing_scan</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>NSBluetoothAlwaysUsageDescription</key><string>Measures the MotiBeam wall's Bluetooth advertising interval.</string>
</dict></plist>
PL
swiftc -O "$HERE/adv_timing_scan.swift" -o "$A/Contents/MacOS/adv_timing_scan"
codesign -s - --force "$A"
echo "built $A"
