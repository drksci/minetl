import datetime as dt
import ssl
import subprocess

import pytest

from ama import config

HOST = "geology.data.nt.gov.au"


def test_pin_applies_to_exactly_one_host():
    assert config.tls_context(f"https://{HOST}/geoserver/ows") is not None
    for other in (
        "https://services.ga.gov.au/x",
        "https://geoscience.nt.gov.au/x",
        f"https://x.{HOST}/",
        "https://example.com/",
    ):
        assert config.tls_context(other) is None, other


def test_context_keeps_verification_on():
    ctx = config.tls_context(f"https://{HOST}/")
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_pinned_files_exist_are_intermediates_and_not_near_expiry():
    files = config.extra_cas(HOST)
    assert files
    for f in files:
        assert f.exists(), f
        out = subprocess.run(
            ["openssl", "x509", "-in", str(f), "-noout", "-enddate", "-ext", "basicConstraints"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "CA:TRUE" in out
        end = dt.datetime.strptime(out.split("notAfter=")[1].splitlines()[0], "%b %d %H:%M:%S %Y %Z")
        assert end - dt.datetime.utcnow() > dt.timedelta(days=30), f"{f.name} expires {end}: replace it"
