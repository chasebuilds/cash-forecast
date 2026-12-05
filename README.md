# cash-forecast

A 13-week direct-method cash flow forecast for a small business, built from open invoices, customer payment history, open bills, payroll, recurring items and the sales pipeline instead of a hand-kept spreadsheet.

![Overview of the demo report: closing cash by week with a scenario band and the minimum cash line](docs/screenshot-overview-light.png)

It answers one question each week: will cash stay above the floor you set, and if not, when does the line of credit have to carry you? Every number traces back to a dated line (an invoice, a bill, a payroll run), and every week reconciles exactly:

```
opening + receipts - disbursements + draws - repayments = closing
```

Outputs: plain text, JSON, CSV (the 13-week grid plus line detail) and a single-file HTML report with six views (overview, 13-week grid, collections by customer, payables plan, variance, assumptions). The report makes no network requests: system fonts, inline CSS, inline SVG charts.

![The 13-week grid in dark mode](docs/screenshot-grid-dark.png)

## Quickstart

Python 3.11 or newer. No runtime dependencies.

```
python -m pip install -e ".[dev]"
cash-forecast demo -o cash-forecast-demo
```

`demo` writes a synthetic dataset for a fictional company (Example Supply Co., 40 customers, 30 vendors), a prior forecast snapshot and synthetic actuals, then every output into `cash-forecast-demo/output/`. Open `report.html` in a browser. The same files are committed under [`examples/`](examples/) and [`docs/example-report.html`](docs/example-report.html).

Run on your own data folder:

```
cash-forecast run --data examples/data --as-of 2026-12-07
cash-forecast run --data examples/data --as-of 2026-12-07 --scenario downside --format csv -o grid.csv
cash-forecast run --data examples/data --as-of 2026-12-07 --format html -o report.html \
    --prior examples/prior_snapshot.json --actuals examples/actuals.csv
cash-forecast run --data examples/data --as-of 2026-12-07 --format all -o out
cash-forecast variance --prior examples/prior_snapshot.json --actuals examples/actuals.csv --format text
```

`--scenario` is `base`, `downside`, `upside` or `all` (default). `--format` is `text`, `json`, `csv`, `html` or `all`. CSV writes the grid to the file you name and the line detail next to it (`grid.csv` and `grid-lines.csv`). Errors in the inputs name the file and row and exit with code 2.

### Inputs

| File | Columns | Notes |
| --- | --- | --- |
| `config.toml` | see [`examples/data/config.toml`](examples/data/config.toml) | weeks, week start, holidays, minimum cash, revolver, payroll, scenarios |
| `accounts.csv` | account, balance, include | opening bank balances; `include = no` leaves an account out (a tax reserve, say) |
| `ar_open.csv` | customer, invoice_id, invoice_date, due_date, amount | open invoices |
| `ar_history.csv` | customer, invoice_id, invoice_date, due_date, paid_date, amount | paid invoices, used to learn each customer's lateness |
| `ap_open.csv` | vendor, bill_id, bill_date, due_date, amount, terms, hold | terms like `2/10 net 30`, `net 45`, `1.5/15 net 45`; due date can be left blank |
| `recurring.csv` | name, category, direction, amount, frequency, day, months, start, end | weekly, biweekly, monthly, quarterly, annual; day of month or `last`, or a weekday |
| `oneoffs.csv` | date, description, category, direction, amount | capex, bonuses, known receipts |
| `pipeline.csv` | week_start, sales, purchases | forecast new invoicing per week, plus purchases |

Only `config.toml` and `accounts.csv` are required. Amounts are read as exact decimals.

## Method

### Weeks and business days

Week 1 is the week (starting on the configured weekday, Monday by default) that holds the `--as-of` date. Anything already overdue is assumed to move now and lands in week 1. A receipt that falls on a weekend or a configured holiday rolls to the next business day; a payment rolls back to the previous business day so it is not late. Both conventions are settings (`following`, `preceding`, `modified_following`, `modified_preceding`, `none`). There is no built-in country holiday calendar; list your holidays in the config.

