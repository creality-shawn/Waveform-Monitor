# -*- coding: utf-8 -*-
"""在项目文件夹创建指向多机位波形实时监控器 exe、使用新图标的快捷方式。"""
import pythoncom
from win32com.shell import shell, shellcon

import os
base = os.path.dirname(os.path.abspath(__file__))
lnk_path = os.path.join(base, "多机位波形实时监控器_v1.0.0.lnk")
exe_path = os.path.join(base, "多机位波形实时监控器_v1.0.0.exe")
ico_path = os.path.join(base, "多机位波形实时监控器.ico")

pythoncom.CoInitialize()
try:
    shortcut = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None,
        pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    shortcut.SetPath(exe_path)
    shortcut.SetWorkingDirectory(base)
    shortcut.SetDescription("多机位波形实时监控器 v1.0.0")
    shortcut.SetIconLocation(ico_path, 0)
    persist = shortcut.QueryInterface(pythoncom.IID_IPersistFile)
    persist.Save(lnk_path, 0)

    # 回读校验
    check = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None,
        pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    check.QueryInterface(pythoncom.IID_IPersistFile).Load(lnk_path, 0)
    print("快捷方式:", lnk_path)
    print("目标:", check.GetPath(shell.SLGP_UNCPRIORITY)[0])
    print("图标:", check.GetIconLocation()[0], check.GetIconLocation()[1])
finally:
    pythoncom.CoUninitialize()
