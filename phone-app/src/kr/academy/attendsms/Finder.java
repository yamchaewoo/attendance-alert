package kr.academy.attendsms;

import android.content.Context;
import android.net.DhcpInfo;
import android.net.wifi.WifiManager;

import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashSet;

/**
 * 같은 와이파이에서 출결 프로그램(PC)을 찾는다.
 * UDP 5057번으로 'ATTENDSMS_FIND'를 방송 → PC가 'ATTENDSMS_HERE <포트>'로 대답
 * → 대답한 곳에 연결 코드로 접속해 보고, 되는 주소를 돌려준다. 못 찾으면 null.
 */
class Finder {
    static final int PORT = 5057;

    static String find(Context ctx, String token) {
        LinkedHashSet<String> candidates = new LinkedHashSet<>();
        try (DatagramSocket s = new DatagramSocket()) {
            s.setBroadcast(true);
            s.setSoTimeout(700);
            byte[] ask = "ATTENDSMS_FIND".getBytes(StandardCharsets.US_ASCII);
            ArrayList<InetAddress> targets = broadcastAddresses(ctx);
            long end = System.currentTimeMillis() + 3000;
            int round = 0;
            while (System.currentTimeMillis() < end) {
                if (round++ < 3) {
                    for (InetAddress a : targets) {
                        try { s.send(new DatagramPacket(ask, ask.length, a, PORT)); } catch (Exception ignored) {}
                    }
                }
                byte[] buf = new byte[256];
                DatagramPacket p = new DatagramPacket(buf, buf.length);
                try {
                    s.receive(p);
                } catch (SocketTimeoutException t) {
                    continue;
                }
                String msg = new String(p.getData(), 0, p.getLength(), StandardCharsets.US_ASCII).trim();
                if (msg.startsWith("ATTENDSMS_HERE ")) {
                    candidates.add("http://" + p.getAddress().getHostAddress() + ":" + msg.substring(15).trim());
                }
            }
        } catch (Exception e) {
            SmsService.addLog("PC 찾기 오류: " + e.getMessage());
        }
        // 연결 코드가 맞는 PC만 (다른 출결 프로그램이 있어도 헷갈리지 않게)
        for (String url : candidates) {
            try {
                SmsService.post(url + "/api/phone/ping", token, new JSONObject());
                return url;
            } catch (Exception ignored) {}
        }
        return null;
    }

    private static ArrayList<InetAddress> broadcastAddresses(Context ctx) {
        ArrayList<InetAddress> list = new ArrayList<>();
        try { list.add(InetAddress.getByName("255.255.255.255")); } catch (Exception ignored) {}
        try {
            WifiManager wm = (WifiManager) ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            @SuppressWarnings("deprecation") DhcpInfo d = wm.getDhcpInfo();
            if (d != null && d.ipAddress != 0 && d.netmask != 0) {
                int b = (d.ipAddress & d.netmask) | ~d.netmask;  // 이 와이파이의 방송 주소
                byte[] q = {(byte) b, (byte) (b >> 8), (byte) (b >> 16), (byte) (b >> 24)};
                list.add(InetAddress.getByAddress(q));
            }
        } catch (Exception ignored) {}
        return list;
    }
}
