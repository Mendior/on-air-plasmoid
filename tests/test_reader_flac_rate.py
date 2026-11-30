# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Read the bit rate of the FLAC frames the relay has recorded."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

READER = Path(__file__).resolve().parents[1] / "package/contents/ui/reader.py"


def _info(path: Path) -> dict[str, int | str]:
    result = subprocess.run([sys.executable, str(READER), "--oggbuf-info", str(path)],
                            check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout) if result.stdout else {}


def _encode(path: Path, codec: str, rate: int, seconds: int = 4, serial: int = 0) -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("real relay file and independent packet sizes need FFmpeg")
    source = f"anoisesrc=duration={seconds}:sample_rate={rate}:seed=143"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source,
                    "-ac", "2", "-c:a", codec, "-metadata", "artist=Ülo",
                    "-metadata", "title=Öö", "-fflags", "+bitexact",
                    "-serial_offset", str(serial), "-page_duration", "200000",
                    "-f", "ogg", str(path)], check=True, timeout=30)


def _packets(path: Path) -> list[dict[str, int]]:
    output = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a",
                                      "-show_packets", "-show_entries", "packet=size,pts,duration,pos",
                                      "-of", "json", str(path)], timeout=30)
    return [{k: int(v) for k, v in row.items()} for row in json.loads(output)["packets"]]


def _rate(packets: list[dict[str, int]], rate: int) -> int:
    return round(sum(p["size"] for p in packets) * 8 * rate
                 / (sum(p["duration"] for p in packets) * 1000))


def _pages(blob: bytes) -> list[bytes]:
    pages = []
    i = 0
    while i < len(blob):
        assert blob[i:i + 4] == b"OggS"
        payload = i + 27 + blob[i + 26]
        end = payload + sum(blob[i + 27:payload])
        pages.append(blob[i:end])
        i = end
    return pages


def _with_crc(page: bytes | bytearray) -> bytes:
    # Reference form of the Ogg polynomial, applied to the bytes in wire order.
    data = bytearray(page)
    data[22:26] = bytes(4)
    crc = 0
    for value in data:
        crc ^= value << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc & (1 << 31) else 0)) & 0xffffffff
    data[22:26] = crc.to_bytes(4, "little")
    return bytes(data)


def test_compressed_rate_and_title_match_the_demuxer(tmp_path):
    path = tmp_path / "audio.oga"
    _encode(path, "flac", 48000)
    expected = _rate(_packets(path), 48000)
    info = _info(path)
    assert info.get("kbps", 0) == expected
    assert info["title"] == "Ülo - Öö"


