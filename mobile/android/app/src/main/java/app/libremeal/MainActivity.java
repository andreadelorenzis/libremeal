package app.libremeal;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.net.HttpURLConnection;
import java.net.URL;
import java.security.SecureRandom;

/**
 * The LibreMeal server (Python, Chaquopy) runs in a background thread on 127.0.0.1; this activity shows the web app
 * in a WebView once /api/health answers. Until then the window background is the splash (theme).
 *
 * Other apps on the phone can reach 127.0.0.1 too, so the server requires a random token for every /api request
 * (TOKEN_FOR_READS): the WebView carries it as the lm_token cookie, which no other app or browser has.
 */
public class MainActivity extends Activity {
    static final String TAG = "LibreMeal";
    static final int PORT = 8765;
    static final String ORIGIN = "http://127.0.0.1:" + PORT;
    static final int PICK_FILE = 1;

    // one server per process: the activity can be recreated (rotation, back) while it keeps running
    static String token;
    static boolean serverStarted = false;

    WebView web;
    ValueCallback<Uri[]> pendingFiles;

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
            pendingFiles.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            pendingFiles = null;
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
            if (ORIGIN.equals(u.getScheme() + "://" + u.getHost() + ":" + u.getPort())) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, u));
            } catch (ActivityNotFoundException ignored) { }
            return true;
        }
    }

    class Chrome extends WebChromeClient {
        /** <input type="file">: meal photos, backups to restore. */
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (pendingFiles != null) pendingFiles.onReceiveValue(null);
            pendingFiles = callback;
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
