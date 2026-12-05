from __future__ import annotations

import re
import struct
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ISRC_PATTERN = re.compile(r"^[A-Z]{2}-?[A-Z0-9]{3}-?\d{2}-?\d{5}$")
UPC_PATTERN = re.compile(r"^\d{12,14}$")


def inspect_image_file(file_path: Path) -> Dict[str, Any]:
    """Pure-Python PNG/JPEG header parser to inspect cover art dimensions & format."""
    if not file_path.exists():
        return {"valid": False, "error": "Artwork file not found on disk."}

    size_bytes = file_path.stat().st_size
    with file_path.open("rb") as f:
        header = f.read(64)
        f.seek(0)
        data = f.read(min(size_bytes, 2 * 1024 * 1024))

    # PNG check
    if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
        width, height = struct.unpack(">II", header[16:24])
        bit_depth = header[24] if len(header) > 24 else 8
        color_type = header[25] if len(header) > 25 else 2
        return {
            "valid": True,
            "format": "PNG",
            "width": width,
            "height": height,
            "size_bytes": size_bytes,
            "bit_depth": bit_depth,
            "color_mode": "RGB/RGBA" if color_type in (2, 6) else f"color_type_{color_type}",
            "is_square": width == height,
        }

    # JPEG check
    if header.startswith(b"\xff\xd8"):
        idx = 2
        length = len(data)
        while idx < length - 9:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            # Skip padding FFs
            while marker == 0xFF and idx + 2 < length:
                idx += 1
                marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[idx + 5 : idx + 9])
                components = data[idx + 9] if idx + 9 < length else 3
                return {
                    "valid": True,
                    "format": "JPEG",
                    "width": width,
                    "height": height,
                    "size_bytes": size_bytes,
                    "color_mode": "RGB" if components == 3 else ("CMYK" if components == 4 else "Grayscale"),
                    "is_square": width == height,
                }
            if idx + 4 > length:
                break
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2:
                break
            idx += 2 + seg_len
        return {"valid": False, "error": "Could not parse JPEG SOF dimensions."}

    # SVG fallback (for demo or vector uploads - flagged as non-DSP)
    if b"<svg" in header[:64].lower():
        return {
            "valid": True,
            "format": "SVG",
            "width": 3000,
            "height": 3000,
            "size_bytes": size_bytes,
            "color_mode": "RGB",
            "is_square": True,
        }

    return {"valid": False, "error": "Unsupported image format. DSPs require RGB PNG or JPEG."}


