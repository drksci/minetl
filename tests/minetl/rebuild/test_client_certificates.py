"""An intermediate certificate that `fetch.yaml` lists for a host completes the chain of that host alone (D70, D179).

The servers are local, with certificates made for the test: a root, an intermediate it signed, and a server
certificate the intermediate signed. A server whose chain is incomplete sends the last one alone."""

from __future__ import annotations

import hashlib
import re
import shutil
import ssl
import subprocess
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import certifi
import pytest

from minetl.connectors.ports import Backoff
from minetl.core.errors import CertificateError
from minetl.core.http import FetchConfig
from minetl.jobs.wiring import load_fetch_config
from minetl.runner.__main__ import _client  # pyright: ignore[reportPrivateUsage]
from minetl.services.http import Client

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
CA = "basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n"
SIGNED = "authorityKeyIdentifier=keyid\n"
SERVER = (
    "basicConstraints=CA:FALSE\nsubjectKeyIdentifier=hash\nextendedKeyUsage=serverAuth\n"
    "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
)
PAST = """[ca]
default_ca = past
[past]
database = index.txt
new_certs_dir = .
serial = serial.txt
default_md = sha256
policy = any
[any]
commonName = supplied
"""
Serve = Callable[..., str]


@pytest.fixture(scope="module")
def certs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("openssl") is None:
        pytest.fail("the test makes its certificates with openssl")
    folder = tmp_path_factory.mktemp("certs")

    def openssl(*words: str) -> None:
        subprocess.run(["openssl", *words], cwd=folder, check=True, capture_output=True)

    def certificate(name: str, signer: str | None, extensions: str) -> None:
        (folder / f"{name}.ext").write_text(extensions)
        openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key", "-out", f"{name}.csr",
                "-subj", f"/CN={name}")  # fmt: skip
        by = ["-signkey", f"{name}.key"]
        if signer:
            by = ["-CA", f"{signer}.pem", "-CAkey", f"{signer}.key", "-CAcreateserial"]
        openssl("x509", "-req", "-sha256", "-in", f"{name}.csr", *by, "-days", "30", "-extfile", f"{name}.ext",
                "-out", f"{name}.pem")  # fmt: skip

    certificate("root", None, CA)
    certificate("intermediate", "root", CA + SIGNED)
    certificate("other", "root", CA + SIGNED)
    certificate("server", "intermediate", SERVER + SIGNED)
    certificate("expired", "intermediate", SERVER + SIGNED)
    (folder / "ca.cnf").write_text(PAST)  # `x509` signs only from now on
    (folder / "index.txt").touch()
    (folder / "serial.txt").write_text("01\n")
    openssl("ca", "-batch", "-notext", "-config", "ca.cnf", "-cert", "intermediate.pem", "-keyfile", "intermediate.key",
            "-startdate", "20200101000000Z", "-enddate", "20200201000000Z", "-extfile", "expired.ext",
            "-in", "expired.csr", "-out", "expired.pem")  # fmt: skip
    certificate(
        "elsewhere", "intermediate", SERVER.replace("DNS:localhost,IP:127.0.0.1", "DNS:elsewhere.test") + SIGNED
    )
    whole = (folder / "server.pem").read_text() + (folder / "intermediate.pem").read_text()
    (folder / "whole.pem").write_text(whole)
    return folder


@pytest.fixture
def serve(certs: Path) -> Iterator[Serve]:
    """Start a server that sends one of the certificates, and answers or redirects: its host and port."""
    servers: list[ThreadingHTTPServer] = []

    def start(name: str = "127.0.0.1", *, sends: str = "server", to: str | None = None) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(302 if to else 200)
                if to:
                    self.send_header("Location", f"https://{to}/")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        key = "server" if sends == "whole" else sends
        context.load_cert_chain(certs / f"{sends}.pem", certs / f"{key}.key")
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"{name}:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def client(certs: Path) -> Callable[..., Client]:
    def make(*listed: str, trusts_root: bool = True, gives: str = "intermediate") -> Client:
        """A client to which the root is a public one, and which lists the intermediate for these hosts."""
        return Client(
            retries=0,
            config=FetchConfig(
                host_ca=dict.fromkeys(listed, str(certs / f"{gives}.pem")), default_interval_s=0, ladder=("plain",)
            ),
            ca_files=(str(certs / "root.pem"),) if trusts_root else (),
        )

    return make


def _get(client: Client, host: str) -> bytes:
    return client.get(f"https://{host}/").body


