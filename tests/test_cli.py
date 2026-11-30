import sys

from careertracker import cli


def test_open_flag_opens_browser_after_start(monkeypatch):
    calls = {}

    class FakeTimer:
        def __init__(self, delay, function, args):
            calls["timer"] = (delay, function, args)

        def start(self):
            calls["started"] = True

    monkeypatch.setattr(cli.threading, "Timer", FakeTimer)
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: calls.setdefault("run", k))
    monkeypatch.setattr(sys, "argv", ["careertracker", "--open", "--port", "8123"])
    cli.main()
    assert calls["timer"][1] is cli.webbrowser.open
    assert calls["timer"][2] == ("http://127.0.0.1:8123",)
    assert calls["started"] and calls["run"]["port"] == 8123


def test_without_open_no_browser(monkeypatch):
    monkeypatch.setattr(cli.threading, "Timer", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["careertracker"])
    cli.main()
