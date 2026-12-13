package kr.academy.attendsms;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.telephony.SmsManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedList;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * PC 출결 프로그램에서 보낼 문자를 몇 초마다 가져와 이 폰 번호로 보내고 결과를 알려 준다.
 * 화면이 꺼져도 돌도록 '포그라운드 서비스'로 돈다 (알림창에 항상 떠 있음).
 */
public class SmsService extends Service {
    static final String CHANNEL = "attend_sms";
    static final String ACTION_SENT = "kr.academy.attendsms.SENT";
    static final int POLL_MS = 3000;

    // 화면(MainActivity)에서 읽어 가는 상태
    static volatile boolean running = false;
    static volatile String state = "꺼져 있음";
    static volatile int sentToday = 0;
    static final LinkedList<String> log = new LinkedList<>();

    private Thread worker;
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;
    private final AtomicInteger reqCode = new AtomicInteger(1);

    static void addLog(String s) {
        String t = new SimpleDateFormat("HH:mm:ss", Locale.KOREA).format(new Date());
        synchronized (log) {
            log.addFirst(t + "  " + s);
            while (log.size() > 50) log.removeLast();
        }
    }

    static String logText() {
        StringBuilder b = new StringBuilder();
        synchronized (log) {
            for (String s : log) b.append(s).append('\n');
        }
        return b.toString();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForegroundNow("연결 중…");
        if (worker == null || !worker.isAlive()) {
            running = true;
            PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "attendsms:worker");
            wakeLock.acquire();
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
            int mode = Build.VERSION.SDK_INT >= 29 ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY
                                                   : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
            wifiLock = wm.createWifiLock(mode, "attendsms:wifi");
            wifiLock.acquire();
            worker = new Thread(this::loop, "attendsms-worker");
            worker.start();
            addLog("시작");
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        if (worker != null) worker.interrupt();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        if (wifiLock != null && wifiLock.isHeld()) wifiLock.release();
        state = "꺼져 있음";
        addLog("중지");
        super.onDestroy();
    }

    // ---------- 알림창 ----------

