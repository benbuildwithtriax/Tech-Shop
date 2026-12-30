"""Where uploaded images are kept.

    local        files in UPLOAD_FOLDER, served at /static/uploads/<name>.
    vercel_blob  Vercel Blob object storage, for hosts with no writable
                 disk (a Vercel function's filesystem is read-only).

save() returns the public URL to store on the row; delete() accepts that
same value back. utils/uploads.py validates and re-encodes the image
first and hands this module clean bytes, so both backends get the same
protection.
"""
import os

import requests
from flask import current_app

_BLOB_API = "https://blob.vercel-storage.com"
_BLOB_API_VERSION = "7"
_CONTENT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


class StorageError(Exception):
    pass


def uploads_available():
    """False when this deployment has nowhere to put an upload: the
    local-disk backend on a read-only serverless filesystem. The admin UI
    uses this to say so up front instead of failing on submit."""
    config = current_app.config
    if config["STORAGE_BACKEND"] == "vercel_blob":
        return True
    return not os.environ.get("VERCEL")


def save(filename, data):
    """Stores `data` (bytes) under `filename`; returns its public URL."""
    config = current_app.config
    if config["STORAGE_BACKEND"] == "vercel_blob":
        return _blob_put(filename, data)
    if not uploads_available():
        raise StorageError("Image uploads need object storage on this deployment "
                           "(set BLOB_READ_WRITE_TOKEN), or add the image by URL instead.")
    folder = config["UPLOAD_FOLDER"]
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, filename), "wb") as handle:
            handle.write(data)
    except OSError as exc:
        raise StorageError("The image couldn't be saved on this server.") from exc
    return f"/static/uploads/{filename}"


def delete(url_or_filename):
    """Removes a stored image if it is one of ours. Failures are
    swallowed on purpose: a missing file must never block updating or
    deleting the database record that pointed at it."""
    if not url_or_filename:
        return
    value = url_or_filename
    if value.startswith("http"):
        if ".blob.vercel-storage.com/" in value and current_app.config.get("BLOB_READ_WRITE_TOKEN"):
            _blob_delete(value)
        return   # any other external URL was never ours to delete
    if value.startswith("/static/uploads/"):
        value = value.rsplit("/", 1)[-1]
    elif "/" in value:
        return   # a path into the bundled catalogue art, not an upload
    try:
        os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"], value))
    except OSError:
        pass


def _blob_headers():
    return {
        "Authorization": f"Bearer {current_app.config['BLOB_READ_WRITE_TOKEN']}",
        "x-api-version": _BLOB_API_VERSION,
    }


def _blob_put(filename, data):
    ext = filename.rsplit(".", 1)[-1]
    try:
        response = requests.put(
            f"{_BLOB_API}/uploads/{filename}", data=data, timeout=20,
            headers={**_blob_headers(), "x-content-type": _CONTENT_TYPES.get(ext, "application/octet-stream"),
                     "x-add-random-suffix": "0", "x-cache-control-max-age": "31536000"},
        )
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        current_app.logger.error("blob_upload_failed", extra={"error": str(exc)})
        raise StorageError("The image couldn't be uploaded to storage. Please try again.") from exc
    if response.status_code >= 400 or not body.get("url"):
        current_app.logger.error("blob_upload_rejected", extra={"status": response.status_code})
        raise StorageError("The image couldn't be uploaded to storage. Please try again.")
    return body["url"]


def _blob_delete(url):
    try:
        requests.post(f"{_BLOB_API}/delete", json={"urls": [url]}, timeout=10, headers=_blob_headers())
    except requests.RequestException:
        current_app.logger.warning("blob_delete_failed", extra={"url": url})
