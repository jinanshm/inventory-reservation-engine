"""Command-line interface for the inventory reservation engine."""

import argparse
import logging
import threading

from .engine import InventoryEngine, InventoryError
from .india import format_indian_number, format_ist
from .worker import run_expiry_worker


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Retail inventory reservation engine")
    parser.add_argument("--db", default="inventory.db", help="SQLite database path")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add-product", help="Add an SKU and initial stock")
    add.add_argument("sku")
    add.add_argument("name")
    add.add_argument("quantity", type=int)

    reserve = commands.add_parser("reserve", help="Reserve stock for an order")
    reserve.add_argument("order_id")
    reserve.add_argument("sku")
    reserve.add_argument("quantity", type=int)
    reserve.add_argument("--ttl-seconds", type=int, default=900)

    confirm = commands.add_parser("confirm", help="Confirm an active reservation")
    confirm.add_argument("reservation_id")

    commands.add_parser("inventory", help="Show available stock")
    commands.add_parser("release-expired", help="Release expired reservations once")
    worker = commands.add_parser("worker", help="Run the expiry worker")
    worker.add_argument("--interval-seconds", type=int, default=30)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    args = _parser().parse_args(argv)
    engine = InventoryEngine(args.db)
    try:
        if args.command == "add-product":
            product = engine.add_product(args.sku, args.name, args.quantity)
            print(f"Added {product.sku}: {format_indian_number(product.on_hand)} units")
        elif args.command == "reserve":
            reservation = engine.reserve(
                args.order_id, args.sku, args.quantity, args.ttl_seconds
            )
            print(f"Reservation: {reservation.reservation_id}")
            print(f"Expires: {format_ist(reservation.expires_at)}")
        elif args.command == "confirm":
            reservation = engine.confirm(args.reservation_id)
            print(f"Confirmed: {reservation.reservation_id}")
        elif args.command == "inventory":
            for product in engine.inventory():
                print(
                    f"{product.sku}\t{product.name}\t"
                    f"{format_indian_number(product.on_hand)} units"
                )
        elif args.command == "release-expired":
            released = engine.release_expired()
            print(f"Released {format_indian_number(released)} reservation(s)")
        elif args.command == "worker":
            try:
                run_expiry_worker(
                    engine, threading.Event(), interval_seconds=args.interval_seconds
                )
            except KeyboardInterrupt:
                logging.info("Expiry worker stopped")
        return 0
    except InventoryError as error:
        logging.error("%s", error)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
