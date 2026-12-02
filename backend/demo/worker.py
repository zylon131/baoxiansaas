import hashlib
import os
import sys
from subprocess import DEVNULL, PIPE, TimeoutExpired, run

import uvicorn

from app.reports import file_parser
from app.reports.file_storage import FileUnavailable, InvalidFile, MAX_FILE, MAX_PREVIEW
from demo.entrypoint import SAMPLE


def preview(data, mime):
    try:
        result = run([sys.executable, "-m", "demo.worker", mime], input=data, timeout=15, stdout=PIPE, stderr=DEVNULL)
    except (OSError, TimeoutExpired):
        raise FileUnavailable() from None
    if result.returncode == 2:
        raise InvalidFile()
    if result.returncode != 0 or not 2 <= len(result.stdout) <= MAX_PREVIEW + 1:
        raise FileUnavailable()
    return result.stdout[0], result.stdout[1:]


def render_sample(mime):
    digest = hashlib.sha256(SAMPLE.read_bytes()).digest()

    def check_sample(data):
        if hashlib.sha256(data).digest() != digest:
            raise InvalidFile()

    file_parser.scan = check_sample
    try:
        count, data = file_parser.render(sys.stdin.buffer.read(MAX_FILE), mime)
    except InvalidFile:
        sys.exit(2)
    sys.stdout.buffer.write(bytes([count]) + data)


if __name__ == "__main__":
    if os.getenv("DEMO_DATA_ONLY") != "yes":
        raise RuntimeError("Synthetic parser is restricted to the demo deployment")
    if len(sys.argv) == 2:
        render_sample(sys.argv[1])
    else:
        file_parser.parse_subprocess = preview
        uvicorn.run(file_parser.app, uds=os.environ["REPORT_PARSER_SOCKET"], access_log=False, limit_concurrency=3)
