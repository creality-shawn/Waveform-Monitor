# -*- coding: utf-8 -*-
"""界面组件：波形画布、数值条、机位卡片。"""

import math

from PyQt5.QtCore import Qt, QRectF, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QSizePolicy, QVBoxLayout, QWidget)

C_BG = QColor("#000000")
C_GRID = QColor("#2e2e2e")
C_AXIS = QColor("#00e000")
C_ORANGE = QColor("#f0c000")
C_CYAN = QColor("#00f0f0")
C_KNEE = QColor("#ff4040")       # V5：本机算出的拐点（红色虚线）
C_TXT = QColor("#c8c8c8")
C_DIM = QColor("#6a6a6a")

FONT_NUM = "Consolas"
FONT_UI = "Microsoft YaHei"


def fmt(v):
    if v is None:
        return ""
    a = abs(v)
    if a >= 1000:
        return str(int(round(v)))
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    if a >= 10:
        return "%.1f" % v
    return "%.2f" % v


def nice_ticks(lo, hi, n):
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo == hi:
        lo -= 1.0
        hi += 1.0
    span = hi - lo
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    norm = raw / mag
    step = (1 if norm < 1.5 else 2 if norm < 3 else 5 if norm < 7 else 10) * mag
    a = math.floor(lo / step) * step
    b = math.ceil(hi / step) * step
    out = []
    v = a
    while v <= b + step * 1e-6:
        out.append(v)
        v += step
    return out


