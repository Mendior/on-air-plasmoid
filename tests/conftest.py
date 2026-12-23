# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Shared test fixtures: load the plasmoid's Python helpers from package/."""
import ast
import importlib.util
import os
import pathlib

import pytest

UI_DIR = pathlib.Path(__file__).resolve().parent.parent / "package" / "contents" / "ui"


def pytest_configure(config):
    # dev.sh lint runs -m 'not slow'; dev.sh check and CI clear the mark.
    config.addinivalue_line(
        "markers",
        "slow: takes seconds per test (subprocess runs of calibrate.py); "
        "skipped by dev.sh lint, always run by dev.sh check and CI",
    )


@pytest.fixture(scope="session")
def cast():
    """cast.py imported as a module (stdlib-only, guarded by __main__)."""
    spec = importlib.util.spec_from_file_location("onair_cast", UI_DIR / "cast.py")
    assert spec is not None and spec.loader is not None, "cast.py is not loadable as a module"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(params=["no-proxy", "behind-a-proxy"])
def reader_road(request, monkeypatch, tmp_path):
    """reader.py asks a station one of two ways, and a proxy named in the
    environment picks the second. Loopback is excused from the proxy, so both
    reach the test's station directly. No netrc of the developer's, no CA
    bundle of theirs and no proxy of theirs gets in."""
    for name in list(os.environ):
        if name.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
            monkeypatch.delenv(name)
    for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NETRC", str(tmp_path / "no-netrc"))
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost,localhost.")
    if request.param == "behind-a-proxy":
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
        monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    return request.param


@pytest.fixture(scope="session")
def reader_funcs():
    """decode_meta/extract_field lifted out of reader.py via AST.

    reader.py runs main() at import time and exits without argv/requests, so
    the pure functions are compiled out of the real source instead — the code
    under test is still byte-for-byte the shipped code.
    """
    src = (UI_DIR / "reader.py").read_text()
    tree = ast.parse(src)
    wanted = [n for n in tree.body
              if isinstance(n, ast.FunctionDef)
              and n.name in ("decode_meta", "extract_field", "resolve_url")]
    assert len(wanted) == 3, "reader.py no longer defines the expected helpers"
    ns = {}
    module = ast.Module(body=list(wanted), type_ignores=[])
    exec(compile(module, str(UI_DIR / "reader.py"), "exec"), ns)
    return ns
