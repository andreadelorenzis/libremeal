# LibreMeal for Android

The whole app on your phone: no server, no account. Your diary and the food database are stored on the phone, and
searching foods, scanning barcodes and logging saved meals work offline.

**[Download the APK](https://github.com/andreadelorenzis/libremeal/releases/latest/download/libremeal-android.apk)**
(about 70 MB, from the project's GitHub releases)

## What you need

- A phone with **Android 7 or later** and a 64-bit processor (almost every phone since 2017). Tried on Android 13 and 14.
- About 300 MB of free space.
- For text, voice and photos, an AI key. [Gemini's](https://aistudio.google.com/apikey) is free. Without a key you can
  still search foods, scan barcodes and log your saved meals.

## Install

LibreMeal is not on the Play Store, so Android asks you to confirm a few times.

1. On the phone, open the download link above. If the browser warns that this type of file can be harmful, choose to
   download it anyway.
2. Open the file `libremeal-android.apk` from the notification or from the Downloads folder.
3. The first time, Android says that your browser is not allowed to install apps. Tap **Settings**, turn on **Allow from
   this source** and go back.
4. Tap **Install**. If Play Protect doesn't know the app, it may offer to scan it, or ask you to open the details before
   you can install.
5. Open LibreMeal. The first start takes a few seconds more than the others.

You can turn **Allow from this source** off again afterwards. The names of the buttons change a little between phones.

**If Android says the developer is not verified**: Google is introducing
[developer verification](https://developer.android.com/developer-verification/guides) for apps from outside the Play
Store, country by country, and LibreMeal is not registered. On those phones the app can still be installed with
Google's "advanced flow" for unverified developers, which includes a one-day wait the first time.

## Set it up

1. **AI key**: Settings → AI models → Gemini key. It stays on the phone. Claude (API key), or Ollama on your home
   network, work too.
2. **Food database**: Settings → Food database. You can change it at any time: your meals and foods stay.

| Database | Foods | Download | On the phone |
|---|---|---|---|
| Base | 278,000 | already in the app | 45 MB |
| Europe | 2 million | 131 MB | 296 MB |
| World | 3.16 million | 212 MB | 485 MB |

Keep the app open during the download. If it stops, it continues from where it was.

## Update

Download the new APK from the same link and open it: Android updates the app and keeps your data. The app does not
check for updates by itself. [Obtainium](https://github.com/ImranR98/Obtainium) can do it: add
`https://github.com/andreadelorenzis/libremeal` and choose `libremeal-android.apk`.

## Keep a copy of your data

Your diary is only on the phone, so export it now and then: Settings → Database backups → All your data in one file →
**Export**. **Import** reads that file on another phone, or on a [LibreMeal server](self-hosting.md) from version 0.4.0.

- Importing **replaces** the data that is there. A copy of the data before the import is kept in the same page.
- AI keys are not in the file: enter them again on the new phone.
- If Android's own backup is on, the diary is part of it too.

## Connect it to your server

If LibreMeal already runs on your computer or server (version 0.4.0 or later), the app can use that diary instead of its
own: Settings → Where your diary is → **Connect a server**.

- **Address**: the one you open in the browser, for example `http://192.168.1.20:8080`. Outside your home network it
  must start with `https://`, except with Tailscale ([Away from home](self-hosting.md#away-from-home)).
- **Token**: `APP_TOKEN` in the server's `.env` file. Usually not needed at home; needed from outside.

The app remembers the servers you used, with their tokens, and lets you choose them from a menu: handy if the same
server has one address at home and another outside.

Meals, AI keys and settings are then the server's, which must be on and reachable. The live barcode scanner and voice
notes work even without HTTPS.

**The phone's diary is not lost.** The two are never merged: the phone's is kept aside, and **Use the phone** in the same
place brings it back as you left it, without the meals logged on the server. To move your meals from the phone to the
server, export them before connecting and import the file afterwards: it **replaces** the server's data.

## App or server?

| | Android app | [Self-hosted](self-hosting.md) |
|---|---|---|
| Needs | a phone | a computer that stays on, with Docker |
| Use it from | that phone | every device on your network |
| Food search | by words | by words and by meaning |
| Barcodes | scanner, or typed | also read from meal photos |
| Claude with a Pro/Max subscription | no | yes |
| Automatic daily backup, weekly report | no | yes |

The two don't synchronize: each has its own diary. The app can [connect to a server](#connect-it-to-your-server) and use
the server's one.

## Check the download

Every release has a `SHA256SUMS` file with the checksums of the APKs. All of them are signed with the same
certificate, which `apksigner verify --print-certs libremeal-android.apk` shows with this SHA-256:

```
79494fea3c0c93e25dc7339cbb3d976ab812df4fb6403072cb36a3b9ab0b33c7
```

## Troubleshooting

- **"App not installed"**: a LibreMeal with another signature, for example a test build, is already there. Export the
  data, uninstall it, install the new one and import.
- **"App not compatible with your phone"**: the processor is 32-bit. For Chromebooks and emulators with an Intel or AMD
  processor use `libremeal-android-x86_64.apk`, from the [releases page](https://github.com/andreadelorenzis/libremeal/releases/latest).
- **The camera or the microphone doesn't work**: Android's Settings → Apps → LibreMeal → Permissions.
- **Anything else**: [open an issue](https://github.com/andreadelorenzis/libremeal/issues) with the phone's model, the
  Android version and the LibreMeal version (at the bottom of Settings).
