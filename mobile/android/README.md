# LibreMeal for Android (#2)

The real LibreMeal server (`server/app`, Python + FastAPI + SQLite) runs **inside** the app with
[Chaquopy](https://chaquo.com/chaquopy/), on `127.0.0.1:8765`, and a WebView shows the real web app (`server/web`).
Nothing is rewritten: the APK is built from the same code as the Docker image. The prototype that proved it is #1.

## How it works

- `MainActivity` starts Python in a background thread (`libremeal_android.serve`), waits for `/api/health`, then
  loads the web app. Until then the window background is the splash (theme `Theme.LibreMeal`).
- **Token**: other apps on the phone can reach `127.0.0.1` too. At every start the app makes a random token; the
  server runs with `TOKEN_FOR_READS=true`, so every `/api` request needs it (reads included), and the WebView carries
  it as the `lm_token` cookie, which no other app or browser has. Only `/api/health` and `/api/config` are open.
- **Data**: `files/data` (the same files as `data/` on a server). Android Auto Backup saves it, except the food
  database, the image cache and `backups/` (`res/xml/backup_rules.xml`, `data_extraction_rules.xml`).
  `hasFragileUserData`: on uninstall Android offers to keep the data.
- **Files**: `<input type="file">` (meal photos) opens the system picker; links outside the app open in the browser.

## What the Android build leaves out

Packages with no Android builds (`app/requirements-android.txt`):

| Package | Effect on the phone |
|---|---|
| fastembed (onnxruntime, tokenizers) | food search is full-text only |
| mcp (jsonschema → rpds-py, Rust) | no `/mcp` endpoint (the server works without it) |
| zxing-cpp | barcodes in meal photos are not read; typed barcodes work |

**pydantic-core** has no Android wheels anywhere: the workflow builds it with cibuildwheel (Android) + maturin.

## Numbers

Android 16 x86_64 emulator (local), debug build:

- **APK**: 48.6 MB arm64, 51.3 MB x86_64 (one APK per ABI, as product flavors: Chaquopy keeps each ABI's Python
  packages in assets, which ABI splits would not filter). No food database inside yet.
- **Server ready**: 4.4 s on the first start after install, 3.1 s later. **Memory**: ~190 MB PSS.

## To do (#2)

- Food database: the Base tier inside the APK; Europe / Full downloaded from Settings (size, progress, checksum,
  delete). Today the app starts without one.
- AI keys entered in the app (today only `models.json` / environment variables).
- One-tap export/import that works in the WebView (downloads), microphone permission for voice notes, camera
  capture straight from the photo button.
- Signed release APKs on GitHub releases, with checksums; the landing download button.

## Build it

Needs JDK 17 or 21 (Android Studio's `jbr` works), Python 3.13 on the PATH, Gradle 8.13+ and the Android SDK
(`local.properties` with `sdk.dir`, or `ANDROID_HOME`). Put the two pydantic-core wheels from the workflow's
artifacts in `app/wheels/`, then:

```bash
cd mobile/android
DISABLE_SQLALCHEMY_CEXT=1 BUILD_EXTENSION=no gradle assembleArm64Debug     # or assembleX86_64Debug, assembleDebug
```

The APKs end up in `app/build/outputs/apk/<abi>/debug/`.
