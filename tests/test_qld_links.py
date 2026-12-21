"""Portal links for Queensland report files (offline: no network)."""

import importlib.util
from pathlib import Path

import pytest

from ama import qld_links
from ama.qld_links import portal_link, resource_links

# Real shapes from the public CKAN API (package_show, 2026-12-13): cr008891 and cr067749.
DS = "a0a319ea-cb1b-4d6a-9c2e-e07521ad1db4"
RAW_TIF = "https://gsq-prod-ckan-horizon-public.s3.ap-southeast-2.amazonaws.com/Report%2f8891%2fDocument%2f953310%2fcr_8891_1.tif"
LINK_TIF = (
    f"https://geoscience.data.qld.gov.au/data/dataset/{DS}/resource/geo-doc953310-cr008891/download/"
    "%252FReport%25252f8891%25252fDocument%25252f953310%25252fcr_8891_1.tif"
)
DS2 = "0797e43e-55b1-41e3-adea-270abb98a29a"
RAW_ZIP_LITERAL = (
    "https://gsq-prod-ckan-horizon-public.s3-ap-southeast-2.amazonaws.com/Report/67749/Document/450453/67749.zip"
)
LINK_ZIP_LITERAL = (
    f"https://geoscience.data.qld.gov.au/data/dataset/{DS2}/resource/geo-doc450453-cr067749/download/"
    "%252FReport%252F67749%252FDocument%252F450453%252F67749.zip"
)
OCR = f"https://geoscience.data.qld.gov.au/data/dataset/{DS}/resource/7baf3e6a-debb-4fa8-a842-7f207273f3eb/download/cr_8891_ocr.docx"


def test_report_file_rule():
    assert portal_link(DS, "geo-doc953310-cr008891", RAW_TIF) == LINK_TIF


def test_uppercase_escape_is_encoded_too():
    raw = RAW_TIF.replace("%2f", "%2F")
    assert portal_link(DS, "r", raw).endswith("%252FReport%25252F8891%25252FDocument%25252F953310%25252Fcr_8891_1.tif")


def test_literal_slash_shape_matches_api_download_url():
    assert portal_link(DS2, "geo-doc450453-cr067749", RAW_ZIP_LITERAL) == LINK_ZIP_LITERAL


def test_portal_url_unchanged():
    assert portal_link(DS, "7baf3e6a-debb-4fa8-a842-7f207273f3eb", OCR) == OCR


@pytest.mark.parametrize(
    "bad",
    [
        "https://example.com/Report%2f1%2fx.tif",
        "http://gsq.s3.ap-southeast-2.amazonaws.com/Report%2f1%2fx.tif",
        "https://geoscience.data.qld.gov.au.evil.example/x",
        "https://amazonaws.com.evil.example/a.amazonaws.com/x",
        "https://bucket.s3.amazonaws.com/x?X-Amz-Signature=abc",
        "https://bucket.s3.amazonaws.com/",
        "",
    ],
)
def test_rejects_other_urls(bad):
    with pytest.raises(ValueError):
        portal_link(DS, "r", bad)


@pytest.mark.parametrize("ds,rs", [("", "r"), ("a/b", "r"), ("d", ""), ("d", "r?x")])
def test_rejects_bad_ids(ds, rs):
    with pytest.raises(ValueError):
        portal_link(ds, rs, RAW_TIF)


def test_resource_links_keeps_raw_as_provenance():
    out = resource_links(DS, {"id": "geo-doc953310-cr008891", "url": RAW_TIF})
    assert out == {"raw_url": RAW_TIF, "portal_link": LINK_TIF}


def test_resource_links_portal_resource_has_no_raw():
    out = resource_links(DS, {"id": "7baf3e6a-debb-4fa8-a842-7f207273f3eb", "url": OCR})
    assert out == {"raw_url": None, "portal_link": OCR}


def _script():
    spec = importlib.util.spec_from_file_location(
        "qld_file_check", Path(__file__).parent.parent / "scripts" / "qld_file_check.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_script_copy_identical_to_module():
    s = _script()
    for ds, rs, raw in [
        (DS, "a", RAW_TIF),
        (DS2, "b", RAW_ZIP_LITERAL),
        (DS, "c", OCR),
        (DS, "d", RAW_TIF.replace("%2f", "%2F")),
    ]:
        assert s.portal_link(ds, rs, raw) == qld_links.portal_link(ds, rs, raw)
    for bad in ["https://example.com/x", "", "https://b.s3.amazonaws.com/x?Signature=1"]:
        with pytest.raises(ValueError):
            s.portal_link(DS, "r", bad)


def test_script_is_standard_library_only():
    src = (Path(__file__).parent.parent / "scripts" / "qld_file_check.py").read_text()
    assert "import ama" not in src and "from ama" not in src


def test_script_records_and_picking():
    s = _script()
    assert (
        8 <= len(s.RECORDS) <= 12
        and any(r.startswith("mr") for r in s.RECORDS)
        and any(r.startswith("cr") for r in s.RECORDS)
    )
    res = [
        {"url": RAW_TIF},
        {"url": RAW_TIF.replace("_1.tif", "_2.tif")},
        {"url": RAW_ZIP_LITERAL},
        {"url": OCR},
        {"url": "https://x/metadata.json"},
        {"url": RAW_TIF.replace("cr_8891_1.tif", "Report_Main.json")},
    ]
    assert [s.extension(r) for r in s.pick_files(res)] == ["tif", "zip", "json"]


def test_script_classify_and_magic():
    s = _script()
    assert s.classify(206, "", b"%PDF-1.4") == "ok"
    assert s.classify(202, "challenge", b"") == "challenged"
    assert s.classify(200, "", b"<script>AwsWafIntegration") == "challenged"
    assert s.classify(403, "", b"AccessDenied") == "refused"
    assert s.classify("URLError", "", b"") == "error"
    assert s.magic_ok("pdf", b"%PDF-1.7") is True and s.magic_ok("tif", b"<html>") is False
    assert s.magic_ok("json", b" {") is True and s.magic_ok("pdf", b"") is None and s.magic_ok("dwg", b"AC10") is None


def test_script_follows_redirect_and_keeps_only_host(tmp_path, capsys):
    s = _script()
    signed = "https://bucket.s3.ap-southeast-2.amazonaws.com/obj.tif?X-Amz-Signature=SECRET&X-Amz-Expires=60"
    calls = []

    def fake(url, read=0, ranged=True):
        calls.append(url)
        return (302, "", signed, b"") if len(calls) == 1 else (206, "", "", b"II*\x00" + b"0" * 100)

    s.request = fake
    statuses, waf, host, head = s.follow_portal(LINK_TIF)
    assert statuses == [302, 206] and host == "bucket.s3.ap-southeast-2.amazonaws.com" and calls[1] == signed
    row = {
        "record": "cr1",
        "type": "report",
        "ext": "tif",
        "raw_status": 403,
        "portal_status": 302,
        "final_status": 206,
        "bytes": len(head),
        "magic_ok": s.magic_ok("tif", head),
        "waf": waf,
        "outcome": s.classify(206, waf, head),
        "final_host": host,
    }
    s.report([row], str(tmp_path / "r.json"))
    assert "SECRET" not in (tmp_path / "r.json").read_text() and "SECRET" not in capsys.readouterr().out
