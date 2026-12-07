from unittest.mock import patch

import pytest
from click.testing import CliRunner

from rqalpha.cmds.run import run
from rqalpha.mod.utils import inject_mod_commands


@pytest.mark.parametrize(("configured", "flags", "expected"), [
    (True, [], True),
    (False, [], False),
    (False, ["--pit-tax"], True),
])
def test_pit_tax_cli_precedence(configured, flags, expected, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("rqalpha.utils.config.rqalpha_path", str(tmp_path))
    inject_mod_commands()
    strategy = tmp_path / "strategy.py"
    strategy_config = {"mod": {"sys_transaction_cost": {"pit_tax": configured}}}
    strategy.write_text(f"__config__ = {strategy_config!r}")

    with patch("rqalpha.main.run", return_value={}) as engine:
        result = CliRunner().invoke(run, ["-f", str(strategy), *flags])

    assert result.exit_code == 0, result.output
    config = engine.call_args.args[0]
    assert config.mod.sys_transaction_cost.pit_tax is expected
