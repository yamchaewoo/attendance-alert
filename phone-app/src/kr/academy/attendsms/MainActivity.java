package kr.academy.attendsms;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.ArrayList;

/**
 * 설정 화면: 서버 주소·연결 코드, 이 기기로 할 일 고르기, 시작/중지, 상태와 최근 기록 보기.
 * 할 일은 두 가지이고 따로 켤 수 있다.
 *  - 입퇴실 화면(role_kiosk): 학생이 번호를 누르는 키패드 → KioskActivity
 *  - 문자 보내기(role_sms): PC가 쌓은 문자를 이 폰 번호로 발송 → SmsService
 * 저장값 on = 문자 보내기가 켜져 있음, kiosk_on = 입퇴실 화면이 켜져 있음(앱을 열면 바로 그 화면으로)
 */
public class MainActivity extends Activity {
    static final String PREFS = "cfg";
    static final int BLUE = 0xFF4F6BED, GREEN = 0xFF1F9D63, GRAY = 0xFF7A8195, RED = 0xFFD9473F;

    /** 입퇴실 화면에서 관리 비밀번호를 맞히고 나왔는지. 아니면 설정 화면을 보여 주지 않는다. */
    static boolean unlocked = false;

    private EditText urlEdit, tokenEdit;
    private Button toggleBtn, updateBtn, kioskBtn;
    private CheckBox kioskCheck, smsCheck, pinCheck;
    private boolean askedPerms = false;
    private boolean updating = false;
    private TextView stateText, logText;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable refresher = new Runnable() {
        @Override public void run() { refresh(); ui.postDelayed(this, 1000); }
    };

