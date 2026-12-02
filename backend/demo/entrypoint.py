import base64
import hashlib
import hmac
import os
import re
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.responses import JSONResponse
from sqlalchemy.engine import make_url

from app.main import create_app
from app.reports.file_storage import FileStorage, FileUnavailable, Parser
from app.security.fields import CryptographyUnavailable, DataKey, FieldCrypto

SAMPLE = Path("/demo/sample.pdf")
OBJECT = re.compile(r"reports/[0-9a-f-]{36}/[0-9a-f-]{36}/(?:original|preview)")


def require_demo_database(name):
    url = make_url(os.environ[name])
    if os.getenv("DEMO_DATA_ONLY") != "yes" or url.database != "investigation_demo" or url.host != "database":
        raise RuntimeError("Demo code requires the isolated Compose demo database")


class DemoKeyProvider:
    def __init__(self, purpose):
        self.purpose = purpose
        self.seed = base64.b64decode(os.environ["DEMO_" + purpose.upper() + "_KEY"], validate=True)
        if len(self.seed) != 32:
            raise RuntimeError("Malformed test encryption key")

    def key_id(self, scope):
        return f"demo-{self.purpose}-{scope}"

    def cipher(self, scope):
        return AESGCM(hmac.digest(self.seed, scope.bytes, "sha256"))

    def generate(self, scope, context):
        plaintext = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(12)
        wrapped = self.cipher(scope).encrypt(nonce, plaintext, FieldCrypto.associated(context, "demo-wrap"))
        return DataKey(plaintext, base64.b64encode(nonce + wrapped).decode("ascii"), self.key_id(scope), "1")

    def unwrap(self, scope, context, wrapped, key_id, version):
        if key_id != self.key_id(scope) or version != "1":
            raise CryptographyUnavailable()
        try:
            data = base64.b64decode(wrapped, validate=True)
            return self.cipher(scope).decrypt(data[:12], data[12:], FieldCrypto.associated(context, "demo-wrap"))
        except (ValueError, InvalidTag):
            raise CryptographyUnavailable() from None


class DemoObjects:
    root = Path("/var/lib/demo-objects")

    def path(self, key):
        if not OBJECT.fullmatch(key):
            raise FileUnavailable()
        return self.root / key

    def put(self, key, data):
        path = self.path(key)
        temporary = None
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
            temporary.replace(path)
        except OSError:
            raise FileUnavailable() from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def get(self, key, limit):
        try:
            with self.path(key).open("rb") as stream:
                data = stream.read(limit + 1)
        except OSError:
            raise FileUnavailable() from None
        if len(data) > limit:
            raise FileUnavailable()
        return data

    def delete(self, key):
        try:
            self.path(key).unlink(missing_ok=True)
        except OSError:
            raise FileUnavailable() from None


class SampleRequired(Exception):
    pass


class DemoFileStorage(FileStorage):
    def __init__(self, sample_digest, keys, store, parser):
        super().__init__(keys, store, parser)
        self.sample_digest = sample_digest

    def generate(self, row):
        if row["content_sha256"] != self.sample_digest:
            raise SampleRequired()
        return super().generate(row)


def create_demo_app():
    require_demo_database("DATABASE_URL")
    app = create_app()
    if app.state.fields is not None or app.state.file_storage is not None:
        raise RuntimeError("Demo and cloud configuration must use separate deployments")
    app.state.fields = FieldCrypto(DemoKeyProvider("field"))
    app.state.file_storage = DemoFileStorage(hashlib.sha256(SAMPLE.read_bytes()).hexdigest(),
                                             DemoKeyProvider("file"), DemoObjects(),
                                             Parser(os.environ["REPORT_PARSER_SOCKET"]))
    app.state.demo_sample_url = "/demo/sample.pdf"

    @app.exception_handler(SampleRequired)
    def sample_required(request, exc):
        return JSONResponse({"detail": "验收环境只接受随附的虚构 PDF，请下载原始样本后重新选择。"}, status_code=422)

    return app
