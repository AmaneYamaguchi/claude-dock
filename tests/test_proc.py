import os
import subprocess
import sys

from claude_dock.proc import alive


def test_alive_self():
    assert alive(os.getpid())


def test_alive_does_not_stop_the_process():
    # Windows の os.kill(pid, 0) は確かめる代わりに止めてしまう．確かめた後も動いていること
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert alive(child.pid)
        assert alive(child.pid)
        assert child.poll() is None
    finally:
        child.kill()
        child.wait()
    assert not alive(child.pid)


def test_alive_missing():
    assert not alive(0)
    assert not alive(-1)
    assert not alive(2**22 + 12345)
