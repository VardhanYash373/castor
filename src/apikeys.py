import argparse
from datetime import datetime

from src import config, db


def _fmt(ts):
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m src.apikeys")
    sub = parser.add_subparsers(dest="cmd", required=True)

    create = sub.add_parser("create")
    create.add_argument("name")
    create.add_argument("--limit", type=int, default=config.API_DEFAULT_RATE_LIMIT)

    sub.add_parser("list")

    revoke = sub.add_parser("revoke")
    revoke.add_argument("id", type=int)

    args = parser.parse_args(argv)
    db.init_db()

    if args.cmd == "create":
        key_id, token = db.create_api_key(args.name, args.limit)
        print(f"id:     {key_id}")
        print(f"name:   {args.name}")
        print(f"limit:  {args.limit} requests per {config.RATE_WINDOW}s")
        print(f"key:    {token}")
        print("Store this key now. It cannot be shown again.")
        return 0

    if args.cmd == "list":
        rows = db.list_api_keys()
        if not rows:
            print("No API keys.")
            return 0
        print(f"{'ID':<4} {'NAME':<20} {'PREFIX':<12} {'LIMIT':<7} {'CREATED':<17} {'LAST USED':<17} STATUS")
        for r in rows:
            status = "revoked" if r["revoked_at"] else "active"
            print(
                f"{r['id']:<4} {r['name'][:20]:<20} {r['prefix']:<12} {r['rate_limit']:<7} "
                f"{_fmt(r['created_at']):<17} {_fmt(r['last_used_at']):<17} {status}"
            )
        return 0

    if args.cmd == "revoke":
        if db.revoke_api_key(args.id):
            print(f"Key {args.id} revoked.")
            return 0
        print(f"Key {args.id} not found or already revoked.")
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
