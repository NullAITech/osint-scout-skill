"""Unit + wiring tests for the shareable scan deep-link feature
(public/osint_deeplink.js wired into public/index.html).

Pure link logic runs under node; the HTML half is asserted statically
(zero inline handlers invariant is preserved by construction).
"""
import json
import os
import subprocess

import pytest

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE = os.path.join(REPO_DIR, "public", "osint_deeplink.js")
INDEX = os.path.join(REPO_DIR, "public", "index.html")

NODE_CASES = {
    "sanitize": [
        ["GitHub.com ", "github.com"],
        ["https://Example.COM/path?q=1", "example.com"],
        ["http://sub.domain.io:8080/x", "sub.domain.io"],
        ["  NULLAI.TECH. ", "nullai.tech"],
        ["", ""],
    ],
    "shape": [
        ["example.com", True],
        ["a-b.io", True],
        ["bad..name", False],
        ["-bad.com", False],
        ["has space.com", False],
        ["", False],
        ["a" * 254, False],
    ],
    "parse": [
        ["?domain=cloudflare.com", "cloudflare.com"],
        ["?x=1&domain=GitHub.com", "github.com"],
        ["?domain=https://stripe.com/pricing", "stripe.com"],
        ["?domain=not+a+domain!", ""],
        ["?domain=localhost&x=1", "localhost"],
        ["", ""],
        ["?other=1", ""],
    ],
    "build": [
        ["http://127.0.0.1:8085/", "example.com",
         "http://127.0.0.1:8085/?domain=example.com"],
        ["http://127.0.0.1:8085/?domain=old.io#frag", "GitHub.com ",
         "http://127.0.0.1:8085/?domain=github.com"],
        ["http://127.0.0.1:8085/", "not a domain!", ""],
        ["http://127.0.0.1:8085/", "", ""],
    ],
}

NODE_DRIVER = """
const d = require(process.env.OSINT_DEEPLINK_MODULE);
const cases = JSON.parse(process.env.OSINT_DEEPLINK_CASES);
const out = {
  sanitize: cases.sanitize.map(([i]) => d.sanitizeDomain(i)),
  shape: cases.shape.map(([i]) => d.isValidDomainShape(i)),
  parse: cases.parse.map(([i]) => d.parseDomainFromQuery(i)),
  build: cases.build.map(([b, dom]) => d.buildDeepLink(b, dom)),
  version: d.VERSION,
};
console.log(JSON.stringify(out));
"""


def _node_results():
    env = dict(os.environ,
               OSINT_DEEPLINK_MODULE=MODULE,
               OSINT_DEEPLINK_CASES=json.dumps(NODE_CASES))
    proc = subprocess.run(["node", "-e", NODE_DRIVER], capture_output=True,
                          text=True, env=env, timeout=30)
    assert proc.returncode == 0, f"node driver failed: {proc.stderr}"
    return json.loads(proc.stdout)


def test_deeplink_pure_helpers():
    res = _node_results()
    assert res["version"] == "1.0.0"
    assert res["sanitize"] == [want for _, want in NODE_CASES["sanitize"]]
    assert res["shape"] == [want for _, want in NODE_CASES["shape"]]
    assert res["parse"] == [want for _, want in NODE_CASES["parse"]]
    assert res["build"] == [want for _, _, want in NODE_CASES["build"]]


def test_deeplink_html_wiring():
    with open(INDEX, encoding="utf-8") as f:
        html = f.read()
    for token in (
        '<script src="/osint_deeplink.js"></script>',
        'data-action="copy-link"',
        'id="btn-copy-link"',
        'function copyDeepLink(btn)',
        'window.OsintDeepLink',
        'parseDomainFromQuery(window.location.search)',
    ):
        assert token in html, f"missing deep-link wiring: {token}"
    import re
    assert not re.search(r"onclick\s*=", html), "zero inline onclick allowed"


def test_deeplink_module_served(live_server=None):
    # Static-file assertion without the network: the module must live in
    # public/ (the dir server.py serves as document root).
    assert os.path.isfile(MODULE)
    with open(MODULE, encoding="utf-8") as f:
        src = f.read()
    assert "OsintDeepLink" in src
    assert "module.exports" in src
