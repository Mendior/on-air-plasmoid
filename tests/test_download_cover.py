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
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "package/contents/ui"
# Where a song is finished, inside the music folder.
STAGING = ".onair-incoming"


def ffmpeg(*args: str | Path) -> bytes:
    return subprocess.check_output(["ffmpeg", "-y", "-v", "error", *args])


def fetch_command(tmp: Path, fmt: str, folder: Path, video: str = "example0001") -> str:
    return command_of(tmp, folder, "_dlFetch", json.dumps(video), fmt)


def command_of(tmp: Path, folder: Path, name: str, given: str = "", fmt: str = "best") -> str:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not Path(runner).is_file():
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    src = (UI / "main.qml").read_text()
    block = re.search(rf"(?ms)^    function {name}\(.*?^    }}", src)
    assert block
    if not (tmp / "ui").exists():
        (tmp / "ui").symlink_to(UI, target_is_directory=True)
        (tmp / "downloadcover.py").symlink_to(UI / "downloadcover.py")
    qml = tmp / "tst_fetch.qml"
    qml.write_text(
        'import QtQuick\nimport QtTest\nimport "ui/PodcastLogic.js" as PodcastLogic\n'
        'import "ui/TrackLogic.js" as TrackLogic\n'
        'TestCase { id: root; name: "Fetch"; property bool downloading: true; property bool _musicDirEnsured\n'
        'property string _mprisId: "7"\nproperty string _dlCurrentQuery\nproperty string _dlPendingRaw\n'
        + f"property string downloadDirPath: {json.dumps(str(folder))}\n"
        + "Timer { id: dlGuardTimer }\nQtObject { id: executable; function exec(cmd) {"
        + 'console.log("FETCHCOMMAND" + JSON.stringify(cmd)) } }\n'
        + block[0]
        .replace("Plasmoid.configuration.downloadFormat", json.dumps(fmt))
        .replace("Plasmoid.configuration.aiHelperEnabled", "true")
        + f"\nfunction test_fetch() {{ downloading = false; {name}({given}) }}\n}}\n"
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


def song_source(
    tmp: Path, title: str, thumbnail: bool = True, video: str = "example0001", settings: tuple[str, ...] = ()
) -> None:
    """A stand-in yt-dlp: the real one, reading a made-up song from local files.

    settings stands for the listener's own yt-dlp configuration, which the engine reads first.
    """
    real_ytdlp = shutil.which("yt-dlp")
    if not real_ytdlp or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("yt-dlp, ffmpeg and ffprobe run the media checks")
    if not Path("/usr/lib/qt6/bin/qmltestrunner").is_file():
        pytest.skip("Qt 6 runs the applet's download command")
    sound, small, clip, thumb = (tmp / f"{video}.{n}" for n in ("webm", "m4a", "mp4", "jpg"))
    first = video == "example0001"
    tone = f"sine=d=8:f={440 if first else 880}"
    ffmpeg("-f", "lavfi", "-i", tone, "-c:a", "libopus", sound)
    ffmpeg("-f", "lavfi", "-i", tone, "-c:a", "aac", small)
    ffmpeg("-f", "lavfi", "-i", "testsrc=d=8:s=160x120:r=5", "-c:v", "libx264", clip)
    ffmpeg("-f", "lavfi", "-i", f"color={'blue' if first else 'red'}:s=48x32", "-frames:v", "1", thumb)
    aac, h264 = {"ext": "m4a", "acodec": "mp4a.40.2"}, {"ext": "mp4", "vcodec": "avc1"}
    info = {
        "id": video,
        "title": title,
        "description": f"About {video}",
        "extractor": "generic",
        "extractor_key": "Generic",
        "webpage_url": "https://www.youtube.com/watch?v=" + video,
        "formats": [
            {"format_id": "140", "url": small.as_uri(), "vcodec": "none", "abr": 128, **aac},
            {"format_id": "251", "url": sound.as_uri(), "vcodec": "none", "abr": 160}
            | {"ext": "webm", "acodec": "opus"},
            {"format_id": "137", "url": clip.as_uri(), "acodec": "none", "height": 120, **h264},
        ],
    }
    if thumbnail:
        info["thumbnail"] = thumb.as_uri()
    manifest = tmp / "source.info.json"
    manifest.write_text(json.dumps(info))
    binary = tmp / "yt-dlp"
    binary.write_text(
        "#!/usr/bin/env python3\nimport os, sys\n"
        + f"os.execv({real_ytdlp!r}, [{real_ytdlp!r}, '--ignore-config', '--enable-file-urls',"
        + f" *{list(settings)!r}, '--load-info-json', {str(manifest)!r}, *sys.argv[1:-1]])\n"
    )
    binary.chmod(0o755)


def run_fetch(tmp: Path, fetch: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", "-c", fetch],
        input="",
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}"},
    )


