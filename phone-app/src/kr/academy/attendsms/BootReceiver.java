package kr.academy.attendsms;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** 폰을 다시 켰을 때, 또는 앱을 새 버전으로 깔았을 때 — 켜 두었던 상태였으면 자동으로 다시 시작. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        String a = i.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(a) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) return;
        if (c.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE).getBoolean("on", false)) {
            c.startForegroundService(new Intent(c, SmsService.class));
        }
    }
}
