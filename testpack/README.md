# Test pack

`make_pack.py` writes synthetic Zerodha files. Every name, ID, price and date in them is made up, and the output is byte-for-byte the same on every machine.

| Case | What it is | Must raise |
|---|---|---|
| `out/clean` | One synthetic client year, FY 2025-26: equity and F&O tradebooks | Nothing |
| `out/seeded` | The same year with planted problems | What `expected.json` lists |

Each planted problem arrives with the file it needs. The duplicate row (E4) is in week 1's tradebooks. Contract notes and the funds ledger bring E1, E5 and E11 in week 2, the AIS brings E9 in week 3, and the GIFT worked example brings E14 in week 4.

The tradebook columns copy the layout the engine expects. When the first real download shows a different layout, change both together.
