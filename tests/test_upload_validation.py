import io
import os

from PIL import Image

from tests.conftest import register_and_login, image_bytes, png_bytes


def _upload_avatar(client, file_obj, filename):
    return client.post(
        "/api/profile/avatar",
        data={"image": (file_obj, filename)},
        content_type="multipart/form-data",
    )


def _saved_path(app, avatar_url):
    return os.path.join(app.config["UPLOAD_FOLDER"], avatar_url.rsplit("/", 1)[-1])


class TestContentIsChecked:
    def test_signature_only_fake_rejected(self, client):
        # The 8-byte PNG signature with nothing after it used to pass,
        # because only the extension was checked.
        register_and_login(client)
        response = _upload_avatar(client, io.BytesIO(b"\x89PNG\r\n\x1a\n"), "avatar.png")
        assert response.status_code == 400

    def test_html_disguised_as_png_rejected(self, client):
        register_and_login(client)
        page = io.BytesIO(b"<html><script>alert(document.cookie)</script></html>")
        assert _upload_avatar(client, page, "avatar.png").status_code == 400

    def test_real_format_decides_extension(self, client, app):
        # A genuine JPEG uploaded as "photo.png" is saved as .jpg, so the
        # served Content-Type always matches what's really in the file.
        register_and_login(client)
        response = _upload_avatar(client, image_bytes("JPEG"), "photo.png")
        assert response.status_code == 200
        assert response.json["avatar_url"].endswith(".jpg")


class TestFileIsReencoded:
    def test_exif_gps_metadata_stripped(self, client, app):
        # Phone photos carry GPS coordinates in EXIF. An avatar must not
        # publish where the user took it.
        register_and_login(client)
        exif = Image.Exif()
        exif[0x8825] = {2: (6.0, 27.0, 0.0)}  # GPSInfo -> GPSLatitude
        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), (10, 120, 200)).save(buffer, format="JPEG", exif=exif)
        buffer.seek(0)
        assert Image.open(io.BytesIO(buffer.getvalue())).getexif()  # sanity: input HAS exif

        response = _upload_avatar(client, buffer, "me.jpg")
        assert response.status_code == 200
        with Image.open(_saved_path(app, response.json["avatar_url"])) as saved:
            assert not saved.getexif()

    def test_data_appended_after_image_is_dropped(self, client, app):
        # A "polyglot": a valid PNG with a payload tacked onto the end.
        # Re-encoding writes only the real pixels.
        register_and_login(client)
        payload = b"<script>alert(1)</script>"
        polyglot = io.BytesIO(png_bytes().getvalue() + payload)

        response = _upload_avatar(client, polyglot, "avatar.png")
        assert response.status_code == 200
        with open(_saved_path(app, response.json["avatar_url"]), "rb") as saved:
            assert payload not in saved.read()


class TestDecompressionBomb:
    def test_oversized_dimensions_rejected_before_decoding(self, client):
        # 6000 x 5000 = 30 megapixels, above the 25 MP cap. A 1-bit,
        # single-colour image compresses to a few KB, which is exactly
        # how a real bomb slips under the 5 MB request size limit.
        register_and_login(client)
        buffer = io.BytesIO()
        Image.new("1", (6000, 5000)).save(buffer, format="PNG")
        buffer.seek(0)
        assert buffer.getbuffer().nbytes < 100_000

        response = _upload_avatar(client, buffer, "bomb.png")
        assert response.status_code == 400
        assert "too large" in response.json["message"]
