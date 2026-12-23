# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Stations whose server takes only an RSA key exchange.

The player and curl open them; Python's default cipher list leaves that
exchange out, so the helpers were refused at the handshake and the station
never showed a name (Happy U, measured). The helpers run against a local
TLS 1.2 server that offers AES256-GCM-SHA384 and nothing else.
"""

import http.server
import importlib
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"
READER = UI / "reader.py"
METAINT = 16
RSA_ONLY = "AES256-GCM-SHA384"

sys.path.insert(0, str(UI))
songcapture = importlib.import_module("songcapture")


def _openssl(*args: str) -> None:
    subprocess.run(["openssl", *args], check=True, capture_output=True, timeout=60)


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    """A test authority, a certificate it issued for 127.0.0.1 and one nobody issued."""
    if shutil.which("openssl") is None:
        pytest.skip("openssl is needed to make the test's certificates")
    d = tmp_path_factory.mktemp("pki")
    p = {k: str(d / k) for k in ("ca.key", "ca.pem", "leaf.key", "leaf.csr", "leaf.pem", "self.key", "self.pem")}
    (d / "leaf.ext").write_text(
        "basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
        "subjectAltName=IP:127.0.0.1\n")
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=Test Authority",
             "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
             "-keyout", p["ca.key"], "-out", p["ca.pem"])
    _openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=127.0.0.1",
             "-keyout", p["leaf.key"], "-out", p["leaf.csr"])
    _openssl("x509", "-req", "-in", p["leaf.csr"], "-CA", p["ca.pem"], "-CAkey", p["ca.key"],
             "-set_serial", "2", "-days", "1", "-extfile", str(d / "leaf.ext"), "-out", p["leaf.pem"])
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
             "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", p["self.key"], "-out", p["self.pem"])
    return p


class _Station(http.server.BaseHTTPRequestHandler):
    connections = 0

    def do_GET(self):
        type(self).connections += 1
        meta = b"StreamTitle='Artist - Song';"
        meta += b"\x00" * (-len(meta) % 16)
        self.send_response(200)
        self.send_header("icy-metaint", str(METAINT))
        self.send_header("Content-Type", "audio/aac")
        self.end_headers()
        self.wfile.write((b"\xff" * METAINT + bytes([len(meta) // 16]) + meta) * 3)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def serve():
    """serve(cert, key, rsa_only) starts an ICY station on https://127.0.0.1:<port>/live
    and returns (url, handler class)."""
    servers = []

    def start(cert: str, key: str, rsa_only: bool = True):
        handler = type("Station", (_Station,), {"connections": 0})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        srv.handle_error = lambda request, client_address: None
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        if rsa_only:
            ctx.maximum_version = ssl.TLSVersion.TLSv1_2
            ctx.set_ciphers(RSA_ONLY)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return "https://127.0.0.1:%d/live" % srv.server_address[1], handler

    yield start
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def _read(url: str, pki: dict):
    env = dict(os.environ, SSL_CERT_FILE=pki["ca.pem"], REQUESTS_CA_BUNDLE=pki["ca.pem"])
    return subprocess.run([sys.executable, str(READER), url, ""], capture_output=True, text=True, timeout=60, env=env)


@pytest.mark.usefixtures("reader_road")
def test_the_reader_names_a_station_that_takes_only_rsa_key_exchange(pki, serve):
    pytest.importorskip("requests")
    url, handler = serve(pki["leaf.pem"], pki["leaf.key"])
    got = _read(url, pki)
    assert got.stdout == "Artist - Song\t\n", (got.stdout, got.stderr)
    assert handler.connections == 1


@pytest.mark.usefixtures("reader_road")
def test_the_reader_still_refuses_a_certificate_nobody_issued(pki, serve):
    pytest.importorskip("requests")
    url, handler = serve(pki["self.pem"], pki["self.key"])
    got = _read(url, pki)
    assert handler.connections == 0
    assert got.stdout == "", (got.stdout, got.stderr)
    assert "SSLError" in got.stderr, got.stderr


def test_the_stream_kind_probe_reaches_it_too(pki, serve, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", pki["ca.pem"])
    streamkind = importlib.import_module("streamkind")
    url, handler = serve(pki["leaf.pem"], pki["leaf.key"])
    with streamkind.open_stream(url, 5) as answer:
        assert answer.status == 200
    url, handler = serve(pki["self.pem"], pki["self.key"])
    with pytest.raises(OSError, match="CERTIFICATE_VERIFY_FAILED"):
        streamkind.open_stream(url, 5)
    assert handler.connections == 0


def test_the_recorder_reaches_it_too(pki, serve, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", pki["ca.pem"])
    # The recorder asks public addresses only; the test station is on loopback.
    monkeypatch.setattr(songcapture, "_public_url", lambda url: True)
    public = SimpleNamespace(is_global=True, is_multicast=False)
    monkeypatch.setattr(songcapture, "ipaddress", SimpleNamespace(ip_address=lambda address: public))
    url, _ = serve(pki["leaf.pem"], pki["leaf.key"])
    with songcapture._open(url, {}) as answer:
        assert answer.status == 200
    url, handler = serve(pki["self.pem"], pki["self.key"])
    with pytest.raises(ssl.SSLCertVerificationError), songcapture._open(url, {}):
        pass
    assert handler.connections == 0


def test_an_ordinary_server_still_gets_tls_1_3(pki, serve, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", pki["ca.pem"])
    stationtls = importlib.import_module("stationtls")
    url, _ = serve(pki["leaf.pem"], pki["leaf.key"], rsa_only=False)
    port = int(url.split(":")[2].split("/")[0])
    with (socket.create_connection(("127.0.0.1", port), timeout=5) as raw,
          stationtls.context().wrap_socket(raw, server_hostname="127.0.0.1") as tls):
        assert tls.version() == "TLSv1.3"


def test_the_context_is_pythons_own_with_rsa_key_exchange_added():
    stationtls = importlib.import_module("stationtls")
    plain, ours = ssl.create_default_context(), stationtls.context()
    before, after = [[c["name"] for c in ctx.get_ciphers()] for ctx in (plain, ours)]
    # Python's own suites stay first and in their order: forward secrecy is still preferred.
    assert after[:len(before)] == before, after
    assert {"AES256-GCM-SHA384", "AES128-GCM-SHA256"} <= set(after)
    for attribute in ("verify_mode", "check_hostname", "security_level", "minimum_version",
                      "maximum_version", "verify_flags"):
        assert getattr(ours, attribute) == getattr(plain, attribute), attribute


def test_an_openssl_that_refuses_the_list_keeps_pythons_own(monkeypatch):
    stationtls = importlib.import_module("stationtls")
    names = [c["name"] for c in ssl.create_default_context().get_ciphers()]
    real = ssl.SSLContext.set_ciphers
    # A refused list leaves a context with no TLS 1.2 suite at all, so the
    # helpers must not go on with the one they tried it on.
    monkeypatch.setattr(ssl.SSLContext, "set_ciphers", lambda ctx, ciphers: real(ctx, "NO-SUCH-CIPHER"))
    assert [c["name"] for c in stationtls.context().get_ciphers()] == names
