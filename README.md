# Synthetic Restaurant Orders

Two years of order history for a fictional casual-dining restaurant, made for practising data cleaning and sales, menu and staffing analysis.

- 85,858 orders and 560,295 order lines, from 2024-01-01 to 2025-12-31
- 59 menu items in 9 menu sections
- Deliberately not clean: it carries the problems a real point-of-sale export has, all listed below
- Fully synthetic: no real restaurant, customer or transaction is represented
- Public domain under CC0 1.0

## Files

| File | Rows | Contents |
| --- | --- | --- |
| `data/menu_items.csv` | 59 | One row per menu item: id, name, menu section, price |
| `data/order_details.csv` | 561,421 | One row per item sold, with the order it belongs to and when it was placed |
| `data/data_dictionary.csv` | 9 | Description of every column |
| `generate.py` | | The script that produced the data |
| `notebooks/demand_forecasting.ipynb` | | A worked example: cleans the data, then forecasts orders per hour a week ahead |

`order_details.item_id` joins to `menu_items.menu_item_id`.

The notebook needs pandas, NumPy, Matplotlib, SciPy and scikit-learn, and runs in about a minute.

## Reading the data

- Each row of `order_details` is one unit of one item. There is no quantity column: two beers on the same order are two rows.
- Rows with the same `order_id` are one order (one table's ticket) and share one date and time. Order ids run in time order.
- Revenue is the sum of `menu_items.price` over the joined rows. Prices are in US dollars and do not change during the period. Tax, tips and discounts are not modelled.
- Dates are meant to be `YYYY-MM-DD` and times 24-hour `HH:MM:SS`.
- The restaurant takes orders from 11:00 to 21:45, and to 22:45 on Fridays and Saturdays.
- It is closed on Thanksgiving and Christmas Day, so those four dates have no rows.
- There are no customer identifiers and no party sizes.

## Data quality problems

About 97% of order lines need no repair. The rest have one of the problems below, and these are the only problems in the files. Counts of order lines are taken after the duplicate rows are removed.

`order_details.csv`

| Problem | Order lines | Detail |
| --- | --- | --- |
| Exact duplicate rows | 1,126 extra rows | Blocks of consecutive rows written a second time |
| Blank `item_id` | 1,435 | The item was not recorded |
| Blank `order_time` | 789, in 122 orders | The date is present |
| Date in another format | 7,268 | `MM/DD/YYYY` for the ten days 2024-10-16 to 2024-10-25 |
| Time in another format | 4,846, in 740 orders | 12-hour `h:MM:SS AM/PM`, on about 30% of orders from 2025-03-12 to 2025-04-01 |
| Reset clock | 121, in 30 consecutive orders | Dated `2000-01-01`, with times counting up from midnight. The orders on either side are dated 2024-08-30 |
| `item_id` missing from `menu_items` | 640 | Item 6007, sold from January to August 2024 |

`menu_items.csv`

| Problem | Rows | Detail |
| --- | --- | --- |
| Item listed twice | 1 extra row | Id 7001 appears twice with different capitalisation, so a join double-counts its sales until one row is dropped |
| Stray spaces in `item_name` | 2 | One leading, one trailing |
| Inconsistent `category` | 4 | Case, a trailing space and "and" for "&" give 13 distinct values for 9 sections |
| Currency sign in `price` | 2 | Makes the column read as text |
| Item not listed | 1 | Item 6007 (Pan-Seared Duck Breast, 24.50) was taken off the menu and removed from the list |

What can be recovered: the duplicates, both formats and every menu problem can be repaired exactly. The 30 reset dates can be inferred from the neighbouring order ids, and their times of day to within a few minutes. Blank times can be estimated the same way, from the orders on either side. Blank item ids are not recorded anywhere else.

Run `python generate.py --out data --clean` to write the same orders with none of these problems, for checking a cleaned result.

## Patterns built into the data

These are deliberate, so analyses have something to find:

- **Demand over time.** Order volume grows about 7% a year, with a seasonal cycle, a weekly cycle that peaks on Saturday, quieter and busier one-off days, and holidays that behave unlike their weekday.
- **Time of day.** There is a lunch peak, an afternoon lull and a dinner peak. Fridays and Saturdays run later; Sunday dinner is earlier. Dinner orders are larger and worth more than lunch orders. Afternoons lean to coffee and dessert, late evenings to drinks and snacks.
- **Item popularity.** A few items carry much of the revenue and there is a long tail of slow sellers. Some items gain or lose popularity steadily, some are seasonal, two join the menu part-way through the period and one leaves it.
- **Items bought together.** What a guest orders depends on the rest of the order: sides go with particular entrees, drinks with particular food, coffee with dessert.

## Regenerating

`generate.py` uses only the Python standard library. It was written for Python 3.8 or later and tested on 3.14. The same seed gives the same files.

```
python generate.py --out data
python generate.py --out data --clean
python generate.py --out data --start 2023-01-01 --end 2025-12-31 --orders-per-day 150 --seed 7
python generate.py --out data --us-datetime
```

`--us-datetime` writes dates as `M/D/YY` and times as `h:MM:SS AM/PM`. Run `python generate.py --help` for all options. The default output is about 22 MB and fits within the row limit of an Excel sheet.

## Provenance

This dataset was created by Monish Khan. It was inspired by the Restaurant Orders practice dataset published by Maven Analytics, and keeps that dataset's two-table layout and column names so that analyses written for it also run here. Nothing else is shared with it: the menu, prices, identifiers, dates and every order were generated independently.

Every value was produced by `generate.py` from rules written for this dataset and a seeded random number generator. The script reads no input data, and it writes the data quality problems too. The script and the notebook were written with Claude, an AI assistant made by Anthropic.

## Licence

To the extent possible under law, Monish Khan has waived all copyright and related or neighbouring rights to the files in this folder under the [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) public domain dedication. The full legal text is in `LICENSE.txt`.
