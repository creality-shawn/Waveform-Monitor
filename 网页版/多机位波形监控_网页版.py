# -*- coding: utf-8 -*-
"""
多机位波形监控 · 网页版  后端
==============================
UDP 21021 收数据 → 按来源 IP 分机位 → 本地网页实时显示。

配套文件：wave_ui.html（界面），启动网页版.bat（双击启动）

命令行：
    python 多机位波形监控_网页版.py [--port 21021] [--http 8080] [--sim 2] [--no-browser]

协议：机子侧 prtouch_v3_wrapper.py 的 print_msg() 发出
      <标题>$<HH:MM:SS>$<数据>\n   →   UDP <本机IP>:21021
"""

import argparse
import ast
import json
import os
import random
import re
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
UI_FILE = os.path.join(BASE_DIR, "wave_ui.html")

MAX_CH = 4
OFFLINE_SEC = 3.0

RE_WAVE = re.compile(r"^PRES_DATA_CH(\d)_(SRC|FTR|CAL)_WAVE$")
RE_TIME = re.compile(r"^PRES_TIME_CH(\d)_(SRC|FTR)(?:_WAVE)?$")
RE_INFO = re.compile(r"^PRES_(?:DATA|TIME)_CH(\d)_INFO$")
RE_APAX = re.compile(r"^APAX_CH(\d)_CHART$")
RE_BEST = re.compile(r"^PRES_BEST_CH(\d)$")


# ============================================================
# 解析
# ============================================================

def parse_numbers(msg):
    if not msg:
        return []
    msg = msg.strip()
    if msg.startswith("[") and msg.endswith("]"):
        try:
            return [float(x) for x in ast.literal_eval(msg)]
        except Exception:
            pass
    nums = re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", msg)
    return [float(x) for x in nums]


def split_packet(text):
    text = text.rstrip("\r\n")
    if not text:
        return None
    parts = text.split("$")
    if len(parts) >= 4:
        return parts[1], parts[2], "$".join(parts[3:])
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return None


def rnd(seq, nd=2):
    return [round(float(v), nd) for v in seq] if seq else []


# ============================================================
# 机位数据
# ============================================================

class Machine:
    def __init__(self, ip):
        self.ip = ip
        self.name = ip
        self.src = [None] * MAX_CH
        self.ftr = [None] * MAX_CH
        self.cal = [None] * MAX_CH
        self.tim = [None] * MAX_CH
        self.info = [None] * MAX_CH
        self.best = [None] * MAX_CH
        self.flag = None
        self.last_seen = 0.0
        self.first_seen = time.time()
        self.pkt = 0
        self.last_title = ""
        self.last_time = ""

    def online(self):
        return (time.time() - self.last_seen) <= OFFLINE_SEC

    def apply(self, title, tstr, msg):
        self.pkt += 1
        self.last_seen = time.time()
        self.last_title = title
        self.last_time = tstr

        m = RE_WAVE.match(title)
        if m:
            ch, kind = int(m.group(1)), m.group(2)
            if ch < MAX_CH:
                vals = parse_numbers(msg)
                if kind == "SRC":
                    self.src[ch] = vals
                elif kind == "FTR":
                    self.ftr[ch] = vals
                else:
                    self.cal[ch] = vals
            return
        m = RE_APAX.match(title)
        if m:
            ch = int(m.group(1))
            if ch < MAX_CH:
                self.src[ch] = parse_numbers(msg)
            return
        m = RE_TIME.match(title)
        if m:
            ch = int(m.group(1))
            if ch < MAX_CH:
                self.tim[ch] = parse_numbers(msg)
            return
        m = RE_INFO.match(title)
        if m:
            ch = int(m.group(1))
            if ch < MAX_CH:
                self.info[ch] = msg
            return
        m = RE_BEST.match(title)
        if m:
            ch = int(m.group(1))
            if ch < MAX_CH:
                m2 = re.search(r"best_indx=(\d+)", msg)
                if m2:
                    self.best[ch] = int(m2.group(1))
            return
        if title == "PRES_DATA_FLAG":
            self.flag = msg.strip()

    def to_dict(self):
        return {
            "ip": self.ip,
            "name": self.name,
            "online": self.online(),
            "pkt": self.pkt,
            "last": self.last_time,
            "title": self.last_title,
            "flag": self.flag,
            "best": self.best,
            "src": [rnd(v, 2) for v in self.src],
            "ftr": [rnd(v, 2) for v in self.ftr],
            "cal": [rnd(v, 1) for v in self.cal],
            "tim": [rnd(v, 4) for v in self.tim],
            "info": self.info,
        }


