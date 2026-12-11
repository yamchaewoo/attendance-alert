package kr.academy.attendsms;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.os.Build;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * 앱 자동 업데이트: PC 출결 프로그램이 들고 있는 새 APK를 받아 설치 창을 띄운다.
 * (PC가 깃허브에서 새 판을 받아 오면, 폰은 3초마다 묻다가 '새 판 있음'을 알게 됨)
 * 안드로이드는 스토어 밖 앱을 몰래 설치하지 못해서, 마지막에 [업데이트] 확인은 사람이 누른다.
 */
class AppUpdater {
    static volatile int latestCode = 0;     // PC가 알려 준 최신 판 번호
    static volatile String latestName = "";
    static volatile String status = "";     // 화면에 보여 줄 진행 상황

    static int myCode(Context c) {
        try {
            PackageInfo pi = c.getPackageManager().getPackageInfo(c.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28 ? (int) pi.getLongVersionCode() : pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    static String myName(Context c) {
        try {
            return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    static boolean available(Context c) {
        return latestCode > myCode(c);
    }

    /** PC에서 APK를 받아 설치 세션에 넣고 설치 확인 창을 띄운다. 오래 걸리니 백그라운드에서 부를 것. */
    static void downloadAndInstall(Context ctx) throws Exception {
        SharedPreferences p = ctx.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE);
        String base = p.getString("url", "").replaceAll("/+$", "");
        String token = p.getString("token", "");
        status = "새 판 받는 중…";
        HttpURLConnection c = (HttpURLConnection) new URL(base + "/api/phone/app.apk").openConnection();
        c.setConnectTimeout(5000);
        c.setReadTimeout(30000);
        c.setRequestProperty("X-Token", token);
        int code = c.getResponseCode();
        if (code != 200) throw new Exception("PC에서 받기 실패 (HTTP " + code + ")");
        long len = c.getContentLengthLong();

        PackageInstaller pi = ctx.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(ctx.getPackageName());
        int sid = pi.createSession(params);
        PackageInstaller.Session s = pi.openSession(sid);
        try (InputStream in = c.getInputStream(); OutputStream out = s.openWrite("app.apk", 0, len)) {
            byte[] b = new byte[64 * 1024];
            int n;
            while ((n = in.read(b)) > 0) out.write(b, 0, n);
            s.fsync(out);
        } catch (Exception e) {
            s.abandon();
            throw e;
        } finally {
            c.disconnect();
        }
        Intent done = new Intent(ctx, InstallReceiver.class);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
        PendingIntent pend = PendingIntent.getBroadcast(ctx, sid, done, flags);
        status = "설치 확인 창을 띄우는 중…";
        s.commit(pend.getIntentSender());
        s.close();
    }

    /** 설치 진행 결과를 받는 곳: 사람 확인이 필요하면 설치 창을 띄운다. */
    public static class InstallReceiver extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (st == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
                if (confirm != null) {
                    confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    c.startActivity(confirm);
                }
                status = "설치 창에서 [업데이트]를 눌러 주세요";
            } else if (st == PackageInstaller.STATUS_SUCCESS) {
                status = "업데이트 완료";
            } else {
                String msg = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
                status = "업데이트 실패" + (msg != null ? ": " + msg : "");
                SmsService.addLog(status);
            }
        }
    }
}