def inspect_audio_file(file_path: Path) -> Dict[str, Any]:
    """Pure-Python WAV/FLAC/MP3 header parser for DSP audio QC."""
    if not file_path.exists():
        return {"valid": False, "error": "Audio file not found on disk."}

    size_bytes = file_path.stat().st_size
    with file_path.open("rb") as f:
        header = f.read(4096)

    # WAV (RIFF....WAVE)
    if len(header) >= 44 and header[0:4] == b"RIFF" and header[8:12] == b"WAVE":
        idx = 12
        fmt_info = None
        data_size = 0
        while idx + 8 <= len(header):
            chunk_id = header[idx : idx + 4]
            chunk_size = struct.unpack("<I", header[idx + 4 : idx + 8])[0]
            if chunk_id == b"fmt " and idx + 24 <= len(header):
                audio_format, channels, sample_rate, byte_rate, block_align, bits_per_sample = struct.unpack(
                    "<HHIIHH", header[idx + 8 : idx + 24]
                )
                fmt_info = (audio_format, channels, sample_rate, byte_rate, bits_per_sample)
            elif chunk_id == b"data":
                data_size = chunk_size
                break
            idx += 8 + chunk_size + (chunk_size % 2)

        if fmt_info:
            audio_format, channels, sample_rate, byte_rate, bits_per_sample = fmt_info
            if data_size == 0:
                data_size = max(0, size_bytes - 44)
            duration_sec = round(data_size / byte_rate, 2) if byte_rate > 0 else 0.0
            return {
                "valid": True,
                "format": "WAV",
                "lossless": audio_format in (1, 3, 65534),
                "channels": channels,
                "sample_rate": sample_rate,
                "bit_depth": bits_per_sample,
                "duration_sec": duration_sec,
                "size_bytes": size_bytes,
            }

    # FLAC (fLaC + STREAMINFO metadata block)
    if len(header) >= 42 and header[0:4] == b"fLaC":
        block_type = header[4] & 0x7F
        if block_type == 0:  # STREAMINFO
            # Bytes 18..25 contain sample_rate (20 bits), channels-1 (3 bits), bps-1 (5 bits), total_samples (36 bits)
            packed = struct.unpack(">Q", header[18:26])[0]
            sample_rate = (packed >> 44) & 0xFFFFF
            channels = ((packed >> 41) & 0x7) + 1
            bit_depth = ((packed >> 36) & 0x1F) + 1
            total_samples = packed & 0xFFFFFFFFF
            duration_sec = round(total_samples / sample_rate, 2) if sample_rate > 0 else 0.0
            return {
                "valid": True,
                "format": "FLAC",
                "lossless": True,
                "channels": channels,
                "sample_rate": sample_rate,
                "bit_depth": bit_depth,
                "duration_sec": duration_sec,
                "size_bytes": size_bytes,
            }

    # MP3 detection (ID3 tag or frame sync)
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return {
            "valid": True,
            "format": "MP3",
            "lossless": False,
            "channels": 2,
            "sample_rate": 44100,
            "bit_depth": 16,
            "duration_sec": 0.0,
            "size_bytes": size_bytes,
        }

    return {"valid": False, "error": "Unsupported audio file. Upload uncompressed WAV or lossless FLAC."}