def test_a_listed_host_verifies_and_an_unlisted_one_does_not(serve: Serve, client: Callable[..., Client]) -> None:
    listed, unlisted = serve(), serve()
    asks = client(listed)
    for _ in range(2):  # in turn: what one host is trusted with is never carried to the next
        assert _get(asks, listed) == b"ok"
        with pytest.raises(CertificateError):
            _get(asks, unlisted)


def test_a_redirect_to_an_unlisted_host_does_not_take_the_certificate_along(
    serve: Serve, client: Callable[..., Client]
) -> None:
    listed = serve(to=serve("localhost"))
    with pytest.raises(CertificateError):
        _get(client(listed), listed)


def test_a_redirect_to_an_unlisted_host_that_sends_its_whole_chain_works(
    serve: Serve, client: Callable[..., Client]
) -> None:
    listed = serve(to=serve("localhost", sends="whole"))
    assert _get(client(listed), listed) == b"ok"


def test_a_redirect_to_a_listed_host_uses_its_certificate(serve: Serve, client: Callable[..., Client]) -> None:
    listed = serve("localhost")
    unlisted = serve(sends="whole", to=listed)
    assert _get(client(listed), unlisted) == b"ok"


def test_a_chain_that_ends_at_a_root_in_neither_store_fails_on_a_listed_host(
    serve: Serve, client: Callable[..., Client]
) -> None:
    listed = serve()
    with pytest.raises(CertificateError):
        _get(client(listed, trusts_root=False), listed)


@pytest.mark.parametrize(
    ("sends", "gives", "said"),
    [
        ("server", "other", "unable to get local issuer"),
        ("expired", "intermediate", "has expired"),
        ("elsewhere", "intermediate", "is not valid for"),
    ],
)
def test_a_wrong_certificate_fails_on_a_listed_host(
    sends: str, gives: str, said: str, serve: Serve, client: Callable[..., Client]
) -> None:
    listed = serve(sends=sends)
    with pytest.raises(CertificateError, match=said):
        _get(client(listed, gives=gives), listed)


def test_a_listed_host_alone_has_the_roots_of_certifi_beside_the_machines_own(certs: Path) -> None:
    client = Client(config=FetchConfig(host_ca={"listed.test": str(certs / "intermediate.pem")}))
    listed = client._context("listed.test")  # pyright: ignore[reportPrivateUsage]
    ours = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ours.load_verify_locations(cafile=certifi.where())
    assert listed is not None
    held = {c["serialNumber"] for c in listed.get_ca_certs()}
    assert {c["serialNumber"] for c in ours.get_ca_certs()} <= held
    assert client._context("unlisted.test") is None  # pyright: ignore[reportPrivateUsage]


def test_every_certificate_listed_is_a_file_that_loads_in_both_pipelines() -> None:
    rebuild = _client(CATALOG, Backoff()).config.host_ca
    assert rebuild and rebuild == load_fetch_config(CATALOG).host_ca
    for path in rebuild.values():
        context = ssl.create_default_context()
        context.load_verify_locations(cafile=path)
        assert context.verify_mode is ssl.CERT_REQUIRED


@pytest.mark.parametrize("file", sorted((CATALOG / "certs").glob("*.pem")), ids=lambda file: file.stem)
def test_a_listed_certificate_is_the_one_its_header_describes(file: Path) -> None:
    text = file.read_text()
    said = {name: value.strip() for name, value in re.findall(r"^# (SHA-256|Expires|Source): (.*)$", text, re.M)}
    held = ssl.create_default_context()
    before = {c["serialNumber"] for c in held.get_ca_certs()}
    held.load_verify_locations(cafile=file)
    (certificate,) = [c for c in held.get_ca_certs() if c["serialNumber"] not in before]
    ends = datetime.fromtimestamp(ssl.cert_time_to_seconds(str(certificate["notAfter"])), UTC)
    der = ssl.PEM_cert_to_DER_cert(text[text.index("-----BEGIN") :])
    assert hashlib.sha256(der).hexdigest().upper() == said["SHA-256"].replace(":", "")
    assert f"{ends:%Y-%m-%d %H:%M:%S} UTC" == said["Expires"] and said["Source"]
    assert ends - datetime.now(UTC) > timedelta(days=30), "replace it before it expires"


def test_the_hosts_are_the_ones_the_owner_allowed() -> None:
    assert set(load_fetch_config(CATALOG).host_ca) == {
        "geology.data.nt.gov.au",
        "www.geologyontario.mndm.gov.on.ca",
        "geocatmin.ingemmet.gob.pe",
        "www.onhym.com",
        "mining.onhym.com",
    }, "another host is a question for the owner (D179)"
