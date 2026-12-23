"""SQLite-backed stock reservation with serialized write transactions."""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator


class InventoryError(Exception):
    """Base exception for expected inventory operation failures."""


class UnknownProduct(InventoryError):
    """Raised when an SKU does not exist."""


class InsufficientStock(InventoryError):
    """Raised when requested stock exceeds the available quantity."""


class ReservationNotActive(InventoryError):
    """Raised when a reservation cannot be confirmed."""


class ReservationExpired(ReservationNotActive):
    """Raised when a reservation has expired."""


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    on_hand: int


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    order_id: str
    sku: str
    quantity: int
    expires_at: datetime
    status: str


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("A timezone-aware datetime is required")
    return value.astimezone(timezone.utc).isoformat()


def _reservation(row: sqlite3.Row) -> Reservation:
    return Reservation(
        reservation_id=row["reservation_id"],
        order_id=row["order_id"],
        sku=row["sku"],
        quantity=row["quantity"],
        expires_at=datetime.fromisoformat(row["expires_at"]),
        status=row["status"],
    )


class InventoryEngine:
    """Manage available stock and time-limited order reservations."""

    def __init__(self, database_path: str | Path):
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path, timeout=30, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    sku TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    on_hand INTEGER NOT NULL CHECK (on_hand >= 0)
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    reservation_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL REFERENCES products(sku),
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    expires_at TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN ('active', 'confirmed', 'released')
                    )
                );
                CREATE INDEX IF NOT EXISTS reservations_expiry_status
                    ON reservations(status, expires_at);
                """
            )
        finally:
            connection.close()

    @staticmethod
    def _validate_identifier(value: str, field: str) -> None:
        if not value or not value.strip():
            raise ValueError(f"{field} must not be blank")

    @staticmethod
    def _validate_quantity(quantity: int) -> None:
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")

    def add_product(self, sku: str, name: str, quantity: int) -> Product:
        self._validate_identifier(sku, "sku")
        self._validate_identifier(name, "name")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
            raise ValueError("quantity must be a non-negative integer")
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO products (sku, name, on_hand) VALUES (?, ?, ?)",
                (sku, name, quantity),
            )
        return Product(sku=sku, name=name, on_hand=quantity)

    def reserve(
        self,
        order_id: str,
        sku: str,
        quantity: int,
        ttl_seconds: int = 900,
        now: datetime | None = None,
    ) -> Reservation:
        self._validate_identifier(order_id, "order_id")
        self._validate_identifier(sku, "sku")
        self._validate_quantity(quantity)
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be a positive integer")
        created_at = now or _utc_now()
        if created_at.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        expires_at = created_at + timedelta(seconds=ttl_seconds)
        reservation_id = str(uuid.uuid4())

        with self._transaction() as connection:
            product = connection.execute(
                "SELECT on_hand FROM products WHERE sku = ?", (sku,)
            ).fetchone()
            if product is None:
                raise UnknownProduct(f"Unknown SKU: {sku}")
            if product["on_hand"] < quantity:
                raise InsufficientStock(f"Insufficient stock for SKU: {sku}")
            connection.execute(
                "UPDATE products SET on_hand = on_hand - ? WHERE sku = ?",
                (quantity, sku),
            )
            connection.execute(
                """
                INSERT INTO reservations
                    (reservation_id, order_id, sku, quantity, expires_at, status)
                VALUES (?, ?, ?, ?, ?, 'active')
                """,
                (
                    reservation_id,
                    order_id,
                    sku,
                    quantity,
                    _iso_utc(expires_at),
                ),
            )
        return Reservation(
            reservation_id=reservation_id,
            order_id=order_id,
            sku=sku,
            quantity=quantity,
            expires_at=expires_at.astimezone(timezone.utc),
            status="active",
        )

    def confirm(self, reservation_id: str, now: datetime | None = None) -> Reservation:
        self._validate_identifier(reservation_id, "reservation_id")
        if now is not None and now.tzinfo is None:
            raise ValueError("now must be timezone-aware")

        expired = False
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT * FROM reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row is None:
                raise InventoryError(f"Unknown reservation: {reservation_id}")
            reservation = _reservation(row)
            if reservation.status != "active":
                raise ReservationNotActive(
                    f"Reservation {reservation_id} is {reservation.status}"
                )
            instant = now or _utc_now()
            if reservation.expires_at <= instant.astimezone(timezone.utc):
                connection.execute(
                    "UPDATE reservations SET status = 'released' "
                    "WHERE reservation_id = ?",
                    (reservation_id,),
                )
                connection.execute(
                    "UPDATE products SET on_hand = on_hand + ? WHERE sku = ?",
                    (reservation.quantity, reservation.sku),
                )
                expired = True
            else:
                connection.execute(
                    "UPDATE reservations SET status = 'confirmed' "
                    "WHERE reservation_id = ?",
                    (reservation_id,),
                )
        if expired:
            raise ReservationExpired(f"Reservation {reservation_id} has expired")
        return Reservation(
            reservation_id=reservation.reservation_id,
            order_id=reservation.order_id,
            sku=reservation.sku,
            quantity=reservation.quantity,
            expires_at=reservation.expires_at,
            status="confirmed",
        )

    def release_expired(self, now: datetime | None = None) -> int:
        instant = now or _utc_now()
        if instant.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        with self._transaction() as connection:
            expired = connection.execute(
                """
                SELECT reservation_id, sku, quantity
                FROM reservations
                WHERE status = 'active' AND expires_at <= ?
                """,
                (_iso_utc(instant),),
            ).fetchall()
            for reservation in expired:
                connection.execute(
                    "UPDATE reservations SET status = 'released' "
                    "WHERE reservation_id = ?",
                    (reservation["reservation_id"],),
                )
                connection.execute(
                    "UPDATE products SET on_hand = on_hand + ? WHERE sku = ?",
                    (reservation["quantity"], reservation["sku"]),
                )
        return len(expired)

    def inventory(self) -> list[Product]:
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT sku, name, on_hand FROM products ORDER BY sku"
            ).fetchall()
        finally:
            connection.close()
        return [Product(row["sku"], row["name"], row["on_hand"]) for row in rows]