@pytest.mark.parametrize("fmt", ["best", "opus", "mp3", "mp4"])
def test_downloading_a_song_again_leaves_the_playing_file_alone(tmp_path: Path, fmt: str):
    """The second download was written over the file on air: the sound broke off for good."""
    song_source(tmp_path, "Song")
    folder = tmp_path / "My Music"
    fetch = fetch_command(tmp_path, fmt, folder)
    first = run_fetch(tmp_path, fetch)
    assert first.returncode == 0, first.stderr
    path = Path(first.stdout.splitlines()[-1])
    with path.open("rb") as player:
        playing = player.read()
        again = run_fetch(tmp_path, fetch)
        assert again.returncode == 0, again.stderr
        assert again.stdout.splitlines()[-1] == str(path)
        player.seek(0)
        assert player.read() == playing, "the file being played was rewritten in place"
    assert path.is_file()
    assert [p.name for p in folder.iterdir() if not p.name.startswith(".")] == [path.name]


@pytest.mark.parametrize("fmt", ["best", "opus", "mp3", "mp4"])
def test_two_songs_of_one_name_are_both_kept(tmp_path: Path, fmt: str):
    """A song's own channel titles it by the song alone, so two artists' "Home" met under one name:
    the second replaced the first, or was called downloaded without ever being fetched."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Home")
    first = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder))
    assert first.returncode == 0, first.stderr
    mine = Path(first.stdout.splitlines()[-1])
    before = mine.read_bytes()
    song_source(tmp_path, "Home", video="example0002")
    second = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder, "example0002"))
    assert second.returncode == 0, second.stderr
    other = Path(second.stdout.splitlines()[-1])
    assert mine.read_bytes() == before, "the song that was there is gone"
    assert other != mine and other.is_file()
    assert other.name == "Home (2)" + mine.suffix
    if fmt != "mp4":
        covers = [(folder / ".covers" / (p.stem + ".jpg")).read_bytes() for p in (mine, other)]
        assert covers == [(tmp_path / f"example000{n}.jpg").read_bytes() for n in (1, 2)]
    # Each of them is known for what it is when it is fetched once more.
    again = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder, "example0002"))
    assert again.stdout.splitlines()[-1] == str(other)
    assert sorted(p.name for p in folder.iterdir() if not p.name.startswith(".")) == sorted([mine.name, other.name])
    assert mine.read_bytes() == before
    assert not (folder / STAGING).exists()


def test_a_name_that_begins_with_dots_is_not_hidden(tmp_path: Path):
    """The widget said "Track downloaded", and My Music did not have it: a dot in front hides a file."""
    folder = tmp_path / "My Music"
    names = ["And Justice for All.opus", "And Justice for All (2).opus"]
    for number, name in enumerate(names, 1):
        song_source(tmp_path, "... And Justice for All", video=f"example000{number}")
        run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder, f"example000{number}"))
        assert run.returncode == 0, run.stderr
        assert run.stdout.splitlines()[-1] == str(folder / name)
        shown = subprocess.run(["ffprobe", "-v", "error", "-show_streams", folder / name], capture_output=True, text=True)
        assert "title=... And Justice for All\n" in shown.stdout
    assert sorted(p.name for p in folder.iterdir()) == sorted([".covers", *names])
    covers = [(folder / ".covers" / name).with_suffix(".jpg").read_bytes() for name in names]
    assert covers == [(tmp_path / f"example000{n}.jpg").read_bytes() for n in (1, 2)]


@pytest.mark.parametrize("fmt", ["best", "mp3", "mp4"])
@pytest.mark.parametrize("setting", ["cover", "archive", "command"])
def test_the_listeners_own_settings_do_not_lose_the_song(tmp_path: Path, fmt: str, setting: str):
    """What a listener has set for yt-dlp elsewhere applied here as well: a song in the archive was
    never found, a picture embedded twice left the file behind, and a command of theirs moved it."""
    folder, archive, taken = tmp_path / "My Music", tmp_path / "archive", tmp_path / "taken"
    archive.write_text("generic example0001\n")
    taken.mkdir()
    settings = {
        "cover": ("--embed-thumbnail",),
        "archive": ("--download-archive", str(archive)),
        "command": ("--exec", f"mv {{}} '{taken}'"),
    }[setting]
    song_source(tmp_path, "Song", settings=settings)
    run = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder))
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip(), "nothing was fetched"
    path = Path(run.stdout.splitlines()[-1])
    assert path.parent == folder and path.is_file()
    assert not list(taken.iterdir())
    assert not (folder / STAGING).exists()


def test_what_the_listener_has_asked_for_besides_the_song_comes_along(tmp_path: Path):
    """Subtitles, a description: theirs, and a file of theirs that is there already stays as it is."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song", settings=("--write-info-json",))
    fetch = fetch_command(tmp_path, "best", folder)
    assert run_fetch(tmp_path, fetch).returncode == 0
    beside = folder / "Song.info.json"
    assert json.loads(beside.read_text())["title"] == "Song"
    beside.write_text("edited since")
    assert run_fetch(tmp_path, fetch).returncode == 0
    assert beside.read_text() == "edited since"
    assert not (folder / STAGING).exists()


