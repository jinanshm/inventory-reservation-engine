from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from inventory_reservation import (
    InsufficientStock,
    InventoryEngine,
    ReservationExpired,
    ReservationNotActive,
)
from inventory_reservation.india import format_indian_number, format_inr, format_ist


class InventoryEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.engine = InventoryEngine(Path(self.temp_dir.name) / "inventory.db")

    def test_parallel_reservations_never_oversell(self):
        self.engine.add_product("MILK-1L", "Milk", 10)

        def reserve(index):
            try:
                self.engine.reserve(f"ORDER-{index}", "MILK-1L", 1)
                return True
            except InsufficientStock:
                return False

        with ThreadPoolExecutor(max_workers=20) as executor:
            results = list(executor.map(reserve, range(40)))

        self.assertEqual(sum(results), 10)
        self.assertEqual(self.engine.inventory()[0].on_hand, 0)

    def test_expired_reservations_release_stock_once(self):
        self.engine.add_product("RICE-5KG", "Rice", 5)
        instant = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
        reservation = self.engine.reserve(
            "ORDER-1", "RICE-5KG", 3, ttl_seconds=60, now=instant
        )

        self.assertEqual(
            self.engine.release_expired(now=instant + timedelta(seconds=60)), 1
        )
        self.assertEqual(
            self.engine.release_expired(now=instant + timedelta(minutes=2)), 0
        )
        self.assertEqual(self.engine.inventory()[0].on_hand, 5)
        with self.assertRaises(ReservationNotActive):
            self.engine.confirm(
                reservation.reservation_id, now=instant + timedelta(minutes=2)
            )

    def test_confirming_expired_reservation_releases_its_stock(self):
        self.engine.add_product("TEA-1KG", "Tea", 4)
        instant = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
        reservation = self.engine.reserve(
            "ORDER-2", "TEA-1KG", 2, ttl_seconds=60, now=instant
        )

        with self.assertRaises(ReservationExpired):
            self.engine.confirm(
                reservation.reservation_id, now=instant + timedelta(seconds=60)
            )

        self.assertEqual(self.engine.inventory()[0].on_hand, 4)

    def test_india_locale_formatting(self):
        self.assertEqual(format_indian_number(12345678), "1,23,45,678")
        self.assertEqual(format_inr("1234567.5"), "₹12,34,567.50")
        self.assertEqual(
            format_ist(datetime(2026, 12, 23, 6, 30, tzinfo=timezone.utc)),
            "23/12/2026 12:00 IST",
        )


if __name__ == "__main__":
    unittest.main()
