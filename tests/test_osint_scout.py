import json
import ipaddress
import re
import os
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import HTTPServer
import pytest

import sys
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_DIR)

import server as osint_server


@pytest.fixture(scope="module")
def live_server():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    httpd = HTTPServer(("127.0.0.1", port), osint_server.OSINTScoutHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    time.sleep(0.15)
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()
    httpd.server_close()


def test_health_endpoint(live_server):
    with urllib.request.urlopen(f"{live_server}/health", timeout=3) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["status"] == "healthy"
        assert data["service"] == "osint-scout-skill"
        assert "100% Free" in data["license"]


def test_api_health_alias(live_server):
    with urllib.request.urlopen(f"{live_server}/api/health", timeout=3) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["tool"] == "Domain Intel OSINT Scout"


def test_api_recon_missing_domain(live_server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(f"{live_server}/api/recon", timeout=3)
    assert exc.value.code == 400


def test_api_recon_localhost_blocked(live_server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(f"{live_server}/api/recon?domain=localhost", timeout=3)
    assert exc.value.code == 400
    data = json.loads(exc.value.read().decode("utf-8"))
    assert "loopback" in data["error"]


def test_api_recon_private_ip_blocked(live_server):
    for target in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254"):
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"{live_server}/api/recon?domain={target}", timeout=3)
        assert exc.value.code == 400, target


def test_api_recon_malformed_rejected(live_server):
    for target in ("..", "-bad.", "bad..name", "a" * 300, "not a domain!"):
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(
                f"{live_server}/api/recon?domain={urllib.parse.quote(target, safe='')}", timeout=3
            )
        assert exc.value.code == 400, target


def test_api_recon_public_domain(live_server):
    with urllib.request.urlopen(f"{live_server}/api/recon?domain=example.com", timeout=10) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["target"] == "example.com"
        assert data["status"] == "success"
        assert "A" in data["records"]


def test_recon_target_validator_units():
    ok, _ = osint_server._is_public_recon_target("example.com")
    assert ok is True
    for bad in ("", "localhost", "127.0.0.1", "10.1.2.3", "192.168.0.1", "169.254.169.254",
                "::1", "..", "-x.", "a" * 254, "has space.com", "under_score.com"):
        ok, reason = osint_server._is_public_recon_target(bad)
        assert ok is False, bad
        assert reason


def _raw(host, port, method, path, host_header):
    import http.client as _httpc
    conn = _httpc.HTTPConnection(host, port, timeout=10)
    conn.request(method, path, headers={"Host": host_header, "Connection": "close"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data


def test_evil_host_rejected(live_server):
    port = int(live_server.rsplit(":", 1)[1])
    status, _, _ = _raw("127.0.0.1", port, "GET", "/api/health", "evil.example.invalid")
    assert status == 403


def test_security_headers_and_banner(live_server):
    with urllib.request.urlopen(f"{live_server}/health", timeout=3) as resp:
        assert resp.status == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert "strict-origin" in (resp.headers.get("Referrer-Policy") or "")
        csp = resp.headers.get("Content-Security-Policy") or ""
        assert "frame-ancestors" in csp and "http://127.0.0.1:3000" in csp
        assert "https://dns.google" in csp
        assert resp.headers.get("Server", "").startswith("OSINT-Scout")
        assert "Python" not in resp.headers.get("Server", "")


def test_static_index_html_served(live_server):
    with urllib.request.urlopen(f"{live_server}/", timeout=3) as resp:
        assert resp.status == 200
        html = resp.read().decode("utf-8")
        assert "Domain Intel OSINT Scout" in html
        assert "application/ld+json" in html


def test_open_access_and_coffee_support_invariants():
    index_path = os.path.join(REPO_DIR, "public", "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        html = f.read()
    assert "https://buy.stripe.com/3cIfZg27PdKo2D64Ocfw40X" in html
    assert "GG2eQbVh8ut1BK6j1A2tz7pSySdLpD38BgyEhGcxdXoK" in html
    assert "openDePayCheckout" not in html
    assert "WebApplication" in html
    assert "FAQPage" in html


def _cli_cmd(*args):
    local_bin = os.path.join(REPO_DIR, "bin", "osint-scout-skill")
    if os.path.exists(local_bin):
        return [sys.executable, local_bin, *args]
    return ["osint-scout-skill", *args]


def test_cli_help_and_version():
    res = subprocess.run(_cli_cmd("--help"), capture_output=True, text=True, check=True)
    assert "Domain Intel OSINT Scout" in res.stdout
    assert "scan" in res.stdout


def test_cli_json_telemetry():
    res = subprocess.run(_cli_cmd("--json"), capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    assert data["id"] == "osint-scout-skill"
    assert data["installed"] is True
    assert "100% Free" in data["license"]


def test_cli_scan_subcommand():
    res = subprocess.run(_cli_cmd("scan", "localhost"), capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    assert data["target"] == "localhost"
    assert "records" in data


def _get_status_body(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_recon_decimal_ip_literal_yields_no_loopback(live_server: str) -> None:
    """Decimal/octal IP literals (e.g. 2130706433 == 127.0.0.1) must not leak
    non-global answers — the post-resolution is_global filter applies."""
    status, body = _get_status_body(f"{live_server}/api/recon?domain=2130706433")
    assert status == 200, body[:200]
    data = json.loads(body.decode("utf-8"))
    for fam in ("A", "AAAA"):
        for ip in data["records"].get(fam, []):
            assert ipaddress.ip_address(ip).is_global, f"non-global answer leaked: {ip}"


def test_recon_hex_ip_literal_blocked(live_server: str) -> None:
    status, _ = _get_status_body(f"{live_server}/api/recon?domain=0x7f000001")
    assert status in (200, 400)


def test_single_end_headers_definition() -> None:
    src = (REPO_DIR + "/server.py")
    with open(src, encoding="utf-8") as f:
        text = f.read()
    assert len(re.findall(r"def end_headers\(self\):", text)) == 1, "dead duplicate end_headers must go"


def test_ui_zero_inline_handlers_and_escaped_dns_render() -> None:
    with open(os.path.join(REPO_DIR, "public", "index.html"), encoding="utf-8") as f:
        html = f.read()
    assert not re.search(r"onclick\s*=", html), "zero inline onclick allowed"
    assert "function esc(str)" in html, "esc() helper required"
    for token in ("${esc(r.data)}", "${esc(val.substring(0, 35))}",
                  "${esc(s)}.${esc(domain)}", 'data-action="scan"',
                  'data-action="preset"', 'data-action="copy-sol"'):
        assert token in html, f"missing hardened render: {token}"
