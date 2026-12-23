# -*- coding: UTF-8 -*-
# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The TLS context the helpers open a station with.

A few stations take only an RSA key exchange. The player and curl offer it,
Python's default list does not, so those stations played and never showed a
name (Happy U, measured).
"""
import ssl

# Put after the list Python already has: that one stays first, and the level
# of the certificate checks stays whatever this system set.
_ADDED = "kRSA+AESGCM"


def context() -> ssl.SSLContext:
    """Python's default context with RSA key exchange offered last.

    Which certificates are accepted does not change. An OpenSSL that takes no
    such list keeps the context Python made.
    """
    ctx = ssl.create_default_context()
    own = [cipher["name"] for cipher in ctx.get_ciphers() if cipher["protocol"] != "TLSv1.3"]
    try:
        ctx.set_ciphers(":".join(own + [_ADDED]))
    except ssl.SSLError:
        return ssl.create_default_context()
    return ctx
