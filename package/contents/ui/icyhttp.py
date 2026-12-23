# -*- coding: UTF-8 -*-
# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The title reader's short road to a station, on http.client.

Importing python-requests was most of what a poll cost, and a poll runs every
five seconds for as long as a station plays. This road takes the plain case:
an ordinary address, an answer that is not packed, redirects to more ordinary
addresses. Anything else raises NeedsRequests and is asked for as before.
"""
import functools
import http.client
import io
import os
import re
import ssl
from collections.abc import Callable, Iterator

TIMEOUT = 10
MAX_HOPS = 5

# Nothing requests would respell on the way out: with an escape, a login, a
# dot segment or a name outside ASCII in it, the address is left to requests.
_PLAIN = re.compile(r"(https?)://([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*)(?::([1-9][0-9]{0,3}|[1-5][0-9]{4}))?"
                    r"((?:/(?!\.)[a-zA-Z0-9_.~!$&'()*+,;=:@-]*)*(?:\?[a-zA-Z0-9_.~!$&'()*+,;=:@/?-]*)?)")

# requests knows which hosts to ask a proxy for and which not.
_PROXIES = {"http_proxy", "https_proxy", "all_proxy"}


class NeedsRequests(Exception):
    """This station takes something only python-requests does here."""


class RadioResponse(http.client.HTTPResponse):
    """Older SHOUTcast stations use an ICY success line before ordinary headers."""

    def _read_status(self) -> tuple[str, int, str]:
        source = self.fp
        if isinstance(source, io.BufferedReader) and source.peek(1)[:1] == b"I":
            if source.readline(128).rstrip(b"\r\n").upper() == b"ICY 200 OK":
                return "HTTP/1.0", 200, "OK"
            raise http.client.BadStatusLine("Invalid ICY status")
        # HTTPResponse's status-line hook is absent from its public type stub.
        return super()._read_status()  # pyright: ignore[reportAttributeAccessIssue]


def get(url: str, headers: dict[str, str],
        context: Callable[[], ssl.SSLContext]) -> tuple[int, http.client.HTTPMessage, Iterator[bytes]]:
    """The status, headers and body of what the station answers, redirects
    followed. context makes the certificate check. A connection that fails
    raises what http.client raises: OSError or HTTPException."""
    if any(value and name.lower() in _PROXIES for name, value in os.environ.items()):
        raise NeedsRequests
    # The words requests uses, in its order.
    words = {"User-Agent": "", "Accept-Encoding": "gzip, deflate", "Accept": "*/*", "Connection": "keep-alive",
             **headers}
    for _ in range(MAX_HOPS):
        plain = _PLAIN.fullmatch(url)
        if not plain:
            raise NeedsRequests
        scheme, host, port, target = plain.groups()
        where = host.lower(), int(port) if port else None
        if scheme == "https":
            conn = http.client.HTTPSConnection(*where, timeout=TIMEOUT, context=context())
        else:
            conn = http.client.HTTPConnection(*where, timeout=TIMEOUT)
        conn.response_class = RadioResponse
        try:
            conn.request("GET", target if target.startswith("/") else "/" + target, headers=words)
        except ssl.SSLCertVerificationError:
            # requests has more authorities to ask: certifi's, and a bundle of the listener's own.
            raise NeedsRequests from None
        answer = conn.getresponse()
        location = answer.headers.get("Location") if answer.status in (301, 302, 303, 307, 308) else None
        packed = answer.headers.get("Content-Encoding", "identity") != "identity"
        # 401: requests may know a login for this station.
        if not (location or packed or answer.status == 401):
            return answer.status, answer.headers, iter(functools.partial(answer.read1, 4096), b"")
        # Hung up before the next one is opened: some stations count connections.
        answer.close()
        conn.close()
        if not location or answer.headers.get("Set-Cookie"):
            raise NeedsRequests
        url = url[:plain.start(4)] + location if re.match(r"/(?!/)", location) else location
    raise NeedsRequests
