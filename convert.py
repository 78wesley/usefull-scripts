#!/usr/bin/env python3
import argparse
import subprocess
import sys
import re
import time
import shutil
from pathlib import Path

# ---------- COLORS ----------
G = "\033[1;32m"
Y = "\033[1;33m"
R = "\033[1;31m"
B = "\033[1;34m"
N = "\033[0m"

# ---------- FUNCTIONS ----------

# TODO if subtitle is CC also add the flag for this subtitle track

def run_cmd(cmd, check=True, *args, **kwargs):
    """Run a shell command safely."""
    try:
        subprocess.run(cmd, shell=False, check=check, *args, **kwargs)
    except FileNotFoundError as e:
        print(f"{R}✖ Command not found:{N} {e}")
        if check:
            sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"{R}✖ Command failed:{N} {e}")
        if check:
            sys.exit(1)

def check_dependency(cmd: list[str]):
    """Ensure command exists."""
    found = True
    for c in cmd:
        if not shutil.which(c):
            print(f"{R}✖ Missing dependency:{N} {c}")
            print(f"    Please install '{c}'.")
            found = False
    if not found:
        print("See https://ffmpeg.org/ or https://mkvtoolnix.download/ for more info.")
        sys.exit(1)


def validate_mkv(file: Path):
    """Check if file is a valid MKV."""
    if not file.exists() or file.suffix.lower() != ".mkv":
        return False
    if not is_valid_mkv(file):
        print(f"{Y}⚠ Skipping invalid MKV: '{file}'{N}")
        return False
    return True

def get_episode_info(file: Path):
    base = file.stem
    m = re.match(r'^\[S([0-9]+)\.Ep([0-9]+)\]\ (.+)$', base)
    if m:
        season = int(m.group(1))
        episode = int(m.group(2))
        title = m.group(3)
        show_name = title.split(" - ")[0]
        # Extract only the episode title part (after the show name)
        episode_title = title.split(" - ", 1)[1] if " - " in title else title
        newbase = f"{show_name} - S{season:02d}E{episode:02d} - {episode_title}"
        return newbase, base
    else:
        return base, base

def find_subtitle(base: Path, sub_lang: str):
    # language-specific - use string concatenation instead of with_suffix
    for ext in [f".{sub_lang}.srt", f".{sub_lang}.SRT"]:
        srt = Path(str(base) + ext)
        if srt.exists():
            return srt
    # fallback any SRT
    for srt in base.parent.glob(f"{base.name}.*.srt"):
        return srt
    for srt in base.parent.glob(f"{base.name}.*.SRT"):
        return srt
    return None

