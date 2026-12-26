# LibreMeal for Android (#2)

The real LibreMeal server (`server/app`, Python + FastAPI + SQLite) runs **inside** the app with
[Chaquopy](https://chaquo.com/chaquopy/), on `127.0.0.1:8765`, and a WebView shows the real web app (`server/web`).
Nothing is rewritten: the APK is built from the same code as the Docker image. The prototype that proved it is #1.

## How it works

- `MainActivity` starts Python in a background thread (`libremeal_android.serve`), waits for `/api/health`, then
  loads the web app. Until then the window background is the splash (theme `Theme.LibreMeal`).
- **Token**: other apps on the phone can reach `127.0.0.1` too. At every start the app makes a random token; the
  server runs with `NO_TOKEN_ON_LAN=false`, so every `/api` request needs it (reads included), and the WebView carries
  it as the `lm_token` cookie, which no other app or browser has. Only `/api/health` and `/api/config` are open.
- **Data**: `files/data` (the same files as `data/` on a server). Android Auto Backup saves it, except the AI keys, the
  image cache and `backups/` (`res/xml/backup_rules.xml`, `data_extraction_rules.xml`). `hasFragileUserData`: on
  uninstall Android offers to keep the data. Settings also exports and imports everything as one file.
- **Food database**: `files/fooddb`, outside the backup. **Base** (278 k foods, 43 MB) is an asset of the APK, copied
  there at the first start; **Europe** (2 M, 125 MB to download) and **World** (3.2 M, 202 MB) come from Settings, one at a
  time, with checksum and resume (`server/app/food/tiers.py`).
- **AI keys**: entered in Settings (`server/app/ai_keys.py`): Gemini, Claude, or an OpenAI-compatible server.
- **Connected to a server** (`server/app/connection.py`): the app's own server forwards everything, pages included, to the
  user's LibreMeal and adds its token. The WebView stays on `127.0.0.1`, a secure context, so camera and microphone work
  without HTTPS. The address is in `data/server.json`, out of the backup; the phone's diary is not touched.
- **Camera and microphone**: asked the first time they are used, for the barcode scanner, meal photos and voice notes.
- **Files**: `<input type="file">` opens the camera or the system picker; downloads (export, CSV diary) are saved where
  the user chooses; links outside the app open in the browser.

## What the Android build leaves out

Packages with no Android builds (`app/requirements-android.txt`):

| Package | Effect on the phone |
|---|---|
| fastembed (onnxruntime, tokenizers) | food search is full-text only |
| mcp (jsonschema → rpds-py, Rust) | no `/mcp` endpoint (the server works without it) |
| zxing-cpp | barcodes in meal photos are not read; typed barcodes work |

**pydantic-core** has no Android wheels anywhere: the workflow builds it with cibuildwheel (Android) + maturin.

## Numbers

Redmi Note 10 Pro (Android 13), arm64 debug build:

- **APK**: 74 MB with the Base food database (one APK per ABI, as product flavors: Chaquopy keeps each ABI's Python
  packages in assets, which ABI splits would not filter).
- **Server ready**: 5.9 s on the first start after install, 3.6 s later. **Memory**: ~200 MB PSS.

## To do (#2)

- Try a World download with the screen off. The rest works on a real phone: scanner, photos, voice notes, export, import.

## Build it

Needs JDK 17 or 21 (Android Studio's `jbr` works), Python 3.13 on the PATH, Gradle 8.13+ and the Android SDK
(`local.properties` with `sdk.dir`, or `ANDROID_HOME`). Put the two pydantic-core wheels from the workflow's
artifacts in `app/wheels/`, then:

```bash
cd mobile/android
DISABLE_SQLALCHEMY_CEXT=1 BUILD_EXTENSION=no gradle assembleArm64Debug     # or assembleX86_64Debug, assembleDebug
```

## Release and signing

Every tag `v*` builds the app too: `release.yml` calls `android.yml` and attaches `libremeal-android.apk` (phones, arm64),
`libremeal-android-x86_64.apk` and `SHA256SUMS` to the GitHub release. The version comes from the tag.

All the releases are signed with the same key: Android refuses an update signed with another one. The key is not in the
repository: the workflow takes it from the secrets `ANDROID_KEYSTORE_BASE64` (PKCS12, alias `libremeal`) and
`ANDROID_KEYSTORE_PASSWORD`, and checks the certificate. Its SHA-256, to verify an APK with `apksigner verify --print-certs`:

`79494fea3c0c93e25dc7339cbb3d976ab812df4fb6403072cb36a3b9ab0b33c7`

To sign on your computer: `ANDROID_KEYSTORE=<file> ANDROID_KEYSTORE_PASSWORD=<password> gradle assembleArm64Release`.
A debug build and a signed one cannot update each other: export the data, uninstall, install, import.

The APKs end up in `app/build/outputs/apk/<abi>/debug/`.