    private int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density); }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        SharedPreferences p = getSharedPreferences(PREFS, MODE_PRIVATE);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(24), dp(20), dp(20));
        root.setBackgroundColor(0xFFF4F6FB);

        TextView title = new TextView(this);
        title.setText("출결 알림");
        title.setTextSize(26);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(BLUE);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("판 " + AppUpdater.myName(this) + " · PC 출결 프로그램 > 관리 > 문자·설정 > 폰·태블릿 연결 의 QR을 카메라로 찍으세요.");
        sub.setTextColor(GRAY);
        sub.setPadding(0, dp(4), 0, dp(12));
        root.addView(sub);

        updateBtn = new Button(this);
        updateBtn.setAllCaps(false);
        updateBtn.setTextColor(Color.WHITE);
        updateBtn.setTextSize(17);
        GradientDrawable ug = new GradientDrawable();
        ug.setColor(GREEN);
        ug.setCornerRadius(dp(12));
        updateBtn.setBackground(ug);
        updateBtn.setVisibility(View.GONE);
        updateBtn.setOnClickListener(v -> startUpdate());
        LinearLayout.LayoutParams ulp = new LinearLayout.LayoutParams(-1, dp(52));
        ulp.bottomMargin = dp(10);
        root.addView(updateBtn, ulp);

        urlEdit = field(root, "서버 주소", "http://192.168.0.10:5055", p.getString("url", ""), InputType.TYPE_TEXT_VARIATION_URI);
        tokenEdit = field(root, "연결 코드", "8자리", p.getString("token", ""),
                InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);

        TextView roleTitle = new TextView(this);
        roleTitle.setText("이 기기로 할 일");
        roleTitle.setTextColor(0xFF4A5168);
        roleTitle.setPadding(0, dp(10), 0, 0);
        root.addView(roleTitle);
        // 1.3까지 쓰던 폰은 문자 보내기를 켠 상태로 이어진다
        boolean old = !p.contains("role_sms") && !p.getString("token", "").isEmpty();
        kioskCheck = check(root, "입퇴실 화면 (학생이 번호 누르는 키패드)", p.getBoolean("role_kiosk", false), "role_kiosk");
        pinCheck = check(root, "    └ 화면 고정 (학생이 다른 앱으로 못 나가게)", p.getBoolean("kiosk_pin_screen", true), "kiosk_pin_screen");
        smsCheck = check(root, "문자 보내기 (이 폰 번호로, 발송 방식이 '업무폰'일 때)", p.getBoolean("role_sms", old), "role_sms");
        if (old) p.edit().putBoolean("role_sms", true).apply();

        toggleBtn = new Button(this);
        toggleBtn.setTextSize(20);
        toggleBtn.setTextColor(Color.WHITE);
        toggleBtn.setAllCaps(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, dp(60));
        lp.topMargin = dp(12);
        root.addView(toggleBtn, lp);
        toggleBtn.setOnClickListener(v -> {
            if (isOn()) stop();
            else start();
        });

        kioskBtn = new Button(this);
        kioskBtn.setText("입퇴실 화면 열기");
        kioskBtn.setTextSize(18);
        kioskBtn.setAllCaps(false);
        kioskBtn.setTextColor(Color.WHITE);
        GradientDrawable kg = new GradientDrawable();
        kg.setColor(GREEN);
        kg.setCornerRadius(dp(12));
        kioskBtn.setBackground(kg);
        kioskBtn.setOnClickListener(v -> openKiosk());
        LinearLayout.LayoutParams klp = new LinearLayout.LayoutParams(-1, dp(56));
        klp.topMargin = dp(10);
        root.addView(kioskBtn, klp);

        stateText = new TextView(this);
        stateText.setTextSize(17);
        stateText.setTypeface(Typeface.DEFAULT_BOLD);
        stateText.setPadding(0, dp(16), 0, dp(4));
        root.addView(stateText);

        Button battery = new Button(this);
        battery.setText("배터리 최적화 끄기 (꺼져도 계속 돌게)");
        battery.setAllCaps(false);
        battery.setOnClickListener(v -> askBattery(true));
        root.addView(battery);

        TextView logTitle = new TextView(this);
        logTitle.setText("최근 기록");
        logTitle.setTextColor(GRAY);
        logTitle.setPadding(0, dp(14), 0, dp(4));
        root.addView(logTitle);

        logText = new TextView(this);
        logText.setTextSize(13);
        logText.setTypeface(Typeface.MONOSPACE);
        logText.setPadding(dp(12), dp(10), dp(12), dp(10));
        logText.setBackground(round(Color.WHITE));
        root.addView(logText, new LinearLayout.LayoutParams(-1, -2));

        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.addView(root);
        setContentView(sv);
        refresh();
        handleSetupLink(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleSetupLink(intent);
    }

    /** QR 연결 화면의 버튼(attendsms://setup?url=..&token=..)으로 들어오면 값을 채우고 바로 시작. */
    private void handleSetupLink(Intent intent) {
        if (intent == null || !Intent.ACTION_VIEW.equals(intent.getAction())) return;
        Uri u = intent.getData();
        if (u == null || !"attendsms".equals(u.getScheme())) return;
        String url = u.getQueryParameter("url");
        String token = u.getQueryParameter("token");
        intent.setAction(Intent.ACTION_MAIN);  // 화면을 돌려도 다시 처리하지 않게
        if (url == null || token == null) return;
        if (kioskOn() && !unlocked) return;  // 입퇴실 화면을 쓰는 중이면 비밀번호부터
        if (isOn()) stop();
        urlEdit.setText(url);
        tokenEdit.setText(token);
        toast("PC에서 값을 받아 왔어요.");
        start();
    }

    private CheckBox check(LinearLayout root, String label, boolean value, String key) {
        CheckBox c = new CheckBox(this);
        c.setText(label);
        c.setTextSize(15);
        c.setChecked(value);
        c.setOnCheckedChangeListener((v, on) -> {
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean(key, on).apply();
            refresh();
        });
        root.addView(c);
        return c;
    }

    private boolean kioskOn() { return getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean("kiosk_on", false); }
    private boolean isOn() { return SmsService.running || kioskOn(); }

    private void openKiosk() {
        unlocked = false;
        startActivity(new Intent(this, KioskActivity.class));
    }

    private EditText field(LinearLayout root, String label, String hint, String value, int type) {
        TextView l = new TextView(this);
        l.setText(label);
        l.setTextColor(0xFF4A5168);
        l.setPadding(0, dp(6), 0, dp(4));
        root.addView(l);
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setText(value);
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | type);
        e.setTextSize(18);
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        e.setBackground(round(Color.WHITE));
        root.addView(e, new LinearLayout.LayoutParams(-1, -2));
        return e;
    }

    private GradientDrawable round(int color) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(10));
        g.setStroke(dp(1), 0xFFE2E6EF);
        return g;
    }

    @Override
    protected void onResume() {
        super.onResume();
        ui.post(refresher);
        // 입퇴실 화면을 켜 둔 기기는 앱을 열면(폰을 껐다 켠 뒤에도) 바로 그 화면으로
        if (kioskOn() && !unlocked) openKiosk();
    }

    @Override protected void onPause() { super.onPause(); ui.removeCallbacks(refresher); }

    private void refresh() {
        boolean on = isOn();
        toggleBtn.setText(on ? "중지" : "시작");
        GradientDrawable g = new GradientDrawable();
        g.setColor(on ? GRAY : BLUE);
        g.setCornerRadius(dp(12));
        toggleBtn.setBackground(g);
        urlEdit.setEnabled(!on);
        tokenEdit.setEnabled(!on);
        kioskCheck.setEnabled(!on);
        smsCheck.setEnabled(!on);
        pinCheck.setVisibility(kioskCheck.isChecked() ? View.VISIBLE : View.GONE);
        kioskBtn.setVisibility(kioskOn() ? View.VISIBLE : View.GONE);
        String s = SmsService.state;
        if (on && !SmsService.running) {
            stateText.setText("● 입퇴실 화면만 사용 중 (문자 보내기 꺼짐)");
            stateText.setTextColor(GREEN);
        } else {
            stateText.setText((on ? "● 문자 보내기: " : "○ ") + s);
            stateText.setTextColor(!on ? GRAY : s.startsWith("PC 연결됨") ? GREEN : s.equals("연결 중…") ? GRAY : RED);
        }
        logText.setText(SmsService.logText());
        if (AppUpdater.available(this)) {
            updateBtn.setVisibility(View.VISIBLE);
            String st = AppUpdater.status;
            updateBtn.setText(updating && !st.isEmpty() ? st : "새 판 " + AppUpdater.latestName + " 업데이트");
            updateBtn.setEnabled(!updating);
        } else {
            updateBtn.setVisibility(View.GONE);
        }
    }

    // ---------- 앱 업데이트 ----------

    private void startUpdate() {
        if (!getPackageManager().canRequestPackageInstalls()) {
            new AlertDialog.Builder(this)
                    .setTitle("설치 허용이 필요해요 (처음 한 번)")
                    .setMessage("다음 화면에서 '이 출처 허용'을 켜고, 뒤로 돌아와 [업데이트]를 다시 눌러 주세요.")
                    .setPositiveButton("설정 열기", (d, w) -> startActivity(new Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName()))))
                    .setNegativeButton("닫기", null)
                    .show();
            return;
        }
        updating = true;
        refresh();
        new Thread(() -> {
            try {
                AppUpdater.downloadAndInstall(this);
            } catch (Exception e) {
                AppUpdater.status = "";
                SmsService.addLog("업데이트 받기 실패: " + e.getMessage());
                ui.post(() -> toast("업데이트 받기 실패: " + e.getMessage()));
            }
            ui.postDelayed(() -> { updating = false; refresh(); }, 8000);
        }).start();
    }

    // ---------- 시작 / 중지 ----------

    private void start() {
        String url = urlEdit.getText().toString().trim();
        String token = tokenEdit.getText().toString().trim().toUpperCase();
        if (!url.startsWith("http")) url = "http://" + url;
        if (url.replace("http://", "").indexOf(':') < 0) url = url.replaceAll("/+$", "") + ":5055";
        urlEdit.setText(url);
        tokenEdit.setText(token);
        if (token.isEmpty()) { toast("연결 코드를 넣어 주세요."); return; }
        if (!kioskCheck.isChecked() && !smsCheck.isChecked()) { askRole(); return; }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("url", url).putString("token", token).apply();

        if (!smsCheck.isChecked()) { testThenStart(url, token); return; }  // 입퇴실 화면만이면 문자 권한 필요 없음

        ArrayList<String> need = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED)
            need.add(Manifest.permission.SEND_SMS);
        if (!askedPerms && Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            need.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!need.isEmpty()) {
            askedPerms = true;  // 알림 권한은 거절해도 되니 한 번만 물어봄
            requestPermissions(need.toArray(new String[0]), 1);
            return;  // 허락 받은 뒤 다시 start()
        }
        testThenStart(url, token);
    }

    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] results) {
        if (checkSelfPermission(Manifest.permission.SEND_SMS) == PackageManager.PERMISSION_GRANTED) {
            start();
        } else {
            new AlertDialog.Builder(this)
                    .setTitle("문자 보내기 권한이 필요해요")
                    .setMessage("설정 > 애플리케이션 > 출결 알림 > 권한 에서 'SMS'를 허용해 주세요.\n\n"
                            + "허용 칸이 회색이면, 앱 정보 화면 오른쪽 위 ⋮ > '제한된 설정 허용'을 먼저 눌러 주세요.\n\n"
                            + "알리고로 보내거나 이 기기를 입퇴실 화면으로만 쓸 거면 '문자 보내기'를 끄고 시작하세요.")
                    .setPositiveButton("설정 열기", (d, w) -> startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            Uri.parse("package:" + getPackageName()))))
                    .setNegativeButton("닫기", null)
                    .show();
        }
    }

    /** 처음 연결할 때: 무엇을 할 기기인지 고르기 */
    private void askRole() {
        String[] items = {"입퇴실 화면만 (입구에 둘 폰·태블릿)", "문자 보내기만 (업무폰)", "둘 다"};
        new AlertDialog.Builder(this)
                .setTitle("이 기기로 무엇을 할까요?")
                .setItems(items, (d, i) -> {
                    kioskCheck.setChecked(i != 1);
                    smsCheck.setChecked(i != 0);
                    start();
                })
                .setNegativeButton("취소", null)
                .show();
    }

    private void testThenStart(String url, String token) {
        toggleBtn.setEnabled(false);
        stateText.setText("PC 연결 확인 중…");
        new Thread(() -> {
            String err = null;
            String academy = "";
            String useUrl = url;
            try {
                JSONObject r = SmsService.post(url + "/api/phone/ping", token,
                        new JSONObject().put("info", Build.MANUFACTURER + " " + Build.MODEL));
                academy = r.optString("academy");
            } catch (SmsService.AuthException e) {
                err = "연결 코드가 맞지 않아요.";
            } catch (Exception e) {
                // 주소가 틀렸거나 바뀌었을 수 있으니 와이파이에서 PC를 찾아본다
                ui.post(() -> stateText.setText("PC를 찾는 중…"));
                String found = Finder.find(this, token);
                if (found != null) {
                    useUrl = found;
                    SmsService.addLog("와이파이에서 PC를 찾음: " + found);
                } else {
                    err = "PC를 찾을 수 없어요.\n\n· 폰과 PC가 같은 와이파이인지\n· PC에서 출결 프로그램이 켜져 있는지\n· 연결 코드가 맞는지 확인해 주세요.\n\n(" + e.getMessage() + ")";
                }
            }
            final String fErr = err, fAcademy = academy, fUrl = useUrl;
            ui.post(() -> {
                toggleBtn.setEnabled(true);
                if (!fUrl.equals(url)) {
                    urlEdit.setText(fUrl);
                    getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("url", fUrl).apply();
                }
                if (fErr != null) {
                    new AlertDialog.Builder(this).setTitle("연결 실패").setMessage(fErr).setPositiveButton("확인", null).show();
                    refresh();
                    return;
                }
                boolean sms = smsCheck.isChecked(), kiosk = kioskCheck.isChecked();
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean("on", sms).putBoolean("kiosk_on", kiosk).apply();
                SmsService.addLog("PC 연결 성공: " + fAcademy);
                unlocked = false;
                boolean dialog = false;
                if (sms) {
                    startForegroundService(new Intent(this, SmsService.class));
                    dialog = askBattery(false);
                }
                refresh();
                // 배터리 창이 떴으면 그 창을 닫고 돌아올 때(onResume) 입퇴실 화면으로
                if (kiosk && !dialog) openKiosk();
            });
        }).start();
    }

    private void stop() {
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean("on", false).putBoolean("kiosk_on", false).apply();
        stopService(new Intent(this, SmsService.class));
        SmsService.running = false;
        refresh();
    }

    /** 배터리 최적화 끄기 창을 띄웠으면 true */
    private boolean askBattery(boolean always) {
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) {
            if (always) toast("이미 배터리 최적화가 꺼져 있어요.");
            return false;
        }
        try {
            startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            startActivity(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
        }
        return true;
    }

    private void toast(String s) {
        android.widget.Toast.makeText(this, s, android.widget.Toast.LENGTH_SHORT).show();
    }
}