def is_valid_mkv(file: Path):
    try:
        run_cmd(["mkvinfo", str(file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def set_title(file: Path, title: str):
    if not validate_mkv(file):
        return
    try:
        run_cmd(["mkvpropedit", str(file), "--edit", "info", "--set", f"title={title}"],stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        print(f"{G}✔ Title set{N}")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print(f"{R}⚠ Failed to set title for '{file}'{N}")

def information(file: Path):
    if not validate_mkv(file):
        return

    shell = subprocess.run(["mkvinfo", str(file)], check=False, stdout=subprocess.PIPE, text=True)
    output = shell.stdout

    # Extract title
    title_match = re.search(r'\| \+ Title: (.+)', output)
    title = title_match.group(1) if title_match else "Unknown"

    # Extract duration
    duration_match = re.search(r'\| \+ Duration: (.+)', output)
    duration = duration_match.group(1) if duration_match else "Unknown"

    # Extract tracks
    tracks = []
    track_blocks = re.split(r'\| \+ Track', output)[1:]
    for block in track_blocks:
        track = {}
        num_match = re.search(r'\|  \+ Track number: (\d+)', block)
        track['number'] = int(num_match.group(1)) if num_match else None

        size_match = re.search(r'\|  \+ Segment: size: (\d+)', block)
        track['size'] = int(size_match.group(1)) if size_match else None

        lang_match = re.search(r'\|  \+ Language: (\w+)', block)
        track['language'] = lang_match.group(1) if lang_match else 'und'

        type_match = re.search(r'\|  \+ Track type: (\w+)', block)
        track['type'] = type_match.group(1) if type_match else 'unknown'

        default_match = re.search(r'\|  \+ "Default track" flag: (\d+)', block)
        track['default'] = default_match.group(1) == '1' if default_match else (track['type'] == 'video')

        tracks.append(track)

    formatted_size_mb = f"{file.stat().st_size / (1024 * 1024):.2f} MB"
    formatted_size = formatted_size_mb if file.stat().st_size < (1024 * 1024 * 1024) else f"{file.stat().st_size / (1024 * 1024 * 1024):.2f} GB"

    # Print results
    print(f"  Title: {title}")
    print(f"  Duration: {duration}")
    print(f"  Size: {file.stat().st_size} bytes, ({formatted_size_mb}) ({formatted_size})")
    print(f"  Tracks:")
    for t in tracks:
        if t['type'] in ['video', 'audio']:
            print(f"    - {t['type']} track #{t['number']}, lang={t['language']}, default={t['default']}")
    print("  Subtitles:")
    for t in tracks:
        if t['type'] == 'subtitles':
            print(f"    - {t['type']} track #{t['number']}, lang={t['language']}, default={t['default']}")

def check_title(file: Path, expected_title: str):
    if not validate_mkv(file):
        return

    shell = subprocess.run(["mkvinfo", str(file)], check=False, stdout=subprocess.PIPE, text=True)
    output = shell.stdout
    # Extract title
    current_title = re.search(r'\| \+ Title: (.+)', output).group(1)
    if current_title == expected_title:
        print(f"{G}  ✔ Title matches{N}")
    else:
        print(f"{R}✖ Title mismatch! Expected: '{expected_title}', Found: '{current_title}'{N}")


def convert_file(file: Path, sub_lang: str):
    newbase, base_name = get_episode_info(file)
    subtitle = find_subtitle(file.with_suffix(""), sub_lang)
    out = file.parent / f"{newbase}.mkv"

    # Remove existing file
    if out.exists():
        out.unlink()

    print(f"{Y}▶ {base_name}{N}")
    if subtitle:
        print(f"  Subtitles : {subtitle}")
        run_cmd(["ffmpeg", "-loglevel", "error", "-stats", "-i", str(file), "-i", str(subtitle), "-map", "0:v", "-map", "0:a", "-map", "1", "-c", "copy", "-c:s", "srt", str(out)])
    else:
        print(f"  {Y}⚠ No subtitles found{N}")
        run_cmd(["ffmpeg", "-loglevel", "error", "-stats","-i", str(file), "-c", "copy", str(out)])

    # Wait to ensure file is finalized
    time.sleep(1)
    set_title(out, newbase)

# ---------- MAIN ----------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Media Convert Tool")
    parser.add_argument("--convert", action="store_true", help="Rename + mux mp4 + srt → mkv")
    parser.add_argument("--set-title", action="store_true", help="Set MKV title only")
    parser.add_argument("--check-title", action="store_true", help="Display MKV info")
    parser.add_argument("--sub-lang", default="nl", help="Subtitle language (default: nl)")
    parser.add_argument("--info", action="store_true", help="Display MKV info")
    parser.add_argument("path", nargs="?", help="Path to the file or directory")
    args = parser.parse_args()

    # Check dependencies
    check_dependency(["ffmpeg", "mkvpropedit", "mkvinfo"])

    if not (args.convert or args.set_title or args.info or args.check_title):
        print(parser.format_help())
        sys.exit(1)

    path = Path(".") if not args.path else Path(args.path)

    if args.convert:
        for mp4 in path.glob("*.mp4"):
            convert_file(mp4, args.sub_lang)
    if args.set_title:
        for mkv in path.glob("*.mkv"):
            newbase, _ = get_episode_info(mkv)
            print(f"{Y}▶ {mkv.name}{N}")
            set_title(mkv, newbase)
    if args.info:
        for mkv in path.glob("*.mkv"):
            print(f"{Y}▶ {mkv.name}{N}")
            information(mkv)
    if args.check_title:
        for mkv in path.glob("*.mkv"):
            newbase, _ = get_episode_info(mkv)
            print(f"{Y}▶ {mkv.name}{N}")
            check_title(mkv, newbase)