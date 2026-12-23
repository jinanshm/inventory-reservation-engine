# Inventory Reservation Engine — Design Note

## Data model

- `products`: SKU, name, and non-negative on-hand quantity.
- `reservations`: order ID, SKU, positive quantity, expiry instant, and status (`active`, `confirmed`, or `released`).
- Timestamps are stored as timezone-aware UTC ISO-8601 values. User-facing timestamps are converted to Asia/Kolkata and shown as `DD/MM/YYYY HH:MM IST`.

## Key algorithms

- Reserve stock in one SQLite `BEGIN IMMEDIATE` transaction. This obtains the database write lock before reading available stock, so concurrent writers serialize and cannot reserve the same units. Reject a request that exceeds available stock; decrement on-hand quantity and insert the reservation atomically.
- Release an expired active reservation in one transaction: mark it released and restore its quantity to on-hand stock. A scheduled worker periodically processes expired rows; the same operation is safe to repeat.
- Confirm an active, unexpired reservation by changing its status. Confirmation consumes the already-decremented stock and does not restore it.
- Render currency with the rupee symbol and Indian digit grouping (lakh/crore); render dates in IST. Quantities remain integers in storage and calculations.

## Edge cases

- Reject blank identifiers, non-positive quantities, and invalid expiry durations.
- Reject reservations for unknown SKUs or insufficient available stock.
- A confirmed/released reservation cannot be released a second time.
- Treat reservations expiring at or before the current instant as expired.
- Use a single shared database connection per operation and enable SQLite busy timeout so concurrent callers wait for the writer lock instead of racing.
- The worker handles failures visibly and keeps running after an individual cycle error; the CLI also exposes a one-shot cleanup command for deterministic operation and tests.
