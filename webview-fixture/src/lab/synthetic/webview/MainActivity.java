package lab.synthetic.webview;
import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.webkit.WebView;
import android.webkit.WebViewClient;
public final class MainActivity extends Activity {
    private WebView view;
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        view = new WebView(this);
        view.getSettings().setJavaScriptEnabled(true);
        view.getSettings().setAllowFileAccess(false);
        view.getSettings().setAllowContentAccess(false);
        view.getSettings().setBlockNetworkLoads(true);
        setContentView(view);
        view.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String url) {
                v.evaluateJavascript("document.getElementById('marker').textContent", result -> {
                    if ("\"SYNTHETIC_READY\"".equals(result)) Log.i("SyntheticWebView", "DOM_READY");
                    else Log.e("SyntheticWebView", "DOM_NOT_READY");
                });
            }
        });
        view.loadDataWithBaseURL(null, "<!doctype html><html><body><h1 id='marker'>SYNTHETIC_READY</h1><button onclick=\"this.textContent='TAPPED'\">TAP</button></body></html>", "text/html", "UTF-8", null);
    }
    @Override protected void onDestroy() { if (view != null) view.destroy(); super.onDestroy(); }
}
