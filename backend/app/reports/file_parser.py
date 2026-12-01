import asyncio
import logging
import os
import sys
from contextlib import closing
from io import BytesIO
from math import isfinite
from subprocess import DEVNULL, PIPE, TimeoutExpired, run
from zipfile import ZipFile

import pypdfium2 as pdfium
from fastapi import FastAPI, Request, Response
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from app.reports.file_storage import MAX_FILE, MAX_PAGE_BYTES, MAX_PAGES, MAX_PREVIEW, FileUnavailable, InvalidFile, media_type

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
slots = asyncio.Semaphore(1)
logger = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = 40_000_000


def scan(data: bytes):
    try:
        result = run([
            "clamscan", "--database=/signatures", "--tempdir=/tmp", "--no-summary",
            "--fail-if-cvd-older-than=3", "--official-db-only=yes", "--alert-exceeds-max=yes", "--alert-encrypted=yes",
            "--max-filesize=30M", "--max-scansize=120M", "-",
        ], input=data, stdout=DEVNULL, stderr=DEVNULL, timeout=40, check=False)
    except (OSError, TimeoutExpired):
        raise FileUnavailable() from None
    if result.returncode == 1:
        raise InvalidFile()
    if result.returncode != 0:
        raise FileUnavailable()


def jpeg(source: Image.Image) -> bytes:
    oriented = ImageOps.exif_transpose(source)
    oriented.thumbnail((1600, 1600))
    picture = Image.new("RGB", oriented.size, "white")
    if "A" in oriented.getbands() or "transparency" in oriented.info:
        alpha = oriented.convert("RGBA")
        picture.paste(alpha, mask=alpha.getchannel("A"))
    else:
        picture.paste(oriented.convert("RGB"))
    encoded = BytesIO()
    picture.save(encoded, format="JPEG", quality=82)
    if encoded.tell() > MAX_PAGE_BYTES:
        raise InvalidFile()
    return encoded.getvalue()


def rasterize_pdf(data: bytes):
    with pdfium.PdfDocument(data) as document:
        if not 1 <= len(document) <= MAX_PAGES:
            raise InvalidFile()
        for index in range(len(document)):
            with closing(document[index]) as page:
                width, height = page.get_size()
                if not isfinite(width + height) or min(width, height) <= 0:
                    raise InvalidFile()
                with closing(page.render(scale=min(1600 / max(width, height), 2.5), draw_annots=True)) as image:
                    yield jpeg(image.to_pil())


def render(data: bytes, mime: str):
    if media_type(data) != mime:
        raise InvalidFile()
    scan(data)
    archive = BytesIO()
    try:
        with ZipFile(archive, "w") as output:
            if mime == "application/pdf":
                count = 0
                for count, page in enumerate(rasterize_pdf(data), start=1):
                    output.writestr(f"{count}.jpg", page)
                    if archive.tell() > MAX_PREVIEW:
                        raise InvalidFile()
            else:
                kind = "JPEG" if mime == "image/jpeg" else "PNG"
                with Image.open(BytesIO(data), formats=[kind]) as picture:
                    if picture.width * picture.height > Image.MAX_IMAGE_PIXELS or picture.n_frames != 1:
                        raise InvalidFile()
                    output.writestr("1.jpg", jpeg(picture))
                count = 1
        if archive.tell() > MAX_PREVIEW:
            raise InvalidFile()
    except (OSError, ValueError, pdfium.PdfiumError, Image.DecompressionBombError, OverflowError):
        raise InvalidFile() from None
    return count, archive.getvalue()


def parse_subprocess(data: bytes, mime: str):
    try:
        result = run([sys.executable, "-m", "app.reports.file_parser", mime], input=data, stdout=PIPE,
                     stderr=DEVNULL, timeout=70, check=False)
    except (TimeoutExpired, OSError):
        raise FileUnavailable() from None
    if result.returncode == 2:
        raise InvalidFile()
    if result.returncode != 0 or not 2 <= len(result.stdout) <= MAX_PREVIEW + 1:
        raise FileUnavailable()
    return result.stdout[0], result.stdout[1:]


@app.post("/render")
async def process(request: Request):
    async with slots:
        try:
            body = BytesIO()
            async with asyncio.timeout(30):
                async for chunk in request.stream():
                    if body.tell() + len(chunk) > MAX_FILE:
                        raise InvalidFile()
                    body.write(chunk)
            count, output = await run_in_threadpool(parse_subprocess, body.getvalue(), request.headers.get("content-type", ""))
        except InvalidFile:
            return Response(status_code=422)
        except (FileUnavailable, TimeoutError):
            logger.error("file scan or render unavailable")
            return Response(status_code=503)
    return Response(output, media_type="application/zip", headers={"X-Page-Count": str(count)})


if __name__ == "__main__":
    if len(sys.argv) == 2:
        try:
            count, preview = render(sys.stdin.buffer.read(MAX_FILE + 1), sys.argv[1])
        except InvalidFile:
            sys.exit(2)
        except FileUnavailable:
            sys.exit(3)
        sys.stdout.buffer.write(bytes([count]) + preview)
        sys.exit(0)
    import uvicorn

    uvicorn.run(app, uds=os.environ["REPORT_PARSER_SOCKET"], access_log=False, limit_concurrency=3)
