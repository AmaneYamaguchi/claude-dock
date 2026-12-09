"""プロセスが動いているかを確かめる（OS を問わない）．

POSIX では os.kill(pid, 0) で確かめられるが，Windows の os.kill はシグナル 0 でもそのプロセスを止めてしまう
（TerminateProcess を呼ぶ）．Windows ではプロセスを開いて終了コードを見る．
"""

from __future__ import annotations

import os
import sys


def alive(pid: int) -> bool:
    """pid のプロセスが動いているか．"""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # 別の利用者のプロセスとして動いている
    except (OSError, ValueError, OverflowError):
        return False
    return True


def _alive_windows(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    ERROR_ACCESS_DENIED = 5

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # 開けないが在る（権限の高いプロセスなど）なら動いている．無いなら ERROR_INVALID_PARAMETER
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)
