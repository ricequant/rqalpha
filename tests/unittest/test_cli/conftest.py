from unittest.mock import patch

import pytest
from click.testing import CliRunner

from rqalpha.cmds.run import run
from rqalpha.mod.utils import inject_mod_commands


@pytest.fixture
def run_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("rqalpha.utils.config.rqalpha_path", str(tmp_path / "user"))
    inject_mod_commands()

    def invoke(*args, strategy_config=None):
        strategy = tmp_path / "strategy.py"
        strategy.write_text(f"__config__ = {strategy_config or {}!r}", encoding="utf-8")
        with patch("rqalpha.main.run", return_value={}) as engine:
            result = CliRunner().invoke(run, ["-f", str(strategy), *args], catch_exceptions=False)
        assert result.exit_code == 0, result.output
        return engine.call_args.args[0]

    return invoke
