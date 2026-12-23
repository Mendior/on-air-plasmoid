# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Reading the receiver must never launch its player or change its content."""

import json
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest

STREAM = "https://radio.example/live"
DEVICE = {
    "kind": "cast",
    "host": "speaker",
    "port": "8009",
    "uuid": "id",
    "deviceModel": "model",
}
PLAYING = "__CAST_PLAYING__"
INACTIVE = "__CAST_INACTIVE__"
UNKNOWN = "__CAST_UNKNOWN__"


@pytest.mark.parametrize(
    "legacy", [True, False], ids=["pychromecast-13", "pychromecast-14"]
)
@pytest.mark.parametrize(("port", "kind"), [(8009, "cast"), (42555, "group")])
def test_status_connects_without_fetching_device_information(
    cast, monkeypatch, capsys, legacy, port, kind
):
    models = SimpleNamespace(CastInfo=Mock())
    service = Mock(return_value="address")
    if legacy:
        models.ServiceInfo = service
    else:
        models.HostServiceInfo = service
    receiver = Mock(
        status=SimpleNamespace(namespaces=[]),
        media_controller=SimpleNamespace(namespace="media"),
    )
    lib = SimpleNamespace(
        models=models,
        const=SimpleNamespace(
            CAST_TYPE_CHROMECAST="cast",
            CAST_TYPE_GROUP="group",
            SERVICE_TYPE_HOST="host",
        ),
        get_chromecast_from_cast_info=Mock(return_value=receiver),
    )
    monkeypatch.setattr(cast, "_import", lambda: lib)
    dev = {**DEVICE, "port": port, "uuid": "8bc5c8dc-e628-4ca7-b169-27498c955e33"}
    cast.cmd_playback_status(STREAM, json.dumps([dev]))
    assert capsys.readouterr().out.splitlines() == [INACTIVE]
    if legacy:
        service.assert_called_once_with("host", ("speaker", port))
    else:
        service.assert_called_once_with("speaker", port)
    models.CastInfo.assert_called_once_with(
        {"address"}, UUID(dev["uuid"]), "model", None, "speaker", port, kind, None
    )
    lib.get_chromecast_from_cast_info.assert_called_once_with(
        models.CastInfo.return_value, zconf=None, tries=1, timeout=cast.CONNECT_TIMEOUT
    )
    receiver.wait.assert_called_once_with(timeout=cast.CONNECT_TIMEOUT)
    receiver.disconnect.assert_called_once()


@pytest.mark.parametrize("missing", ["ServiceInfo", "SERVICE_TYPE_HOST"])
def test_incomplete_legacy_library_cannot_open_a_receiver(
    cast, monkeypatch, missing: str
) -> None:
    lib = SimpleNamespace(
        models=SimpleNamespace(ServiceInfo=Mock()),
        const=SimpleNamespace(SERVICE_TYPE_HOST="host"),
        get_chromecast_from_cast_info=Mock(),
    )
    delattr(lib.models if missing == "ServiceInfo" else lib.const, missing)
    monkeypatch.setattr(cast, "_import", lambda: lib)
    with pytest.raises(RuntimeError, match="PyChromecast"):
        cast._connect_status(DEVICE)
    lib.get_chromecast_from_cast_info.assert_not_called()


def test_no_receiver_status_leaves_playback_unknown(cast, monkeypatch) -> None:
    receiver = Mock(status=None)
    monkeypatch.setattr(cast, "_connect_status", lambda dev: receiver)
    assert cast._cast_playback(DEVICE, STREAM) == UNKNOWN
    receiver.media_controller.send_message_nocheck.assert_not_called()
    receiver.disconnect.assert_called_once()


def test_connect_timeout_closes_its_socket_worker(cast):
    receiver = Mock()
    receiver.wait.side_effect = TimeoutError("no response")
    lib = SimpleNamespace(get_chromecast_from_host=Mock(return_value=receiver))
    with pytest.raises(TimeoutError):
        cast._connect_host(
            lib, "speaker", 8009, "8bc5c8dc-e628-4ca7-b169-27498c955e33", None
        )
    receiver.disconnect.assert_called_once()


@pytest.mark.parametrize(
    ("targets", "expected"), [("[]", INACTIVE), ("{}", UNKNOWN), ("oops", UNKNOWN)]
)
def test_status_command(cast, targets, expected):
    p = subprocess.run(
        [sys.executable, cast.__file__, "playback-status", STREAM, targets],
        text=True,
        capture_output=True,
        timeout=4,
        check=True,
    )
    assert p.stdout.splitlines() == [expected]


def test_status_helper_has_a_short_process_backstop(cast, monkeypatch, capsys):
    alarm = Mock(spec=signal, SIGALRM=signal.SIGALRM)
    monkeypatch.setattr(cast, "signal", alarm)
    monkeypatch.setattr(sys, "argv", ["cast.py", "playback-status", STREAM, "[]"])
    cast.main()
    alarm.alarm.assert_called_once_with(20)
    assert capsys.readouterr().out.splitlines() == [INACTIVE]


def test_wedged_status_helper_reports_uncertainty(cast):
    script = (
        "import importlib.util, signal, sys; "
        "spec = importlib.util.spec_from_file_location('cast', sys.argv[1]); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "sys.argv = ['cast.py', 'playback-status', 'url', '[]']; "
        "m.cmd_playback_status = lambda *a: signal.raise_signal(signal.SIGALRM); m.main()"
    )
    p = subprocess.run(
        [sys.executable, "-c", script, cast.__file__],
        capture_output=True,
        text=True,
        timeout=4,
        check=False,
    )
    assert p.stdout.splitlines() == [UNKNOWN]


