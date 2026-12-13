from ama import reach


def test_classify():
    assert reach.classify(200, b"<WFS_Capabilities/>") == "reachable"
    assert reach.classify(403, b"<html>Just a moment...</html>") == "challenge"
    assert reach.classify(200, b"<script>AwsWafIntegration</script>") == "challenge"
    assert reach.classify(403, b"AccessDenied") == "refused"
    assert reach.classify(202, b"", waf_action="challenge") == "challenge"  # AWS WAF: 202, empty body
    assert reach.classify(None, b"", "tls") == "tls"
    assert reach.classify(None, b"", "net") == "error"


def test_ingested_targets_are_small_requests():
    t = reach.ingested_targets()
    assert len(t) >= 7
    for _id, url, hdrs in t:
        assert url.startswith("https://")
    assert any(h.get("Range") for _i, _u, h in t)  # the csv_zip source uses a range request


def test_never_says_blocked():
    r = reach.Result("x", "https://h/", 403, 10, "challenge")
    assert "blocked" not in reach.display_verdict(r)
    assert reach.display_verdict(r) == "in progress (challenge)"
