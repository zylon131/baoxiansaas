import hashlib
import json
import logging
import os
import socket
from http.client import HTTPConnection, HTTPException
from io import BytesIO
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageDraw, ImageFont

from app.security.fields import AUTH_SCOPE, VERSION, AliyunKms, CryptographyUnavailable, FieldCrypto

MAX_FILE = 30 * 1024 * 1024
MAX_PREVIEW = 32 * 1024 * 1024
MAX_PAGES = 80
MAX_PAGE_BYTES = 2 * 1024 * 1024
FORMATS = {"image/jpeg": "jpg", "image/png": "png", "application/pdf": "pdf"}
logger = logging.getLogger(__name__)


class FileUnavailable(CryptographyUnavailable):
    pass


class InvalidFile(Exception):
    pass


def media_type(data: bytes) -> str:
    for prefix, mime in ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"),
                         (b"%PDF-", "application/pdf")):
        if data.startswith(prefix):
            return mime
    raise InvalidFile()


class OssStore:
    def __init__(self, cfg, bucket):
        import alibabacloud_oss_v2 as oss

        self.sdk = oss
        self.client = oss.Client(cfg)
        self.bucket = bucket

    def put(self, key: str, data: bytes):
        try:
            result = self.client.put_object(self.sdk.PutObjectRequest(
                bucket=self.bucket, key=key, body=data, content_type="application/octet-stream",
            ))
            logger.info("oss write request_id=%s", result.request_id)
        except Exception:
            raise FileUnavailable() from None

    def get(self, key: str, limit: int) -> bytes:
        try:
            response = self.client.get_object(self.sdk.GetObjectRequest(bucket=self.bucket, key=key))
            with response.body as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError()
            return data
        except Exception:
            raise FileUnavailable() from None

    def delete(self, key: str):
        try:
            self.client.delete_object(self.sdk.DeleteObjectRequest(bucket=self.bucket, key=key))
        except Exception:
            raise FileUnavailable() from None


class ParserConnection(HTTPConnection):
    def __init__(self, path: str):
        super().__init__("localhost", timeout=85)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Parser:
    def __init__(self, path: str):
        self.path = path

    def __call__(self, data: bytes, mime: str) -> tuple[int, bytes]:
        connection = ParserConnection(self.path)
        try:
            connection.request("POST", "/render", data, {"Content-Type": mime})
            with connection.getresponse() as response:
                if response.status == 422:
                    raise InvalidFile()
                if response.status != 200:
                    raise FileUnavailable()
                count = int(response.getheader("X-Page-Count", "0"))
                preview = response.read(MAX_PREVIEW + 1)
                if not 1 <= count <= MAX_PAGES or not 0 < len(preview) <= MAX_PREVIEW:
                    raise FileUnavailable()
                with ZipFile(BytesIO(preview)) as archive:
                    if archive.namelist() != [f"{page}.jpg" for page in range(1, count + 1)]:
                        raise FileUnavailable()
                    if any(item.file_size > MAX_PAGE_BYTES for item in archive.infolist()):
                        raise FileUnavailable()
                return count, preview
        except (OSError, ValueError, HTTPException, BadZipFile):
            raise FileUnavailable() from None
        finally:
            connection.close()


class FileStorage:
    def __init__(self, keys, store, parser):
        self.keys, self.store, self.parser = keys, store, parser

    @staticmethod
    def context(row: dict) -> dict[str, str]:
        return FieldCrypto.context(row["insurer_id"], row["id"], "report-file")

    def generate(self, row: dict) -> tuple[dict, bytes]:
        key = self.keys.generate(row["insurer_id"], self.context(row))
        if len(key.plaintext) != 32:
            raise FileUnavailable()
        return {"v": VERSION, "wrapped": key.wrapped, "key_id": key.key_id,
                "key_version": key.key_version}, key.plaintext

    def key(self, row: dict) -> bytes:
        try:
            envelope = row["envelope"]
            if envelope["v"] != VERSION:
                raise ValueError()
            key = self.keys.unwrap(row["insurer_id"], self.context(row), envelope["wrapped"],
                                   envelope["key_id"], envelope["key_version"])
            if len(key) != 32:
                raise ValueError()
            return key
        except (TypeError, KeyError, ValueError, CryptographyUnavailable):
            raise FileUnavailable() from None

    def write(self, row: dict, key: bytes, part: str, data: bytes):
        nonce = os.urandom(12)
        protected = AESGCM(key).encrypt(nonce, data, FieldCrypto.associated(self.context(row), part))
        self.store.put(row["object_id"] + "/" + part, nonce + protected)

    def read(self, row: dict, key: bytes, part: str) -> bytes:
        limit = MAX_PREVIEW if part == "preview" else row["byte_size"]
        data = self.store.get(row["object_id"] + "/" + part, limit + 28)
        try:
            plaintext = AESGCM(key).decrypt(data[:12], data[12:], FieldCrypto.associated(self.context(row), part))
        except (ValueError, InvalidTag):
            raise FileUnavailable() from None
        if part == "original" and (len(plaintext) != row["byte_size"] or
                                   hashlib.sha256(plaintext).hexdigest() != row["content_sha256"]):
            raise FileUnavailable()
        return plaintext

    def delete(self, row: dict):
        self.store.delete(row["object_id"] + "/original")
        self.store.delete(row["object_id"] + "/preview")