def test_partial_first_page_of_large_buffer_and_growing_last_page(tmp_path):
    path = tmp_path / "high-rate.oga"
    _encode(path, "flac", 192000, seconds=10)
    packets = _packets(path)
    blob = path.read_bytes()
    pages = _pages(blob)
    # A writer is halfway through its last page. The first page visible in
    # full provides the first sample position, after its last completed frame.
    end = len(blob) - len(pages[-1])
    path.write_bytes(blob[:end + len(pages[-1]) // 2])
    start = path.stat().st_size - 4 * 1024 * 1024
    assert start > len(pages[0])
    first_page = next(p["pos"] for p in packets if p["pos"] >= start)
    through_first = max(p["pts"] + p["duration"] for p in packets if p["pos"] == first_page)
    through_last = int.from_bytes(pages[-2][6:14], "little")
    whole = [p for p in packets if through_first <= p["pts"] < through_last]
    assert _info(path).get("kbps", 0) == _rate(whole, 192000)


def test_broken_pages_and_unknown_logical_streams_do_not_supply_a_rate(tmp_path):
    path = tmp_path / "audio.oga"
    other = tmp_path / "next.oga"
    check = tmp_path / "check.oga"
    _encode(path, "flac", 48000)
    _encode(other, "libvorbis", 44100, serial=17)
    pages = _pages(path.read_bytes())
    foreign = _pages(other.read_bytes())
    damaged = bytearray(pages[5])
    damaged[6] ^= 0x40  # still plausible timestamp, wrong checksum
    for label, parts in {
        "less than one second": pages[:3],
        "page missing": pages[:4] + pages[5:],
        "corrupt granule": [*pages[:5], damaged, *pages[6:]],
        "foreign page": [*pages[:-2], foreign[3], *pages[-2:]],
        "partial foreign page": [*pages[:-1], foreign[3][:32]],
        "next chain just started": pages + foreign[:1],
        "next chain": pages + foreign,
    }.items():
        check.write_bytes(b"".join(parts))
        assert _info(check)["kbps"] == 0, label
    assert _info(other) == {"title": "Ülo - Öö", "kbps": 0}
    assert _info(tmp_path / "missing") == {"title": "", "kbps": 0}


def test_new_flac_chain_uses_its_own_sample_rate(tmp_path):
    first, second, chain = (tmp_path / name for name in ("old.oga", "new.oga", "chain.oga"))
    _encode(first, "flac", 48000)
    _encode(second, "flac", 96000, serial=34)
    chain.write_bytes(first.read_bytes() + second.read_bytes())
    assert _info(chain).get("kbps", 0) == _rate(_packets(second), 96000)


def test_ogg_capture_pattern_inside_a_comment_is_still_a_comment(tmp_path):
    path = tmp_path / "audio.oga"
    _encode(path, "flac", 48000)
    pages = _pages(path.read_bytes())
    assert b"ffmpeg" in pages[1]
    pages[1] = _with_crc(pages[1].replace(b"ffmpeg", b"OggS\x00\x02"))
    path.write_bytes(b"".join(pages))
    assert _info(path).get("kbps", 0) == _rate(_packets(path), 48000)


def test_last_chain_can_start_after_an_unidentified_tail_fragment(tmp_path):
    chain = tmp_path / "chain.oga"
    parts = [tmp_path / f"part-{i}.oga" for i in range(3)]
    for i, (rate, seconds) in enumerate(((48000, 1), (192000, 10), (96000, 2))):
        _encode(parts[i], "flac", rate, seconds, serial=i)
    chain.write_bytes(b"".join(path.read_bytes() for path in parts))
    start = chain.stat().st_size - 4 * 1024 * 1024
    assert parts[0].stat().st_size < start < parts[0].stat().st_size + parts[1].stat().st_size
    assert _info(chain).get("kbps", 0) == _rate(_packets(parts[2]), 96000)


@pytest.mark.parametrize("initial_rate", [48000, 192000])
def test_a_later_chains_identification_can_age_out_of_the_tail(tmp_path: Path, initial_rate: int) -> None:
    first, second, chain = (tmp_path / name for name in ("old.oga", "new.oga", "chain.oga"))
    _encode(first, "flac", initial_rate, seconds=3, serial=16)
    _encode(second, "flac", 192000, seconds=12, serial=72)
    old, new = first.read_bytes(), second.read_bytes()
    chain.write_bytes(old + new)
    start = len(new) - 4 * 1024 * 1024
    packets = _packets(second)
    first_page = next(p["pos"] for p in packets if p["pos"] >= start)
    through_first = max(p["pts"] + p["duration"] for p in packets if p["pos"] == first_page)
    expected = _rate([p for p in packets if p["pts"] >= through_first], 192000)
    assert first_page > 79
    assert _info(chain).get("kbps", 0) == expected

    damaged = bytearray(new)
    damaged[55] ^= 1  # a plausible sample rate without a valid STREAMINFO page
    chain.write_bytes(old + damaged)
    assert _info(chain)["kbps"] == 0


@pytest.mark.parametrize("rate", [96000, 11025, 12340])
def test_valid_page_with_a_stale_sample_rate_does_not_override_its_frames(tmp_path: Path, rate: int) -> None:
    path = tmp_path / "remux.oga"
    _encode(path, "flac", rate)
    expected = _rate(_packets(path), rate)
    assert _info(path)["kbps"] == expected
    pages = _pages(path.read_bytes())
    head = bytearray(pages[0])
    # A remux can repeat the preceding station's STREAMINFO even though it
    # already carries the new station's frames. Its Ogg CRC is valid.
    head[55:58] = ((44100 << 4) | (head[57] & 15)).to_bytes(3, "big")
    pages[0] = _with_crc(head)
    path.write_bytes(b"".join(pages))
    assert _info(path)["kbps"] == 0
