"""Run minetl three times on made-up registers, and see what each run asks for."""

import hashlib
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

HERE = Path(__file__).resolve().parents[1]
REGISTERS = {
    f"xx_register_{letter}": [f"{n},Mine {letter}{n},{20 + n % 80}" for n in range(500)]
    for letter in "abc"
}
ENTRY = """\
{source}:
  title: A made-up register
  publisher: Example Geological Survey
  country: XX
  url: "http://127.0.0.1:{port}/{source}.csv"
  kind: file
  options: {{format: csv}}
  cadence: always
  licence: CC-BY-4.0
  redistribute: yes
  role: primary
  status: active
"""


class Publisher(BaseHTTPRequestHandler):
    """Names each version of a file, and answers 304 to a caller that has it already."""

    answers: ClassVar[list[int]] = []

    def do_GET(self) -> None:
        body = "\n".join(["id,name,depth_m", *REGISTERS[Path(self.path).stem]]).encode()
        tag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
        known = self.headers.get("If-None-Match") == tag
        self.send_response(304 if known else 200)
        self.send_header("ETag", tag)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", "0" if known else str(len(body)))
        self.end_headers()
        self.wfile.write(b"" if known else body)
        self.answers.append(304 if known else 200)

    def log_message(self, *_: object) -> None:
        pass


def no_sources(folder: str, names: list[str]) -> list[str]:
    return names if Path(folder).name == "sources" else []


def run(work: Path, title: str) -> None:
    tables = {p: p.stat().st_mtime_ns for p in work.glob("store/tables/**/*.parquet")}
    Publisher.answers.clear()
    options = [
        "--no-publish",
        "--store",
        f"file://{work}/store",
        "--catalog",
        f"{work}/catalog",
        "--work",
        f"{work}/work",
    ]
    done = subprocess.run(
        [sys.executable, "-m", "minetl.runner", "run", *options],
        capture_output=True,
        text=True,
        cwd=HERE,
    )
    if done.returncode:
        sys.exit(done.stdout + done.stderr)
    made = [
        p
        for p in work.glob("store/tables/**/*.parquet")
        if tables.get(p) != p.stat().st_mtime_ns
    ]
    asked = Publisher.answers
    new, same = asked.count(200), asked.count(304)
    print(f"{title:16}{len(asked):9}{new:11}{same:11}{len(made):13}")


with tempfile.TemporaryDirectory() as folder:
    work = Path(folder)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Publisher)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shutil.copytree(HERE / "catalog", work / "catalog", ignore=no_sources)
    entries = [
        ENTRY.format(source=source, port=server.server_port) for source in REGISTERS
    ]
    (work / "catalog/sources/xx.yaml").write_text("".join(entries))

    print(
        f"{'':16}{'requests':>9}{'downloads':>11}{'unchanged':>11}{'tables made':>13}"
    )
    run(work, "first load")
    run(work, "nothing changed")
    REGISTERS["xx_register_b"][41] = "41,Mine b41,97"
    run(work, "one row changed")
