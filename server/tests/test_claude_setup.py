"""Claude Code installed at start with INSTALL_CLAUDE_CODE=true: when it runs, what Settings says meanwhile.
The install script is faked: nothing is downloaded."""
import shutil
import subprocess
import threading

import pytest

from app import claude_setup
from app.agent.providers import claude_code


class Done:
    """Runs the install thread at once, so the test sees its outcome."""
    def __init__(self, target, daemon): self.target = target
    def start(self): self.target()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setitem(claude_setup._state, "status", "off")
    monkeypatch.setitem(claude_setup._state, "error", "")
    monkeypatch.setattr(threading, "Thread", Done)


def test_nothing_happens_when_off_or_already_installed(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.delenv("INSTALL_CLAUDE_CODE", raising=False)
    claude_setup.start()
    monkeypatch.setenv("INSTALL_CLAUDE_CODE", "true")
    monkeypatch.setattr(shutil, "which", lambda name: "/root/.local/bin/claude")
    claude_setup.start()
    assert calls == [] and claude_setup._state["status"] == "off"


def test_installs_with_anthropic_script(monkeypatch):
    monkeypatch.setenv("INSTALL_CLAUDE_CODE", "true")
    installed = {"yes": False}
    monkeypatch.setattr(shutil, "which", lambda name: "/root/.local/bin/claude" if installed["yes"] else None)

    def run(args, **kw):
        assert "https://claude.ai/install.sh" in args[-1]
        installed["yes"] = True
        return subprocess.CompletedProcess(args, 0, "ok", "")
    monkeypatch.setattr(subprocess, "run", run)
    claude_setup.start()
    assert claude_setup._state["status"] == "ready" and claude_setup.problem() is None


def test_failure_is_shown_in_settings(monkeypatch):
    monkeypatch.setenv("INSTALL_CLAUDE_CODE", "true")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 6, "", "curl: (6) Could not resolve host: claude.ai"))
    claude_setup.start()
    assert claude_setup._state["status"] == "failed"
    assert "Could not resolve host" in claude_code.auth_problem()


def test_while_installing_and_when_off(monkeypatch):
    monkeypatch.setattr(claude_code, "binary", lambda: None)
    claude_setup._state["status"] = "installing"
    assert "being installed" in claude_code.auth_problem()
    claude_setup._state["status"] = "off"
    assert "INSTALL_CLAUDE_CODE=true" in claude_code.auth_problem()
