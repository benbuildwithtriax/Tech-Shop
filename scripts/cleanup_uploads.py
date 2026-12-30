# One-off maintenance script: finds files in public/static/uploads/ that no
# database row points to (left behind by old deletes, failed requests,
# or test runs before the test suite got its own upload folder).
#
#   python -m scripts.cleanup_uploads            # DRY RUN: only lists orphans
#   python -m scripts.cleanup_uploads --delete   # actually removes them
#
# Dry run by default on purpose: deleting files can't be undone, so the
# safe default is to show what WOULD happen and make deletion a
# deliberate second step.

import os
import sys

from app import create_app
from app.models.item_image import ItemImage
from app.models.user import User

KEEP = {".gitkeep"}  # placeholder that keeps the folder in git

app = create_app()

with app.app_context():
    upload_folder = app.config["UPLOAD_FOLDER"]

    # Every filename a row still points at. Product images store
    # "/static/uploads/<name>", avatars store just "<name>", so both are
    # reduced to the bare filename.
    referenced = {url.rsplit("/", 1)[-1] for (url,) in ItemImage.query.with_entities(ItemImage.image_url)}
    referenced |= {name for (name,) in User.query.with_entities(User.avatar_filename) if name}

    on_disk = set(os.listdir(upload_folder)) if os.path.isdir(upload_folder) else set()
    orphans = sorted(on_disk - referenced - KEEP)
    missing = sorted(referenced - on_disk)

    print(f"{len(on_disk - KEEP)} files on disk, {len(referenced)} referenced, {len(orphans)} orphaned.")
    for name in orphans:
        print(f"  orphan: {name}")
    for name in missing:
        # The opposite problem: a row points at a file that's gone. Listed
        # for information only; fixing it means re-uploading the image.
        print(f"  MISSING (row points here, file absent): {name}")

    if "--delete" in sys.argv:
        for name in orphans:
            os.remove(os.path.join(upload_folder, name))
        print(f"Deleted {len(orphans)} orphaned files.")
    elif orphans:
        print("Dry run: nothing deleted. Re-run with --delete to remove the orphans.")
