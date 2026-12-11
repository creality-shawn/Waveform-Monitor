# -*- coding: utf-8 -*-
"""数据层：UDP 收包、报文解析、按来源 IP 分机位。

协议（机子侧 prtouch_v3_wrapper.py 的 print_msg）：
    <标题>$<HH:MM:SS>$<数据>\n   →   UDP <本机IP>:21021
标题示例：PRES_DATA_CH0_SRC_WAVE / _FTR_WAVE / _CAL_WAVE / _INFO
"""

import ast
import random
import re
import socket
import threading
import time

from knee import knee_index       # V5：按主机 pres_cal_fter(5,1,0) 算拐点

MAX_CH = 4
OFFLINE_SEC = 10.0   # 超过这么久没收到包 → 只标记「离线」，卡片和图像继续保留

RE_WAVE = re.compile(r"^PRES_DATA_CH(\d)_(SRC|FTR|CAL)_WAVE$")
RE_TIME = re.compile(r"^PRES_TIME_CH(\d)_(SRC|FTR)(?:_WAVE)?$")
RE_INFO = re.compile(r"^PRES_(?:DATA|TIME)_CH(\d)_INFO$")
RE_APAX = re.compile(r"^APAX_CH(\d)_CHART$")
RE_BEST = re.compile(r"^PRES_BEST_CH(\d)$")


def parse_numbers(msg):
    if not msg:
        return []
    msg = msg.strip()
    if msg.startswith("[") and msg.endswith("]"):
        try:
            return [float(x) for x in ast.literal_eval(msg)]
        except Exception:
            pass
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", msg)]


def split_packet(text):
    """兼容 3 段（新固件）与 4 段（旧固件）报文。"""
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


class Machine(object):
    def __init__(self, ip):
        self.ip = ip
        self.name = ip
        self.src = [None] * MAX_CH
        self.ftr = [None] * MAX_CH
        self.cal = [None] * MAX_CH
        self.info = [None] * MAX_CH
        self.best = [None] * MAX_CH
        self.flag = None
        self.last_seen = 0.0
        self.first_seen = time.time()
        self.pkt = 0
        self.last_time = ""

    def online(self):
        return (time.time() - self.last_seen) <= OFFLINE_SEC

    def active_channels(self):
        out = []
        for c in range(MAX_CH):
            if (self.src[c] or self.ftr[c] or self.cal[c]):
                out.append(c)
        return out

    def apply(self, title, tstr, msg):
        self.pkt += 1
        self.last_seen = time.time()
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
            return  # 时间轴数据暂不使用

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


class Store(object):
    def __init__(self):
        self.machines = {}
        self.names = {}          # ip -> 用户改过的名字（机位被移除后仍记住）
        self.lock = threading.Lock()
        self.total = 0
        self.listen_ok = False
        self.listen_msg = "未开始"
        self.udp_port = 0

    def get_or_create(self, ip):
        m = self.machines.get(ip)
        if m is None:
            m = Machine(ip)
            m.name = self.names.get(ip, ip)   # 掉线重连后恢复原来的名字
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

    def snapshot(self, online_only=False):
        """online_only=True 时只返回在线机位；默认返回全部（掉线也保留最后数据）。"""
        now = time.time()
        with self.lock:
            items = sorted(self.machines.values(), key=lambda m: m.first_seen)
            if online_only:
                items = [m for m in items if m.online()]
            return {
                "total": self.total,
                "listen_ok": self.listen_ok,
                "listen_msg": self.listen_msg,
                "machines": [
                    {
                        "ip": m.ip,
                        "name": m.name,
                        "online": m.online(),
                        "idle": round(now - (m.last_seen or m.first_seen), 1),
                        "last_time": m.last_time,
                        "pkt": m.pkt,
                        "flag": m.flag,
                        "best": list(m.best),
                        "src": [rnd(v, 2) for v in m.src],
                        "ftr": [rnd(v, 2) for v in m.ftr],
                        "cal": [rnd(v, 1) for v in m.cal],
                        # V5：拐点只从 SRC 算（已减基线+平方，见 knee.py）。
                        # 机子没推 SRC 或点数不足时给 -1，界面不画红线。
                        "knee": [knee_index(v) if v else -1 for v in m.src],
                        "active": m.active_channels(),
                    }
                    for m in items
                ],
            }

    def clear(self):
        with self.lock:
            for m in self.machines.values():
                m.src = [None] * MAX_CH
                m.ftr = [None] * MAX_CH
                m.cal = [None] * MAX_CH
                m.best = [None] * MAX_CH
                m.flag = None
            self.total = 0

    def rename(self, ip, name):
        with self.lock:
            if name:
                self.names[ip] = name
            if ip in self.machines and name:
                self.machines[ip].name = name


class UdpReceiver(threading.Thread):
    def __init__(self, store, port):
        super().__init__(daemon=True)
        self.store = store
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
            self.store.listen_ok = True
            self.store.listen_msg = "已监听 0.0.0.0:%d" % self.port
            self.store.udp_port = self.port
        except OSError as e:
            self.store.listen_ok = False
            self.store.listen_msg = "端口 %d 被占用（%s）" % (self.port, e)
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
                    self.store.feed(addr[0], line)

    def stop(self):
        self._stop.set()
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass


class Simulator(threading.Thread):
    """仅用于本地自测（--sim N），界面上没有入口。"""

    def __init__(self, store, n=2, hz=10):
        super().__init__(daemon=True)
        self.store = store
        self.n = n
        self.hz = hz
        self._stop = threading.Event()
        self.t = 0

    @staticmethod
    def _wave(seed):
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
                nch = MAX_CH if k == 0 else 1
                for ch in range(nch):
                    sd = self.t * 7 + ch * 13 + k * 101
                    src = self._wave(sd)
                    ftr = self._smooth(src)
                    self.store.feed(ip, "PRES_DATA_CH%d_SRC_WAVE$%s$%s" % (ch, ts, src))
                    self.store.feed(ip, "PRES_DATA_CH%d_FTR_WAVE$%s$%s" % (ch, ts, ftr))
                    self.store.feed(ip, "PRES_BEST_CH%d$%s$best_indx=%d"
                                    % (ch, ts, random.randint(8, 60)))
                self.store.feed(ip, "PRES_DATA_FLAG$%s$True" % ts)
            time.sleep(period)

    def stop(self):
        self._stop.set()