class Store:
    def __init__(self):
        self.machines = {}
        self.lock = threading.Lock()
        self.total = 0
        self.listen_ok = False
        self.listen_msg = "未开始"
        self.udp_port = 0

    def get_or_create(self, ip):
        m = self.machines.get(ip)
        if m is None:
            m = Machine(ip)
            self.machines[ip] = m
        return m

    def feed(self, ip, line):
        parsed = split_packet(line)
        if not parsed:
            return
        title, tstr, msg = parsed
        with self.lock:
            self.get_or_create(ip).apply(title, tstr, msg)
            self.total += 1

    def snapshot(self):
        with self.lock:
            items = sorted(self.machines.values(), key=lambda m: m.first_seen)
            return {
                "total": self.total,
                "listen_ok": self.listen_ok,
                "listen_msg": self.listen_msg,
                "udp_port": self.udp_port,
                "ts": time.time(),
                "machines": [m.to_dict() for m in items],
            }


STORE = Store()


# ============================================================
# UDP 接收
# ============================================================

class UdpReceiver(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port = port
        self._stop = threading.Event()
        self.sock = None

    def run(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port))
            s.settimeout(0.5)
            self.sock = s
            STORE.listen_ok = True
            STORE.listen_msg = "已监听 0.0.0.0:%d" % self.port
            STORE.udp_port = self.port
            print("[UDP] 已监听 0.0.0.0:%d" % self.port)
        except OSError as e:
            STORE.listen_ok = False
            STORE.listen_msg = "端口 %d 被占用（%s）" % (self.port, e)
            print("[UDP] 绑定失败：%s" % e)
            return
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            text = data.decode("utf-8", errors="ignore")
            for line in text.split("\n"):
                if line.strip():
                    STORE.feed(addr[0], line)

    def stop(self):
        self._stop.set()
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass


# ============================================================
# 模拟数据（没有真机时演示）
# ============================================================

class Simulator(threading.Thread):
    def __init__(self, n=2, hz=10):
        super().__init__(daemon=True)
        self.n = n
        self.hz = hz
        self._stop = threading.Event()
        self.t = 0

    @staticmethod
    def _wave(seed):
        """模拟真实的 PRES_DATA_CHx_SRC（去均值+平方），量级在几百~几千。"""
        r = random.Random(seed)
        base = r.uniform(40, 320)
        data = [base + r.uniform(-45, 45) for _ in range(12)]
        peak = r.uniform(1200, 9000)
        for i in range(3):
            data.append(base + (peak - base) * (i + 1) / 3)
        data.append(peak)
        data.append(peak * 0.78)
        while len(data) < 64:
            data.append(base + r.uniform(-60, 60))
        return [round(v) for v in data[:64]]

    @staticmethod
    def _smooth(a):
        """Ftr = Src 的平滑滞后版本（更接近真实滤波效果，也便于区分两条线）。"""
        out = []
        for i, v in enumerate(a):
            w = a[max(0, i - 2):i + 1]
            out.append(round(sum(w) / len(w) * 0.92))
        return out

    def run(self):
        period = 1.0 / self.hz
        while not self._stop.is_set():
            self.t += 1
            ts = time.strftime("%H:%M:%S")
            for k in range(self.n):
                ip = "192.168.1.%d" % (101 + k)
                nch = MAX_CH if k == 0 else 1   # 演示：0 号机 4 通道，其余机只接 1 路（贴近真机）
                for ch in range(nch):
                    sd = self.t * 7 + ch * 13 + k * 101
                    src = self._wave(sd)
                    ftr = self._smooth(src)
                    cal = [round((v - min(src)) / (max(src) - min(src) + 1e-9), 3)
                           for v in src]
                    STORE.feed(ip, "PRES_DATA_CH%d_SRC_WAVE$%s$%s" % (ch, ts, src))
                    STORE.feed(ip, "PRES_DATA_CH%d_FTR_WAVE$%s$%s" % (ch, ts, ftr))
                    STORE.feed(ip, "PRES_DATA_CH%d_CAL_WAVE$%s$%s" % (ch, ts, cal))
                    STORE.feed(ip, "PRES_BEST_CH%d$%s$best_indx=%d best_time=0.000"
                               % (ch, ts, random.randint(8, 60)))
                    STORE.feed(ip, "PRES_DATA_CH%d_INFO$%s$[CFG=0x11 MIN=%d MAX=%d DIF=%d AVG=%d]"
                               % (ch, ts, min(src), max(src),
                                  max(src) - min(src), sum(src) / len(src)))
                STORE.feed(ip, "PRES_DATA_FLAG$%s$True" % ts)
            time.sleep(period)

    def stop(self):
        self._stop.set()


