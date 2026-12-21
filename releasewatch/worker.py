import argparse
import os
import time

from .service import Ledger


def main():
    parser = argparse.ArgumentParser(
        description="Process durable shadow inference requests"
    )
    parser.add_argument(
        "--drain",
        action="store_true",
        help="Stop when no work is immediately available",
    )
    args = parser.parse_args()
    ledger = Ledger(os.getenv("RELEASEWATCH_DB", ".releasewatch/service.db"))
    while True:
        if ledger.work_once():
            continue
        if args.drain:
            return
        time.sleep(0.3)


if __name__ == "__main__":
    main()