def test_a_song_arrives_even_if_its_cover_helper_falls_over(tmp_path: Path):
    """The file is finished by then, and nobody looks for it in a hidden folder."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song")
    python = tmp_path / "python3"
    python.write_text(f"#!/bin/sh\ncase \"$2\" in *downloadcover.py) exit 3;; esac\nexec {sys.executable} \"$@\"\n")
    python.chmod(0o755)
    run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder))
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines()[-1] == str(folder / "Song.opus")
    assert (folder / "Song.opus").is_file()


@pytest.mark.parametrize("fmt", ["best", "opus", "mp3", "mp4"])
def test_a_song_that_cannot_be_moved_in_is_not_called_downloaded(tmp_path: Path, fmt: str):
    """It waits where it was finished, and the next try brings it."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song")
    fetch = fetch_command(tmp_path, fmt, folder)
    mover = tmp_path / "mv"
    mover.write_text("#!/bin/sh\necho 'mv: No space left on device' >&2\nexit 1\n")
    mover.chmod(0o755)
    run = run_fetch(tmp_path, fetch)
    assert run.returncode == 1
    assert not run.stdout.strip()
    assert "No space left on device" in run.stderr
    assert list((folder / STAGING).glob("*/Song.*")), "the finished song was thrown away"
    mover.unlink()
    run = run_fetch(tmp_path, fetch)
    assert run.returncode == 0, run.stderr
    assert Path(run.stdout.splitlines()[-1]).is_file()
    assert not (folder / STAGING).exists()


def cut_off(tmp: Path, fetch: str) -> None:
    """A download that ends in the middle of its conversion: a logout, a full disk, the time limit."""
    cutter = tmp / "ffmpeg"
    cutter.write_text(
        f"#!/bin/sh\nfor out; do :; done\n{shutil.which('ffmpeg')} \"$@\" || exit\n"
        'case $out in file:*) out=${out#file:};; *) exit 0;; esac\n'
        'head -c 9000 "$out" > "$out.half" && mv "$out.half" "$out" && kill -9 $PPID\n'
    )
    cutter.chmod(0o755)
    assert run_fetch(tmp, fetch).returncode, "nothing was cut off"
    cutter.unlink()


