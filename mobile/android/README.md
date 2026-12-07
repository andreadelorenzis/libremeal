# Android prototype (#1)

Question: can the LibreMeal server (Python, FastAPI, SQLite) run **inside** an Android app, so the phone needs no
server? Answer: **yes**. This folder is the proof: a minimal app where [Chaquopy](https://chaquo.com/chaquopy/) runs the
real `server/app` on `127.0.0.1` and a WebView shows the real `server/web`. Nothing was rewritten.

Built and tested in CI (`.github/workflows/android-proto.yml`): pydantic-core for Android → debug APK → Android 14
emulator, where it starts, answers the API, saves a meal and shows the Log page.

## What it took

| Piece | Status |
|---|---|
| **pydantic-core** (Rust, needed by FastAPI and SQLModel) | No Android wheels anywhere (PyPI, Chaquopy, BeeWare). **Built in CI** with cibuildwheel 4.3 for Android + maturin, `cp313` `android_24` arm64-v8a and x86_64, in ~5 min per ABI. |
| numpy, cryptography, cffi | Chaquopy's own wheels (numpy 1.26: the server's code works with it). |
| FastAPI, Starlette, uvicorn, SQLModel, SQLAlchemy, httpx, google-genai, websockets | Pure Python (SQLAlchemy and websockets without their optional C speedups). |
| SQLite with FTS5 | In Chaquopy's Python 3.13. |
| **fastembed** (onnxruntime + tokenizers) | **Not available** on Android: the food search would be full-text only, unless the query embedding moves to the ONNX Runtime Android library (Java/Kotlin) or a TFLite model. |

## Numbers (Android 14 x86_64 emulator on a GitHub runner)

- **APK**: 77 MB debug with two ABIs; one ABI (what a phone downloads from the Play Store or a per-ABI APK) ≈ 45 MB. No food database inside yet.
- **First start after install**: Python runtime 3.8 s, app imports 1.9–3.9 s, **server ready in 6.7–8.6 s**.
  **Later starts**: **3.2 s** (runtime 1.5 s, imports 1.3 s).
  A real phone is usually faster than this emulator; precompiled `.pyc` (Chaquopy `pyc { src = true }`) and lazy
  imports (the AI provider SDKs are needed only when analyzing) should cut it a lot (not measured yet).
- **Memory**: ~150 MB PSS with the Log page open.

## Not production-ready (to do in the real app, #2)

- **Startup screen**: 3 s (7–9 s the first time) needs a proper splash, or the UI loaded from assets immediately while the server starts.
- **Security**: any app on the phone can reach `127.0.0.1:8765`. The real app must give the WebView a random token
  (no `NO_TOKEN_ON_LAN`), or talk to Python through a Chaquopy bridge instead of a socket.
- **Food database tiers**, data export/backup, Android Auto Backup, Health Connect (#3): not started.
- **Capacitor**: this prototype is a plain WebView activity, which is what Capacitor wraps. Capacitor becomes useful
  for its plugins (Health Connect, camera, files); adding it does not change any of the findings above.
- **iOS**: the same idea needs pydantic-core built for iOS (cibuildwheel supports iOS too) and BeeWare/Briefcase or
  the official CPython iOS build; not tried.

## Build it yourself

Needs JDK 17, Python 3.13 and Gradle 8.14. Put the two pydantic-core wheels from the workflow's artifacts in
`app/wheels/`, then:

```bash
cd mobile/android
DISABLE_SQLALCHEMY_CEXT=1 BUILD_EXTENSION=no gradle assembleDebug
```
