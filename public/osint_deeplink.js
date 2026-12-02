/**
 * Domain Intel OSINT Scout — Shareable Scan Deep Links (v1.0.0)
 * Pure client-side helpers: `?domain=` parsing + deep-link building.
 * No DOM, no network. Browser global `OsintDeepLink` + Node-compatible export.
 */
(function (global, factory) {
  'use strict';
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = factory();
  } else {
    global.OsintDeepLink = factory();
  }
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var VERSION = '1.0.0';

  // Normalise operator input / URL input: lowercase, strip scheme, path,
  // query, fragment, port and one trailing dot. Never throws.
  function sanitizeDomain(raw) {
    var d = String(raw == null ? '' : raw).trim().toLowerCase();
    d = d.replace(/^[a-z][a-z0-9+.-]*:\/\//, '');
    d = d.split(/[/?#]/)[0];
    if (d.charAt(0) === '[') {
      d = d.split(']')[0].slice(1);
    } else {
      d = d.split('@').pop().split(':')[0];
    }
    if (d.length > 1) d = d.replace(/\.+$/, '');
    return d;
  }

  // Client-side shape pre-check (server re-validates + filters non-public
  // targets; this only decides whether a deep link is worth applying).
  function isValidDomainShape(domain) {
    if (!domain || domain.length > 253) return false;
    if (!/^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$/.test(domain)) return false;
    if (domain.indexOf('..') !== -1) return false;
    return true;
  }

  // Extract a usable scan target from a query string like "?domain=x".
  // Returns '' when absent or invalid.
  function parseDomainFromQuery(search) {
    var q = String(search == null ? '' : search).replace(/^[?]/, '');
    var out = '';
    q.split('&').forEach(function (pair) {
      var kv = pair.split('=');
      if (decodeURIComponent(kv[0] || '') !== 'domain') return;
      var val = '';
      try {
        val = decodeURIComponent((kv[1] || '').replace(/\+/g, ' '));
      } catch (e) {
        val = '';
      }
      var clean = sanitizeDomain(val);
      if (clean && isValidDomainShape(clean)) out = clean;
    });
    return out;
  }

  // Build a shareable scan link: base page URL + exactly one ?domain=.
  // Returns '' when the domain is invalid.
  function buildDeepLink(baseUrl, domain) {
    var clean = sanitizeDomain(domain);
    if (!isValidDomainShape(clean)) return '';
    var base = String(baseUrl == null ? '' : baseUrl).split(/[?#]/)[0];
    if (!base) return '';
    return base + '?domain=' + encodeURIComponent(clean);
  }

  return {
    VERSION: VERSION,
    sanitizeDomain: sanitizeDomain,
    isValidDomainShape: isValidDomainShape,
    parseDomainFromQuery: parseDomainFromQuery,
    buildDeepLink: buildDeepLink
  };
});
