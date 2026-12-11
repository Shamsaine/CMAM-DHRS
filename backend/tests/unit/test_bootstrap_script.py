import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock

import pytest


def script_module():
    spec = importlib.util.spec_from_file_location(
        "bootstrap_script", Path("scripts/create_bootstrap_account.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_interactive_script_uses_hidden_prompt_and_service(monkeypatch, capsys):
    module = script_module()
    password = "a long bootstrap testing passphrase"
    monkeypatch.setattr("sys.argv", ["bootstrap", "--email", "OPERATOR@example.com"])
    monkeypatch.setattr(module.getpass, "getpass", lambda prompt: password)
    create = AsyncMock()
    monkeypatch.setattr(module, "create_account", create)
    assert module.main() == 0
    create.assert_awaited_once_with("operator@example.com", password)
    output = capsys.readouterr()
    assert password not in output.out + output.err


@pytest.mark.parametrize("kind", ["weak", "mismatch", "noninteractive"])
def test_script_rejects_unsafe_input(monkeypatch, kind):
    module = script_module()
    monkeypatch.setattr("sys.argv", ["bootstrap", "--email", "operator@example.com"])
    create = AsyncMock()
    monkeypatch.setattr(module, "create_account", create)
    if kind == "noninteractive":

        def no_terminal(prompt):
            raise module.getpass.GetPassWarning("No safe terminal")

        monkeypatch.setattr(module.getpass, "getpass", no_terminal)
    else:
        values = iter(
            ["short", "short"] if kind == "weak" else ["long password one", "long password two"]
        )
        monkeypatch.setattr(module.getpass, "getpass", lambda prompt: next(values))
    assert module.main() == 1
    create.assert_not_awaited()
