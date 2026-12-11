# -*- coding: utf-8 -*-
"""拐点计算：与上位机 get_bst_time() / 波形分析工具 knee_pipeline() 同一套算法。

输入用 ``PRES_DATA_CH{n}_SRC_WAVE``：固件侧已经做过「减基线 + 平方」，
所以这里不再重复这两步；只跑主机侧 pres_cal_fter(默认 5, 1, 0) 的后半段::

    T(5 点钳位去毛刺) → H(排序中间 1/3 均值去基线) → L(一阶 IIR，默认关)
    → 归一化 0~1 → 旋转 -atan(首尾差) * 1.2 → 取第一个最小值 = 拐点索引

之所以不用 FTR_WAVE：那条已经过 MCU 的 T/H/L(5,1,0.8)，再跑一遍会双重滤波；
也不用 CAL_WAVE：它是上位机对 SRC 做 T/H/L 的结果，本机从 SRC 直接算即可，
不必依赖机子是否推送 CAL 报文。

纯 Python 实现（无 numpy），逐点对齐 grid_viewer.knee_pipeline 的
square=False / debase=False 分支，参数默认值照抄固件 + 主机现值。
"""

import math

T_WIN = 5        # T 滤波窗口 = cal_fter[0]（固件 ned_tftr 也是 5）
H_ON = True      # H 滤波 = cal_fter[1] 默认 1（开）
L_COEF = 0.0     # L 滤波 = cal_fter[2] 默认 0（关）；固件 pres_tri_fter[2]=0.8 只管停车
ROT_K = 1.2      # 旋转过转系数（主机固定 1.2）


def knee_pipeline(src, t_win=T_WIN, h_on=H_ON, l_coef=L_COEF, rot_k=ROT_K):
    """对已「减基线 + 平方」的 SRC 序列算拐点。

    返回 dict：
        ftr       T/H/L 之后（相当于 CAL_WAVE 的滤波结果）
        norm      归一化 0~1
        rot       旋转去趋势之后（取最小值的对象）
        bst_indx  拐点索引；数据点不足 4 个时为 -1
        angle     实际旋转角（弧度）
        n         点数
    """
    # 非有限值兜底：报文里万一混进 nan/inf，别让整条链算出垃圾索引
    x = [float(v) if math.isfinite(float(v)) else 0.0 for v in (src or [])]
    n = len(x)
    out = {"ftr": x, "norm": x, "rot": x, "bst_indx": -1,
           "angle": 0.0, "n": n}
    if n < 4:
        return out

    y = list(x)

    # 1) T 滤波：窗口内挑与上一点最接近的样本（钳位去毛刺，不是均值）。
    #    窗口含当前点并往前看，是非因果的，会把边沿整体往前拖一点。
    #    注意 y 是原地更新的：y[j-1] 用的是本次已经滤过的值（照抄原码）。
    win = int(t_win or 0)
    if win > 0 and n >= 5:
        y[0] = sorted(y[:5])[2]                 # 首点取前 5 个的中位数
        for j in range(1, n - 2):               # 末两位不滤（照抄固件）
            seg = y[j:min(j + win, n)]
            if not seg:
                break
            prev = y[j - 1]
            k = min(range(len(seg)), key=lambda i: abs(seg[i] - prev))
            y[j] = seg[k]

    # 2) H 滤波：排序后取中间 1/3 的均值当基线减掉（抗尖峰的中位数近似）
    if h_on:
        s = sorted(y)
        lo, hi = int(n / 3), int(n * 2 / 3)
        if hi > lo:
            mv = sum(s[lo:hi]) / (hi - lo)
            y = [v - mv for v in y]

    # 3) L 滤波：一阶 IIR  a*x + (1-a)*y_prev；a=0 时整条跳过
    a = float(l_coef or 0.0)
    if 0.0 < a < 1.0:
        for j in range(1, n):
            y[j] = y[j] * a + y[j - 1] * (1.0 - a)
    out["ftr"] = list(y)

    # 4) 归一化 0~1
    lo, hi = min(y), max(y)
    z = [(v - lo) / (hi - lo) if hi > lo else 0.0 for v in y]
    out["norm"] = list(z)

    # 5) 旋转去趋势：把首尾连线转平，1.2 是过转系数（让谷更突出）
    ang = math.atan(z[-1] - z[0]) * float(rot_k or 0.0)
    sn, cs = math.sin(-ang), math.cos(-ang)
    rot = [(j / n) * sn + v * cs for j, v in enumerate(z)]
    out["rot"] = rot
    out["angle"] = ang

    # 6) 取谷：第一个最小值（np.argmin / list.index(min()) 的语义）
    out["bst_indx"] = min(range(n), key=lambda i: rot[i])
    return out


def knee_index(src, **kw):
    """只要索引的快捷入口；算不出时返回 -1。"""
    return knee_pipeline(src, **kw)["bst_indx"]
