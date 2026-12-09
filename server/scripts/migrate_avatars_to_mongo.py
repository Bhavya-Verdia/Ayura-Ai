"""Copy avatars written to the uploads directory into MongoDB (`db.avatars`).

Avatars used to be files on the server's disk, the only user data there. New
uploads go to Mongo; this moves the old ones so the disk can be lost without
losing anything. Idempotent: a name already in Mongo is skipped. Files are left
in place (the server still falls back to them); delete them by hand once checked.

    docker compose exec api python scripts/migrate_avatars_to_mongo.py           # dry run
    docker compose exec api python scripts/migrate_avatars_to_mongo.py --write
"""
import asyncio
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402

TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
NAME = re.compile(r"^(?P<user>[A-Za-z0-9-]+)_[0-9a-f]{8}\.(?:jpg|jpeg|png|webp)$")


async def main(write: bool) -> int:
    from database.mongodb import init_mongodb, get_mongodb
    from routes.profile import store_avatar
    await init_mongodb()
    db = get_mongodb()
    root = Path(settings.UPLOADS_DIR)
    files = sorted(p for p in root.iterdir() if p.is_file()) if root.exists() else []
    moved = skipped = orphan = 0
    for p in files:
        m = NAME.match(p.name)
        if not m:
            print(f"skip (not an avatar name): {p.name}")
            continue
        if await db.avatars.find_one({"_id": p.name}, {"_id": 1}):
            skipped += 1
            continue
        user = await db.users.find_one({"_id": m["user"]}, {"avatar_url": 1})
        if not user or (user.get("avatar_url") or "") != f"/uploads/{p.name}":
            orphan += 1
            print(f"orphan (no user points at it): {p.name}")
            continue
        print(f"{'copy' if write else 'would copy'}: {p.name} ({p.stat().st_size} bytes)")
        if write:
            await store_avatar(db, m["user"], p.name, TYPES[p.suffix.lower()], p.read_bytes())
        moved += 1
    print(f"\n{len(files)} files: {moved} {'copied' if write else 'to copy'}, "
          f"{skipped} already in Mongo, {orphan} orphaned")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--write" in sys.argv)))