def validate_release_qc(
    release: Dict[str, Any],
    tracks: List[Dict[str, Any]],
    splits: List[Dict[str, Any]],
    upload_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run full DSP quality-control checks against a release, its tracks, artwork, and royalty splits."""
    errors: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []
    checks: List[Dict[str, Any]] = []

    def add_check(code: str, label: str, status: str, detail: str) -> None:
        checks.append({"code": code, "label": label, "status": status, "detail": detail})
        if status == "fail":
            errors.append({"code": code, "message": detail})
        elif status == "warn":
            warnings.append({"code": code, "message": detail})

    # 1. Core metadata
    title = (release.get("title") or "").strip()
    if not title:
        add_check("META_TITLE", "Release Title", "fail", "Release title is required.")
    elif title.isupper() and len(title) > 4:
        add_check("META_TITLE", "Release Title", "warn", "Avoid ALL CAPS titles — Apple Music/Spotify may reject them.")
    else:
        add_check("META_TITLE", "Release Title", "pass", f"Title '{title}' meets DSP capitalization standards.")

    if not (release.get("artist_name") or "").strip():
        add_check("META_ARTIST", "Primary Artist", "fail", "A primary artist must be assigned to this release.")
    else:
        add_check("META_ARTIST", "Primary Artist", "pass", f"Primary artist: {release.get('artist_name')}.")

    if not (release.get("genre") or "").strip():
        add_check("META_GENRE", "Primary Genre", "fail", "Select a primary music genre.")
    else:
        add_check("META_GENRE", "Primary Genre", "pass", f"Genre set to {release.get('genre')}.")

    # 2. Release date & pitching window
    rel_date_str = (release.get("release_date") or "").strip()
    if not rel_date_str:
        add_check("META_DATE", "Release Date", "fail", "Release date (YYYY-MM-DD) is required.")
    else:
        try:
            rel_date = datetime.strptime(rel_date_str[:10], "%Y-%m-%d").date()
            days_until = (rel_date - date.today()).days
            if days_until < 0:
                add_check("META_DATE", "Release Date", "pass", f"Back-catalog release date ({rel_date_str}).")
            elif days_until < 7:
                add_check(
                    "META_DATE",
                    "Release Date",
                    "warn",
                    f"Only {days_until} day(s) lead time. DSPs recommend 14+ days for playlist pitching & Pre-Saves.",
                )
            elif days_until < 14:
                add_check(
                    "META_DATE",
                    "Release Date",
                    "warn",
                    f"{days_until} days lead time — fine for delivery, but 14+ days is ideal for Spotify editorial pitching.",
                )
            else:
                add_check("META_DATE", "Release Date", "pass", f"{days_until} days lead time — ideal for DSP ingestion & Pre-Save.")
        except ValueError:
            add_check("META_DATE", "Release Date", "fail", "Invalid release date format. Use YYYY-MM-DD.")

    # 3. UPC check
    upc = (release.get("upc") or "").strip()
    if upc:
        if UPC_PATTERN.match(upc):
            add_check("META_UPC", "UPC / EAN Barcode", "pass", f"Valid barcode ({upc}).")
        else:
            add_check("META_UPC", "UPC / EAN Barcode", "fail", f"UPC '{upc}' must be 12–14 numeric digits.")
    else:
        add_check("META_UPC", "UPC / EAN Barcode", "pass", "Auto-assign UPC upon delivery.")

    # 4. DSP targets
    dsps = release.get("dsps") or []
    if not dsps:
        add_check("DSP_TARGETS", "Target Stores (DSPs)", "fail", "Select at least one streaming store (DSP).")
    else:
        add_check("DSP_TARGETS", "Target Stores (DSPs)", "pass", f"Delivering to {len(dsps)} store(s).")

    # 5. Cover artwork inspection
    cover_filename = (release.get("cover_filename") or "").strip()
    artwork_meta = release.get("artwork_meta") or {}
    if cover_filename and upload_dir and (upload_dir / cover_filename).exists():
        artwork_meta = inspect_image_file(upload_dir / cover_filename)

    if not cover_filename and not release.get("cover_url"):
        add_check("ARTWORK", "Cover Artwork (3000×3000)", "fail", "Cover artwork is required (3000×3000px square PNG or JPEG).")
    elif artwork_meta and artwork_meta.get("valid"):
        w = int(artwork_meta.get("width", 0))
        h = int(artwork_meta.get("height", 0))
        fmt = artwork_meta.get("format", "UNKNOWN")
        if fmt == "SVG":
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "warn", "SVG detected (demo). Export as 3000×3000 PNG/JPEG before live DSP delivery.")
        elif w != h:
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "fail", f"Artwork is {w}×{h}px. DSPs require a strict 1:1 square ratio.")
        elif w < 1400:
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "fail", f"Artwork is {w}×{h}px. Minimum DSP requirement is 1400×1400px (3000×3000px recommended).")
        elif w < 3000:
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "warn", f"Artwork is {w}×{h}px {fmt}. Accepted by most DSPs, though 3000×3000px is recommended.")
        elif artwork_meta.get("color_mode") == "CMYK":
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "fail", "CMYK color profile detected. Convert artwork to RGB for streaming stores.")
        else:
            add_check("ARTWORK", "Cover Artwork (3000×3000)", "pass", f"Perfect {w}×{h}px RGB {fmt} cover artwork.")
    else:
        add_check("ARTWORK", "Cover Artwork (3000×3000)", "warn", "External cover URL provided; local pixel dimension verification skipped.")

    # 6. Tracks & Audio QC
    rel_type = (release.get("release_type") or "single").lower()
    if not tracks:
        add_check("TRACKS", "Audio Tracklist", "fail", "At least one audio track is required.")
    else:
        if rel_type == "single" and len(tracks) > 3:
            add_check("TRACK_COUNT", "Release Format Match", "warn", f"Marked as Single with {len(tracks)} tracks — DSPs classify 4–6 tracks as an EP.")
        elif rel_type == "album" and len(tracks) < 7:
            add_check("TRACK_COUNT", "Release Format Match", "warn", f"Marked as Album with {len(tracks)} track(s) — DSPs typically expect 7+ tracks for an Album.")
        else:
            add_check("TRACK_COUNT", "Release Format Match", "pass", f"{len(tracks)} track(s) matching '{rel_type.title()}' format.")

        bad_tracks = 0
        warn_tracks = 0
        for i, track in enumerate(tracks, start=1):
            t_title = (track.get("title") or "").strip()
            if not t_title:
                bad_tracks += 1
                add_check(f"TRACK_{i}_TITLE", f"Track {i} Title", "fail", f"Track #{i} is missing a title.")
            isrc = (track.get("isrc") or "").strip()
            if isrc and not ISRC_PATTERN.match(isrc.upper()):
                bad_tracks += 1
                add_check(f"TRACK_{i}_ISRC", f"Track {i} ISRC", "fail", f"Track #{i} ISRC '{isrc}' is invalid (expected e.g. US-SB1-26-00001).")

            audio_fn = (track.get("audio_filename") or "").strip()
            audio_meta = track.get("audio_meta") or {}
            if audio_fn and upload_dir and (upload_dir / audio_fn).exists():
                audio_meta = inspect_audio_file(upload_dir / audio_fn)

            if not audio_fn and not track.get("audio_url"):
                bad_tracks += 1
                add_check(f"TRACK_{i}_AUDIO", f"Track {i} Audio", "fail", f"Track '{t_title or i}' has no audio file uploaded.")
            elif audio_meta and audio_meta.get("valid"):
                fmt = audio_meta.get("format", "UNKNOWN")
                sr = int(audio_meta.get("sample_rate", 0))
                bd = int(audio_meta.get("bit_depth", 0))
                if not audio_meta.get("lossless"):
                    bad_tracks += 1
                    add_check(
                        f"TRACK_{i}_AUDIO",
                        f"Track {i} Audio ({t_title})",
                        "fail",
                        f"{fmt} is lossy. DSPs require lossless WAV or FLAC (16/24-bit, ≥44.1kHz).",
                    )
                elif sr < 44100 or bd < 16:
                    bad_tracks += 1
                    add_check(
                        f"TRACK_{i}_AUDIO",
                        f"Track {i} Audio ({t_title})",
                        "fail",
                        f"{fmt} {bd}-bit/{sr}Hz is below CD spec (minimum 16-bit / 44.1kHz).",
                    )
                else:
                    add_check(
                        f"TRACK_{i}_AUDIO",
                        f"Track {i} Audio ({t_title})",
                        "pass",
                        f"Lossless {fmt} ({bd}-bit / {sr / 1000:.1f}kHz, {audio_meta.get('channels', 2)}ch).",
                    )
            else:
                warn_tracks += 1
                add_check(f"TRACK_{i}_AUDIO", f"Track {i} Audio", "warn", f"Track '{t_title or i}' audio metadata could not be inspected locally.")

    # 7. Royalty Splits validation
    if splits:
        total_pct = round(sum(float(s.get("percentage", 0)) for s in splits), 2)
        if abs(total_pct - 100.0) > 0.01:
            add_check("SPLITS", "Royalty Splits", "fail", f"Royalty splits total {total_pct}% — they must equal exactly 100%.")
        else:
            add_check("SPLITS", "Royalty Splits", "pass", f"{len(splits)} collaborator split(s) totaling 100%.")
    else:
        add_check("SPLITS", "Royalty Splits", "pass", "100% allocated to primary rights holder (default).")

    total_checks = max(1, len(checks))
    fail_count = len(errors)
    warn_count = len(warnings)
    score = max(0, min(100, round(((total_checks - fail_count - 0.35 * warn_count) / total_checks) * 100)))

    return {
        "passed": fail_count == 0,
        "score": score,
        "error_count": fail_count,
        "warning_count": warn_count,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
