"""The source health sweep over a fake network: what each kind of answer is reported as."""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from typer.testing import CliRunner

from minetl.cli import app
from minetl.core.http import FetchConfig
from minetl.jobs.probe import MAX_BYTES, Result, summary, sweep, targets, write_report


class Reply:
    def __init__(self, body: bytes, headers: dict[str, str], status: int = 200) -> None:
        self.status, self.headers, self._body = status, headers, io.BytesIO(body)

    def __enter__(self) -> Reply:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self, amt: int = -1) -> bytes:
        return self._body.read(amt)


def _refuse(url: str, status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, status, "no", email.message.Message(), None)


class Net:
    """Answers by host; keeps what was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self, req: urllib.request.Request, timeout: float) -> Any:
        url = req.full_url
        self.asked.append(url)
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query)
        match parts.netloc:
            case "arcgis.test":
                if parts.path.endswith("/query"):
                    return Reply(json.dumps({"count": 7}).encode(), {})
                layer = {
                    "objectIdField": "objectid",
                    "maxRecordCount": 1000,
                    "editingInfo": {"lastEditDate": 1_700_000_000_000},
                    "fields": [{"name": "objectid", "type": "esriFieldTypeOID"}],
                }
                return Reply(json.dumps(layer).encode(), {"ETag": "x"})
            case "token.test":
                assert query["f"] == ["json"]
                return Reply(b'{"error": {"code": 499, "message": "Token Required"}}', {})
            case "page.test":
                return Reply(b"<html>ok</html>", {"Last-Modified": "Mon, 01 Jan 2024 00:00:00 GMT"})
            case "html.test":
                return Reply(b"<html>a portal, not a service</html>", {})
            case "big.test":
                return Reply(b"a" * (MAX_BYTES + 10), {"ETag": '"v1"'})
            case "no.test":
                raise _refuse(url, 403)
            case "gone.test":
                raise _refuse(url, 404)
            case "slow.test":
                raise TimeoutError("timed out")
            case "bot.test":
                return Reply(b"<html><title>Just a moment...</title></html>", {})
            case _:
                raise urllib.error.URLError("[Errno 8] nodename nor servname provided")


def _entry(source_id: str, host: str, kind: str = "html", extra: str = "") -> str:
    return (
        f"{source_id}:\n  country: AU\n  kind: {kind}\n  url: https://{host}/s\n"
        f"  licence: CC-BY-4.0\n  redistribute: true\n{extra}"
    )


def _catalog(tmp_path: Path) -> Path:
    (tmp_path / "sources").mkdir()
    (tmp_path / "enrich" / "sources").mkdir(parents=True)
    (tmp_path / "sources" / "au.yaml").write_text(
        _entry("au_a", "arcgis.test", "arcgis")
        + _entry("au_b", "big.test", "file", "  options: {format: csv}\n")
        + _entry("au_c", "no.test")
        + _entry("au_d", "gone.test")
        + _entry("au_e", "slow.test")
        + _entry("au_f", "token.test", "arcgis")
        + _entry("au_g", "page.test", "file", "  options: {format: csv, refresh: cadence}\n")
        + _entry("au_j", "html.test", "arcgis")
        + _entry("au_k", "monthly.test/{yyyy}", "file")
    )
    (tmp_path / "enrich" / "sources" / "au.yaml").write_text(
        _entry("au_h", "bot.test") + _entry("au_i", "nowhere.test", "api")
    )
    return tmp_path


def _run(tmp_path: Path, net: Net, **kwargs: Any) -> dict[str, Result]:
    entries = targets(_catalog(tmp_path), country="au", enrich=True)
    config = FetchConfig(default_interval_s=0.0)
    results = sweep(entries, config=config, staging_root=tmp_path / "ops", opener=net, sleep=lambda _: None, **kwargs)
    return {r.id: r for r in results}


def test_each_answer_is_reported_as_what_it_is(tmp_path: Path) -> None:
    got = _run(tmp_path, Net())
    assert {k: (r.status, r.error_class) for k, r in got.items()} == {
        "au_a": ("ok", ""),
        "au_b": ("ok", ""),
        "au_c": ("refused", "http_403"),
        "au_d": ("down", "http_404"),
        "au_e": ("timeout", "timeout"),
        "au_f": ("refused", "token_required_499"),
        "au_g": ("ok", ""),
        "au_h": ("refused", "bot_challenge"),
        "au_i": ("down", "dns"),
        "au_j": ("unreadable", "not_json"),
        "au_k": ("unreadable", "templated_url"),
    }
    assert (got["au_a"].method, got["au_a"].count, got["au_a"].change_signal) == ("connector", 7, "lastEditDate")
    assert got["au_b"].change_signal == "ETag"  # read from the headers although the body passed the cap
    assert (got["au_g"].method, got["au_g"].change_signal) == ("url", "Last-Modified")
    assert (got["au_c"].reachable, got["au_c"].http_status, got["au_a"].redistribute) == (False, 403, "true")


def test_only_down_and_timeout_are_asked_again(tmp_path: Path) -> None:
    net = Net()
    got = _run(tmp_path, net, retry_delay=0.0)
    asked = {host: sum(host in url for url in net.asked) for host in ("no.test", "gone.test", "slow.test")}
    assert asked == {"no.test": 1, "gone.test": 2, "slow.test": 2}
    assert (got["au_c"].attempts, got["au_e"].attempts) == (1, 2)


def test_report_and_summary(tmp_path: Path) -> None:
    results = list(_run(tmp_path, Net(), retry_delay=None).values())
    parquet, table = write_report(results, tmp_path / "probe", "r")
    assert pq.read_table(parquet).num_rows == len(results) == 11  # pyright: ignore[reportUnknownMemberType]
    assert len(table.read_text().splitlines()) == 12
    assert summary(results)[0].split() == ["all", "n=11", "ok=3", "unreadable=2", "refused=3", "down=2", "timeout=1"]


def test_norway_is_not_false(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path)
    (catalog / "sources" / "no.yaml").write_text("no_a:\n  country: NO\n  kind: html\n  url: https://page.test/\n")
    assert [t.country for t in targets(catalog, country="no", enrich=False)] == ["NO"]


def test_the_command_wants_a_country_or_all(tmp_path: Path) -> None:
    assert CliRunner().invoke(app, ["probe", "--out", str(tmp_path)]).exit_code != 0