SIM = {"thread": None}


# ============================================================
# HTTP
# ============================================================

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)

        if path in ("/", "/index.html"):
            try:
                with open(UI_FILE, "r", encoding="utf-8") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except OSError as e:
                self._send(500, "无法读取界面文件 wave_ui.html：%s" % e,
                           "text/plain; charset=utf-8")
            return

        if path == "/api/data":
            self._send(200, json.dumps(STORE.snapshot(), separators=(",", ":")),
                       "application/json; charset=utf-8")
            return

        if path == "/api/rename":
            ip = (qs.get("ip") or [""])[0]
            name = (qs.get("name") or [""])[0]
            with STORE.lock:
                if ip in STORE.machines and name:
                    STORE.machines[ip].name = name
            self._send(200, '{"ok":true}', "application/json")
            return

        if path == "/api/sim":
            on = (qs.get("on") or ["1"])[0] == "1"
            n = int((qs.get("n") or ["2"])[0])
            if on and SIM["thread"] is None:
                SIM["thread"] = Simulator(n=n)
                SIM["thread"].start()
            elif not on and SIM["thread"] is not None:
                SIM["thread"].stop()
                SIM["thread"] = None
            self._send(200, '{"ok":true,"on":%s}' % ("true" if on else "false"),
                       "application/json")
            return

        if path == "/api/clear":
            with STORE.lock:
                for m in STORE.machines.values():
                    m.src = [None] * MAX_CH
                    m.ftr = [None] * MAX_CH
                    m.cal = [None] * MAX_CH
                    m.info = [None] * MAX_CH
                    m.best = [None] * MAX_CH
                    m.flag = None
                STORE.total = 0
            self._send(200, '{"ok":true}', "application/json")
            return

        self._send(404, "not found", "text/plain")


def free_tcp_port(start):
    for p in range(start, start + 30):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("0.0.0.0", p))
            s.close()
            return p
        except OSError:
            s.close()
    return start


def local_ips():
    """列出本机所有 IPv4 地址（用于提示 prth_dbg_ippt 该填什么）。"""
    ips = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ips.append(s.getsockname()[0])
            s.close()
        except Exception:
            pass
    return ips


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=21021, help="UDP 接收端口")
    ap.add_argument("--http", type=int, default=8080, help="网页端口")
    ap.add_argument("--sim", type=int, default=0, help="启动时开几台模拟机")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    UdpReceiver(args.port).start()
    if args.sim:
        SIM["thread"] = Simulator(n=args.sim)
        SIM["thread"].start()

    http_port = free_tcp_port(args.http)
    srv = ThreadingHTTPServer(("0.0.0.0", http_port), Handler)
    url = "http://127.0.0.1:%d/" % http_port

    ips = local_ips()
    print("=" * 52)
    print("  多机位波形实时监控器")
    print("=" * 52)
    print("  UDP 接收端口 : %d" % args.port)
    print("  网页地址     : %s" % url)
    if ips:
        print("  本机 IP      : %s" % " / ".join(ips))
        print("  → 机子 printer.cfg 里填: prth_dbg_ippt=%s" % ips[0])
    print("-" * 52)
    print("  提示：先关掉旧的 WaveShow_V3（它独占 21021）")
    print("  关闭本窗口即停止服务。")
    print("=" * 52)
    sys.stdout.flush()

    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
