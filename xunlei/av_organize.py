#!/usr/bin/env python3
"""Move completed Xunlei downloads into the Jellyfin AV library.

Naming format: [YYYYMMDD][CODE][Actor]Title.ext (date is the release date).
Metadata is cached in av_titles_cache.json; unknown codes are looked up on JavDB.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

SRC = Path("/mnt/backup/xunlei")
DST = Path("/mnt/hdd4t/nsfw/videos/avs")
CACHE = Path(__file__).with_name("av_titles_cache.json")
VIDEO_EXTS = {".mp4", ".mkv", ".wmv", ".avi", ".mov", ".m4v", ".ts"}
SKIP = {".bt", "云盘缓存文件"}


def extract_code(entry: str, video: str) -> str | None:
    for name in (video, entry):
        m = re.search(r"S-Cute\s*(\d{3})_[a-z]+_(\d{2})", name, re.I)
        if m:
            return f"S-Cute-{m.group(1)}-{m.group(2)}"
    for name in (video, entry):
        m = re.search(r"fc2-ppv-(\d+)(?:-(\d+))?", name, re.I)
        if m:
            return f"FC2-PPV-{m.group(1)}" + (f"-{m.group(2)}" if m.group(2) else "")
    for name in (entry, video):
        s = re.sub(r"^\[[^\]]+\]\s*", "", name)
        m = re.search(r"([A-Za-z]{2,6})-?(\d{2,5})", s)
        if m:
            return f"{m.group(1).upper()}-{m.group(2)}"
    return None


def translate_ja_zh(text: str) -> str:
    url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode({
        "client": "gtx", "sl": "ja", "tl": "zh-CN", "dt": "t", "q": text,
    })
    for _ in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = json.load(urllib.request.urlopen(req, timeout=20))
            out = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
            if out:
                return out
        except Exception:
            pass
    return text


def strip_actors(title: str, actors: list[str]) -> str:
    for actor in actors:
        if actor not in ("素人",) and "等" not in actor:
            title = title.replace(actor, "")
    return re.sub(r"\s+", " ", title).strip(" 　,，.。-")


def lookup_meta(code: str, cache: dict[str, dict]) -> dict:
    if code in cache and isinstance(cache[code], dict):
        return cache[code]
    meta = {"date": "", "actors": [], "title": code}
    url = "https://r.jina.ai/https://javdb.com/search?f=all&locale=zh-CN&q=" + urllib.parse.quote(code)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"})
        body = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        for line in body.splitlines():
            m = re.search(
                r'\*\*([A-Za-z0-9-]+)\*\*\s+(.*?)\s+\d+\.\d+分.*?(\d{4}-\d{2}-\d{2}).*?\]\(https://javdb\.com/v/([A-Za-z0-9]+) "([^"]*)"\)',
                line,
            )
            if m and m.group(1).upper() == code.upper():
                meta["date"] = m.group(3)
                vid = m.group(4)
                meta["title"] = translate_ja_zh(m.group(5).replace("\xa0", " ").strip())
                try:
                    page = urllib.request.urlopen(urllib.request.Request(
                        f"https://javdb.com/v/{vid}", headers={"User-Agent": "Mozilla/5.0"}
                    ), timeout=30).read().decode("utf-8", "replace")
                    act = re.findall(r'<a class="actor-female" href="/actors/[^"]+">([^<]+)</a>', page)
                    meta["actors"] = [translate_ja_zh(a) for a in act]
                except Exception:
                    pass
                break
    except Exception as exc:
        print(f"  metadata lookup failed for {code}: {exc}", file=sys.stderr)
    if not meta["actors"] and code.startswith("FC2-"):
        meta["actors"] = ["素人"]
    meta["title"] = strip_actors(meta["title"], meta["actors"])
    cache[code] = meta
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return meta


def clean_title(title: str) -> str:
    trans = str.maketrans({
        "/": "／", "\\": "＼", ":": "：", "*": "＊", "?": "？",
        '"': "＂", "<": "＜", ">": "＞", "|": "｜",
    })
    title = re.sub(r"[\x00-\x1f]+", " ", title.translate(trans))
    return re.sub(r"\s+", " ", title).strip(" .")


def fit_title(prefix: str, title: str, ext: str) -> tuple[str, bool]:
    title = clean_title(title)
    room = 255 - len((prefix + ext).encode())
    if room <= 0:
        raise ValueError(f"prefix too long: {prefix}")
    out = ""
    used = 0
    for ch in title:
        n = len(ch.encode())
        if used + n > room:
            break
        out += ch
        used += n
    return out.rstrip(" .") or "untitled", len(out) < len(title)


def find_video(entry: Path) -> Path | None:
    if entry.is_file():
        return entry if entry.suffix.lower() in VIDEO_EXTS else None
    if any(p.suffix == ".xltd" for p in entry.iterdir()):
        return None
    vids = [p for p in entry.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    return max(vids, key=lambda p: p.stat().st_size) if vids else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="print planned moves without moving files")
    args = ap.parse_args()

    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    DST.mkdir(parents=True, exist_ok=True)
    moved = skipped = 0

    for entry in sorted(SRC.iterdir(), key=lambda p: p.name):
        if entry.name in SKIP or entry.name.startswith("."):
            continue
        video = find_video(entry)
        if not video:
            continue
        code = extract_code(entry.name, video.name)
        if not code:
            print(f"SKIP (no code): {entry}")
            skipped += 1
            continue
        meta = lookup_meta(code, cache)
        date = meta["date"].replace("-", "") or datetime.fromtimestamp(video.stat().st_mtime).strftime("%Y%m%d")
        actors = meta["actors"]
        prefix = f"[{date}][{code}]" + (f"[{'、'.join(actors)}]" if actors else "")
        title, truncated = fit_title(prefix, strip_actors(meta["title"], actors), video.suffix)
        dst = DST / f"{prefix}{title}{video.suffix.lower()}"
        if truncated:
            print(f"  note: title truncated for {code}")
        if dst.exists():
            print(f"SKIP (exists): {dst}")
            skipped += 1
            continue
        print(f"{video} -> {dst}")
        if args.dry_run:
            continue
        shutil.move(str(video), str(dst))
        if video != entry:
            try:
                entry.rmdir()
            except OSError:
                pass
        moved += 1

    if args.dry_run:
        print("dry run complete")
    else:
        print(f"moved {moved}, skipped {skipped}")


if __name__ == "__main__":
    main()
