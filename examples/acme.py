"""Collect the haunted houses of Acme County from the three offices that list them.

Run it, change a file in `examples/acme`, and run it again.
"""

import hashlib
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
COUNTY = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "examples/acme"
WORK = COUNTY / "out"
OFFICES = {
    "town_hall": "csv",
    "tourist_board": "geojson",
    "ghost_society": "csv",
}

# %% Settings
# This is all minetl needs to know about an office: an address, a format, how often to
# look and the licence. No code is written for any of them.
ENTRY = """\
xx_{office}:
  title: Haunted houses, by the {name}
  publisher: "{name}, Acme County"
  country: XX
  url: "http://127.0.0.1:{port}/{office}.{form}"
  kind: file
  options: {{format: {form}}}
  cadence: always
  licence: CC-BY-4.0
  redistribute: yes
  role: primary
  status: active
"""


# %% Offices
# The three offices, played by a small web server on your own computer. Like a good
# publisher, it names each version of a file, and answers "304 Not Modified" to a caller
# that has it already.
class Office(BaseHTTPRequestHandler):
    answers: ClassVar[dict[str, str]] = {}

    def do_GET(self) -> None:
        body = (COUNTY / Path(self.path).name).read_bytes()
        tag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
        known = self.headers.get("If-None-Match") == tag
        self.send_response(304 if known else 200)
        self.send_header("ETag", tag)
        self.send_header("Content-Length", "0" if known else str(len(body)))
        self.end_headers()
        self.wfile.write(b"" if known else body)
        self.answers[Path(self.path).stem] = "not changed" if known else "downloaded"

    def log_message(self, *_: object) -> None:
        pass


# %% Run
# The same command that runs minetl anywhere. Everything it keeps goes into one folder,
# and `--no-publish` keeps it on this computer.
def run(port: int) -> None:
    sources = WORK / "catalog/sources"
    if not sources.exists():
        only = shutil.ignore_patterns("*.yaml")
        shutil.copytree(ROOT / "catalog", WORK / "catalog", dirs_exist_ok=True)
        shutil.rmtree(sources)
        shutil.copytree(ROOT / "catalog/sources", sources, ignore=only)
    entries = [
        ENTRY.format(
            office=office, form=form, port=port, name=office.replace("_", " ").title()
        )
        for office, form in OFFICES.items()
    ]
    (sources / "xx.yaml").write_text("".join(entries))
    command = [sys.executable, "-m", "minetl.runner", "run", "--no-publish"]
    folders = ["--store", f"file://{WORK}/store", "--catalog", f"{WORK}/catalog"]
    done = subprocess.run(
        [*command, *folders, "--work", f"{WORK}/work"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if done.returncode:
        sys.exit(done.stdout + done.stderr)


# %% Result
# One table for each office, in that office's own words, and how many versions of it are
# kept. Nothing is renamed, corrected or joined yet.
server = ThreadingHTTPServer(("127.0.0.1", 8765), Office)
threading.Thread(target=server.serve_forever, daemon=True).start()
run(server.server_port)
for office in OFFICES:
    versions = len(list(WORK.glob(f"store/snapshots/xx_{office}/*.json")))
    print(f"{office}: {Office.answers[office]}, {versions} kept")
    for part in sorted(WORK.glob(f"store/tables/xx_{office}/**/*.parquet")):
        for row in pq.read_table(part).to_pylist():
            words = {
                k: v for k, v in row.items() if "minetl" not in k and "geom" not in k
            }
            print(
                "   ", " | ".join("-" if v is None else str(v) for v in words.values())
            )