def watermark(preview: bytes, page: int, login: str, viewed_at: str) -> bytes:
    try:
        with ZipFile(BytesIO(preview)) as archive:
            member = archive.getinfo(f"{page}.jpg")
            if member.file_size > MAX_PAGE_BYTES:
                raise ValueError()
            with Image.open(BytesIO(archive.read(member)), formats=["JPEG"]) as image:
                if max(image.size) > 1600:
                    raise ValueError()
                picture = image.convert("RGB")
    except (ValueError, BadZipFile, OSError, KeyError):
        raise FileUnavailable() from None
    # A minimum canvas width keeps the complete stamp legible on narrow scans.
    if picture.width < 360 or picture.height < 100:
        resized = Image.new("RGB", (max(360, picture.width), max(100, picture.height)), "white")
        resized.paste(picture, ((resized.width - picture.width) // 2, 0))
        picture = resized
    font = ImageFont.load_default(size=max(12, min(22, picture.width // 36)))
    draw = ImageDraw.Draw(picture)
    stamp = "\n".join([login[index:index + 32] for index in range(0, len(login), 32)] + [viewed_at])
    for y in range(0, picture.height - font.size * 3, max(font.size * 4, picture.height // 5)):
        draw.multiline_text((8, y), stamp, font=font, fill="#4E5969", stroke_width=1, stroke_fill="white")
    result = BytesIO()
    picture.save(result, format="JPEG", quality=86)
    return result.getvalue()


def configured_storage() -> FileStorage | None:
    bucket = os.getenv("REPORT_OSS_BUCKET")
    configured = os.getenv("REPORT_FILE_KMS_KEYS")
    if not bucket and not configured:
        return None
    from alibabacloud_oss_v2 import config, credentials

    try:
        required = ("FIELD_KMS_ENDPOINT", "FIELD_KMS_REGION", "REPORT_PARSER_SOCKET", "REPORT_OSS_REGION",
                    "REPORT_OSS_ACCESS_KEY_ID", "REPORT_OSS_ACCESS_KEY_SECRET", "REPORT_OSS_SECURITY_TOKEN",
                    "ALIBABA_CLOUD_ACCESS_KEY_ID", "ALIBABA_CLOUD_ACCESS_KEY_SECRET", "ALIBABA_CLOUD_SECURITY_TOKEN")
        if any(not os.getenv(name) for name in required):
            raise ValueError()
        keys = {UUID(scope): value for scope, value in json.loads(configured or "{}").items()}
        other_keys = set(json.loads(os.getenv("FIELD_KMS_KEYS") or "{}").values())
        other_keys.add(os.getenv("AUTH_KMS_KEY_ID"))
        if (not bucket or not keys or AUTH_SCOPE in keys or not all(
            isinstance(value, str) and value.strip() for value in keys.values()
        ) or len(set(keys.values())) != len(keys) or other_keys.intersection(keys.values())):
            raise ValueError()
        ca = os.getenv("FIELD_KMS_CA")
        if ca:
            from pathlib import Path

            ca = Path(ca).read_text(encoding="ascii")
        kms = AliyunKms(os.environ["FIELD_KMS_ENDPOINT"], os.environ["FIELD_KMS_REGION"], keys, ca)
        oss = config.Config(
            region=os.environ["REPORT_OSS_REGION"], use_internal_endpoint=True,
            connect_timeout=3, readwrite_timeout=15, retry_max_attempts=1,
            credentials_provider=credentials.StaticCredentialsProvider(
                os.environ["REPORT_OSS_ACCESS_KEY_ID"], os.environ["REPORT_OSS_ACCESS_KEY_SECRET"],
                os.environ["REPORT_OSS_SECURITY_TOKEN"],
            ),
        )
        parser = Parser(os.environ["REPORT_PARSER_SOCKET"])
        return FileStorage(kms, OssStore(oss, bucket), parser)
    except (KeyError, OSError, TypeError, ValueError, AttributeError):
        raise RuntimeError("Incomplete or overlapping report file security configuration") from None
