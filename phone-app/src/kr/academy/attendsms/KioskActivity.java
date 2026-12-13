package kr.academy.attendsms;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Insets;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Collections;

/**
 * 입퇴실 화면: PC의 출결 화면(/phone-kiosk)을 전체 화면으로 띄운다.
 * - 학생이 나가지 못하게: 뒤로 가기 막기, 화면 고정(설정에서 켬), [설정]은 PC 관리 비밀번호
 * - 10초마다 PC를 확인: 끊기면 안내를 덮고, PC 주소가 바뀌었으면 찾아서 다시 붙는다.
 */
public class KioskActivity extends Activity {
    static final int CHECK_MS = 10000;

    private WebView web;
    private LinearLayout cover;      // PC에 못 붙었을 때 덮는 안내
    private TextView coverText;
    private SharedPreferences prefs;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private volatile Thread watcher;  // 지금 PC를 지켜보는 스레드 (화면이 가려지면 null)
    private String boot = "";        // PC 프로그램이 다시 켜졌는지 (바뀌면 화면 새로 부르기)
    private boolean pageOk = false;
    private boolean loadFailed = false;

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density); }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences(MainActivity.PREFS, MODE_PRIVATE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xFFEEF1FB);

        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setTextZoom(100);  // 폰 글자 크기 설정 때문에 화면이 깨지지 않게
        web.getSettings().setAllowFileAccess(false);
        web.setOnLongClickListener(v -> true);
        web.setHapticFeedbackEnabled(false);
        web.setWebViewClient(new Client());
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));

        cover = new LinearLayout(this);
        cover.setOrientation(LinearLayout.VERTICAL);
        cover.setGravity(Gravity.CENTER);
        cover.setBackgroundColor(0xFFEEF1FB);
        cover.setClickable(true);  // 밑의 키패드가 눌리지 않게
        coverText = new TextView(this);
        coverText.setTextSize(20);
        coverText.setGravity(Gravity.CENTER);
        coverText.setTextColor(0xFF4A5168);
        coverText.setPadding(dp(28), 0, dp(28), dp(24));
        cover.addView(coverText);
        Button set = new Button(this);
        set.setText("설정");
        set.setAllCaps(false);
        set.setOnClickListener(v -> askPin());
        cover.addView(set, new LinearLayout.LayoutParams(-2, -2));
        root.addView(cover, new FrameLayout.LayoutParams(-1, -1));
        showCover("PC에 연결하는 중…");

        setContentView(root);

        if (Build.VERSION.SDK_INT >= 30) {
            // 전체 화면에서는 키보드가 화면을 가리므로(외출 사유 직접 입력) 키보드 높이만큼 비켜 준다
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((v, in) -> {
                Insets i = in.getInsets(WindowInsets.Type.ime() | WindowInsets.Type.displayCutout());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            });
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        hideBars();
        watcher = new Thread(this::watch, "kiosk-watch");
        watcher.start();
        if (prefs.getBoolean("kiosk_pin_screen", true)) lockScreen();
    }

    @Override
    protected void onPause() {
        Thread w = watcher;
        watcher = null;
        if (w != null) w.interrupt();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        web.destroy();
        super.onDestroy();
    }

    @Override
    public void onWindowFocusChanged(boolean has) {
        super.onWindowFocusChanged(has);
        if (has) hideBars();
    }

    @Override
    public void onBackPressed() { /* 학생이 뒤로 가기로 나가지 못하게 */ }

    @SuppressWarnings("deprecation")
    private void hideBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c == null) return;
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            c.hide(WindowInsets.Type.systemBars());
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN);
        }
    }

    /** 안드로이드 '앱 고정' — 처음 켤 때 시스템이 한 번 물어본다. 이미 고정돼 있으면 그대로. */
    private void lockScreen() {
        ActivityManager am = getSystemService(ActivityManager.class);
        if (am.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE) return;
        try { startLockTask(); } catch (Exception ignored) {}
    }

    private void showCover(String text) {
        coverText.setText(text);
        cover.setVisibility(View.VISIBLE);
    }

    // ---------- PC 화면 불러오기 ----------

    private String base() { return prefs.getString("url", "").replaceAll("/+$", ""); }
    private String token() { return prefs.getString("token", ""); }

    private void load() {
        loadFailed = false;
        web.loadUrl(base() + "/phone-kiosk", Collections.singletonMap("X-Token", token()));
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            if ("attendsms-app".equals(r.getUrl().getScheme())) askPin();
            return true;  // 출결 화면 밖으로는 나가지 않음
        }

        @Override
        public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) loadFailed = true;
        }

        @Override
        public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame()) loadFailed = true;
        }

        @Override
        public void onPageFinished(WebView v, String url) {
            pageOk = !loadFailed;
            if (pageOk) {
                cover.setVisibility(View.GONE);
                markUpdate();
            } else {
                showCover("PC 화면을 불러오지 못했어요.\n잠시 뒤 다시 해 볼게요.");
            }
        }
    }

    /** 새 앱이 있으면 구석의 [설정] 글자에 표시 */
    private void markUpdate() {
        if (AppUpdater.available(this))
            web.evaluateJavascript("document.getElementById('app-settings').textContent='설정 (새 판 있음)'", null);
    }

    /** 10초마다 PC 확인. 화면이 보이는 동안만 돈다. */
    private void watch() {
        int fails = 0;
        while (Thread.currentThread() == watcher) {
            try {
                JSONObject r = SmsService.post(base() + "/api/phone/kiosk", token(), new JSONObject()
                        .put("device", Settings.Secure.getString(getContentResolver(), Settings.Secure.ANDROID_ID))
                        .put("info", Build.MANUFACTURER + " " + Build.MODEL));
                fails = 0;
                AppUpdater.latestCode = r.optInt("app_version", AppUpdater.latestCode);
                AppUpdater.latestName = r.optString("app_name", AppUpdater.latestName);
                final String now = r.optString("boot");
                ui.post(() -> {
                    if (!pageOk || !now.equals(boot)) { boot = now; load(); }
                    else { cover.setVisibility(View.GONE); markUpdate(); }
                });
            } catch (SmsService.AuthException e) {
                ui.post(() -> { pageOk = false; showCover("연결 코드가 바뀌었어요.\n\n[설정]으로 들어간 뒤, PC 관리 화면의 QR을\n폰 카메라로 다시 찍어 주세요."); });
            } catch (Exception e) {
                if (Thread.currentThread() != watcher) return;
                fails++;
                if (fails >= 2) {
                    ui.post(() -> showCover("PC와 연결이 끊겼어요. 찾는 중…\n\nPC의 출결 프로그램이 켜져 있는지,\n같은 와이파이인지 확인해 주세요."));
                    String found = Finder.find(this, token());
                    if (found != null) {
                        prefs.edit().putString("url", found).apply();
                        ui.post(() -> pageOk = false);  // 주소가 바뀌었을 수 있으니 새로 부르기
                        continue;
                    }
                }
            }
            try {
                Thread.sleep(fails == 1 ? 2000 : CHECK_MS);
            } catch (InterruptedException ie) {
                return;
            }
        }
    }

    // ---------- 설정으로 나가기 (PC 관리 비밀번호) ----------

    private boolean asking = false;

    private void askPin() {
        if (asking) return;
        asking = true;
        EditText e = new EditText(this);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        e.setHint("PC 관리 비밀번호");
        FrameLayout box = new FrameLayout(this);
        box.setPadding(dp(22), dp(8), dp(22), 0);
        box.addView(e);
        AlertDialog d = new AlertDialog.Builder(this)
                .setTitle("설정 (선생님용)")
                .setView(box)
                .setPositiveButton("확인", (x, w) -> checkPin(e.getText().toString()))
                .setNegativeButton("취소", null)
                .setOnDismissListener(x -> { asking = false; hideBars(); })
                .create();
        d.show();
        // 학생이 눌러 놓고 가도 30초 뒤 출결 화면으로
        ui.postDelayed(() -> { if (d.isShowing() && e.getText().length() == 0) d.dismiss(); }, 30000);
    }

    private void checkPin(String pin) {
        new Thread(() -> {
            boolean ok;
            String msg = "비밀번호가 맞지 않아요.";
            try {
                JSONObject r = SmsService.post(base() + "/api/phone/pin", token(), new JSONObject().put("pin", pin));
                ok = r.optBoolean("ok");
                msg = r.optString("message", msg);
                if (ok) prefs.edit().putString("pin_hash", hash(pin)).apply();
            } catch (Exception e) {
                // PC에 못 물어볼 때: 마지막으로 맞았던 비밀번호와 비교. 한 번도 없으면 열어 준다(안 그러면 연결을 못 고침)
                String saved = prefs.getString("pin_hash", "");
                ok = saved.isEmpty() || saved.equals(hash(pin));
            }
            final boolean fOk = ok;
            final String fMsg = msg;
            ui.post(() -> {
                if (isFinishing()) return;
                if (fOk) openSettings();
                else android.widget.Toast.makeText(this, fMsg, android.widget.Toast.LENGTH_LONG).show();
            });
        }).start();
    }

    private String hash(String pin) {
        try {
            String salt = Settings.Secure.getString(getContentResolver(), Settings.Secure.ANDROID_ID);
            byte[] h = MessageDigest.getInstance("SHA-256").digest((salt + ":" + pin).getBytes(StandardCharsets.UTF_8));
            StringBuilder s = new StringBuilder();
            for (byte x : h) s.append(String.format("%02x", x));
            return s.toString();
        } catch (Exception e) {
            return "?";
        }
    }

    private void openSettings() {
        MainActivity.unlocked = true;
        try { stopLockTask(); } catch (Exception ignored) {}
        startActivity(new Intent(this, MainActivity.class));
        finish();
    }
}
