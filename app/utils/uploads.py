import io
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

from app.services import storage

# The image formats we accept, keyed by what Pillow DETECTS from the
# file's bytes, mapped to the extension we save under. The detected
# format, not the uploaded filename, decides the extension: a JPEG
# named "photo.png" is saved as .jpg.
_FORMAT_EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}

# Pixel cap, checked from the image header BEFORE decoding. A
# "decompression bomb" is a tiny file (well under the 5 MB request limit)
# that claims to be e.g. 50,000 x 50,000 pixels and needs gigabytes of
# RAM to decode. 25 megapixels is roughly 6000 x 4000, more than any
# product photo or avatar needs.
MAX_IMAGE_PIXELS = 25_000_000


class UploadError(Exception):
    """Raised when an uploaded file fails validation. Carries the HTTP
    status code the calling route should return, same pattern as
    PurchaseError in services/purchases.py — one place decides what's
    wrong, the route just translates it to JSON."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def save_uploaded_image(file_storage):
    """Validates and stores an uploaded image, returning its public URL:
    "/static/uploads/<name>" on local disk, or an https:// URL when
    object storage is configured (services/storage.py).

    Shared by product images (admin.py) and avatars (profile.py), so both
    get the same protection without a second copy to keep in sync:

    1. Extension allowlist: a quick early rejection of obvious non-images.
    2. Content check: Pillow must recognize the BYTES as a PNG, JPEG,
       WEBP or GIF. Before this, any file named ".png" was accepted and
       served back from the API's origin, whatever was really inside.
    3. Pixel cap: refuses decompression bombs before decoding them.
    4. Re-encode: the saved file is written fresh by Pillow, never the
       uploaded bytes. That drops EXIF metadata (phone photos embed GPS
       coordinates, which would leak where a user lives via their
       avatar) and anything smuggled in after the real image data.
    5. Random filename: no user input ever becomes part of a path (no
       path traversal), and two "photo.jpg" uploads can never collide.
    """
    if file_storage is None or file_storage.filename == "":
        raise UploadError("No image file provided.")

    filename = file_storage.filename
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    if ext not in allowed:
        raise UploadError(f"Unsupported file type. Allowed: {', '.join(sorted(allowed))}.")

    stream = file_storage.stream

    # Pass 1: identify and structurally verify the file without fully
    # decoding it. verify() catches truncated or corrupt files, but
    # leaves the image object unusable, hence the second open below.
    try:
        with Image.open(stream) as probe:
            detected_format = probe.format
            width, height = probe.size
            if width * height > MAX_IMAGE_PIXELS:
                raise UploadError(f"Image is too large ({width}x{height}). Maximum is {MAX_IMAGE_PIXELS:,} pixels.")
            probe.verify()
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        # Pillow raises a range of exceptions for "not an image" and
        # "corrupt image". To the user they all mean the same thing.
        raise UploadError("That file isn't a valid image.")

    saved_ext = _FORMAT_EXTENSIONS.get(detected_format)
    if saved_ext is None:
        raise UploadError(f"Unsupported image format. Allowed: {', '.join(sorted(allowed))}.")

    saved_filename = f"{uuid.uuid4().hex}.{saved_ext}"

    # Pass 2: decode for real and encode a clean copy in memory. Only
    # those fresh bytes ever reach storage, never the uploaded ones.
    clean = io.BytesIO()
    try:
        stream.seek(0)
        with Image.open(stream) as img:
            img.load()
            _reencode(img, detected_format, clean)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise UploadError("That file isn't a valid image.")

    try:
        return storage.save(saved_filename, clean.getvalue())
    except storage.StorageError as exc:
        raise UploadError(str(exc), 503)


def _reencode(img, image_format, target):
    """Writes a fresh copy of `img` to `target` (a file object), in its
    original format.

    Pillow only writes metadata such as EXIF or PNG text chunks when it is
    passed explicitly, and nothing is passed here, so metadata is dropped.
    """
    params = {}

    if image_format == "JPEG":
        # Phones store "rotate 90°" as an EXIF flag rather than rotating
        # the pixels. Since EXIF is being dropped, apply the rotation to
        # the pixels first, or the photo would show up sideways.
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")  # JPEG can't store alpha/palette modes
        params["quality"] = 90
    elif image_format == "GIF" and getattr(img, "is_animated", False):
        params["save_all"] = True  # keep every frame of an animated GIF
    elif image_format == "WEBP" and getattr(img, "is_animated", False):
        params["save_all"] = True

    img.save(target, format=image_format, **params)


def delete_uploaded_file(filename_or_url):
    """Removes a previously-uploaded image. Accepts whatever was stored
    on the row: a bare filename, a "/static/uploads/..." path or a
    storage URL. Anything that isn't one of our uploads is left alone."""
    storage.delete(filename_or_url)
