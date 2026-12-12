# NSE market data for the test pack

`nse-eod-2025-26.csv` holds 121 rows copied unchanged from NSE's daily "UDiFF Common Bhavcopy Final" files, CM and F&O, for 13 trading days of FY 2025-26: 16 April, 28 May, 18 June, 9 July, 20 August, 17 September, 8 October, 19 November and 17 December 2025, and 7 January, 25 February, 18 March and 30 March 2026.

- **Columns**: 17 of NSE's 34, under NSE's own names (`TradDt`, `FinInstrmNm`, `OpnPric` and so on).
- **Rows**: HDFCBANK, INFY, RELIANCE, SBIN and TCS (EQ series) on every day, plus the 37 NIFTY and BANKNIFTY contracts `pick_market.py` chose: 18 bought and sold within a day, 19 held from one day to the next.
- **Checked**: 78 rows were compared value by value with NSE's original zip files. The other 43 come from the same kind of file, filtered with `awk`, which only drops lines.

**Source**: National Stock Exchange of India Ltd, nseindia.com, All Reports, Archives. NSE owns this data. It is here only as test input for this project. NSE's copyright terms allow download for personal, non-commercial or educational use with acknowledgement, so do not republish this file, and keep this repository private.

## Downloading the files again

On a Mac, in Terminal. The two-second pauses keep the downloads gentle on NSE's servers.

```bash
mkdir -p ~/Downloads/nse-prices && cd ~/Downloads/nse-prices
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
for d in 20250416 20250528 20250618 20250709 20250820 20250917 20251008 20251119 20251217 20260107 20260225 20260318 20260330; do
  curl -fsSLO -A "$UA" "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_${d}_F_0000.csv.zip" && echo "ok fo $d" || echo "FAILED fo $d"
  sleep 2
  curl -fsSLO -A "$UA" "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_${d}_F_0000.csv.zip" && echo "ok cm $d" || echo "FAILED cm $d"
  sleep 2
done
```

Then run `python3 testpack/pick_market.py ~/Downloads/nse-prices` from the repo folder. It reads the zip files directly. Keep the downloads outside the repo; `.gitignore` refuses `BhavCopy_NSE_*` files as a backstop.