def seconds(path: Path) -> float:
    return len(ffmpeg("-i", path, "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1")) / 16000


def shown(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))


CUT_THEN = [("best", "best"), ("opus", "opus"), ("mp3", "mp3"), ("mp4", "mp4")]
CUT_THEN += [("mp4", "best"), ("best", "mp4"), ("mp3", "best"), ("opus", "mp3")]


@pytest.mark.parametrize(("cut", "then"), CUT_THEN)
def test_a_download_that_was_cut_off_does_not_spoil_the_next(tmp_path: Path, cut: str, then: str):
    """Half an MP3 was taken for the finished song and put in the place of the whole one. What was
    left of another format came along into the music folder: a video without sound, a raw file."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song")
    fetch = fetch_command(tmp_path, then, folder)
    path = Path(run_fetch(tmp_path, fetch).stdout.splitlines()[-1])
    whole = path.read_bytes()
    cut_off(tmp_path, fetch_command(tmp_path, cut, folder))
    assert shown(folder) == [path.name] and path.read_bytes() == whole
    again = run_fetch(tmp_path, fetch)
    assert again.returncode == 0, again.stderr
    assert again.stdout.splitlines()[-1] == str(path)
    assert seconds(path) == pytest.approx(8, abs=0.1), "half a song took the place of the whole one"
    assert shown(folder) == [path.name]
    assert not (folder / STAGING).exists()


@pytest.mark.parametrize("fmt", ["best", "mp3", "mp4"])
def test_a_video_renamed_since_the_download_was_cut_off_leaves_one_file(tmp_path: Path, fmt: str):
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song")
    cut_off(tmp_path, fetch_command(tmp_path, fmt, folder))
    song_source(tmp_path, "Song (Official Video)")
    run = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder))
    assert run.returncode == 0, run.stderr
    assert shown(folder) == [Path(run.stdout.splitlines()[-1]).name]


@pytest.mark.parametrize("fmt", ["opus", "mp3"])
def test_half_a_song_in_the_listeners_own_working_folder_is_not_the_song(tmp_path: Path, fmt: str):
    """yt-dlp can be told to work elsewhere, on a faster disk say. The half stayed there."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song", settings=("-P", f"temp:{tmp_path / 'work'}"))
    fetch = fetch_command(tmp_path, fmt, folder)
    cut_off(tmp_path, fetch)
    run = run_fetch(tmp_path, fetch)
    assert run.returncode == 0, run.stderr
    assert seconds(Path(run.stdout.splitlines()[-1])) == pytest.approx(8, abs=0.1)


def test_a_picture_fetched_whole_is_not_fetched_again(tmp_path: Path):
    """A long video on a slow line needs more than one go, and each has half an hour."""
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song")
    fetch = fetch_command(tmp_path, "mp4", folder)
    cut_off(tmp_path, fetch)
    (tmp_path / "example0001.mp4").unlink()
    run = run_fetch(tmp_path, fetch)
    assert run.returncode == 0, run.stderr
    assert shown(folder) == ["Song.mp4"]


def test_a_new_try_goes_on_from_what_was_fetched(tmp_path: Path):
    folder = tmp_path / "My Music"
    fetch = fetch_command(tmp_path, "best", folder)
    binary = tmp_path / "yt-dlp"
    binary.write_text("#!/bin/sh\nexit 1\n")
    binary.chmod(0o755)
    place = folder / STAGING / "7-example0001"
    place.mkdir(parents=True)
    fetched = {"Song.webm.part", "Song.webm.part-Frag3", "Song.webm.ytdl", "Song.f137.mp4", "Song.f251-drc.webm"}
    for name in {*fetched, "Song.webm", "Song.mp3", "Song.temp.mp4", "Song.jpg", "Song.description"}:
        (place / name).write_bytes(b"x")
    assert run_fetch(tmp_path, fetch).returncode == 1
    assert {p.name for p in place.iterdir()} == fetched


