# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the applet's download command against a local audio file and artwork."""

import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"


def ffmpeg(*args: str | Path) -> bytes:
    return subprocess.check_output(["ffmpeg", "-v", "error", *args])


def fetch_command(tmp: Path, fmt: str, folder: Path) -> str:
    runner = "/usr/lib/qt6/bin/qmltestrunner"
    src = (UI / "main.qml").read_text()
    block = re.search(r"(?ms)^    function _dlFetch\(.*?^    }", src)
    assert block
    (tmp / "ui").symlink_to(UI, target_is_directory=True)
    (tmp / "downloadcover.py").symlink_to(UI / "downloadcover.py")
    qml = tmp / "tst_fetch.qml"
    qml.write_text(
        'import QtQuick\nimport QtTest\nimport "ui/PodcastLogic.js" as PodcastLogic\n'
        'TestCase { name: "Fetch"; property bool downloading: true\n'
        + f"property string downloadDirPath: {json.dumps(str(folder))}\n"
        + "Timer { id: dlGuardTimer }\nQtObject { id: executable; function exec(cmd) {"
        + 'console.log("FETCHCOMMAND" + JSON.stringify(cmd)) } }\n'
        + block[0].replace("Plasmoid.configuration.downloadFormat", json.dumps(fmt))
        + '\nfunction test_fetch() { _dlFetch("example0001", false) }\n}\n'
    )
    run = subprocess.run(
        [runner, "-input", qml],
        text=True,
        capture_output=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
    )
    line = next(line for line in run.stdout.splitlines() if "FETCHCOMMAND" in line)
    return json.loads(line.split("FETCHCOMMAND", 1)[1])


@pytest.mark.parametrize(
    ("fmt", "cover", "ext"),
    [
        ("opus", "jpg", "opus"),
        ("best", "jpg", "opus"),
        ("best", "broken", "opus"),
        ("opus", "missing", "opus"),
        ("mp3", "broken", "mp3"),
        ("mp3", "jpg", "mp3"),
        ("best", "jpg", "m4a"),
        ("best", "jpg", "flac"),
        ("best", "jpg", "ogg"),
        ("best", "webp", "opus"),
    ],
)
def test_download_keeps_the_audio_and_reports_its_cover(
    tmp_path: Path, fmt: str, cover: str, ext: str
):
    real_ytdlp = shutil.which("yt-dlp")
    if not real_ytdlp or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("yt-dlp, ffmpeg and ffprobe run the media checks")
    if not Path("/usr/lib/qt6/bin/qmltestrunner").is_file():
        pytest.skip("Qt 6 runs the applet's download command")
    source = tmp_path / ("source." + ext)
    thumb = tmp_path / ("front.webp" if cover == "webp" else "front.jpg")
    codec = {
        "opus": "libopus",
        "m4a": "aac",
        "mp3": "libmp3lame",
        "flac": "flac",
        "ogg": "libvorbis",
    }[ext]
    ffmpeg("-f", "lavfi", "-i", "sine=d=0.27", "-c:a", codec, source)
    info = {
        "id": "example0001",
        "title": "DJ's (75%) Song",
        "url": source.as_uri(),
        "extractor": "generic",
        "webpage_url": source.as_uri(),
        "ext": ext,
        "vcodec": "none",
        "acodec": codec.removeprefix("lib"),
        "artist": "The Artist",
    }
    if cover != "missing":
        if cover == "broken":
            thumb.write_bytes(b"not a picture")
        else:
            ffmpeg("-f", "lavfi", "-i", "color=blue:s=48x32", "-frames:v", "1", thumb)
        info["thumbnail"] = thumb.as_uri()
    manifest = tmp_path / "source.info.json"
    manifest.write_text(json.dumps(info))
    binary = tmp_path / "yt-dlp"
    binary.write_text(
        "#!/usr/bin/env python3\nimport os, sys\n"
        + f"os.execv({real_ytdlp!r}, [{real_ytdlp!r}, '--ignore-config', '--enable-file-urls',"
        + f" '--load-info-json', {str(manifest)!r}, *sys.argv[1:-1]])\n"
    )
    binary.chmod(0o755)
    folder = tmp_path / ("My Music 75% %(title)s" if fmt == "mp3" else "My Music")
    fetch = fetch_command(tmp_path, fmt, folder)
    run = subprocess.run(
        ["sh", "-c", fetch],
        capture_output=True,
        text=True,
        timeout=25,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
    )
    assert run.returncode == 0, run.stderr
    (output,) = folder.glob("*." + ext)
    assert str(output) in run.stdout.splitlines()

    def pcm(path: Path) -> bytes:
        return ffmpeg("-i", path, "-map", "0:a:0", "-f", "s16le", "pipe:1")

    # yt-dlp's own metadata remux changes the starting granule of short Vorbis files.
    reference = source
    if ext == "ogg":
        reference = tmp_path / "before-cover.ogg"
        subprocess.run(
            [
                real_ytdlp,
                "--ignore-config",
                "--enable-file-urls",
                "--load-info-json",
                str(manifest),
                "-f",
                "bestaudio",
                "-x",
                "--embed-metadata",
                "-o",
                str(reference),
            ],
            capture_output=True,
            check=True,
        )
    assert pcm(output) == pcm(reference)
    if cover in ("jpg", "webp"):
        embedded = ffmpeg(
            "-i", output, "-map", "0:v:0", "-c", "copy", "-f", "image2pipe", "pipe:1"
        )
        assert (folder / ".covers" / (output.stem + ".jpg")).read_bytes() == embedded
        assert embedded.startswith(b"\xff\xd8\xff")
        if cover == "jpg":
            assert embedded == thumb.read_bytes()
        assert not list((folder / ".covers").glob("*.webp"))
    else:
        assert "__ONAIR_NO_COVER__" in run.stderr
        assert not list((folder / ".covers").glob("*.jpg"))


