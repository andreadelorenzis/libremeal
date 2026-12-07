package app.libremeal.proto;

import android.app.Activity;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.webkit.WebSettings;
import android.webkit.WebView;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.net.HttpURLConnection;
import java.net.URL;

/** Starts the Python server in a background thread, waits for /api/health, then shows the web app. */
public class MainActivity extends Activity {
    static final String TAG = "LibreMeal";
    static final int PORT = 8765;
    static boolean serverStarted = false;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        final long t0 = SystemClock.elapsedRealtime();
        final WebView web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        web.loadData("<body style='background:#12171d;color:#9aa7a0;font:16px sans-serif;display:grid;place-items:center;height:90vh'>Starting LibreMeal…</body>", "text/html", "utf-8");
        setContentView(web);

        if (!serverStarted) {
            serverStarted = true;
            new Thread(() -> {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
                Log.i(TAG, "python started in " + (SystemClock.elapsedRealtime() - t0) + " ms");
                Python.getInstance().getModule("libremeal_android")
                      .callAttr("serve", getFilesDir().getAbsolutePath(), PORT, java.util.TimeZone.getDefault().getID());
            }, "server").start();
        }
        new Thread(() -> {
            while (true) {
                try {
                    HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + PORT + "/api/health").openConnection();
                    c.setConnectTimeout(500);
                    if (c.getResponseCode() == 200) break;
                } catch (Exception ignored) { }
                SystemClock.sleep(100);
            }
            Log.i(TAG, "server ready in " + (SystemClock.elapsedRealtime() - t0) + " ms");
            runOnUiThread(() -> web.loadUrl("http://127.0.0.1:" + PORT + "/"));
        }, "wait").start();
    }
}