@pytest.mark.parametrize("fmt", ["best", "mp4"])
def test_a_download_goes_on_where_the_line_broke(tmp_path: Path, fmt: str):
    """Even if the listener has yt-dlp write straight onto the name: half a video that is called what
    the whole one is would be taken for it."""
    whole = threading.Event()
    starts: list[int] = []

    class Line(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            data = (tmp_path / Path(self.path).name).read_bytes()
            start = int(self.headers.get("Range", "bytes=0-")[6:].partition("-")[0])
            starts.append(start)
            self.send_response(206 if start else 200)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            self.wfile.write(data[start : None if whole.is_set() else len(data) // 2])

    folder = tmp_path / "My Music"
    with ThreadingHTTPServer(("127.0.0.1", 0), Line) as line:
        threading.Thread(target=line.serve_forever, daemon=True).start()
        for settings in (("--no-part",), ()):
            song_source(tmp_path, "Song", settings=settings)
            manifest = tmp_path / "source.info.json"
            info = json.loads(manifest.read_text())
            for entry in info["formats"]:
                entry["url"] = f"http://127.0.0.1:{line.server_port}/{Path(entry['url']).name}"
            manifest.write_text(json.dumps(info))
            starts.clear()
            run = run_fetch(tmp_path, fetch_command(tmp_path, fmt, folder))
            assert (run.returncode == 0) == whole.is_set(), run.stderr
            whole.set()
        line.shutdown()
    assert min(starts) > 0, "what had been fetched was fetched again"
    assert seconds(Path(run.stdout.splitlines()[-1])) == pytest.approx(8, abs=0.1)


def test_side_files_go_into_the_folder_the_listener_gave_them(tmp_path: Path):
    """The folder was there from the first song on, and the second one's description was lost."""
    folder = tmp_path / "My Music"
    given = ("--write-description", "-P", "description:notes")
    for video, title in (("example0001", "One"), ("example0002", "Two")):
        song_source(tmp_path, title, video=video, settings=given)
        run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder, video))
        assert run.returncode == 0, run.stderr
        assert (folder / "notes" / f"{title}.description").read_text() == f"About {video}"


def test_a_cover_is_found_whatever_the_listener_calls_theirs(tmp_path: Path):
    folder = tmp_path / "My Music"
    song_source(tmp_path, "Song", settings=("-o", "thumbnail:front-%(id)s.%(ext)s"))
    run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder))
    assert run.returncode == 0, run.stderr
    assert [p.name for p in (folder / ".covers").iterdir()] == ["Song.jpg"]


def test_a_song_is_shown_in_the_folder_it_was_asked_into(tmp_path: Path):
    """A music folder on another disk is often a link. The song's own path led behind it, and
    Show in My Music found nothing under that name."""
    disk = tmp_path / "disk"
    disk.mkdir()
    folder = tmp_path / "My Music"
    folder.symlink_to(disk, target_is_directory=True)
    song_source(tmp_path, "Song")
    run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder))
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines()[-1] == str(folder / "Song.opus")
    assert (disk / "Song.opus").is_file()


def test_an_unfinished_download_stays_out_of_the_music_folder(tmp_path: Path):
    """A song half written, or half converted, was listed in My Music and could be played."""
    song_source(tmp_path, "Song")
    folder = tmp_path / "My Music"
    seen = tmp_path / "seen"
    muxer = tmp_path / "ffmpeg"
    real = shutil.which("ffmpeg")
    muxer.write_text(f"#!/bin/sh\nls '{folder}' >> '{seen}'\nexec {real} \"$@\"\n")
    muxer.chmod(0o755)
    shutil.copy(shutil.which("ffprobe") or "", tmp_path / "ffprobe")
    run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder))
    assert run.returncode == 0, run.stderr
    assert seen.is_file(), "ffmpeg was not used: the check saw nothing"
    listed = [name for name in seen.read_text().splitlines() if name.strip()]
    assert not [name for name in listed if name != "Song.opus"], listed


