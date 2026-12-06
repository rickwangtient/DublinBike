# Dublin Bike: Cordova Android app

A small Android app (Apache Cordova 13, `cordova-android@13.0.0`) that wraps the live Dublin Bike map
(Django + PostGIS + Leaflet PWA) in a native shell, so it installs as a normal app with its own icon,
splash screen, status-bar colour and native location permission.

- **App id:** `ie.tudublin.dublinbike`, **name:** Dublin Bike, **version:** 1.0.0
- **Live site it opens:** https://20.250.99.120.sslip.io
- **Android:** 7.0+ (minSdk 24), targets Android 14 (API 34)

## How it works

- `app/www/index.html` is a tiny local page. It asks for location permission (the Cordova geolocation
  plugin is what makes Android show the permission dialog), checks the server is reachable, then opens the live site.
  If the server can't be reached it shows a friendly "Can't reach the server" page with a **Try again** button.
- The map, API, login and all features run on the server, so site updates appear in the app without rebuilding.
- `config.xml` limits in-app navigation to the site's host (`allow-navigation`). Links to OpenStreetMap and
  Leaflet open in the phone's browser (`allow-intent`).
- Plugins: `cordova-plugin-geolocation` (Nearest stations to me, bike alerts), `cordova-plugin-statusbar` (theme colour).
- Permissions in the APK: `INTERNET`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION`.

## Install the APK on a phone

1. Copy `DublinBike-debug.apk` to the phone (email it to yourself, Google Drive, USB cable or AirDrop-style share).
2. On the phone open the file. If Android asks, allow **Install unknown apps** for the app you opened it from
   (Settings → Apps → special access → Install unknown apps), then tap **Install**.
   If Play Protect warns about an unknown developer, choose **Install anyway**: it is a debug-signed student build.
3. Open **Dublin Bike**, allow location ("While using the app"), and the map loads.

Or with a USB cable and `adb`: `adb install -r DublinBike-debug.apk`.

## Build it yourself

Needs: Node 18+, JDK 17, Android SDK (`platforms;android-34`, `build-tools;34.0.0`, platform-tools),
Gradle 8.7, `npm i -g cordova@13`, and `ANDROID_HOME` / `JAVA_HOME` set.

```bash
cd cordova
./build.sh          # builds and copies the APK to cordova/DublinBike-debug.apk
```

Manual equivalent:

```bash
cd cordova/app
cordova platform add android@13.0.0
cordova plugin add cordova-plugin-geolocation cordova-plugin-statusbar   # already listed in package.json
cordova build android --debug
```

## Notes and limits

- **Debug-signed**: fine for the demo and sideloading, but cannot be published to Google Play (needs a release keystore).
- **Android only** (no iOS build). iPhone users use the PWA ("Add to Home Screen").
- **Needs the live site and an internet connection**; there is no offline map in the app (the PWA caches some pages and data).
- Phone notifications for bike alerts depend on what the website supports inside the Android WebView; the app does not include a native notification plugin.
- If the VM's address changes, update `SITE` in `app/www/index.html` and the URLs in `app/config.xml`, then rebuild.
- Build outputs (`platforms/`, `plugins/`, `node_modules/`), the APK and any keystore are excluded by `.gitignore`. Submit the APK as a separate file alongside the GitHub link, not inside the repo.