def test_failed_cover_write_keeps_the_completed_audio_and_picture(tmp_path: Path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe generate and check the fixtures")
    audio = tmp_path / "Track.mp3"
    audio.write_bytes(b"original completed download")
    covers = tmp_path / ".covers"
    covers.mkdir()
    thumb = covers / "Track.jpg"
    ffmpeg("-f", "lavfi", "-i", "color=red:s=32x32", "-frames:v", "1", thumb)
    original = thumb.read_bytes()
    # A full disk or a muxer failure can leave a partial output before failing.
    muxer = tmp_path / "ffmpeg"
    muxer.write_text(
        "#!/usr/bin/env python3\nimport pathlib, sys\n"
        "pathlib.Path(sys.argv[-1]).write_bytes(b'partial')\nsys.exit(1)\n"
    )
    muxer.chmod(0o755)
    run = subprocess.run(
        [sys.executable, "-I", UI / "downloadcover.py", audio, thumb],
        capture_output=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        check=True,
    )
    assert b"__ONAIR_NO_COVER__" in run.stderr
    assert audio.read_bytes() == b"original completed download"
    assert thumb.read_bytes() == original
    assert not list(tmp_path.glob(".onair-cover-*"))


def ogg_records(path: Path) -> tuple[list[bytes], list[int], list[bytes]]:
    packets, granules = [], []
    packet = bytearray()
    with path.open("rb") as reader:
        while head := reader.read(27):
            assert head[:5] == b"OggS\x00"
            granules.append(int.from_bytes(head[6:14], "little", signed=True))
            for size in reader.read(head[26]):
                packet.extend(reader.read(size))
                if size < 255:
                    packets.append(bytes(packet))
                    packet.clear()
    packet = packets[1]
    header = BytesIO(packet[8:] if packet.startswith(b"OpusTags") else packet[7:])

    def integer():
        return int.from_bytes(header.read(4), "little")

    vendor = header.read(integer())
    fields = [header.read(integer()) for _ in range(integer())]
    # A header-only continuation page has no completed packet to timestamp.
    return (
        [*packets[:1], vendor, header.read(), *packets[2:]],
        [n for n in granules if n >= 0],
        fields,
    )


@pytest.mark.parametrize(("ext", "codec"), [("opus", "libopus"), ("ogg", "libvorbis")])
def test_ogg_cover_changes_only_the_picture_comment(
    tmp_path: Path, ext: str, codec: str
):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe exercise both codecs")
    audio = tmp_path / ("Original." + ext)
    covers = tmp_path / ".covers"
    covers.mkdir()
    thumb = covers / "Original.jpg"
    ffmpeg("-f", "lavfi", "-i", "color=green:s=16x16", "-frames:v", "1", thumb)
    back_image = thumb.read_bytes()
    back = base64.b64encode(
        struct.pack(">II", 4, 10)
        + b"image/jpeg"
        + struct.pack(">IIIIII", 0, 16, 16, 24, 0, len(back_image))
        + back_image
    )
    back_field = b"METADATA_BLOCK_PICTURE=" + back
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=877:duration=1.3",
        "-c:a",
        codec,
        "-metadata",
        "ARTIST=Anne",
        "-metadata",
        "ARTIS2=Jüri",
        "-metadata",
        "Genre=Jazz",
        "-metadata",
        "Genr2=Folk",
        "-metadata",
        "description=A separated credit",
        "-metadata",
        "DESCRIPTIO2=A source URL",
        "-metadata",
        back_field.decode("ascii"),
        audio,
    )
    # FFmpeg accepts distinct dictionary keys. Change three equal-width names
    # on its tag page to create the repeated fields Ogg actually permits.
    data = bytearray(audio.read_bytes())
    pos = 0
    while pos < len(data):
        end = pos + 27 + data[pos + 26]
        end += sum(data[pos + 27 : end])
        page = bytes(data[pos:end])
        changed = (
            page.replace(b"ARTIS2=", b"ARTIST=")
            .replace(b"Genr2=", b"GENRE=")
            .replace(b"DESCRIPTIO2=", b"DESCRIPTION=")
        )
        if changed != page:
            page = changed[:22] + bytes(4) + changed[26:]
            crc = 0
            for octet in page:
                crc ^= octet << 24
                for _ in range(8):
                    crc = ((crc << 1) ^ (0x04C11DB7 if crc >> 31 else 0)) & 0xFFFFFFFF
            data[pos:end] = page[:22] + crc.to_bytes(4, "little") + page[26:]
        pos = end
    audio.write_bytes(data)
    original, clock, fields = ogg_records(audio)
    assert sum(value.lower().startswith(b"artist=") for value in fields) == 2
    assert sum(value.lower().startswith(b"genre=") for value in fields) == 2
    assert sum(value.lower().startswith(b"description=") for value in fields) == 2
    assert back_field in fields
    pcm = ffmpeg("-i", audio, "-map", "0:a:0", "-f", "s16le", "pipe:1")
    # Grow the header across pages, then shrink it again to replace the old cover.
    for size in ("1280x720", "32x32"):
        ffmpeg(
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=" + size + ",noise=all_strength=70:all_seed=11",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            thumb,
        )
        if size == "1280x720":
            assert thumb.stat().st_size > 2 * 65025
        result = subprocess.run(
            [sys.executable, "-I", UI / "downloadcover.py", audio, thumb],
            capture_output=True,
            check=True,
        )
        assert result.stderr == b""
        packets, after_clock, after_fields = ogg_records(audio)
        pictures = [
            value
            for value in after_fields
            if value.lower().startswith(b"metadata_block_picture=")
            and value != back_field
        ]
        assert [value for value in after_fields if value not in pictures] == fields
        assert len(pictures) == 1
        assert packets == original
        assert after_clock == clock
        assert ffmpeg("-i", audio, "-map", "0:a:0", "-f", "s16le", "pipe:1") == pcm
        assert (
            ffmpeg(
                "-i",
                audio,
                "-map",
                "0:v:m:comment:Cover (front)",
                "-c",
                "copy",
                "-f",
                "image2pipe",
                "pipe:1",
            )
            == thumb.read_bytes()
        )


@pytest.mark.parametrize("damage", ["crc", "truncated", "chained"])
def test_an_unexpected_ogg_stream_keeps_its_original_bytes(tmp_path: Path, damage: str):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe generate and check the fixtures")
    audio = tmp_path / "Sample.opus"
    covers = tmp_path / ".covers"
    covers.mkdir()
    thumb = covers / "Sample.jpg"
    ffmpeg("-f", "lavfi", "-i", "sine=d=0.25", "-c:a", "libopus", audio)
    ffmpeg("-f", "lavfi", "-i", "color=red:s=32x32", "-frames:v", "1", thumb)
    original = audio.read_bytes()
    modified = {
        "crc": original[:-1] + bytes([original[-1] ^ 1]),
        "truncated": original[:-5],
        "chained": original * 2,
    }[damage]
    audio.write_bytes(modified)
    answer = subprocess.run(
        [sys.executable, "-I", UI / "downloadcover.py", audio, thumb],
        capture_output=True,
        check=True,
    )
    assert b"__ONAIR_NO_COVER__" in answer.stderr
    assert audio.read_bytes() == modified
