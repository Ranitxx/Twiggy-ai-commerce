import pytest

from app import genie, rules, services


def test_history_never_starts_with_a_tool_result():
    turn = [{"role": "user"}, {"role": "assistant"}, {"role": "tool"}, {"role": "assistant"}]
    for n in range(1, 20):
        assert genie._trim((turn * n)[:], 30)[0]["role"] == "user"
        assert genie._trim(turn * n, 30 - n % 4)[0]["role"] == "user"


def test_nuts_blocks_both_kinds():
    assert {"peanut", "tree_nut"} <= rules.normalized_allergens(["nuts"])


@pytest.mark.parametrize("quantity", [-5, 0, 51, "2"])
def test_bad_quantity_rejected_in_service_layer(quantity):
    with pytest.raises(services.RuleError):
        services.add_item(None, None, "x", quantity)