def test_a_title_longer_than_a_file_name_still_downloads(tmp_path: Path):
    """A hundred characters are allowed in a title, and in Japanese they need 300 bytes."""
    song_source(tmp_path, "歌" * 100)
    folder = tmp_path / "My Music"
    run = run_fetch(tmp_path, fetch_command(tmp_path, "best", folder))
    assert run.returncode == 0, run.stderr
    (path,) = folder.glob("*.opus")
    assert set(path.stem) == {"歌"}
    assert (folder / ".covers" / (path.stem + ".jpg")).is_file()


def test_a_download_gives_way_to_the_sound_and_the_panel(tmp_path: Path):
    """It shares the panel's share of the processor, and it must not wait for a keyboard."""
    folder = tmp_path / "My Music"
    fetch = fetch_command(tmp_path, "best", folder)
    seen = tmp_path / "seen"
    binary = tmp_path / "yt-dlp"
    binary.write_text(f"#!/bin/sh\nreadlink /proc/self/fd/0 >> '{seen}'\nexit 1\n")
    # Asked for, not measured: ananicy moves running programs about by itself.
    wrapper = tmp_path / "nice"
    wrapper.write_text(f"#!/bin/sh\necho \"$1 $2 ${{3##*/}}\" >> '{seen}'\nshift 2\nexec \"$@\"\n")
    for program in (binary, wrapper):
        program.chmod(0o755)
    run = run_fetch(tmp_path, fetch)
    assert run.returncode == 1
    assert seen.read_text().splitlines() == ["-n 19 yt-dlp", "/dev/null"]


HEAVY = [
    pytest.param("_startDownload", '"Artist - Song", ""', "yt-dlp", 3, id="search"),
    pytest.param("_dlFetch", '"example0001"', "yt-dlp", 3, id="song"),
    pytest.param("downloadTrack", '"Artist - Song"', "claude", 0, id="title"),
]


def run_heavy(tmp: Path, manager: str, name: str, given: str, program: str) -> tuple[int, str, list[str]]:
    """Run one step with a stand-in for its program and for systemd-run."""
    seen = tmp / "seen"
    for path, lines in [(tmp / program, f"echo \"apart=$APART\" >> '{seen}'\nexit 3\n"), (tmp / "systemd-run", manager)]:
        path.write_text("#!/bin/sh\n" + lines)
        path.chmod(0o755)
    run = run_fetch(tmp, command_of(tmp, tmp / "My Music", name, given))
    return run.returncode, run.stderr, seen.read_text().splitlines() if seen.exists() else []


@pytest.mark.parametrize(("name", "given", "program", "code"), HEAVY)
def test_a_heavy_helper_is_not_charged_to_the_panel(tmp_path: Path, name: str, given: str, program: str, code: int):
    """Where Plasma's memory is limited, the panel had to wait for whatever yt-dlp took of it: it
    stood still for up to five seconds at a time, and a whole download long."""
    asked = tmp_path / "asked"
    manager = (
        f"echo \"$(cat /proc/$PPID/comm) $*\" >> '{asked}'\n"
        'while [ "${1#-}" != "$1" ]; do shift; done\nAPART=yes exec "$@"\n'
    )
    assert run_heavy(tmp_path, manager, name, given, program)[::2] == (code, ["apart=yes"])
    # The clock stays outside: when the panel goes, it is the clock that takes the helper along.
    for line in asked.read_text().splitlines():
        assert line.startswith("timeout --user --scope -q --collect --slice=background.slice ")