@pytest.mark.parametrize(
    ("namespaces", "response", "expected"),
    [
        ([], None, INACTIVE),
        (["media"], {"type": "MEDIA_STATUS", "status": []}, INACTIVE),
        (
            ["media"],
            {
                "type": "MEDIA_STATUS",
                "status": [{"playerState": "PLAYING", "media": {"contentId": STREAM}}],
            },
            PLAYING,
        ),
        (
            ["media"],
            {
                "type": "MEDIA_STATUS",
                "status": [{"playerState": "PLAYING", "media": {"contentId": "other"}}],
            },
            INACTIVE,
        ),
        (
            ["media"],
            {"type": "MEDIA_STATUS", "status": [{"playerState": "PAUSED"}]},
            INACTIVE,
        ),
        (
            ["media"],
            {
                "type": "MEDIA_STATUS",
                "status": [{"playerState": "IDLE", "idleReason": "FINISHED"}],
            },
            INACTIVE,
        ),
        (
            ["media"],
            {
                "type": "MEDIA_STATUS",
                "status": [
                    {
                        "playerState": "IDLE",
                        "extendedStatus": {"playerState": "LOADING"},
                    }
                ],
            },
            UNKNOWN,
        ),
        (
            ["media"],
            {
                "type": "MEDIA_STATUS",
                "status": [
                    {"playerState": "BUFFERING", "media": {"contentId": STREAM}}
                ],
            },
            UNKNOWN,
        ),
        (
            ["media"],
            {"type": "MEDIA_STATUS", "status": [{"playerState": "PLAYING"}]},
            UNKNOWN,
        ),
        (["media"], {"type": "MEDIA_STATUS"}, UNKNOWN),
        (["media"], {"type": "INVALID_REQUEST"}, UNKNOWN),
        (["media"], None, UNKNOWN),
    ],
)
@pytest.mark.parametrize(
    "with_sent_flag", [True, False], ids=["pychromecast-14", "pychromecast-13"]
)
def test_cast_asks_only_the_running_app(
    cast, monkeypatch, capsys, namespaces, response, expected, with_sent_flag
):
    messages = []

    def request(command, *, callback_function):
        messages.append(command)
        if with_sent_flag:
            callback_function(response is not None, response)
        else:
            callback_function(response)

    mc = SimpleNamespace(namespace="media", send_message_nocheck=request)
    disconnected = []
    receiver = SimpleNamespace(
        status=SimpleNamespace(namespaces=namespaces),
        media_controller=mc,
        disconnect=lambda timeout: disconnected.append(True),
    )
    monkeypatch.setattr(cast, "_connect_status", lambda dev: receiver)
    cast.cmd_playback_status(STREAM, json.dumps([DEVICE]))
    assert capsys.readouterr().out.splitlines() == [expected]
    assert messages == ([{"type": "GET_STATUS"}] if namespaces else [])
    assert disconnected == [True]


def test_one_confirmed_target_is_enough_while_another_is_unreachable(
    cast, monkeypatch, capsys
):
    arrived = threading.Barrier(2)

    def connect(dev):
        arrived.wait(timeout=2)
        if dev["host"] == "offline":
            raise OSError("offline")
        status = {
            "type": "MEDIA_STATUS",
            "status": [{"playerState": "PLAYING", "media": {"contentId": STREAM}}],
        }
        mc = SimpleNamespace(
            namespace="media",
            send_message_nocheck=lambda msg, callback_function: callback_function(
                True, status
            ),
        )
        return SimpleNamespace(
            status=SimpleNamespace(namespaces=["media"]),
            media_controller=mc,
            disconnect=lambda timeout: None,
        )

    monkeypatch.setattr(cast, "_connect_status", connect)
    cast.cmd_playback_status(
        STREAM, json.dumps([{**DEVICE, "host": "offline"}, DEVICE])
    )
    assert capsys.readouterr().out.splitlines() == [PLAYING]


def test_unanswered_receiver_has_one_deadline_for_the_whole_group(
    cast, monkeypatch, capsys
):
    release = threading.Event()
    arrived = threading.Event()

    def connect(dev):
        arrived.set()
        release.wait(timeout=3)
        raise OSError("receiver went away")

    monkeypatch.setattr(cast, "_connect_status", connect)
    monkeypatch.setattr(cast, "PLAYBACK_TIMEOUT", 0.1)
    try:
        started = time.monotonic()
        cast.cmd_playback_status(STREAM, json.dumps([DEVICE] * 16))
        assert time.monotonic() - started < 1.5
        assert arrived.is_set()
        assert capsys.readouterr().out.splitlines() == [UNKNOWN]
    finally:
        release.set()


def test_silent_target_and_paused_target_leave_the_verdict_open(
    cast, monkeypatch, capsys
):
    def connect(dev):
        if dev["host"] == "offline":
            raise OSError("offline")
        return SimpleNamespace(
            status=SimpleNamespace(namespaces=[]),
            media_controller=SimpleNamespace(namespace="media"),
            disconnect=lambda timeout: None,
        )

    monkeypatch.setattr(cast, "_connect_status", connect)
    cast.cmd_playback_status(
        STREAM, json.dumps([DEVICE, {**DEVICE, "host": "offline"}])
    )
    assert capsys.readouterr().out.splitlines() == [UNKNOWN]
