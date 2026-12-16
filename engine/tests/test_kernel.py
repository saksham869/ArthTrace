from decimal import Decimal

import pytest

from arth_engine.kernel import canonical, money
from arth_engine.kernel.ids import finding_id, record_id


def test_canonical_sorts_keys_and_keeps_decimal_scale():
    assert canonical.canonical_bytes({"b": Decimal("1.50"), "a": 1}) == b'{"a":1,"b":"1.50"}'


def test_canonical_refuses_floats():
    with pytest.raises(canonical.NotCanonical):
        canonical.canonical_bytes({"price": 1.5})


def test_negative_zero_is_written_as_zero():
    assert canonical.canonical_bytes([Decimal("-0.00")]) == b'["0.00"]'


@pytest.mark.parametrize("text", ["1e3", "1,000", "", " ", "NaN", "12.", ".5", "Rs10", "₹10"])
def test_parse_decimal_refuses_anything_but_plain_numbers(text):
    with pytest.raises(money.NotExact):
        money.parse_decimal(text)


def test_fix_scale_pads_but_never_rounds():
    assert str(money.fix_scale(Decimal("120.05"), money.PRICE)) == "120.050000"
    with pytest.raises(money.NotExact):
        money.fix_scale(Decimal("1.0000001"), money.PRICE)


def test_quantity_must_be_whole():
    assert money.parse_quantity("75") == 75
    assert money.parse_quantity("75.000000") == 75
    with pytest.raises(money.NotExact):
        money.parse_quantity("7.5")


def test_ids_come_from_content():
    assert record_id("trade", "abc", None, 2) == record_id("trade", "abc", None, 2)
    assert record_id("trade", "abc", None, 2) != record_id("trade", "abc", None, 3)
    assert finding_id("R2", "0.1.0", "E4", ["b", "a"]) == finding_id("R2", "0.1.0", "E4", ["a", "b"])