class WaveCanvas(QWidget):
    """黑底 + 绿轴 + 左橙(Src)/右青(Ftr) 双 Y 轴 + × 数据点标记。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.m = None
        self.ch = 0
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_data(self, m, ch):
        self.m = m
        self.ch = ch
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        W = self.width()
        H = self.height()
        p.fillRect(0, 0, W, H, C_BG)

        m = self.m
        ch = self.ch
        src = (m["src"][ch] if m and m["src"][ch] else []) if m else []
        ftr = (m["ftr"][ch] if m and m["ftr"][ch] else []) if m else []
        n = max(len(src), len(ftr))

        PL, PR, PT, PB = 52, 52, 20, 24
        x0, y0 = PL, PT
        x1, y1 = W - PR, H - PB

        if n < 2:
            p.setPen(QColor("#3a3a3a"))
            p.setFont(QFont(FONT_UI, 9))
            if len(src) + len(ftr):
                msg = "CH%d 数据点不足" % ch
            elif (m or {}).get("pkt"):
                msg = "CH%d 暂无数据" % ch
            else:
                msg = "CH%d 未接入传感器" % ch
            p.drawText(QRectF(0, 0, W, H), Qt.AlignCenter, msg)
            p.end()
            return

        s_lo, s_hi = (min(src), max(src)) if src else (0.0, 1.0)
        f_lo, f_hi = (min(ftr), max(ftr)) if ftr else (0.0, 1.0)

        def pad(lo, hi):
            d = (hi - lo) or 1.0
            return lo - d * 0.08, hi + d * 0.08

        SL_lo, SL_hi = pad(s_lo, s_hi)
        FR_lo, FR_hi = pad(f_lo, f_hi)

        def X(i):
            return x0 + (x1 - x0) * i / float(n - 1)

        def YL(v):
            return y1 - (y1 - y0) * (v - SL_lo) / ((SL_hi - SL_lo) or 1.0)

        def YR(v):
            return y1 - (y1 - y0) * (v - FR_lo) / ((FR_hi - FR_lo) or 1.0)

        tick_l = nice_ticks(SL_lo, SL_hi, 5)
        tick_r = nice_ticks(FR_lo, FR_hi, 5)
        step = max(4, int(round(n / 8.0)))

        # 网格
        pen = QPen(C_GRID, 1, Qt.DashLine)
        pen.setDashPattern([2, 4])
        p.setPen(pen)
        for v in tick_l:
            y = YL(v)
            if y0 - 1 <= y <= y1 + 1:
                p.drawLine(int(x0), int(y), int(x1), int(y))
        for i in range(0, n, step):
            x = X(i)
            p.drawLine(int(x), int(y0), int(x), int(y1))

        # 坐标轴（绿）
        p.setPen(QPen(C_AXIS, 1))
        p.drawLine(int(x0), int(y0), int(x0), int(y1))
        p.drawLine(int(x1), int(y0), int(x1), int(y1))
        p.drawLine(int(x0), int(y1), int(x1), int(y1))

        # 触发游标（橙虚线）
        best = m.get("best") or []
        bi = best[ch] if ch < len(best) else None
        if bi is not None and 0 <= bi < n:
            pen = QPen(C_ORANGE, 1, Qt.DashLine)
            pen.setDashPattern([5, 4])
            p.setPen(pen)
            bx = int(X(bi))
            p.drawLine(bx, int(y0), bx, int(y1))

        # 折线 + × 标记
        def draw_line(arr, yfn, color):
            if not arr:
                return
            p.setPen(QPen(color, 1.4))
            pts = []
            for i, v in enumerate(arr):
                pts.append((X(i), yfn(v)))
            for i in range(len(pts) - 1):
                p.drawLine(int(pts[i][0]), int(pts[i][1]),
                           int(pts[i + 1][0]), int(pts[i + 1][1]))
            if len(arr) <= 80:
                p.setPen(QPen(color, 1))
                s = 2.2
                for (px, py) in pts:
                    p.drawLine(int(px - s), int(py - s), int(px + s), int(py + s))
                    p.drawLine(int(px - s), int(py + s), int(px + s), int(py - s))

        draw_line(ftr, YR, C_CYAN)
        draw_line(src, YL, C_ORANGE)

        # V5：红色虚线 = 本机按 pres_cal_fter(5,1,0) 从 SRC 算出的拐点。
        # 与橙色虚线（固件 PRES_BEST_CHn 的 best_indx）并列，方便对照两套算法。
        kn = (m.get("knee") or []) if m else []
        ki = kn[ch] if ch < len(kn) else -1
        if 0 <= ki < n:
            kx = int(X(ki))
            pen = QPen(C_KNEE, 1.6, Qt.DashLine)
            pen.setDashPattern([6, 4])
            p.setPen(pen)
            p.drawLine(kx, int(y0), kx, int(y1))
            p.setPen(C_KNEE)
            p.setFont(QFont(FONT_NUM, 8))
            kfm = QFontMetrics(QFont(FONT_NUM, 8))
            ktxt = "Knee #%d" % ki
            ktw = kfm.width(ktxt)
            ktx = kx + 5 if kx + 5 + ktw < x1 - 2 else kx - 5 - ktw
            p.drawText(QRectF(ktx, y0 + 14, ktw + 4, 12),
                       Qt.AlignLeft | Qt.AlignVCenter, ktxt)

        # 峰值标注
        fm = QFontMetrics(QFont(FONT_NUM, 8))
        p.setFont(QFont(FONT_NUM, 8))

        def annot(arr, yfn, color, dy):
            if not arr:
                return
            mi = max(range(len(arr)), key=lambda i: arr[i])
            px, py = X(mi), yfn(arr[mi])
            p.setPen(QPen(color, 1))
            p.drawEllipse(QRectF(px - 4, py - 4, 8, 8))
            p.drawLine(int(px - 6), int(py), int(px + 6), int(py))
            p.drawLine(int(px), int(py - 6), int(px), int(py + 6))
            txt = "(%d, %d)" % (mi, int(round(arr[mi])))
            tw = fm.width(txt)
            ty = min(max(py + dy, y0 + 12), y1 - 2)
            tx = max(px - 8 - tw, x0 + 2)
            p.setPen(color)
            p.drawText(QRectF(tx, ty - 10, tw + 4, 12), Qt.AlignLeft | Qt.AlignVCenter, txt)

        annot(ftr, YR, C_CYAN, 16)
        annot(src, YL, C_ORANGE, -8)

        # 刻度文字
        p.setFont(QFont(FONT_NUM, 8))
        fm = QFontMetrics(QFont(FONT_NUM, 8))
        for v in tick_l:
            y = YL(v)
            if y0 - 1 <= y <= y1 + 1:
                s = str(int(round(v)))
                p.setPen(C_ORANGE)
                p.drawText(QRectF(x0 - 46, y - 7, 40, 14),
                           Qt.AlignRight | Qt.AlignVCenter, s)
        for v in tick_r:
            y = YR(v)
            if y0 - 1 <= y <= y1 + 1:
                s = str(int(round(v)))
                p.setPen(C_CYAN)
                p.drawText(QRectF(x1 + 6, y - 7, 42, 14),
                           Qt.AlignLeft | Qt.AlignVCenter, s)
        p.setPen(C_TXT)
        for i in range(0, n, step):
            s = str(i)
            w = fm.width(s)
            p.drawText(QRectF(X(i) - w / 2.0, y1 + 4, w + 4, 12),
                       Qt.AlignCenter, s)

        # 图例
        p.setFont(QFont(FONT_UI, 8))
        p.setPen(C_ORANGE)
        p.drawText(QRectF(x0 + 6, y0 + 2, 30, 12), Qt.AlignLeft | Qt.AlignVCenter, "Src")
        p.setPen(C_CYAN)
        p.drawText(QRectF(x0 + 38, y0 + 2, 30, 12), Qt.AlignLeft | Qt.AlignVCenter, "Ftr")
        if 0 <= ki < n:
            p.setPen(C_KNEE)
            p.drawText(QRectF(x0 + 70, y0 + 2, 60, 12),
                       Qt.AlignLeft | Qt.AlignVCenter, "Knee(红)")

        p.end()


class NumStrip(QWidget):
    """一行数值，无滚动条；滚轮 / ← → 横向滚动。"""

    CELL = 52

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.offset = 0.0
        self.setFixedHeight(24)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.SizeHorCursor)

    def set_values(self, vals):
        self.values = vals or []
        self._clamp()
        self.update()

    def _max_offset(self):
        return max(0.0, len(self.values) * self.CELL - self.width())

    def _clamp(self):
        self.offset = max(0.0, min(self.offset, self._max_offset()))

    def resizeEvent(self, ev):
        self._clamp()
        super().resizeEvent(ev)

    def wheelEvent(self, ev):
        d = ev.angleDelta().y() or ev.angleDelta().x()
        self.offset -= d * 0.5
        self._clamp()
        self.update()
        ev.accept()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Left:
            self.offset -= self.CELL
        elif ev.key() == Qt.Key_Right:
            self.offset += self.CELL
        else:
            super().keyPressEvent(ev)
            return
        self._clamp()
        self.update()
        ev.accept()

    def mousePressEvent(self, ev):
        self.setFocus(Qt.MouseFocusReason)
        super().mousePressEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        W, H = self.width(), self.height()
        p.fillRect(0, 0, W, H, C_BG)

        p.setFont(QFont(FONT_NUM, 8))
        p.setPen(QColor("#00f000"))
        start = int(self.offset // self.CELL)
        for idx in range(start, len(self.values)):
            x = idx * self.CELL - self.offset
            if x > W:
                break
            if x + self.CELL < 0:
                continue
            p.drawText(QRectF(x, 0, self.CELL - 4, H),
                       Qt.AlignRight | Qt.AlignVCenter, fmt(self.values[idx]))
        p.end()


class MachineCard(QFrame):
    channelPicked = pyqtSignal(str, int)
    renamed = pyqtSignal(str, str)

    def __init__(self, ip, parent=None):
        super().__init__(parent)
        self.ip = ip
        self._sel = 0
        self._online = None
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(340)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 头部 ----
        head = QWidget()
        head.setObjectName("chead")
        h = QHBoxLayout(head)
        h.setContentsMargins(12, 6, 12, 6)
        h.setSpacing(10)

        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.dot.setStyleSheet("background:#444;border-radius:4px;")

        self.name = QLineEdit()
        self.name.setObjectName("mname")
        self.name.setFixedWidth(120)
        self.name.editingFinished.connect(
            lambda: self.renamed.emit(self.ip, self.name.text().strip() or self.ip))

        self.lbl_ip = QLabel(ip)
        self.lbl_ip.setObjectName("mip")

        self.lbl_pkt = QLabel("包 0")
        self.lbl_pkt.setObjectName("mmeta")

        self.lbl_state = QLabel("")
        self.lbl_state.setObjectName("mstate")

        self.lbl_flag = QLabel("")
        self.lbl_flag.setObjectName("mflag")

        h.addWidget(self.dot)
        h.addWidget(self.name)
        h.addWidget(self.lbl_ip)
        h.addWidget(self.lbl_pkt)
        h.addWidget(self.lbl_state)
        h.addWidget(self.lbl_flag)
        h.addStretch(1)

        self.btns = []
        for c in range(4):
            b = QPushButton("CH%d" % c)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, cc=c: self.channelPicked.emit(self.ip, cc))
            self.btns.append(b)
            h.addWidget(b)

        root.addWidget(head)

        # ---- 画布 ----
        self.canvas = WaveCanvas()
        root.addWidget(self.canvas, 1)

        # ---- 数值条 ----
        strip = QWidget()
        strip.setObjectName("strip")
        s = QHBoxLayout(strip)
        s.setContentsMargins(12, 2, 12, 8)
        s.setSpacing(8)

        lab = QLabel("Src")
        lab.setObjectName("striplab")
        lab.setFixedWidth(28)

        self.nums = NumStrip()

        s.addWidget(lab)
        s.addWidget(self.nums, 1)
        root.addWidget(strip)

        self.setStyleSheet("""
            QFrame#card{border:1px solid #242424;border-radius:8px;background:#050505;}
            QWidget#chead{background:#0a0a0a;border-top-left-radius:8px;border-top-right-radius:8px;}
            QLabel#mip{color:#8a8a8a;font-family:Consolas;font-size:11px;}
            QLabel#mmeta{color:#8a8a8a;font-size:11px;}
            QLabel#mflag{font-size:11px;font-weight:600;}
            QLineEdit#mname{background:#111;border:1px solid #242424;border-radius:4px;
                color:#eee;font-size:11px;padding:2px 6px;}
            QLineEdit#mname:focus{border-color:#2f6b2f;}
            QWidget#strip{background:transparent;}
            QLabel#striplab{color:#00f0f0;font-size:11px;font-weight:600;}
        """)

    def set_channel(self, ch):
        self._sel = ch

    def update_from(self, vm, sel):
        self._sel = sel

        if self._online != vm["online"]:
            self._online = vm["online"]
            self.dot.setStyleSheet(
                "background:#22d322;border-radius:4px;" if vm["online"]
                else "background:#444;border-radius:4px;")

        if not self.name.hasFocus() and self.name.text() != vm["name"]:
            self.name.setText(vm["name"])

        # 名字就是 IP 时不必重复显示 IP
        self.lbl_ip.setVisible(vm["name"] != vm["ip"])

        lt = vm.get("last_time") or ""
        self.lbl_pkt.setText(("包 %d · %s" % (vm["pkt"], lt)) if lt else ("包 %d" % vm["pkt"]))

        # 在线 / 离线状态：离线时只提示，数据不清空
        if vm.get("online"):
            self.lbl_state.setText("在线")
            self.lbl_state.setStyleSheet("color:#22d322;font-size:11px;")
        else:
            idle = float(vm.get("idle") or 0)
            if idle < 60:
                s = "%d 秒" % int(idle)
            elif idle < 3600:
                s = "%d 分钟" % int(idle // 60)
            else:
                s = "%d 小时" % int(idle // 3600)
            self.lbl_state.setText("离线 %s · 数据已保留" % s)
            self.lbl_state.setStyleSheet("color:#f0c000;font-size:11px;")

        flag = vm.get("flag")
        if flag:
            self.lbl_flag.setText("FLAG=%s" % flag)
            ok = str(flag).lower() == "true"
            self.lbl_flag.setStyleSheet(
                "font-size:11px;font-weight:600;color:%s;" % ("#22d322" if ok else "#ff5b5b"))
        else:
            self.lbl_flag.setText("")

        active = set(vm.get("active") or [])
        any_active = bool(active)
        for c, b in enumerate(self.btns):
            on = (c == sel)
            off = any_active and (c not in active)
            b.setEnabled(not off)
            b.setCheckable(False)
            if off:
                b.setStyleSheet(
                    "QPushButton{color:#4a4a4a;border:1px dashed #262626;border-radius:4px;"
                    "padding:2px 10px;font-size:11px;background:transparent;}")
                b.setToolTip("CH%d 未接入传感器" % c)
            elif on:
                b.setStyleSheet(
                    "QPushButton{color:#f0c000;border:1px solid #f0c000;border-radius:4px;"
                    "padding:2px 10px;font-size:11px;background:#3a2f00;}")
                b.setToolTip("")
            else:
                b.setStyleSheet(
                    "QPushButton{color:#9a9a9a;border:1px solid #242424;border-radius:4px;"
                    "padding:2px 10px;font-size:11px;background:#141414;}"
                    "QPushButton:hover{background:#1e1e1e;border-color:#3a3a3a;}")
                b.setToolTip("")

        # V4：去掉缓存优化，每次刷新都重新设置画布数据
        # 确保断线后最后的波形图像永久保留，窗口遮挡/恢复也不会消失
        self.canvas.set_data(vm, sel)
        self.nums.set_values(vm["src"][sel] if sel < len(vm["src"]) else [])
