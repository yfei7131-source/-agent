import socket
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tests import test_browser
from tests.test_review import peak_rss


def test_platform_peak():
    assert peak_rss() > 0


def test_launch_failure_releases_port(tmp_path_factory):
    owned = []
    popen = subprocess.Popen

    def spawn(*a, **kw):
        proc = popen(*a, **kw)
        owned.append(proc)
        return proc

    class Boot:
        def __enter__(self):
            def fail(**kw):
                raise RuntimeError("browser boot failed")

            return SimpleNamespace(chromium=SimpleNamespace(launch=fail))

        def __exit__(self, *_):
            pass

    try:
        with (
            patch.object(test_browser, "sync_playwright", Boot),
            patch.object(test_browser.subprocess, "Popen", spawn),
            pytest.raises(RuntimeError, match="browser boot failed"),
        ):
            next(test_browser.service.__wrapped__(tmp_path_factory))
        assert owned and all(p.poll() is not None for p in owned)
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", test_browser.PORT)) != 0
    finally:
        for p in owned:
            if p.poll() is None:
                p.communicate(b"quit\n", timeout=15)
