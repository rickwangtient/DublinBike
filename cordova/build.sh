#!/usr/bin/env bash
# Rebuild the debug APK. Needs JDK 17, Android SDK (platform 34, build-tools 34.0.0), Gradle 8.7, Node and Cordova 13.
# See README.md. Usage: ./build.sh
set -euo pipefail
cd "$(dirname "$0")/app"
[ -d platforms/android ] || cordova platform add android@13.0.0
cordova prepare android
cordova build android --debug
cp platforms/android/app/build/outputs/apk/debug/app-debug.apk ../DublinBike-debug.apk
echo "Built: $(cd .. && pwd)/DublinBike-debug.apk"
