#!/usr/bin/env python3
"""
Domain Intel OSINT Scout - Sovereign Local Server & REST API
Port: 8085
Engineered by 1nc0gn30 (@1nc0gn30) • NullAI Platform
"""

import sys
import os
import json
import time
import socket
import argparse
import ipaddress as _ipaddress
from http.server import HTTPServer, SimpleHTTPRequestHandler
import urllib.parse
import urllib.request

START_TIME = time.time()
PUBLIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'public')

_TRUSTED_HOSTS = ("127.0.0.1", "localhost", "::1")
_MAX_DOMAIN_LEN = 253


def _is_trusted_host(value):
    """True only for loopback Host headers (DNS-rebinding guard)."""
    if not value:
        return False
    host = str(value).split("@")[-1].split(",")[0].strip()
    if host.startswith("["):
        hostname = host[1:].split("]")[0]
    else:
        hostname = host.split(":")[0].strip().lower()
    return hostname in _TRUSTED_HOSTS


def _is_public_recon_target(domain):
    """Reject empty, malformed, or non-public recon targets (internal-network oracle guard)."""
    import re as _re
    import ipaddress as _ip
    if not domain or len(domain) > _MAX_DOMAIN_LEN:
        return False, "domain must be 1-253 characters"
    if not _re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", domain):
        return False, "domain contains invalid characters"
    if ".." in domain or domain.startswith(("-", ".")) or domain.endswith(("-", ".")):
        return False, "malformed domain"
    lowered = domain.lower()
    if lowered == "localhost":
        return False, "loopback targets are not permitted"
    try:
        addr = _ip.ip_address(domain)
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast:
            return False, "non-public IP targets are not permitted"
        return True, ""
    except ValueError:
        pass
    labels = lowered.split(".")
    if any(len(l) == 0 or len(l) > 63 for l in labels):
        return False, "malformed domain label"
    return True, ""


class OSINTScoutHandler(SimpleHTTPRequestHandler):
    server_version = "OSINT-Scout"
    sys_version = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    def _deny_non_loopback_host(self):
        """Reject DNS-rebinding style Host headers with 403. True when denied."""
        if not _is_trusted_host(self.headers.get("Host", "")):
            self._send_json({"error": "Forbidden: non-loopback Host header"}, status=403)
            return True
        return False

    def _send_security_headers(self):
        """Loopback-hardened security headers on every response."""
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        # NOTE: script/style 'unsafe-inline' covers this page's own first-party
        # init scripts + presentational attributes (audited: no eval, no remote
        # code). connect-src explicitly allowlists the client-side DNS-over-HTTPS
        # lookup the recon UI performs (https://dns.google) — the tool's only
        # egress, user-initiated per recon run.
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data: https://fonts.gstatic.com; "
            "connect-src 'self' https://dns.google; "
            "frame-ancestors 'self' http://127.0.0.1:3000 http://localhost:3000 http://127.0.0.1:* http://localhost:*; "
            "base-uri 'self'; "
            "object-src 'none'",
        )

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
        self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self._deny_non_loopback_host():
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ('/health', '/api/health'):
            self._send_json({
                "status": "healthy",
                "service": "osint-scout-skill",
                "tool": "Domain Intel OSINT Scout",
                "port": 8085,
                "uptime_seconds": round(time.time() - START_TIME, 2),
                "license": "100% Free & Open Access",
                "support": {
                    "stripe_coffee": "https://buy.stripe.com/3cIfZg27PdKo2D64Ocfw40X",
                    "solana_tip": "GG2eQbVh8ut1BK6j1A2tz7pSySdLpD38BgyEhGcxdXoK"
                }
            })
            return

        if path == '/api/recon':
            query = urllib.parse.parse_qs(parsed.query)
            domain = query.get('domain', [''])[0].strip().lower()
            ok, reason = _is_public_recon_target(domain)
            if not ok:
                self._send_json({"error": reason or "domain query parameter required"}, status=400)
                return

            # Passive resolution using standard library socket
            results = {
                "target": domain,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "records": {},
                "status": "success"
            }

            def _public_only(addresses):
                # Names can be decimal/octal/hex IP literals (e.g. 2130706433
                # == 127.0.0.1): only ever disclose globally-routable answers,
                # never loopback/private/link-local/reserved hits.
                out = []
                for ip in addresses:
                    try:
                        if _ipaddress.ip_address(ip).is_global:
                            out.append(ip)
                    except ValueError:
                        continue
                return sorted(set(out))

            try:
                # Resolve IPv4
                addr_info = socket.getaddrinfo(domain, 80, socket.AF_INET, socket.SOCK_STREAM)
                ips = [item[4][0] for item in addr_info]
                results["records"]["A"] = _public_only(ips)
            except Exception:
                results["records"]["A"] = []

            try:
                # Resolve IPv6
                addr_info6 = socket.getaddrinfo(domain, 80, socket.AF_INET6, socket.SOCK_STREAM)
                ips6 = [item[4][0] for item in addr_info6]
                results["records"]["AAAA"] = _public_only(ips6)
            except Exception:
                results["records"]["AAAA"] = []

            body = json.dumps(results, indent=2).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1')
            self.send_header('Vary', 'Origin')
            self.end_headers()
            self.wfile.write(body)
            return

        return super().do_GET()

    def end_headers(self):
        self._send_security_headers()
        super().end_headers()

def main():
    parser = argparse.ArgumentParser(description="Domain Intel OSINT Scout Server")
    parser.add_argument('--port', type=int, default=8085, help='Port to bind (default: 8085)')
    parser.add_argument('--host', type=str, default='127.0.0.1', help='Host to bind (default: 127.0.0.1)')
    args = parser.parse_args()

    server_address = (args.host, args.port)
    httpd = HTTPServer(server_address, OSINTScoutHandler)
    print(f"✦ Domain Intel OSINT Scout running at http://{args.host}:{args.port}")
    print(f"✦ Endpoints: /health, /api/recon?domain=<domain>")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping OSINT Scout server.")
        httpd.server_close()

if __name__ == '__main__':
    main()
