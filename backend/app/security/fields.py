import base64
from dataclasses import dataclass
import json
import logging
import os
import re
from typing import Protocol
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger(__name__)
VERSION = 1
AUTH_SCOPE = UUID(int=0)


class CryptographyUnavailable(Exception):
    pass


@dataclass(frozen=True)
class DataKey:
    plaintext: bytes
    wrapped: str
    key_id: str
    key_version: str


class KeyProvider(Protocol):
    def generate(self, scope: UUID, context: dict[str, str]) -> DataKey: ...
    def unwrap(self, scope: UUID, context: dict[str, str], wrapped: str, key_id: str, version: str) -> bytes: ...


class FieldCrypto:
    def __init__(self, keys: KeyProvider):
        self.keys = keys

    @staticmethod
    def context(scope: UUID, record: UUID, purpose: str) -> dict[str, str]:
        return {"org": str(scope), "record": str(record), "purpose": purpose, "version": str(VERSION)}

    @staticmethod
    def associated(context: dict[str, str], field: str) -> bytes:
        return json.dumps({**context, "field": field}, sort_keys=True, separators=(",", ":")).encode("ascii")

    def seal(self, scope: UUID, record: UUID, purpose: str, values: dict[str, str | None]) -> dict:
        context = self.context(scope, record, purpose)
        context["fields"] = ",".join(sorted(field for field, value in values.items() if value is not None))
        key = self.keys.generate(scope, context)
        if len(key.plaintext) != 32:
            raise CryptographyUnavailable()
        cipher = AESGCM(key.plaintext)
        fields = {}
        for field, value in values.items():
            if value is not None:
                nonce = os.urandom(12)
                ciphertext = cipher.encrypt(nonce, value.encode("utf-8"), self.associated(context, field))
                fields[field] = base64.b64encode(nonce + ciphertext).decode("ascii")
        return {"v": VERSION, "key_id": key.key_id, "key_version": key.key_version, "wrapped": key.wrapped,
                "fields": fields}

    def open(self, scope: UUID, record: UUID, purpose: str, envelope: dict, allowed: tuple[str, ...]) -> dict:
        try:
            if envelope["v"] != VERSION:
                raise ValueError("Unknown encrypted record format")
            context = self.context(scope, record, purpose)
            context["fields"] = ",".join(sorted(envelope["fields"]))
            plaintext = self.keys.unwrap(scope, context, envelope["wrapped"], envelope["key_id"], envelope["key_version"])
            if len(plaintext) != 32:
                raise ValueError("Invalid data key length")
            cipher = AESGCM(plaintext)
            result = {}
            for field in allowed:
                if field in envelope["fields"]:
                    data = base64.b64decode(envelope["fields"][field], validate=True)
                    result[field] = cipher.decrypt(data[:12], data[12:], self.associated(context, field)).decode("utf-8")
            return result
        except (ValueError, InvalidTag, KeyError, TypeError):
            raise CryptographyUnavailable() from None

    def totp_seed(self, account: UUID, data: bytes) -> str:
        try:
            envelope = json.loads(data)
            return self.open(AUTH_SCOPE, account, "totp", envelope, ("seed",))["seed"]
        except (ValueError, KeyError):
            raise CryptographyUnavailable() from None


class AliyunKms:
    def __init__(self, endpoint: str, region: str, keys: dict[UUID, str], ca: str | None):
        from alibabacloud_kms20160120.client import Client
        from alibabacloud_tea_openapi.utils_models import Config
        from darabonba.runtime import RuntimeOptions

        self.client = Client(Config(
            endpoint=endpoint, region_id=region, protocol="HTTPS", type="sts",
            access_key_id=os.environ["ALIBABA_CLOUD_ACCESS_KEY_ID"],
            access_key_secret=os.environ["ALIBABA_CLOUD_ACCESS_KEY_SECRET"],
            security_token=os.environ["ALIBABA_CLOUD_SECURITY_TOKEN"],
        ))
        self.runtime = RuntimeOptions(connect_timeout=2500, read_timeout=5000, autoretry=False, ca=ca)
        self.keys = keys

    def key_id(self, scope: UUID) -> str:
        key_id = self.keys.get(scope)
        if key_id is None:
            raise CryptographyUnavailable()
        return key_id

    def generate(self, scope: UUID, context: dict[str, str]) -> DataKey:
        from alibabacloud_kms20160120.models import GenerateDataKeyRequest

        key_id = self.key_id(scope)
        try:
            response = self.client.generate_data_key_with_options(
                GenerateDataKeyRequest(key_id=key_id, key_spec="AES_256", encryption_context=context),
                self.runtime,
            ).body
            if response.key_id != key_id or not response.key_version_id or not response.ciphertext_blob:
                raise ValueError("Unexpected data-key response")
            logger.info("kms generate request_id=%s", response.request_id)
            return DataKey(base64.b64decode(response.plaintext, validate=True),
                           response.ciphertext_blob, response.key_id, response.key_version_id)
        except Exception:
            raise CryptographyUnavailable() from None

    def unwrap(self, scope: UUID, context: dict[str, str], wrapped: str, key_id: str, version: str) -> bytes:
        from alibabacloud_kms20160120.models import DecryptRequest

        if key_id != self.key_id(scope):
            raise CryptographyUnavailable()
        try:
            response = self.client.decrypt_with_options(
                DecryptRequest(ciphertext_blob=wrapped, encryption_context=context), self.runtime,
            ).body
            if response.key_id != key_id or response.key_version_id != version:
                raise ValueError("Unexpected key identity")
            logger.info("kms unwrap request_id=%s", response.request_id)
            return base64.b64decode(response.plaintext, validate=True)
        except Exception:
            raise CryptographyUnavailable() from None


def configured_fields() -> tuple[FieldCrypto | None, bool]:
    endpoint = os.getenv("FIELD_KMS_ENDPOINT")
    region = os.getenv("FIELD_KMS_REGION")
    configured = os.getenv("FIELD_KMS_KEYS")
    auth_key = os.getenv("AUTH_KMS_KEY_ID")
    if not any((endpoint, region, configured, auth_key)):
        return None, False

    credential_names = ("ALIBABA_CLOUD_ACCESS_KEY_ID", "ALIBABA_CLOUD_ACCESS_KEY_SECRET",
                        "ALIBABA_CLOUD_SECURITY_TOKEN")
    if (not endpoint or not re.fullmatch(r"[A-Za-z0-9.-]+", endpoint) or not region
            or any(not os.getenv(name) for name in credential_names)):
        raise RuntimeError("Incomplete isolated KMS configuration")
    try:
        keys = {UUID(scope): key for scope, key in json.loads(configured or "{}").items()}
        if AUTH_SCOPE in keys:
            raise ValueError()
        if auth_key:
            keys[AUTH_SCOPE] = auth_key
        if not keys or any(not isinstance(key, str) or not key.strip() for key in keys.values()):
            raise ValueError()
        if len(set(keys.values())) != len(keys):
            raise ValueError()
    except (ValueError, AttributeError, TypeError):
        raise RuntimeError("Invalid isolated KMS key map") from None
    ca_path = os.getenv("FIELD_KMS_CA")
    if ca_path:
        from pathlib import Path

        ca = Path(ca_path).read_text(encoding="ascii")
    else:
        ca = None
    return FieldCrypto(AliyunKms(endpoint, region, keys, ca)), bool(auth_key)
