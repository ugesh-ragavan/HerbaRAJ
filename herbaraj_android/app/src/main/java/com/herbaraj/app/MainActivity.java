package com.herbaraj.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.UiModeManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.os.Bundle;
import android.view.KeyEvent;
import android.webkit.JavascriptInterface;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final String PREFS = "herbaraj_prefs";
    private WebView webView;
    private HerbaDatabase db;
    private final ExecutorService executor = Executors.newCachedThreadPool();

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        db = new HerbaDatabase(this);

        webView = new WebView(this);
        webView.setBackgroundColor(0xFF0F2A1D);
        webView.setFocusable(true);
        webView.setFocusableInTouchMode(true);
        webView.requestFocus();

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);

        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onJsAlert(WebView view, String url, String message, final JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("HerbaRAJ")
                        .setMessage(message)
                        .setPositiveButton("OK", (d, w) -> result.confirm())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }

            @Override
            public boolean onJsConfirm(WebView view, String url, String message, final JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("Confirm")
                        .setMessage(message)
                        .setPositiveButton("Confirm", (d, w) -> result.confirm())
                        .setNegativeButton("Cancel", (d, w) -> result.cancel())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }
        });
        webView.addJavascriptInterface(new HerbaBridge(), "HerbaNative");
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        // Ensure Android TV D-Pad Back navigates cleanly before closing app
        if (event.getKeyCode() == KeyEvent.KEYCODE_BACK && event.getAction() == KeyEvent.ACTION_UP) {
            webView.evaluateJavascript("window.onAndroidBack && window.onAndroidBack()", value -> {
                if (!"\"handled\"".equals(value)) {
                    finish();
                }
            });
            return true;
        }
        return super.dispatchKeyEvent(event);
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        if (db != null) {
            db.close();
        }
        super.onDestroy();
    }

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static String nowIso() {
        SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
        return sdf.format(new Date());
    }

    private static String maskKey(String k) {
        String s = k == null ? "" : k.trim();
        if (s.isEmpty()) return "Not configured";
        if (s.length() <= 10) return s.substring(0, Math.min(2, s.length())) + "••••";
        return s.substring(0, 4) + "••••" + s.substring(s.length() - 4);
    }

    private void emitToJs(String fnName, String jsonPayload) {
        final String quoted = JSONObject.quote(jsonPayload == null ? "{}" : jsonPayload);
        runOnUiThread(() -> {
            if (webView != null) {
                webView.evaluateJavascript("window." + fnName + " && window." + fnName + "(JSON.parse(" + quoted + "))", null);
            }
        });
    }

    public class HerbaBridge {

        @JavascriptInterface
        public boolean isTVDevice() {
            UiModeManager uiModeManager = (UiModeManager) getSystemService(UI_MODE_SERVICE);
            return uiModeManager != null && uiModeManager.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION;
        }

        @JavascriptInterface
        public String getCatalogJson() {
            try (InputStream is = getAssets().open("catalog.json");
                 ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = is.read(buf)) > 0) bos.write(buf, 0, n);
                return bos.toString("UTF-8");
            } catch (Exception e) {
                return "{\"categories\":[\"All\"],\"products\":[]}";
            }
        }

        @JavascriptInterface
        public String listCustomers(String query) {
            try {
                return db.listCustomers(query).toString();
            } catch (Exception e) {
                return "[]";
            }
        }

        @JavascriptInterface
        public String saveCustomer(String jsonStr) {
            try {
                return db.saveCustomer(new JSONObject(jsonStr)).toString();
            } catch (Exception e) {
                return "{\"error\":\"" + e.getMessage() + "\"}";
            }
        }

        @JavascriptInterface
        public boolean deleteCustomer(long id) {
            return db.deleteCustomer(id);
        }

        @JavascriptInterface
        public String listReadings(long customerId) {
            try {
                return db.listReadings(customerId).toString();
            } catch (Exception e) {
                return "[]";
            }
        }

        @JavascriptInterface
        public String addReading(String jsonStr) {
            try {
                return db.addReading(new JSONObject(jsonStr)).toString();
            } catch (Exception e) {
                return "{\"error\":\"" + e.getMessage() + "\"}";
            }
        }

        @JavascriptInterface
        public String getSettingsAndUsage() {
            SharedPreferences p = prefs();
            String key = p.getString("gemini_api_key", "");
            String engMode = p.getString("engine_mode", "gemini");
            String customUrl = p.getString("custom_base_url", "http://127.0.0.1:11434/v1");
            String customModel = p.getString("custom_model", "qwen3:8b");
            String coachName = p.getString("coach_name", "Coach");
            boolean offlineChosen = p.getBoolean("local_only", false);
            try {
                JSONObject out = new JSONObject();
                out.put("is_tv", isTVDevice());
                out.put("configured", !key.trim().isEmpty() && key.trim().length() > 15);
                out.put("masked_key", maskKey(key));
                out.put("local_only", offlineChosen);
                out.put("engine_mode", engMode);
                out.put("custom_base_url", customUrl);
                out.put("custom_model", customModel);
                out.put("coach_name", coachName);
                out.put("pc_sync_url", p.getString("pc_sync_url", ""));
                out.put("total_requests", p.getInt("usage_total_req", 0));
                out.put("successful_requests", p.getInt("usage_ok_req", 0));
                out.put("quota_hits", p.getInt("usage_quota_hits", 0));
                out.put("auth_errors", p.getInt("usage_auth_errs", 0));
                out.put("prompt_tokens", p.getInt("usage_prompt_tok", 0));
                out.put("output_tokens", p.getInt("usage_output_tok", 0));
                out.put("total_tokens", p.getInt("usage_total_tok", 0));
                out.put("last_model", p.getString("usage_last_model", ""));
                out.put("last_status", p.getString("usage_last_status", "Not tested yet"));
                out.put("last_error", p.getString("usage_last_error", ""));
                out.put("last_call_at", p.getString("usage_last_at", ""));
                return out.toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void saveSettings(String jsonStr) {
            try {
                JSONObject obj = new JSONObject(jsonStr);
                SharedPreferences.Editor ed = prefs().edit();
                if (obj.has("gemini_api_key")) {
                    String k = obj.optString("gemini_api_key", "").trim();
                    ed.putString("gemini_api_key", k);
                    if (!k.isEmpty()) ed.putBoolean("local_only", false);
                }
                if (obj.has("local_only")) ed.putBoolean("local_only", obj.optBoolean("local_only", false));
                if (obj.has("engine_mode")) ed.putString("engine_mode", obj.optString("engine_mode", "gemini"));
                if (obj.has("custom_base_url")) ed.putString("custom_base_url", obj.optString("custom_base_url", ""));
                if (obj.has("custom_model")) ed.putString("custom_model", obj.optString("custom_model", ""));
                if (obj.has("custom_api_key")) ed.putString("custom_api_key", obj.optString("custom_api_key", ""));
                if (obj.has("coach_name")) ed.putString("coach_name", obj.optString("coach_name", "Coach"));
                if (obj.has("pc_sync_url")) ed.putString("pc_sync_url", obj.optString("pc_sync_url", ""));
                ed.apply();
            } catch (Exception ignored) {}
        }

        @JavascriptInterface
        public void resetApiUsage() {
            prefs().edit()
                .putInt("usage_total_req", 0)
                .putInt("usage_ok_req", 0)
                .putInt("usage_quota_hits", 0)
                .putInt("usage_auth_errs", 0)
                .putInt("usage_prompt_tok", 0)
                .putInt("usage_output_tok", 0)
                .putInt("usage_total_tok", 0)
                .putString("usage_last_model", "")
                .putString("usage_last_status", "Reset")
                .putString("usage_last_error", "")
                .putString("usage_last_at", "")
                .apply();
        }

        private void recordUsage(String model, boolean ok, String status, int pt, int ot, int tt, String err) {
            SharedPreferences p = prefs();
            SharedPreferences.Editor ed = p.edit();
            ed.putInt("usage_total_req", p.getInt("usage_total_req", 0) + 1);
            if (ok) {
                ed.putInt("usage_ok_req", p.getInt("usage_ok_req", 0) + 1);
                ed.putString("usage_last_error", "");
            } else {
                String st = status.toLowerCase(Locale.US);
                if (st.contains("quota")) ed.putInt("usage_quota_hits", p.getInt("usage_quota_hits", 0) + 1);
                else if (st.contains("key") || st.contains("auth")) ed.putInt("usage_auth_errs", p.getInt("usage_auth_errs", 0) + 1);
                ed.putString("usage_last_error", err == null ? "" : err);
            }
            ed.putInt("usage_prompt_tok", p.getInt("usage_prompt_tok", 0) + pt);
            ed.putInt("usage_output_tok", p.getInt("usage_output_tok", 0) + ot);
            ed.putInt("usage_total_tok", p.getInt("usage_total_tok", 0) + Math.max(tt, pt + ot));
            ed.putString("usage_last_model", model);
            ed.putString("usage_last_status", status);
            ed.putString("usage_last_at", nowIso());
            ed.apply();
        }

        @JavascriptInterface
        public void testApi(final String candidateKey) {
            executor.submit(() -> {
                String key = (candidateKey != null && !candidateKey.trim().isEmpty())
                        ? candidateKey.trim()
                        : prefs().getString("gemini_api_key", "").trim();
                JSONObject res = new JSONObject();
                try {
                    if (key.length() <= 15) {
                        res.put("ok", false);
                        res.put("message", "Enter a valid Gemini API key first.");
                        emitToJs("onApiTestResult", res.toString());
                        return;
                    }
                    long t0 = System.currentTimeMillis();
                    JSONObject body = new JSONObject();
                    JSONArray contents = new JSONArray();
                    JSONObject msg = new JSONObject();
                    JSONArray parts = new JSONArray();
                    parts.put(new JSONObject().put("text", "Reply with OK"));
                    msg.put("parts", parts);
                    contents.put(msg);
                    body.put("contents", contents);

                    String model = "gemini-2.5-flash";
                    HttpResponse r = postJson(
                            "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + key,
                            body.toString(),
                            null
                    );
                    long ms = System.currentTimeMillis() - t0;
                    if (r.code >= 200 && r.code < 300) {
                        int[] toks = extractGeminiTokens(r.body);
                        recordUsage(model, true, "Test OK", toks[0], toks[1], toks[2], "");
                        res.put("ok", true);
                        res.put("message", "Connected to " + model + " in " + ms + " ms.");
                    } else {
                        String err = extractErrorMsg(r.body, r.code);
                        String status = (r.code == 400 || r.code == 401 || r.code == 403) ? "Key Refused" : (r.code == 429 ? "Quota Cooldown" : "Error");
                        recordUsage(model, false, status, 0, 0, 0, err);
                        res.put("ok", false);
                        res.put("message", err);
                    }
                } catch (Exception e) {
                    try {
                        res.put("ok", false);
                        res.put("message", "Connection error: " + e.getMessage());
                    } catch (Exception ignored) {}
                }
                emitToJs("onApiTestResult", res.toString());
            });
        }

        @JavascriptInterface
        public void askAssistant(final String promptText, final String systemContext) {
            executor.submit(() -> {
                JSONObject out = new JSONObject();
                try {
                    SharedPreferences p = prefs();
                    String engMode = p.getString("engine_mode", "gemini");
                    String key = p.getString("gemini_api_key", "").trim();

                    if ("pipeline".equals(engMode)) {
                        String baseUrl = p.getString("custom_base_url", "http://127.0.0.1:11434/v1").replaceAll("/+$", "");
                        String model = p.getString("custom_model", "qwen3:8b");
                        String provKey = p.getString("custom_api_key", "").trim();
                        JSONObject payload = new JSONObject();
                        payload.put("model", model);
                        JSONArray msgs = new JSONArray();
                        msgs.put(new JSONObject().put("role", "system").put("content", systemContext));
                        msgs.put(new JSONObject().put("role", "user").put("content", promptText));
                        payload.put("messages", msgs);

                        HttpResponse r = postJson(baseUrl + "/chat/completions", payload.toString(), provKey.isEmpty() ? null : "Bearer " + provKey);
                        if (r.code >= 200 && r.code < 300) {
                            JSONObject jr = new JSONObject(r.body);
                            String reply = jr.getJSONArray("choices").getJSONObject(0).getJSONObject("message").getString("content");
                            recordUsage(model, true, "OK", 0, 0, 0, "");
                            out.put("ok", true);
                            out.put("reply", reply.trim());
                            emitToJs("onAssistantReply", out.toString());
                            return;
                        }
                        String err = extractErrorMsg(r.body, r.code);
                        recordUsage(model, false, "Error", 0, 0, 0, err);
                        out.put("ok", false);
                        out.put("reply", "Local/Custom engine error: " + err);
                        emitToJs("onAssistantReply", out.toString());
                        return;
                    }

                    if (key.length() <= 15) {
                        out.put("ok", false);
                        out.put("needs_key", true);
                        out.put("reply", "No Gemini API key configured yet. Tap Settings to enter your Gemini API key or select a Local Engine.");
                        emitToJs("onAssistantReply", out.toString());
                        return;
                    }

                    String[] models = new String[]{"gemini-2.5-flash", "gemini-2.5-flash-lite"};
                    for (String model : models) {
                        JSONObject body = new JSONObject();
                        body.put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", systemContext))));
                        body.put("contents", new JSONArray().put(new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", promptText)))));

                        HttpResponse r = postJson(
                                "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + key,
                                body.toString(),
                                null
                        );
                        if (r.code >= 200 && r.code < 300) {
                            JSONObject jr = new JSONObject(r.body);
                            String reply = jr.getJSONArray("candidates").getJSONObject(0).getJSONObject("content").getJSONArray("parts").getJSONObject(0).getString("text");
                            int[] toks = extractGeminiTokens(r.body);
                            recordUsage(model, true, "OK", toks[0], toks[1], toks[2], "");
                            out.put("ok", true);
                            out.put("reply", reply.trim());
                            emitToJs("onAssistantReply", out.toString());
                            return;
                        }
                        String err = extractErrorMsg(r.body, r.code);
                        if (r.code == 429) {
                            recordUsage(model, false, "Quota Cooldown", 0, 0, 0, err);
                            continue;
                        }
                        String status = (r.code == 400 || r.code == 401 || r.code == 403) ? "Key Refused" : "Error";
                        recordUsage(model, false, status, 0, 0, 0, err);
                        out.put("ok", false);
                        out.put("reply", "Gemini API error (" + status + "): " + err);
                        emitToJs("onAssistantReply", out.toString());
                        return;
                    }
                    out.put("ok", false);
                    out.put("reply", "All Gemini rungs returned quota errors. Please retry shortly or check API usage in Settings.");
                } catch (Exception e) {
                    try {
                        out.put("ok", false);
                        out.put("reply", "Network error: " + e.getMessage());
                    } catch (Exception ignored) {}
                }
                emitToJs("onAssistantReply", out.toString());
            });
        }
    }

    private static class HttpResponse {
        int code;
        String body;
        HttpResponse(int c, String b) { code = c; body = b; }
    }

    private static HttpResponse postJson(String urlStr, String jsonBody, String authHeader) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setRequestMethod("POST");
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(25000);
        conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
        if (authHeader != null && !authHeader.isEmpty()) {
            conn.setRequestProperty("Authorization", authHeader);
        }
        conn.setDoOutput(true);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(jsonBody.getBytes(StandardCharsets.UTF_8));
        }
        int code = conn.getResponseCode();
        InputStream stream = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
        StringBuilder sb = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) sb.append(line).append('\n');
            }
        }
        conn.disconnect();
        return new HttpResponse(code, sb.toString());
    }

    private static int[] extractGeminiTokens(String body) {
        try {
            JSONObject jr = new JSONObject(body);
            JSONObject um = jr.optJSONObject("usageMetadata");
            if (um != null) {
                int pt = um.optInt("promptTokenCount", 0);
                int ot = um.optInt("candidatesTokenCount", 0);
                int tt = um.optInt("totalTokenCount", pt + ot);
                return new int[]{pt, ot, tt};
            }
        } catch (Exception ignored) {}
        return new int[]{0, 0, 0};
    }

    private static String extractErrorMsg(String body, int code) {
        try {
            JSONObject jr = new JSONObject(body);
            JSONObject err = jr.optJSONObject("error");
            if (err != null) return err.optString("message", "HTTP " + code);
        } catch (Exception ignored) {}
        return "HTTP " + code;
    }
}
