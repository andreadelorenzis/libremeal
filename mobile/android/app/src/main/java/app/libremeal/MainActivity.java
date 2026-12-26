package app.libremeal;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.text.TextUtils;
import android.util.Log;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.List;

/**
 * The LibreMeal server (Python, Chaquopy) runs in a background thread on 127.0.0.1; this activity shows the web app
 * in a WebView once /api/health answers. Until then the window background is the splash (theme).
 *
 * Other apps on the phone can reach 127.0.0.1 too, so the server requires a random token for every /api request
 * (NO_TOKEN_ON_LAN=false): the WebView carries it as the lm_token cookie, which no other app or browser has.
 */
public class MainActivity extends Activity {
    static final String TAG = "LibreMeal";
    static final int PORT = 8765;
    static final String ORIGIN = "http://127.0.0.1:" + PORT;
    static final int PICK_FILE = 1;
    static final int SAVE_FILE = 2;
    static final int ASK_MEDIA = 3;
    static final int ASK_CAMERA = 4;
    static final String BASE_DB = "foods-base.db";

    // one server per process: the activity can be recreated (rotation, back) while it keeps running
    static String token;
    static boolean serverStarted = false;

    WebView web;
    ValueCallback<Uri[]> pendingFiles;
    Uri pendingPhoto;                   // where the camera app writes the photo of pendingFiles
    PermissionRequest pendingMedia;     // the page asked for the camera or the microphone
    String pendingDownload;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        final long t0 = SystemClock.elapsedRealtime();
        if (token == null) token = newToken();

        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);      // the splash shows through until the page paints
        web.setVisibility(View.INVISIBLE);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, mime, length) -> saveAs(url, disposition, mime));
        setContentView(web);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setCookie(ORIGIN, "lm_token=" + token + "; Path=/; HttpOnly; SameSite=Strict");
        cookies.flush();

        if (!serverStarted) {
            serverStarted = true;
            final String filesDir = getFilesDir().getAbsolutePath();
            final String tz = java.util.TimeZone.getDefault().getID();
            final String lang = java.util.Locale.getDefault().getLanguage();
            new Thread(() -> {
                installBaseDb();
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                Log.i(TAG, "python started in " + (SystemClock.elapsedRealtime() - t0) + " ms");
                Python.getInstance().getModule("libremeal_android")
                      .callAttr("serve", filesDir, PORT, token, tz, lang, BuildConfig.VERSION_NAME);
            }, "server").start();
        }
        if (state != null) {
            web.restoreState(state);
            web.setVisibility(View.VISIBLE);
            return;
        }
        new Thread(() -> {
            while (!ready()) SystemClock.sleep(100);
            Log.i(TAG, "server ready in " + (SystemClock.elapsedRealtime() - t0) + " ms");
            runOnUiThread(() -> web.loadUrl(ORIGIN + "/"));
        }, "wait").start();
    }

    /**
     * The Base food database is an asset of the APK: SQLite needs a real file, so it is copied to files/fooddb at the
     * first start and again when an update of the app brings a new one. The marker next to it says which one is there.
     */
    void installBaseDb() {
        File dir = new File(getFilesDir(), "fooddb"), db = new File(dir, BASE_DB), marker = new File(dir, BASE_DB + ".sha256");
        try {
            if (db.exists() && marker.exists() && BuildConfig.FOOD_DB_SHA256.equals(read(marker))) return;
            dir.mkdirs();
            marker.delete();
            File tmp = new File(dir, BASE_DB + ".tmp");
            try (InputStream in = getAssets().open(BASE_DB); OutputStream out = new FileOutputStream(tmp)) {
                copy(in, out);
            }
            if (!tmp.renameTo(db)) throw new IOException("rename failed");
            try (OutputStream out = new FileOutputStream(marker)) {
                out.write(BuildConfig.FOOD_DB_SHA256.getBytes(StandardCharsets.UTF_8));
            }
            Log.i(TAG, "base food database installed");
        } catch (IOException e) {                  // no space: the app works, without the food search
            Log.e(TAG, "base food database not installed", e);
        }
    }

    static String read(File f) throws IOException {
        byte[] b = new byte[200];
        try (InputStream in = new FileInputStream(f)) {
            int n = in.read(b);
            return n <= 0 ? "" : new String(b, 0, n, StandardCharsets.UTF_8).trim();
        }
    }

    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[1 << 16];
        for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
    }

    static boolean ownPage(Uri u) {
        return ORIGIN.equals(u.getScheme() + "://" + u.getHost() + ":" + u.getPort());
    }

    boolean granted(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    // ---------- downloads: exported data and CSV diary, saved where the user chooses ----------

    void saveAs(String url, String disposition, String mime) {
        if (!ownPage(Uri.parse(url))) return;
        pendingDownload = url;
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(mime == null || mime.isEmpty() ? "application/octet-stream" : mime.split(";")[0])
                .putExtra(Intent.EXTRA_TITLE, URLUtil.guessFileName(url, disposition, mime));
        try {
            startActivityForResult(i, SAVE_FILE);
        } catch (ActivityNotFoundException e) {
            pendingDownload = null;
            toast(getString(R.string.save_failed));
        }
    }

    void download(String url, Uri target) {
        new Thread(() -> {
            String message;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                c.setRequestProperty("Authorization", "Bearer " + token);
                if (c.getResponseCode() != 200) throw new IOException("HTTP " + c.getResponseCode());
                try (InputStream in = c.getInputStream(); OutputStream out = getContentResolver().openOutputStream(target, "wt")) {
                    copy(in, out);
                }
                message = getString(R.string.saved, nameOf(target));
            } catch (Exception e) {
                Log.e(TAG, "file not saved", e);
                message = getString(R.string.save_failed);
            }
            final String m = message;
            runOnUiThread(() -> toast(m));
        }, "save").start();
    }

    /** The name the file really got (Android adds a number if it was taken). */
    String nameOf(Uri file) {
        try (Cursor c = getContentResolver().query(file, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && c.getString(0) != null) return c.getString(0);
        } catch (Exception ignored) { }
        return "";
    }

    void toast(String text) {
        Toast.makeText(getApplicationContext(), text, Toast.LENGTH_LONG).show();
    }

    // ---------- camera and microphone ----------

    /** The camera app, writing to a file of ours. False if there is none. */
    boolean takePhoto() {
        File dir = new File(getCacheDir(), "photos");
        dir.mkdirs();
        File[] old = dir.listFiles();
        if (old != null) for (File f : old) f.delete();
        pendingPhoto = FileProvider.getUriForFile(this, getPackageName() + ".photos",
                new File(dir, System.currentTimeMillis() + ".jpg"));
        Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, pendingPhoto)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivityForResult(i, PICK_FILE);
            return true;
        } catch (ActivityNotFoundException e) {
            pendingPhoto = null;
            return false;
        }
    }

    void noFile() {
        if (pendingFiles != null) pendingFiles.onReceiveValue(null);
        pendingFiles = null;
        pendingPhoto = null;
    }

    /** What the page asked for and the user has allowed: camera (barcode scanner), microphone (voice notes). */
    static String permissionOf(String resource) {
        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)) return Manifest.permission.CAMERA;
        if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resource)) return Manifest.permission.RECORD_AUDIO;
        return null;
    }

    void answerMedia(PermissionRequest request) {
        List<String> ok = new ArrayList<>();
        for (String r : request.getResources()) {
            String p = permissionOf(r);
            if (p != null && granted(p)) ok.add(r);
        }
        if (ok.isEmpty()) request.deny();
        else request.grant(ok.toArray(new String[0]));
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == ASK_MEDIA && pendingMedia != null) {
            PermissionRequest request = pendingMedia;
            pendingMedia = null;
            answerMedia(request);
        } else if (code == ASK_CAMERA && pendingFiles != null) {
            if (!granted(Manifest.permission.CAMERA) || !takePhoto()) noFile();
        }
    }

    static boolean ready() {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(ORIGIN + "/api/health").openConnection();
            c.setConnectTimeout(500);
            c.setReadTimeout(1000);
            return c.getResponseCode() == 200;
        } catch (Exception e) {
            return false;
        }
    }

    static String newToken() {
        byte[] b = new byte[24];
        new SecureRandom().nextBytes(b);
        StringBuilder sb = new StringBuilder();
        for (byte x : b) sb.append(String.format("%02x", x));
        return sb.toString();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == PICK_FILE && pendingFiles != null) {
            if (pendingPhoto != null) pendingFiles.onReceiveValue(result == RESULT_OK ? new Uri[]{pendingPhoto} : null);
            else pendingFiles.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            pendingFiles = null;
            pendingPhoto = null;
            return;
        }
        if (request == SAVE_FILE) {
            String url = pendingDownload;
            pendingDownload = null;
            if (url != null && result == RESULT_OK && data != null && data.getData() != null) download(url, data.getData());
            return;
        }
        super.onActivityResult(request, result, data);
    }

    class Client extends WebViewClient {
        @Override
        public void onPageCommitVisible(WebView view, String url) {
            view.setVisibility(View.VISIBLE);
        }

        /** The app's own pages stay in the WebView; any other link (Open Food Facts, docs...) opens in the browser. */
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            if (ownPage(u)) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, u));
            } catch (ActivityNotFoundException ignored) { }
            return true;
        }
    }

    class Chrome extends WebChromeClient {
        /** getUserMedia of our own pages: Android's permission first, then the page's. */
        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> {
                if (!ownPage(request.getOrigin())) {
                    request.deny();
                    return;
                }
                List<String> missing = new ArrayList<>();
                for (String r : request.getResources()) {
                    String p = permissionOf(r);
                    if (p != null && !granted(p)) missing.add(p);
                }
                if (missing.isEmpty()) {
                    answerMedia(request);
                    return;
                }
                if (pendingMedia != null) pendingMedia.deny();
                pendingMedia = request;
                requestPermissions(missing.toArray(new String[0]), ASK_MEDIA);
            });
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            if (request == pendingMedia) pendingMedia = null;
        }

        /** <input type="file">: meal photos, backups to restore. */
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            noFile();
            pendingFiles = callback;
            // <input capture>: straight to the camera; with the camera permission in the manifest, Android wants it granted
            if (params.isCaptureEnabled() && TextUtils.join(",", params.getAcceptTypes()).contains("image")) {
                if (!granted(Manifest.permission.CAMERA)) {
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, ASK_CAMERA);
                    return true;
                }
                if (takePhoto()) return true;
            }
            try {
                startActivityForResult(params.createIntent(), PICK_FILE);
            } catch (ActivityNotFoundException e) {
                pendingFiles = null;
                return false;
            }
            return true;
        }
    }
}
