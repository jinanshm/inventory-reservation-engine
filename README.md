# Inventory Reservation Engine — Retail

A small Python 3.10+ and SQLite service for neighbourhood supermarket inventory. It serializes stock-changing transactions with SQLite's `BEGIN IMMEDIATE` lock, preventing parallel orders from reserving more stock than is available.

## Setup

No third-party packages are required. From the project root:

```powershell
python --version
```

The SQLite database is created automatically when the first command runs. It defaults to `inventory.db`; use the global `--db` option to choose another file.

## Run

```powershell
python -m inventory_reservation add-product MILK-1L "Milk 1L" 25
python -m inventory_reservation reserve ORDER-100 MILK-1L 2 --ttl-seconds 600
python -m inventory_reservation inventory
python -m inventory_reservation confirm <reservation-id>
python -m inventory_reservation release-expired
python -m inventory_reservation worker --interval-seconds 30
```

The worker checks for expiry continuously; stop it with Ctrl+C. Reservations expire automatically after their TTL and release stock back to inventory. `release-expired` runs the same cleanup once.

All timestamps are stored as UTC instants and displayed in IST using `DD/MM/YYYY HH:MM IST`. Quantities are stored as integers and displayed with Indian grouping (lakh/crore); currency formatting uses `₹` and two decimal places. The sample engine does not store prices.

## Tests

```powershell
python -m unittest discover -v
```

The suite includes concurrent reservations against limited stock and verifies that the accepted reservations never exceed the initial inventory.

See [DESIGN.md](DESIGN.md) for the data model, algorithms, and edge cases.
