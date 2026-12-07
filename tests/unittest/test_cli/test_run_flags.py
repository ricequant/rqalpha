from types import SimpleNamespace

import pytest
import yaml

from rqalpha.mod import ModHandler


@pytest.mark.parametrize("source", ["strategy", "yaml"])
def test_omitted_flags_preserve_configuration(run_cli, tmp_path, source):
    settings = {
        "base": {"round_price": True},
        "mod": {
            "sys_accounts": {"cash_return_by_stock_delisted": False, "validate_stock_position": False},
            "sys_risk": {"validate_cash": False},
            "sys_analyser": {"plot": "ricequant"},
            "sys_progress": {"show": True},
            "sys_transaction_cost": {"pit_tax": True},
        },
    }
    if source == "strategy":
        config = run_cli(strategy_config=settings)
    else:
        config_file = tmp_path / "settings.yml"
        config_file.write_text(yaml.safe_dump(settings), encoding="utf-8")
        config = run_cli("--config", str(config_file))

    assert config.base.round_price is True
    assert config.mod.sys_accounts.cash_return_by_stock_delisted is False
    assert config.mod.sys_accounts.validate_stock_position is False
    assert config.mod.sys_risk.validate_cash is False
    assert config.mod.sys_analyser.plot == "ricequant"
    assert config.mod.sys_progress.show is True
    assert config.mod.sys_transaction_cost.pit_tax is True


@pytest.mark.parametrize(("flags", "expected"), [
    ([], False),
    (["--round-price", "--plot", "--progress", "--pit-tax"], True),
])
def test_one_way_flags_with_disabled_configuration(run_cli, flags, expected):
    settings = {
        "base": {"round_price": False},
        "mod": {
            "sys_analyser": {"plot": False},
            "sys_progress": {"show": False},
            "sys_transaction_cost": {"pit_tax": False},
        },
    }
    config = run_cli(*flags, strategy_config=settings)
    assert config.base.round_price is expected
    assert config.mod.sys_analyser.plot is expected
    assert config.mod.sys_progress.show is expected
    assert config.mod.sys_transaction_cost.pit_tax is expected


@pytest.mark.parametrize(("flags", "expected"), [
    (["--cash-return-by-stock-delisted", "--no-short-stock", "--cash-validation"], True),
    (["--no-cash-return-by-stock-delisted", "--short-stock", "--no-cash-validation"], False),
])
def test_explicit_account_and_risk_flags_override_configuration(run_cli, flags, expected):
    settings = {"mod": {
        "sys_accounts": {"cash_return_by_stock_delisted": not expected, "validate_stock_position": not expected},
        "sys_risk": {"validate_cash": not expected},
    }}
    config = run_cli(*flags, strategy_config=settings)
    assert config.mod.sys_accounts.cash_return_by_stock_delisted is expected
    assert config.mod.sys_accounts.validate_stock_position is expected
    assert config.mod.sys_risk.validate_cash is expected


def test_unconfigured_flags_use_base_and_mod_defaults(run_cli):
    config = run_cli()
    ModHandler().set_env(SimpleNamespace(config=config))
    assert config.base.round_price is False
    assert config.mod.sys_accounts.cash_return_by_stock_delisted is True
    assert config.mod.sys_accounts.validate_stock_position is True
    assert config.mod.sys_risk.validate_cash is True
    assert config.mod.sys_analyser.plot is False
    assert config.mod.sys_progress.show is False
    assert config.mod.sys_transaction_cost.pit_tax is False