@pytest.mark.parametrize(("name", "given", "program", "code"), HEAVY)
def test_a_heavy_helper_runs_as_before_where_it_cannot_be_set_apart(
    tmp_path: Path, name: str, given: str, program: str, code: int
):
    """Not every system runs on systemd, and its complaint is no reason to show the listener."""
    refusal = "echo 'Failed to connect to bus' >&2\nexit 1\n"
    assert run_heavy(tmp_path, refusal, name, given, program) == (code, "", ["apart="])


def test_a_download_does_not_wait_for_a_systemd_that_does_not_answer(tmp_path: Path):
    assert run_heavy(tmp_path, "exec sleep 8\n", "_dlFetch", '"example0001"', "yt-dlp") == (3, "", ["apart="])


def test_leftovers_of_broken_downloads_go_after_a_week(tmp_path: Path):
    folder = tmp_path / "My Music"
    fetch = fetch_command(tmp_path, "best", folder)
    binary = tmp_path / "yt-dlp"
    binary.write_text("#!/bin/sh\nexit 1\n")
    binary.chmod(0o755)
    gone, used = folder / STAGING / "7-old", folder / STAGING / "8-new"
    old = [folder / "Old.webm.part", gone / ".covers" / "Old.jpg", gone / "Old.webm.part"]
    # yt-dlp may date a file by its upload, so an old one is no leftover in a folder that is in use.
    new = [folder / "New.webm.part", used / "New.webm.part", used / "New.webm"]
    # And a folder that only sounds like it is somebody else's.
    mine = [folder / "Mine.opus", folder / ".incoming" / "album" / "Mine.flac"]
    for path in [*old, *new, *mine]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    for path in [*old, old[1].parent, gone, new[2], *mine, mine[1].parent, mine[1].parent.parent]:
        os.utime(path, (path.stat().st_atime - 8 * 24 * 3600, path.stat().st_mtime - 8 * 24 * 3600))
    assert run_fetch(tmp_path, fetch).returncode == 1
    assert not [p for p in [*old, gone] if p.exists()]
    assert not [p for p in [*new, *mine] if not p.exists()]


@pytest.mark.parametrize("linked", [False, True], ids=["a folder", "a link to one"])
def test_what_a_killed_helper_left_in_the_music_folder_is_cleared(tmp_path: Path, linked: bool):
    """The hidden copy of a long FLAC recording takes hundreds of megabytes, and nothing showed it."""
    folder = tmp_path / "My 'Music'"
    if linked:
        (tmp_path / "disk").mkdir()
        folder.symlink_to("disk")
    command = command_of(tmp_path, folder, "_ensureMusicDir")
    podcasts = folder / "Podcasts"
    podcasts.mkdir(parents=True)
    age = 3 * 24 * 3600

    def put(path: Path, old: bool, inside: str = "") -> Path:
        if inside:
            path.mkdir()
            (path / inside).write_bytes(b"x")
        else:
            path.write_bytes(b"x")
        if old:
            os.utime(path, (path.stat().st_atime - age, path.stat().st_mtime - age))
        return path

    gone = [
        put(folder / ".onair-flac-ab12.part", True),
        put(folder / ".onair-cover-ab12", True, "Song.opus"),
        put(folder / ".onair-song-ab12", True, "audio.part"),
        put(podcasts / ".onair-trim-ab12", True, "copy.flac"),
        put(podcasts / "Episode.mp3.part", True),
        put(podcasts / ".episode.Ab12Cd34", True),
    ]
    kept = [
        put(folder / ".onair-flac-cd34.part", False),
        put(folder / ".onair-cover-cd34", False, "Song.opus"),
        # A recording is made in here, and may be all there is of it.
        put(folder / ".onair-48-7", True, "audio.flac"),
        put(folder / "Recording.flac", True),
        put(folder / ".covers", True, "Song.jpg"),
        put(podcasts / "Episode.mp3", True),
        put(podcasts / ".episode.Ef56Gh78", False),
    ]
    run = subprocess.run(["sh", "-c", command], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "__MUSICDIR_OK__"
    assert not [p.name for p in gone if p.exists()]
    assert not [p.name for p in kept if not p.exists()]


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
