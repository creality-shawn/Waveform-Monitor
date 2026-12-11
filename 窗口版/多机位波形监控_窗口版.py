# -*- coding: utf-8 -*-
"""
多机位波形实时监控器（窗口版）
================================
独立的桌面窗口程序，不经过浏览器。

数据链路：机子 → UDP 21021 → 本程序 → 按来源 IP 分面板显示

用法：
    双击 exe，或 python 多机位波形监控_窗口版.py [--port 21021] [--sim 2]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QIcon
from PyQt5.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMainWindow,
                             QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from wave_core import Store, UdpReceiver, Simulator
from wave_widgets import MachineCard

APP_VERSION = "v1.0.0"                              # 打包文件名与窗口标题都用它（语义化版本 MAJOR.MINOR.PATCH）
APP_TITLE = "多机位波形实时监控器 " + APP_VERSION
REFRESH_MS = 250


class MainWindow(QMainWindow):
    def __init__(self, port):
        super().__init__()
        self.store = Store()
        self.cards = {}
        self.sel = {}

        self.setWindowTitle(APP_TITLE)
        self.resize(1320, 920)
        self.setMinimumSize(900, 600)

        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- 顶栏 ----------
        top = QWidget()
        top.setObjectName("topbar")
        t = QHBoxLayout(top)
        t.setContentsMargins(16, 10, 16, 10)
        t.setSpacing(14)

        title = QLabel(APP_TITLE)
        title.setObjectName("title")

        self.lbl_listen = QLabel("正在启动…")
        self.lbl_listen.setObjectName("tag")

        self.lbl_count = QLabel("机位 0")
        self.lbl_count.setObjectName("tag")

        self.lbl_pkt = QLabel("包 0")
        self.lbl_pkt.setObjectName("tag")

        self.btn_clear = QPushButton("清空")
        self.btn_clear.setObjectName("btn")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.on_clear)

        t.addWidget(title)
        t.addWidget(self.lbl_listen)
        t.addWidget(self.lbl_count)
        t.addWidget(self.lbl_pkt)
        t.addStretch(1)
        t.addWidget(self.btn_clear)

        root.addWidget(top)

        # ---------- 卡片区 ----------
        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)

        self.holder = QWidget()
        self.holder.setObjectName("holder")
        self.vbox = QVBoxLayout(self.holder)
        self.vbox.setContentsMargins(14, 12, 14, 14)
        self.vbox.setSpacing(14)

        self.empty = QLabel(
            "等待机位数据…\n\n"
            "红色虚线 = 本机按 pres_cal_fter(5,1,0) 从 Src 算出的拐点；\n"
            "橙色虚线 = 固件给的 best_indx，两者可对照。\n"
            "断线后最后的波形永久保留，只有「清空」或关窗口才清除。\n\n"
            "1. 先关闭旧版 WaveShow_V3（它独占 UDP 21021）\n"
            "2. 每台机子的 printer.cfg 里设置  prth_dbg_ippt=<本机IP>"
        )
        self.empty.setObjectName("empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.vbox.insertWidget(0, self.empty)

        self.scroll.setWidget(self.holder)
        root.addWidget(self.scroll, 1)

        self.setStyleSheet(STYLE)

        # ---------- 数据 ----------
        self.recv = UdpReceiver(self.store, port)
        self.recv.start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        QTimer.singleShot(60, self.refresh)

    # ---------- 刷新 ----------
    def refresh(self):
        # 不用 online_only：掉线的机位也保留卡片与最后一帧图像
        snap = self.store.snapshot()

        if snap["listen_ok"]:
            self.lbl_listen.setText("已监听 0.0.0.0:%d" % self.recv.port)
            self.lbl_listen.setProperty("state", "ok")
        else:
            self.lbl_listen.setText("端口被占用：请先关闭旧版 WaveShow_V3")
            self.lbl_listen.setProperty("state", "bad")
        self._repolish(self.lbl_listen)

        machines = snap["machines"]
        n_online = sum(1 for m in machines if m["online"])
        self.lbl_count.setText("机位 %d（在线 %d）" % (len(machines), n_online))
        self.lbl_pkt.setText("包 %d" % snap["total"])

        self.empty.setVisible(len(machines) == 0)

        for m in machines:
            ip = m["ip"]
            card = self.cards.get(ip)
            if card is None:
                card = MachineCard(ip)
                card.channelPicked.connect(self.on_pick_channel)
                card.renamed.connect(self.store.rename)
                self.cards[ip] = card
                self.sel[ip] = 0
                self.vbox.addWidget(card)

            act = m.get("active") or []
            ch = self.sel.get(ip, 0)
            if act and ch not in act:
                ch = act[0]
                self.sel[ip] = ch
            card.update_from(m, ch)

        # 机位一旦出现就常驻：不因掉线而移除，图像与数值一直保留

    @staticmethod
    def _repolish(w):
        w.style().unpolish(w)
        w.style().polish(w)

    def on_pick_channel(self, ip, ch):
        self.sel[ip] = ch
        self.refresh()

    def on_clear(self):
        self.store.clear()
        self.refresh()

    def closeEvent(self, ev):
        self.timer.stop()
        try:
            self.recv.stop()
        except Exception:
            pass
        super().closeEvent(ev)


STYLE = """
QWidget#root{background:#000000;}
QWidget#topbar{background:#0d0d0d;border-bottom:1px solid #242424;}
QWidget#holder{background:#000000;}
QScrollArea#scroll{background:#000000;border:none;}
QLabel#title{color:#eeeeee;font-size:15px;font-weight:600;font-family:"Microsoft YaHei";}
QLabel#tag{color:#8a8a8a;border:1px solid #242424;border-radius:10px;
    padding:2px 10px;font-size:11px;font-family:"Microsoft YaHei";}
QLabel#tag[state="ok"]{color:#00e000;border-color:#0a4a0a;}
QLabel#tag[state="bad"]{color:#ff5b5b;border-color:#4a0a0a;}
QPushButton#btn{background:#141414;color:#d0d0d0;border:1px solid #242424;
    border-radius:5px;padding:4px 14px;font-size:11px;font-family:"Microsoft YaHei";}
QPushButton#btn:hover{background:#1e1e1e;border-color:#3a3a3a;}
QLabel#empty{color:#555555;font-size:12px;line-height:2;font-family:"Microsoft YaHei";}
QScrollBar:vertical{background:#0a0a0a;width:10px;margin:0;}
QScrollBar::handle:vertical{background:#2a2a2a;border-radius:5px;min-height:30px;}
QScrollBar::handle:vertical:hover{background:#3a3a3a;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=21021)
    ap.add_argument("--sim", type=int, default=0, help="自测：开 N 台模拟机（界面无入口）")
    args = ap.parse_args()

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 9))

    win = MainWindow(args.port)

    if args.sim:
        sim = Simulator(win.store, n=args.sim)
        sim.start()
        win._sim = sim

    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
