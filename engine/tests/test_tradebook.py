import pytest

from arth_engine.packs.capital_markets.adapters.zerodha_tradebook import EQ_LAYOUT, FO_LAYOUT, ZerodhaTradebook
from arth_engine.errors import RowError
from arth_engine.kernel.ids import document_id

ADAPTER = ZerodhaTradebook()
EQ_HEADER = (
    "symbol,isin,trade_date,exchange,segment,series,trade_type,auction,"
    "quantity,price,trade_id,order_id,order_execution_time"
)
EQ_ROW = "INFY,INE009A01021,2025-04-07,NSE,EQ,EQ,buy,false,10,1402.70,10000001,1100000000000001,2025-04-07T09:20:14"
FO_HEADER = EQ_HEADER + ",expiry_date"
FO_ROW = "NIFTY25APR22500CE,,2025-04-15,NSE,FO,,buy,false,75,120.05,10000002,1100000000000002,2025-04-15T10:02:11,2025-04-24"


def csv_bytes(header: str, *rows: str, newline: str = "\n") -> bytes:
    return (newline.join((header,) + rows) + newline).encode("utf-8")


def read(blob: bytes, name: str = "file.csv"):
    layout = ADAPTER.detect(blob)
    rows = ADAPTER.parse(blob, layout, document_id(blob), name)
    return layout, rows, ADAPTER.map(rows, layout, name)


def test_detects_both_layouts():
    assert ADAPTER.detect(csv_bytes(EQ_HEADER, EQ_ROW)) == EQ_LAYOUT
    assert ADAPTER.detect(csv_bytes(FO_HEADER, FO_ROW)) == FO_LAYOUT


def test_columns_are_mapped_by_name_not_position():
    columns, values = EQ_HEADER.split(","), EQ_ROW.split(",")
    order = list(reversed(range(len(columns))))
    blob = csv_bytes(",".join(columns[i] for i in order), ",".join(values[i] for i in order))
    _, _, (trade,) = read(blob)
    assert trade.instrument_key == "NSE|EQ|INFY"
    assert trade.quantity == 10
    assert str(trade.price) == "1402.700000"


def test_windows_line_endings_and_byte_order_mark_read_the_same():
    plain = csv_bytes(EQ_HEADER, EQ_ROW)
    windows = b"\xef\xbb\xbf" + csv_bytes(EQ_HEADER, EQ_ROW, newline="\r\n")
    assert read(plain)[2][0].facts() == read(windows)[2][0].facts()


def test_unknown_layout_is_refused_with_reasons():
    blob = csv_bytes(EQ_HEADER.replace("trade_id", "trade_no"), EQ_ROW)
    assert ADAPTER.detect(blob) is None
    reason = ADAPTER.explain(blob)
    assert "missing columns: trade_id" in reason
    assert "unexpected columns: trade_no" in reason


def test_spreadsheet_is_not_mistaken_for_csv():
    assert ADAPTER.detect(b"PK\x03\x04\x14\x00\x06\x00\x08\x00\x00\x00!\x00\xff\xfe") is None


def test_trade_keeps_its_source_row_and_raw_text():
    _, rows, (trade,) = read(csv_bytes(EQ_HEADER, EQ_ROW))
    assert trade.source.row == 2
    assert trade.raw_row_id == rows[0].id
    assert rows[0].cell("price") == "1402.70"
    assert trade.trade_time == "2025-04-07T09:20:14+05:30"
    assert trade.side == "BUY"


def test_ambiguous_date_is_refused_naming_row_and_column():
    blob = csv_bytes(EQ_HEADER, EQ_ROW.replace("2025-04-07,NSE", "07/04/2025,NSE"))
    with pytest.raises(RowError) as error:
        read(blob, "eq.csv")
    assert "eq.csv, row 2, column trade_date" in str(error.value)


def test_short_row_is_refused():
    blob = csv_bytes(EQ_HEADER, EQ_ROW.rsplit(",", 1)[0])
    with pytest.raises(RowError) as error:
        read(blob)
    assert "row 2" in str(error.value)


def test_fo_row_takes_expiry_from_its_column():
    layout, _, (trade,) = read(csv_bytes(FO_HEADER, FO_ROW))
    assert layout == FO_LAYOUT
    assert trade.instrument_key == "NFO|OPT|NIFTY|2025-04-24|22500|CE"
    assert trade.expiry_date == "2025-04-24"


def test_fo_symbol_that_disagrees_with_expiry_is_refused():
    blob = csv_bytes(FO_HEADER, FO_ROW.replace(",2025-04-24", ",2025-05-29"))
    with pytest.raises(RowError) as error:
        read(blob)
    assert "column symbol" in str(error.value)


def test_equity_row_in_fo_file_is_refused():
    blob = csv_bytes(FO_HEADER, FO_ROW.replace(",FO,", ",EQ,"))
    with pytest.raises(RowError) as error:
        read(blob)
    assert "column segment" in str(error.value)
