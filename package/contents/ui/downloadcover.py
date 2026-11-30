# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Attach the downloaded picture to finished audio, keeping the audio packets."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def picture(thumb: Path, scratch: Path) -> tuple[Path, int, int]:
    """Decode a frame before using the sidecar in the library or in a tag."""
    with thumb.open("rb") as source:
        magic = source.read(12)
    if magic.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg_pipe"
    elif magic.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png_pipe"
    elif magic.startswith(b"RIFF") and magic[8:] == b"WEBP":
        fmt = "webp_pipe"
    elif magic.startswith((b"GIF87a", b"GIF89a")):
        fmt = "gif"
    else:
        raise ValueError("unrecognized cover")
    source_args = ["-f", fmt, "-i", str(thumb)]
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-read_intervals",
            "%+#1",
            *source_args,
            "-show_frames",
            "-show_entries",
            "frame=width,height",
            "-of",
            "json",
        ],
        capture_output=True,
        timeout=20,
    )
    frames = json.loads(probe.stdout or b"{}").get("frames") or []
    if probe.returncode or probe.stderr or not frames:
        raise ValueError("unreadable cover")
    jpeg = thumb.with_suffix(".jpg")
    if fmt != "jpeg_pipe":
        converted = scratch / "cover.jpg"
        ffmpeg([*source_args, "-frames:v", "1", "-update", "1", str(converted)])
        os.replace(converted, jpeg)
    elif jpeg != thumb:
        shutil.copyfile(thumb, scratch / "cover.jpg")
        os.replace(scratch / "cover.jpg", jpeg)
    if jpeg != thumb:
        thumb.unlink()
    return jpeg, frames[0]["width"], frames[0]["height"]


def ffmpeg(args: list[str]) -> None:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=300,
    )


def attach(audio: Path, thumb: Path) -> None:
    # yt-dlp's thumbnail record can keep the path from before MoveFiles.
    thumb = audio.parent / ".covers" / thumb.name
    if (
        thumb.stem != audio.stem
        or thumb.is_symlink()
        or thumb.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".gif")
    ):
        raise ValueError("no cover for this download")
    with tempfile.TemporaryDirectory(prefix=".onair-cover-", dir=audio.parent) as temp:
        scratch = Path(temp)
        try:
            jpeg, width, height = picture(thumb, scratch)
        except ValueError:
            # The library otherwise advertises this invalid image as album art.
            thumb.unlink(missing_ok=True)
            raise
        result = scratch / audio.name
        suffix = audio.suffix.lower()
        args = ["-i", str(audio)]
        if suffix in (".opus", ".ogg", ".oga"):
            # Python -I excludes even this installed script's own directory.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from oggcover import save_cover

            save_cover(audio, result, jpeg, width, height)
        elif suffix in (".mka", ".mkv"):
            args += [
                "-map",
                "0:a",
                "-c",
                "copy",
                "-attach",
                str(jpeg),
                "-metadata:s:t:0",
                "mimetype=image/jpeg",
                "-metadata:s:t:0",
                "filename=cover.jpg",
            ]
        elif suffix in (".mp3", ".m4a", ".mp4", ".m4v", ".mov", ".flac"):
            args += [
                "-i",
                str(jpeg),
                "-map",
                "0:a",
                "-map",
                "1:v:0",
                "-c",
                "copy",
                "-disposition:v:0",
                "attached_pic",
            ]
            if suffix == ".mp3":
                args += ["-id3v2_version", "3"]
        else:
            raise ValueError("container has no cover support")
        if suffix not in (".opus", ".ogg", ".oga"):
            ffmpeg([*args, str(result)])
        shutil.copystat(audio, result)
        os.replace(result, audio)


if __name__ == "__main__":
    try:
        attach(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"__ONAIR_NO_COVER__ {exc}", file=sys.stderr)