    private Notification buildNotification(String text) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "출결 문자 발송", NotificationManager.IMPORTANCE_LOW);
            nm.createNotificationChannel(ch);
        }
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.sym_action_chat)
                .setContentTitle("출결 문자 대기 중")
                .setContentText(text)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }

    private void startForegroundNow(String text) {
        Notification n = buildNotification(text);
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(1, n);
        }
    }

    private void setState(String s) {
        if (!s.equals(state)) {
            state = s;
            getSystemService(NotificationManager.class).notify(1, buildNotification(s));
        }
    }

    // ---------- 일하는 곳 ----------

    private void loop() {
        SharedPreferences p = getSharedPreferences(MainActivity.PREFS, MODE_PRIVATE);
        String base = p.getString("url", "").replaceAll("/+$", "");
        String token = p.getString("token", "");
        String info = Build.MANUFACTURER + " " + Build.MODEL;
        int fails = 0;      // 연속 실패 (기다리는 시간 늘리기용)
        int netFails = 0;   // 연속 '연결 안 됨' (PC 주소가 바뀌었는지 찾기용)
        long lastFind = 0;
        while (running) {
            // 몇 번 연속 안 되면 PC 주소가 바뀌었을 수 있으니 와이파이에서 다시 찾아본다 (30초에 한 번까지)
            if (netFails >= 3 && System.currentTimeMillis() - lastFind > 30000) {
                lastFind = System.currentTimeMillis();
                setState("PC를 찾는 중…");
                String found = Finder.find(this, token);
                if (found != null && !found.equals(base)) {
                    addLog("PC 주소가 바뀌어 새로 찾음: " + found);
                    base = found;
                    p.edit().putString("url", found).apply();
                    fails = 0;
                    netFails = 0;
                }
            }
            try {
                JSONObject req = new JSONObject().put("info", info).put("ver", AppUpdater.myCode(this));
                JSONObject res = post(base + "/api/phone/pull", token, req);
                fails = 0;
                netFails = 0;
                checkAppVersion(res);
                JSONArray msgs = res.optJSONArray("messages");
                String note = res.optString("note", "");
                setState(note.isEmpty() ? "PC 연결됨 · 오늘 보낸 문자 " + sentToday + "건" : "PC 연결됨 · " + note);
                if (msgs != null) {
                    for (int i = 0; i < msgs.length() && running; i++) {
                        JSONObject m = msgs.getJSONObject(i);
                        String result = sendSms(m.getString("to"), m.getString("text"));
                        boolean ok = result == null;
                        if (ok) sentToday++;
                        addLog((ok ? "보냄 " : "실패 ") + mask(m.getString("to")) + (ok ? "" : " - " + result));
                        JSONObject r = new JSONObject()
                                .put("id", m.getInt("id"))
                                .put("ok", ok)
                                .put("detail", ok ? "업무폰 발송 완료" : result);
                        postWithRetry(base + "/api/phone/result", token, r);
                    }
                }
            } catch (AuthException e) {
                setState("연결 코드가 틀렸어요");
                if (fails % 20 == 0) addLog("연결 코드가 맞지 않음 (PC에서 코드를 새로 만들었다면 QR을 다시 찍으세요)");
                fails++;
                netFails = 0;  // PC는 찾은 것이니 주소 찾기는 안 함
            } catch (Exception e) {
                fails++;
                netFails++;
                setState("PC에 연결 안 됨 (와이파이·PC 프로그램 확인)");
                if (fails == 1 || fails % 20 == 0) addLog("연결 안 됨: " + e.getMessage());
            }
            try {
                Thread.sleep(fails == 0 ? POLL_MS : Math.min(15000, POLL_MS * (1 + fails)));
            } catch (InterruptedException ie) {
                break;
            }
        }
    }

    private int notifiedCode = 0;

    /** PC가 더 새 앱을 갖고 있으면 알림 한 번 (누르면 앱 화면 → [업데이트]) */
    private void checkAppVersion(JSONObject res) {
        int code = res.optInt("app_version", 0);
        if (code <= 0) return;
        AppUpdater.latestCode = code;
        AppUpdater.latestName = res.optString("app_name", "");
        if (code > AppUpdater.myCode(this) && code != notifiedCode) {
            notifiedCode = code;
            addLog("새 판 " + AppUpdater.latestName + " 있음 - 앱에서 [업데이트]");
            Intent open = new Intent(this, MainActivity.class);
            PendingIntent pi = PendingIntent.getActivity(this, 1, open, PendingIntent.FLAG_IMMUTABLE);
            Notification n = new Notification.Builder(this, CHANNEL)
                    .setSmallIcon(android.R.drawable.stat_sys_download_done)
                    .setContentTitle("출결 알림 앱 새 판 " + AppUpdater.latestName)
                    .setContentText("눌러서 업데이트해 주세요")
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .build();
            getSystemService(NotificationManager.class).notify(2, n);
        }
    }

    private static String mask(String to) {
        return to.length() > 4 ? "****-" + to.substring(to.length() - 4) : to;
    }

    /** 문자를 보내고 결과를 기다린다. 성공이면 null, 실패면 이유. */
    private String sendSms(String to, String text) throws InterruptedException {
        SmsManager sm = Build.VERSION.SDK_INT >= 31 ? getSystemService(SmsManager.class) : SmsManager.getDefault();
        ArrayList<String> parts = sm.divideMessage(text);
        final CountDownLatch latch = new CountDownLatch(parts.size());
        final int[] worst = {android.app.Activity.RESULT_OK};
        String action = ACTION_SENT + "." + reqCode.incrementAndGet();
        BroadcastReceiver rcv = new BroadcastReceiver() {
            @Override
            public void onReceive(Context c, Intent i) {
                int code = getResultCode();
                if (code != android.app.Activity.RESULT_OK) worst[0] = code;
                latch.countDown();
            }
        };
        IntentFilter f = new IntentFilter(action);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(rcv, f, Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(rcv, f);
        try {
            ArrayList<PendingIntent> sent = new ArrayList<>();
            for (int i = 0; i < parts.size(); i++) {
                Intent it = new Intent(action).setPackage(getPackageName());
                sent.add(PendingIntent.getBroadcast(this, reqCode.incrementAndGet(), it, PendingIntent.FLAG_IMMUTABLE));
            }
            try {
                if (parts.size() == 1) sm.sendTextMessage(to, null, text, sent.get(0), null);
                else sm.sendMultipartTextMessage(to, null, parts, sent, null);
            } catch (Exception e) {
                return "보내기 오류: " + e.getMessage();
            }
            if (!latch.await(60, TimeUnit.SECONDS)) return "60초 안에 결과가 안 옴";
            switch (worst[0]) {
                case android.app.Activity.RESULT_OK: return null;
                case SmsManager.RESULT_ERROR_NO_SERVICE: return "통신 안 됨 (신호 없음)";
                case SmsManager.RESULT_ERROR_RADIO_OFF: return "비행기 모드/통신 꺼짐";
                case SmsManager.RESULT_ERROR_NULL_PDU: return "문자 만들기 실패";
                default: return "발송 실패 (코드 " + worst[0] + ")";
            }
        } finally {
            unregisterReceiver(rcv);
        }
    }

    // ---------- PC와 주고받기 ----------

    static class AuthException extends Exception {}

    private void postWithRetry(String url, String token, JSONObject body) {
        for (int i = 0; i < 5; i++) {
            try {
                post(url, token, body);
                return;
            } catch (Exception e) {
                try { Thread.sleep(2000); } catch (InterruptedException ie) { return; }
            }
        }
        addLog("결과를 PC에 못 알림 (PC에서는 다시 보낼 수 있음)");
    }

    static JSONObject post(String url, String token, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(5000);
            c.setReadTimeout(10000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            c.setRequestProperty("X-Token", token);
            try (OutputStream os = c.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = c.getResponseCode();
            if (code == 401) throw new AuthException();
            InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] b = new byte[4096];
            int n;
            while (in != null && (n = in.read(b)) > 0) buf.write(b, 0, n);
            if (code >= 400) throw new Exception("HTTP " + code);
            return new JSONObject(buf.toString("UTF-8"));
        } finally {
            c.disconnect();
        }
    }
}