### Collections

1. For every paid invoice, days late = paid date minus due date (negative means early).
2. A customer with at least `min_history` paid invoices (3 by default) gets their own median, 25th and 75th percentile. Others use the portfolio profile pooled from all paid invoices. With no history at all, invoices are expected on the due date.
3. Percentiles use linear interpolation between closest ranks, position = (n - 1) x p, the variant [Wikipedia's percentile article](https://en.wikipedia.org/wiki/Percentile) attributes to NumPy and Excel's PERCENTILE.INC.
4. Expected date = due date + days late, rounded half away from zero. Past dates move to the as-of date, then roll to a business day.
5. With `method = "empirical"` the invoice is instead split into equal parts, one per historical payment, each landing on due date + that payment's days late. Parts are allocated in cents with the largest-remainder rule, so they always add up to the invoice exactly.

Hand-worked example (also a unit test). A customer paid four invoices 2 days early, on time, 3 days late and 10 days late: values -2, 0, 3, 10, so n - 1 = 3.

| | position | value | rounded |
| --- | --- | --- | --- |
| median | 3 x 0.5 = 1.5 | 0 + 0.5 x (3 - 0) = 1.5 | 2 days |
| p25 | 3 x 0.25 = 0.75 | -2 + 0.75 x (0 - (-2)) = -0.5 | -1 day |
| p75 | 3 x 0.75 = 2.25 | 3 + 0.25 x (10 - 3) = 4.75 | 5 days |

An invoice due Thursday 2026-12-10 is expected Saturday 2026-12-12 in the base case, which rolls to Monday 2026-12-14. The downside case uses p75 (Tuesday 2026-12-15) and the upside uses p25 (Wednesday 2026-12-09).

New sales from the pipeline are collected with a lag profile, for example `["0", "0.05", "0.15", "0.30", "0.30", "0.15", "0.05"]` = shares collected 0, 1, 2, ... weeks after invoicing.

### Scenarios

| Scenario | Days late | Haircut | New sales factor |
| --- | --- | --- | --- |
| base | median | 0% | 1.00 |
| downside | p75 | 5% | 0.85 |
| upside | p25 | 0% | 1.10 |

All of these are settings. The haircut is treated as never collected and reported as uncollected. The payables plan is decided once on the base case and held fixed, so scenarios differ only in receipts. The report's band runs from the lowest to the highest closing cash across the three. Closing cash can cross between scenarios in a week where one of them draws on the revolver in whole increments; cash net of the revolver balance does not cross, and the tests check that ordering every week on the demo.

### Payables policy

Each bill is paid on its due date, moved back to a business day. Vendors on the hold list (or rows with `hold = yes`) are not scheduled and are reported. A bill with an early-pay discount is paid on the last day of its discount window only if the projected ending cash of every week from then to the end of the horizon stays at or above minimum cash plus `discount_buffer`, without borrowing. Candidates are taken in deadline order, highest annualized rate first.

Cost of skipping a discount, as a simple annual rate:

```
rate = d / (1 - d) x days_in_year / (net_days - discount_days)
2/10 net 30, 365-day year:  2/98 x 365/20 = 0.3724  (37.2%)
2/10 net 30, 360-day year:  2/98 x 360/20 = 0.3673  (36.7%)
1/10 net 30, 365-day year:  1/99 x 365/20 = 0.1843  (18.4%)
```

The often-quoted "about 36.7%" for 2/10 net 30 comes from a 360-day year; with 365 days the same formula gives 37.2%. The basis is the `[ap] day_count` setting (default 365). The report lists discounts taken, missed for cash, declined by policy, and already expired at the as-of date.

### Revolver

Each week, in order:

1. Interest = balance at the start of the week x rate x 7 / day_count, paid that week. 100,000 at 8.5% is 100,000 x 0.085 x 7 / 365 = 163.01.
2. Cash before financing = opening + receipts - disbursements.
3. Below minimum cash: draw the shortfall rounded up to the draw increment, capped by the unused limit.
4. Above minimum cash plus the repay cushion: repay the excess, up to the balance.
5. If closing cash is still below minimum after a full draw, the week is flagged as a breach with the shortfall.

Hand-worked (a unit test): opening 10,000, minimum 5,000, a 12,300 payment, increment 1,000. Cash before financing is -2,300; the shortfall of 7,300 rounds up to an 8,000 draw; closing cash is 5,700. Next week interest is 8,000 x 10% x 7 / 365 = 15.34.

### Variance

`variance` (or `run --prior ... --actuals ...`) compares a JSON snapshot from an earlier run against actual cash lines (`date, category, direction, amount`) for the weeks that have elapsed. It reports forecast, actual and variance by category and week, and accuracy as MAPE: the mean of |actual - forecast| / |actual| over elapsed weeks. Weeks with an actual of zero are skipped and counted, because the ratio is undefined there ([Wikipedia: mean absolute percentage error](https://en.wikipedia.org/wiki/Mean_absolute_percentage_error) covers the zero-actual problem). WAPE (sum of absolute errors over sum of actuals) is shown alongside as the steadier figure. By default actuals are assumed complete through the end of the week that holds the latest actual line; pass `--through` to leave out a partial week.

Hand-worked: forecast 100 and 100, actual 110 and 90. MAPE = (10/110 + 10/90) / 2 = 10.1%. WAPE = 20/200 = 10.0%.

The direct method (scheduling receipts and disbursements) is the short-horizon approach described in [Wikipedia: cash flow forecasting](https://en.wikipedia.org/wiki/Cash_flow_forecasting).

## Sample output

From `cash-forecast run --data examples/data --as-of 2026-12-07` (synthetic data):

```
Example Supply Co.: 13-week cash forecast (USD), as of 2026-12-07
Weeks start MON, 2026-12-07 to 2027-03-07. Minimum cash 75,000. Opening cash 200,550.

Scenario summary
  scenario     ending cash   lowest cash  low wk  peak revolver  draw wks  breach wks
  base             161,329        76,202       4         20,000         1           0
  downside          79,961        75,000       4         97,150         8           0
  upside           242,275        86,379       4              0         0           0

Payables: discounts taken 255.38, discounts missed 709.53, held 4,756.68
  take 2/10 net 30    Quarry Paper Goods           B-756    pay 2026-12-16 save     69.53  (37.2% annualized)
```

Week 4 (starting 2026-12-28) is the tight week in the demo: a 68,000 truck purchase, year-end bonuses, a payroll run and January rent (moved back from the New Year holiday) land together, and the base case draws 20,000 on the revolver, repaid in weeks 6 and 7. The full text output, JSON, grid CSV and line detail are in [`examples/output/`](examples/output/).

## Honest limits

- Single currency. No FX conversion.
- No tax computation beyond the configured percentages: employer payroll tax is a flat percent of gross, and estimated taxes are fixed amounts you enter.
- Direct method only. No indirect method, income statement or balance sheet.
- Payment timing estimated from history is a heuristic. Customers change habits, and a handful of paid invoices is a noisy sample.
- Holidays come from the config list. No country calendar is built in.
- The payables plan is decided once, on the base case, and held fixed across scenarios. Discount decisions do not borrow.
- Payroll taxes are paid on the pay date; real deposit schedules vary.
- The demo is synthetic: a fictional company with made-up customers and vendors.
- This is a planning tool, not financial advice.

## Development

```
python -m pytest
python -m ruff check .
python scripts/screenshots.py   # regenerates the README screenshots with headless Edge
```

The demo data is generated by `random.Random` with a fixed seed, and a test checks that `examples/` matches the generator byte for byte.

## Related projects

- [ar-aging](https://github.com/chasebuilds/ar-aging): A/R aging and collections
- [ap-match](https://github.com/chasebuilds/ap-match): accounts payable controls

## License

MIT. See [LICENSE](LICENSE).
