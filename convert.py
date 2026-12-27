#!/usr/bin/env python3
"""Rename and mux MP4 + SRT files into MKV."""
import argparse
import codecs
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

G, Y, R, B, N = "\033[1;32m", "\033[1;33m", "\033[1;31m", "\033[1;34m", "\033[0m"

# Filename tag -> ISO 639-2 code
LANGUAGES = {
    "dut": ("nl", "nld", "dut", "dutch", "nederlands"),
    "eng": ("en", "eng", "english"),
    "ger": ("de", "deu", "ger", "german"),
    "fre": ("fr", "fra", "fre", "french"),
    "spa": ("es", "spa", "spanish"),
    "ita": ("it", "ita", "italian"),
    "por": ("pt", "por", "portuguese"),
    "swe": ("sv", "swe", "swedish"),
    "nor": ("no", "nor", "norwegian"),
    "dan": ("da", "dan", "danish"),
    "pol": ("pl", "pol", "polish"),
    "tur": ("tr", "tur", "turkish"),
}
UNTAGGED_LANG = "eng"  # language of a .srt without a language tag
LANG_CODES = {alias: code for code, aliases in LANGUAGES.items() for alias in aliases}
# Filename tag -> mkvpropedit flag
FLAGS = {
    "cc": "flag-hearing-impaired",
    "sdh": "flag-hearing-impaired",
    "hi": "flag-hearing-impaired",
    "forced": "flag-forced",
}


# ---------- HELPERS ----------

def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a command; raises CalledProcessError on failure."""
    return subprocess.run(cmd, check=True, **kwargs)


def check_dependencies(commands: list[str]):
    missing = [c for c in commands if not shutil.which(c)]
    if missing:
        print(f"{R}✖ Missing dependencies:{N} {', '.join(missing)}")
        print("See https://ffmpeg.org/ and https://mkvtoolnix.download/")
        sys.exit(1)


ASSUME_YES = False  # set by --yes, or by answering "a"
ROOT: Path | None = None  # folder to search including subfolders, set by --recursive


def ask(question: str) -> str:
    try:
        answer = input(f"  {B}? {question}: {N}").strip().lower()
    except EOFError:
        print(f"\n{R}✖ No input available. Use --yes for automation.{N}")
        sys.exit(1)
    if answer in ("q", "quit"):
        sys.exit(0)
    return answer


def confirm(question: str) -> bool:
    """Ask before changing a file. Enter means no."""
    global ASSUME_YES
    while not ASSUME_YES:
        answer = ask(f"{question} [y]es/[N]o/[a]ll/[q]uit")
        if answer in ("y", "yes"):
            return True
        if answer in ("", "n", "no"):
            print("  Skipped")
            return False
        if answer in ("a", "all"):
            ASSUME_YES = True
    return True


def approved(question: str, items: list, item_question):
    """Ask once about a list that was just shown, and yield the items to process.

    item_question(item) is the question for each item after answering "o".
    """
    global ASSUME_YES
    while not ASSUME_YES:
        answer = ask(f"{question} [y]es/[N]o/[o]ne by one/[q]uit")
        if answer in ("y", "yes"):
            break
        if answer in ("", "n", "no"):
            print("  Skipped")
            return
        if answer in ("a", "all"):
            ASSUME_YES = True
        if answer in ("o", "one"):
            yield from (item for item in items if confirm(item_question(item)))
            return
    yield from items


def summarize(counts: str, failed: list[Path]):
    print(f"\n{R if failed else G}{counts}, {len(failed)} failed{N}")
    for file in failed:
        print(f"  {R}✖{N} {label(file)}")


def list_files(path: Path, suffix: str) -> list[Path]:
    """Files with this extension (any case). path may be a file or a folder."""
    candidates = [path] if path.is_file() else path.iterdir()
    return sorted(
        f for f in candidates
        if f.is_file() and f.suffix.lower() == suffix
        and not f.name.lower().endswith(".part.mkv")
    )


def find_files(path: Path, *suffixes: str) -> list[Path]:
    """The files to work on: like list_files, plus subfolders with --recursive."""
    folders = [path]
    if ROOT and path.is_dir():
        # os.walk: doesn't follow symlinks, and continues after an unreadable folder
        folders = sorted(Path(folder) for folder, _, _ in os.walk(path, onerror=lambda e: print(
            f"{Y}⚠ Can't read folder, skipping:{N} {e.filename}")))
    return [f for folder in folders for suffix in suffixes for f in list_files(folder, suffix)]


def label(file: Path) -> str:
    """Filename to show, including the subfolder with --recursive."""
    return str(file.relative_to(ROOT)) if ROOT else file.name


def get_new_name(file: Path) -> str:
    """'[S1.Ep2] Show - Title' -> 'Show - S01E02 - Title'."""
    m = re.match(r"^\[S(\d+)\.Ep(\d+)\]\s*(.+)$", file.stem, re.IGNORECASE)
    if not m:
        return file.stem
    season, episode, title = int(m[1]), int(m[2]), m[3]
    show, sep, episode_title = title.partition(" - ")
    newname = f"{show} - S{season:02d}E{episode:02d}"
    return f"{newname} - {episode_title}" if sep else newname


# ---------- SUBTITLES ----------

def parse_subtitle(srt: Path, stem: str) -> dict | None:
    """Return language and flags if srt belongs to the video name 'stem'."""
    name = srt.stem.lower()
    stem = stem.lower()
    if name != stem and not name.startswith(stem + "."):
        return None

    lang, flags = None, set()
    tags = [t for t in re.split(r"[.\-]", name[len(stem):]) if t]
    for tag in tags:
        if tag in LANG_CODES and lang is None:
            lang = LANG_CODES[tag]
        elif tag in FLAGS:
            flags.add(FLAGS[tag])
        elif not tag.isdigit():
            return None  # unknown tag: may belong to another video

    return {"path": srt, "lang": lang or UNTAGGED_LANG, "assumed": lang is None, "flags": flags}


def find_subtitles(video: Path, preferred: str) -> list[dict]:
    """All subtitles for a video, preferred language first."""
    # Not using glob(): it treats [S01.Ep02] as a character class.
    stems = {video.stem, get_new_name(video)}
    found = []
    for srt in list_files(video.parent, ".srt"):
        for stem in stems:
            info = parse_subtitle(srt, stem)
            if info:
                found.append(info)
                break
    # preferred language, then full before forced, then normal before CC/SDH
    return sorted(found, key=lambda s: (
        s["lang"] != preferred,
        "flag-forced" in s["flags"],
        "flag-hearing-impaired" in s["flags"],
        s["path"].name.lower(),
    ))


def describe(sub: dict) -> str:
    notes = [sub["lang"] + (" (assumed)" if sub["assumed"] else "")]
    notes += sorted(f.removeprefix("flag-") for f in sub["flags"])
    return f"{sub['path'].name}  [{', '.join(notes)}]"


def check_subtitles(path: Path, preferred: str):
    """Report which subtitle files match which video, and which match nothing."""
    videos = find_files(path, ".mp4", ".mkv")
    matched = set()

    for video in videos:
        print(f"{Y}▶ {label(video)}{N}")
        subs = find_subtitles(video, preferred)
        for sub in subs:
            matched.add(sub["path"])
            print(f"  {G}✔{N} {describe(sub)}")
        if not subs:
            print(f"  {Y}⚠ No subtitle files{N}")

    orphans = [s for s in find_files(path, ".srt") if s not in matched]
    if orphans and not path.is_file():
        print(f"\n{R}Subtitle files that match no video:{N}")
        for srt in orphans:
            print(f"  - {label(srt)}")


def needs_cp1252(srt: Path) -> bool:
    """True for old Windows-encoded files, which ffmpeg can't read as UTF-8."""
    data = srt.read_bytes()
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return False
    try:
        data.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


# ---------- RENAME ----------

EPISODE_PATTERN = re.compile(
    r"^(?P<show>.*?)[ ._\-]*(?<![a-z0-9])"
    r"(?:s(?P<s1>\d{1,2})[ ._]?e(?P<e1>\d{1,3})|(?P<s2>\d{1,2})x(?P<e2>\d{2,3}))"
    r"(?![a-z0-9])(?P<rest>.*)$",
    re.IGNORECASE,
)


def split_tags(file: Path) -> tuple[str, str]:
    """Separate subtitle language/flag tags: 'Name.dut.srt' -> ('Name', '.dut')."""
    stem, tags = file.stem, ""
    if file.suffix.lower() == ".srt":
        while "." in stem:
            base, _, tag = stem.rpartition(".")
            if tag.lower() not in LANG_CODES and tag.lower() not in FLAGS:
                break
            stem, tags = base, f".{tag}{tags}"
    return stem, tags


# What may be a tag we don't know: '.fi', '.pt-br', '.nl-forced', '.nl.2'
UNKNOWN_TAG = re.compile(r"\.[^\W\d_]{2,}(?:[-_][a-z0-9]+)*(?:\.\d+)*$", re.IGNORECASE)


def lost_tag(file: Path, dropped: str) -> str | None:
    """The possible subtitle tag in 'dropped', the text that a rename removes.

    Without its tag the subtitle would be taken for UNTAGGED_LANG.
    """
    stem, tags = split_tags(file)
    m = UNKNOWN_TAG.search(dropped)
    if file.suffix.lower() != ".srt" or not m:
        return None
    if any(tag in LANG_CODES for tag in tags.lower().split(".")):
        return None  # the language is known and kept
    videos = [v for ext in (".mp4", ".mkv") for v in list_files(file.parent, ext)]
    if stem.lower() in (v.stem.lower() for v in videos):
        return None  # same name as the video: 'BluRay' and the like, not a tag
    return m[0]


def loses_tag(file: Path, dropped: str) -> bool:
    tag = lost_tag(file, dropped)
    if tag:
        print(f"  {Y}⚠ Unknown subtitle tag '{tag}', skipping:{N} {label(file)}")
    return bool(tag)


def parse_episode(file: Path) -> dict | None:
    """Split a series filename into its parts. None for movies and unknown names."""
    stem, tags = split_tags(file)
    m = re.match(r"^\[S(\d+)\.Ep(\d+)\]\s*(.+)$", stem, re.IGNORECASE)
    if m:
        show, _, title = m[3].partition(" - ")
        season, episode = int(m[1]), int(m[2])
        rest = show
    else:
        m = EPISODE_PATTERN.match(stem)
        if not m:
            return None
        show = m["show"] if " " in m["show"] else re.sub(r"[._]+", " ", m["show"])
        season, episode = int(m["s1"] or m["s2"]), int(m["e1"] or m["e2"])
        # only keep a title written as " - Title"; drops things like 1080p.WEB
        rest = m["rest"]
        title = rest[3:] if rest.startswith(" - ") else ""

    return {"show": show.strip(" -"), "season": season, "episode": episode,
            "title": title.strip(), "tags": tags, "dropped": "" if title else rest}


# 'S01E02 Title', 'S01E02 - Title' or a copied table row: 'S01E02<tab>Title<tab>...'
TITLE_LINE = re.compile(r"^\s*S(\d{1,2})E(\d{1,3})(?:\s*[-–:]\s+|\s+)(\S.*)$", re.IGNORECASE)
# Label that TheTVDB shows behind a title (lowercase, unlike a real title)
TVDB_LABEL = re.compile(r"\s+(?:mid-?season|season|series) (?:finale|premiere)\s*$")


def clean_title(title: str) -> str:
    """Make a title usable in a filename: 'Part 1: Who?' -> 'Part 1 - Who'."""
    title = re.sub(r"\s*:\s+", " - ", title)
    title = re.sub(r"[:/\\|]", "-", title)
    return " ".join(re.sub(r'[<>"?*]', "", title).split())


def read_titles(file: Path) -> dict[tuple[int, int], str]:
    """Read a text file with 'S01E02 Title' per line. Other lines are ignored."""
    try:
        text = file.read_text(encoding="cp1252" if needs_cp1252(file) else "utf-8-sig")
    except OSError as e:
        print(f"{R}✖ Can't read the episode titles:{N} {e}")
        sys.exit(1)
    except UnicodeError:
        print(f"{R}✖ Unknown text encoding, save the file as UTF-8:{N} {file}")
        sys.exit(1)

    titles, ignored = {}, 0
    for line in filter(str.strip, text.splitlines()):
        m = TITLE_LINE.match(line)
        title = clean_title(TVDB_LABEL.sub("", m[3].split("\t")[0])) if m else ""
        if not title:
            ignored += 1
            continue
        key = int(m[1]), int(m[2])
        if titles.setdefault(key, title) != title:
            print(f"{Y}⚠ S{key[0]:02d}E{key[1]:02d} is listed twice, using:{N} {titles[key]}")
    print(f"{len(titles)} episode title(s) in {file.name}, {ignored} other line(s) ignored")
    if not titles:
        print(f"{R}✖ Expected lines like: S01E02 Title{N}")
        sys.exit(1)
    return titles


def ask_series_name(shows: list[str]) -> str:
    """Let the user type a series name. Enter keeps the current one."""
    if ASSUME_YES:
        return ""
    current = ", ".join(shows) or "none found"
    try:
        return input(f"{B}? Series name (current: {current}) [Enter = keep]: {N}").strip()
    except EOFError:
        print(f"\n{R}✖ No input available. Use --yes for automation.{N}")
        sys.exit(1)


MOVIE_PATTERN = re.compile(
    r"^(?P<title>.+)[ ._(\[]+(?P<year>(?:19|20)\d{2})(?![a-z0-9])", re.IGNORECASE
)


def files_to_rename(path: Path, preferred: str) -> list[Path]:
    if path.is_file():
        files = [path] + [s["path"] for s in find_subtitles(path, preferred) if s["path"] != path]
    else:
        files = find_files(path, ".mp4", ".mkv", ".srt")
    return files


def movie_target(file: Path) -> tuple[Path, str] | None:
    """New path and the dropped text. None if this is not a movie with a year."""
    stem, tags = split_tags(file)
    m = None if parse_episode(file) else MOVIE_PATTERN.match(stem)
    if not m:
        return None
    title = m["title"] if " " in m["title"] else re.sub(r"[._]+", " ", m["title"])
    newname = f"{title.strip(' -')} ({m['year']})"
    return file.with_name(newname + tags + file.suffix), stem[m.end():]


def episode_target(file: Path, info: dict, show: str) -> Path:
    newname = f"{show} - S{info['season']:02d}E{info['episode']:02d}"
    if info["title"]:
        newname += f" - {info['title']}"
    return file.with_name(newname + info["tags"] + file.suffix)


def movie_rename(path: Path, preferred: str, dry_run: bool) -> tuple[Path, bool]:
    """'Title.2025.1080p.BluRay...' -> 'Title (2025)'."""
    renames = []
    for file in files_to_rename(path, preferred):
        movie = movie_target(file)
        if not movie:
            print(f"  {Y}↷ Not a movie with a year, skipping:{N} {label(file)}")
            continue
        target, dropped = movie
        if not loses_tag(file, dropped):
            renames.append((file, target))
    return apply_renames(path, renames, dry_run)


def series_rename(path: Path, preferred: str, dry_run: bool, name: str,
                  titles: dict) -> tuple[Path, bool]:
    """'Show.S01E02...' -> 'Show - S01E02', plus ' - Title' if known."""
    files = files_to_rename(path, preferred)
    episodes, untitled = [], set()
    for file in files:
        info = parse_episode(file)
        if not info:
            print(f"  {Y}↷ Not a series episode, skipping:{N} {label(file)}")
            continue
        title = titles.get((info["season"], info["episode"]))
        if title:
            info["dropped"] = info["title"] or info["dropped"]  # the old title goes
            info["title"] = title
        elif titles:
            untitled.add(f"S{info['season']:02d}E{info['episode']:02d}")
        if not loses_tag(file, info["dropped"]):
            episodes.append((file, info))
    if untitled:
        print(f"{Y}⚠ No title in the list for:{N} {', '.join(sorted(untitled))}")
    if not episodes:
        print("Nothing to rename")
        return path, True

    shows = sorted({info["show"] for _, info in episodes if info["show"]})
    name = name or ask_series_name(shows)
    if re.search(r'[<>:"/\\|?*]', name):
        print(f"{R}✖ Invalid characters in series name:{N} {name}")
        sys.exit(1)
    if (name or titles) and len({s.lower() for s in shows}) > 1:
        print(f"{Y}⚠ This folder has several series: {', '.join(shows)}{N}")
        if ASSUME_YES:
            print(f"{R}✖ Not giving them all the same name or titles with --yes.{N}")
            sys.exit(1)

    renames = []
    for file, info in episodes:
        show = name or info["show"]
        if not show:
            print(f"  {Y}↷ No series name, use --name:{N} {label(file)}")
            continue
        renames.append((file, episode_target(file, info, show)))
    return apply_renames(path, renames, dry_run)


def plan_renames(renames: list) -> tuple[list, list]:
    """Split into (files to rename, files whose new name is already taken)."""
    plan, taken, targets = [], [], set()
    for file, target in renames:
        if target == file:
            continue
        if target.exists() or target in targets:
            taken.append((file, target))
            continue
        targets.add(target)
        plan.append((file, target))
    return plan, taken


def apply_renames(path: Path, renames: list, dry_run: bool) -> tuple[Path, bool]:
    """Preview, confirm and rename. An MKV also gets its new name as title.

    Returns the (possibly new) path, and False if something failed.
    """
    plan, taken = plan_renames(renames)
    for file, target in taken:
        print(f"{R}✖ Skipping, name already taken:{N} {label(file)} → {target.name}")
    if not plan:
        print("Nothing to rename")
        return path, True

    for old, new in plan:
        print(f"  {label(old)}\n    {G}→ {new.name}{N}")
    what = f"{len(plan)} file(s)"
    mkvs = sum(new.suffix.lower() == ".mkv" for _, new in plan)
    set_titles = mkvs and shutil.which("mkvpropedit")
    if set_titles:
        what += f" and set {mkvs} MKV title(s)"
    elif mkvs:
        print(f"{Y}⚠ mkvpropedit not found: MKV titles will not be changed{N}")
    if dry_run:
        print(f"{B}Dry run: would rename {what}{N}")
        return path, True

    renamed = titled = 0
    ok = True
    for old, new in approved(f"Rename {what}?", plan, lambda p: f"Rename to '{p[1].name}'?"):
        try:
            old.rename(new)
        except OSError as e:
            print(f"  {R}✖ {label(old)}:{N} {e}")
            ok = False
            continue
        renamed += 1
        if old == path:
            path = new
        if set_titles and new.suffix.lower() == ".mkv":
            if write_title(new, get_new_name(new)):
                titled += 1
            else:
                ok = False
    if renamed:
        print(f"{G}✔ Renamed {renamed} file(s), set {titled} MKV title(s){N}")
    return path, ok


# ---------- MKV ----------

def read_mkv(file: Path) -> dict | None:
    """Container and track info. None if this is not a valid MKV."""
    try:
        result = run(["mkvmerge", "-J", str(file)], capture_output=True, text=True)
        info = json.loads(result.stdout)
    except (subprocess.CalledProcessError, json.JSONDecodeError):
        return None
    return info if info.get("container", {}).get("recognized") else None


def read_mkvs(files: list[Path]):
    """Yield (file, info) in order, info is None if invalid. Reads several files at a time, for large folders."""
    with ThreadPoolExecutor(8) as pool:
        yield from zip(files, pool.map(read_mkv, files))


def get_title(info: dict) -> str | None:
    return info["container"].get("properties", {}).get("title")


def edit_mkv(file: Path, title: str, subs: list[dict] = ()):
    """Set the title and subtitle flags in one mkvpropedit call."""
    cmd = ["mkvpropedit", str(file), "--edit", "info", "--set", f"title={title}"]
    for i, sub in enumerate(subs, start=1):
        cmd += ["--edit", f"track:s{i}", "--set", f"flag-default={int(i == 1)}"]
        for flag in sorted(sub["flags"]):
            cmd += ["--set", f"{flag}=1"]
    run(cmd, stdout=subprocess.DEVNULL)


def convert_files(path: Path, preferred: str, overwrite: bool) -> bool:
    """Show what will be converted, ask once, then convert."""
    plan, targets = [], set()
    for video in find_files(path, ".mp4"):
        out = video.with_name(f"{get_new_name(video)}.mkv")
        if out in targets:
            print(f"{R}✖ Skipping, name already taken:{N} {label(video)} → {out.name}")
            continue
        if out.exists() and not overwrite:
            print(f"{B}↷ Output exists, skipping (use --overwrite):{N} {label(video)}")
            continue
        targets.add(out)
        subs = find_subtitles(video, preferred)
        plan.append((video, out, subs))

        print(f"{Y}▶ {label(video)}{N}")
        print(f"  {G}→ {out.name}{N}" + (f" {R}(replaces existing file){N}" if out.exists() else ""))
        for sub in subs:
            print(f"  Subtitle: {describe(sub)}")
        if not subs:
            print(f"  {Y}⚠ No subtitles found{N}")

    if not plan:
        print("Nothing to convert")
        return True

    done, failed = 0, []
    try:
        for video, out, subs in approved(
                f"Convert {len(plan)} file(s)?", plan,
                lambda p: f"{'Overwrite' if p[1].exists() else 'Create'} '{p[1].name}'?"):
            print(f"{Y}▶ [{done + len(failed) + 1}/{len(plan)}] {label(video)}{N}")
            if convert_file(video, out, subs):
                done += 1
            else:
                failed.append(video)
    finally:  # also after quitting halfway
        summarize(f"{done} converted, {len(plan) - done - len(failed)} skipped", failed)
    return not failed


def convert_file(video: Path, out: Path, subs: list[dict]) -> bool:
    tmp = out.with_name(f"{out.stem}.part.mkv")
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-stats", "-i", str(video)]
    for sub in subs:
        if needs_cp1252(sub["path"]):
            cmd += ["-sub_charenc", "CP1252"]
        cmd += ["-i", str(sub["path"])]

    # V = real video only (no cover art); ? = optional
    cmd += ["-map", "0:V", "-map", "0:a?"]
    for i in range(1, len(subs) + 1):
        cmd += ["-map", str(i)]
    cmd += ["-map", "0:s?", "-c", "copy", "-c:s", "srt"]
    for i, sub in enumerate(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={sub['lang']}"]
    cmd.append(str(tmp))

    try:
        run(cmd)
        edit_mkv(tmp, out.stem, subs)
        tmp.replace(out)  # an existing output is only replaced on success
    except (subprocess.CalledProcessError, OSError) as e:
        print(f"  {R}✖ Failed:{N} {e}")
        return False
    finally:
        tmp.unlink(missing_ok=True)

    print(f"  {G}✔ {out.name}{N}")
    return True


def write_title(file: Path, title: str) -> bool:
    try:
        edit_mkv(file, title)
    except subprocess.CalledProcessError as e:
        print(f"  {R}✖ Failed to set the title of {label(file)}:{N} {e}")
        return False
    return True


def update_titles(path: Path, only_wrong: bool) -> bool:
    """Set the MKV titles to the filename: show all changes, ask once, then write.

    only_wrong leaves out files that already have the right title.
    """
    files = find_files(path, ".mkv")
    print(f"Reading {len(files)} MKV file(s)")
    plan, failed = [], []
    for file, info in read_mkvs(files):
        if not info:
            print(f"{Y}⚠ Skipping invalid MKV: {label(file)}{N}")
            failed.append(file)
            continue
        title, current = get_new_name(file), get_title(info)
        if only_wrong and current == title:
            continue
        plan.append((file, title))
        print(f"  {label(file)}\n    {current or '(no title)'} {G}→ {title}{N}")

    done, invalid = 0, len(failed)
    try:
        if plan:
            for file, title in approved(f"Set {len(plan)} title(s)?", plan,
                                        lambda p: f"Set title to '{p[1]}'?"):
                if write_title(file, title):
                    done += 1
                    print(f"  {G}✔{N} {label(file)}")
                else:
                    failed.append(file)
    finally:  # also after quitting halfway
        skipped = len(plan) - done - (len(failed) - invalid)
        summarize(f"{len(files)} checked, {done} updated, {skipped} skipped", failed)
    return not failed


def check_title(file: Path, info: dict) -> bool:
    expected, current = get_new_name(file), get_title(info)
    if current == expected:
        print(f"  {G}✔ Title matches{N}")
        return True
    print(f"  {R}✖ Title mismatch! Expected: '{expected}', found: '{current}'{N}")
    return False


def show_info(file: Path, info: dict) -> bool:
    props = info["container"].get("properties", {})
    seconds = int(props.get("duration", 0) / 1e9)
    size = file.stat().st_size
    unit, divisor = ("GB", 1024**3) if size >= 1024**3 else ("MB", 1024**2)

    print(f"  Title:    {props.get('title', 'Unknown')}")
    print(f"  Duration: {seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}")
    print(f"  Size:     {size / divisor:.2f} {unit} ({size} bytes)")
    print("  Tracks:")
    for track in info.get("tracks", []):
        p = track.get("properties", {})
        flags = [name for name, key in (
            ("default", "default_track"),
            ("forced", "forced_track"),
            ("hearing-impaired", "flag_hearing_impaired"),
        ) if p.get(key)]
        print(f"    - #{p.get('number')} {track['type']:<9} "
              f"lang={p.get('language', 'und')} {' '.join(flags)}")
    return True


# ---------- CHECK ----------

def find_owner(srt: Path, videos: set[tuple[Path, str]]) -> tuple[Path, str] | None:
    """The (folder, name) in videos that this subtitle belongs to."""
    stem = srt.stem.lower()
    while stem:
        if (srt.parent, stem) in videos and parse_subtitle(srt, stem):
            return srt.parent, stem
        stem = stem.rpartition(".")[0]
    return None


def check_all(path: Path, preferred: str, arguments: str) -> bool:
    """Show what still needs to be done, without changing anything.

    arguments: the options and path to repeat in the commands to run.
    """
    files = files_to_rename(path, preferred)
    subtitles, mkvs, mp4s = ([f for f in files if f.suffix.lower() == suffix]
                             for suffix in (".srt", ".mkv", ".mp4"))
    videos = mp4s + mkvs
    print(f"Checking {len(videos)} video(s) and {len(subtitles)} subtitle file(s)\n")

    # names
    movies, episodes, untitled, unknown, bad_subs = [], [], [], [], {}
    for file in files:
        info, movie = parse_episode(file), movie_target(file)
        is_video = file.suffix.lower() != ".srt"
        if info and info["show"]:
            target, dropped = episode_target(file, info, info["show"]), info["dropped"]
            if is_video and not info["title"]:
                untitled.append(label(file))
        elif movie:
            target, dropped = movie
        else:
            if is_video:
                unknown.append(label(file))
            continue
        tag = lost_tag(file, dropped)
        if tag:
            bad_subs[file] = f"unknown tag '{tag}'"
        else:
            (episodes if info else movies).append((file, target))
    movies, taken = plan_renames(movies)
    episodes, taken_episodes = plan_renames(episodes)
    taken += taken_episodes

    # From here on use the new names: renaming can make a subtitle match its video.
    renamed = dict(movies + episodes)
    names = {f: renamed.get(f, f) for f in files}
    key = {f: (f.parent, names[f].stem.lower()) for f in videos}

    owners, subtitled = set(key.values()), set()
    for srt in subtitles:
        if srt in bad_subs:
            continue
        owner = find_owner(names[srt], owners)
        if owner:
            subtitled.add(owner)
        elif not path.is_file():
            bad_subs[srt] = "no matching video"

    to_convert = [
        f for f in mp4s
        if not f.with_name(f"{get_new_name(f)}.mkv").exists()
        and not f.with_name(f"{names[f].stem}.mkv").exists()
    ]
    wrong_titles, invalid = [], []
    for file, info in read_mkvs(mkvs):
        if not info:
            invalid.append(file)
            continue
        if any(track["type"] == "subtitles" for track in info.get("tracks", [])):
            subtitled.add(key[file])
        title, current = get_new_name(file), get_title(info)
        if current != title and file not in renamed:  # renaming also sets the title
            wrong_titles.append(f"{label(file)}\n    {current or '(no title)'} {G}→ {title}{N}")
    subtitled |= {key[f] for f in invalid}  # already reported
    unsubtitled = [f for f in to_convert + mkvs if key[f] not in subtitled]

    def arrows(plan):
        return [f"{label(old)}\n    {G}→ {new.name}{N}" for old, new in plan]

    # What was checked, what is wrong, the files, and the step to take. In the order to do
    # them: --convert uses the filenames and subtitles, so those come first.
    command = f"{shlex.quote(sys.argv[0])} {{}} {arguments}".format
    add_titles = command("--series-rename --episode-titles titles.txt")
    checks = (
        ("MKV files", "damaged", [label(f) for f in invalid], "Replace the damaged files"),
        ("Recognised names", "without a year or series and episode", unknown,
         "Rename these yourself: 'Movie (2025)' or 'Show S01E02'"),
        ("Unique names", "with a new name that is already taken", arrows(taken),
         "Remove or rename the duplicates"),
        ("Movie names", "to rename", arrows(movies), command("--movie-rename")),
        ("Episode names", "to rename", arrows(episodes),
         add_titles if untitled else command("--series-rename")),
        ("Episode titles", "missing in the filename", untitled, add_titles),
        ("Subtitle names", "that will not be used",
         [f"{label(srt)}  [{why}]" for srt, why in bad_subs.items()],
         "Fix the names of these subtitles, or use --sub-lang for an unknown language"),
        ("Subtitles", "video(s) without", [label(f) for f in unsubtitled], "Add subtitles, if you want them"),
        ("Converted to MKV", "to convert", [label(f) for f in to_convert], command("--convert")),
        ("MKV titles", "different from the filename", wrong_titles, command("--fix-title")),
    )
    steps = []
    for name, problem, lines, step in checks:
        if not lines:
            print(f"{G}✔ {name}{N}")
            continue
        print(f"{Y}⚠ {name}: {len(lines)} {problem}{N}")
        for line in lines:
            print(f"  {line}")
        if step not in steps:
            steps.append(step)

    if not steps:
        print(f"\n{G}Nothing to do{N}")
        return True
    print(f"\n{B}To do, in this order:{N}")
    for number, step in enumerate(steps, start=1):
        print(f"  {number}. {step}")
    return False


# ---------- MAIN ----------

def main():
    parser = argparse.ArgumentParser(description="Media Convert Tool")
    parser.add_argument("--check", action="store_true", help="Show what still needs to be done")
    parser.add_argument("--convert", action="store_true", help="Rename + mux mp4 + srt → mkv")
    parser.add_argument("--movie-rename", action="store_true", help="Bulk rename movies and subtitles")
    parser.add_argument("--series-rename", action="store_true", help="Bulk rename episodes and subtitles")
    parser.add_argument("--name", default="", help="With --series-rename: series name to use")
    parser.add_argument("--episode-titles", type=Path, metavar="FILE",
                        help="With --series-rename: text file with 'S01E02 Title' per line")
    parser.add_argument("--dry-run", action="store_true", help="With a rename option: only preview")
    parser.add_argument("--set-title", action="store_true", help="Set MKV title only")
    parser.add_argument("--fix-title", action="store_true", help="Set MKV title only where it differs from the filename")
    parser.add_argument("--check-title", action="store_true", help="Compare MKV title with filename")
    parser.add_argument("--check-subs", action="store_true", help="Check subtitle filenames")
    parser.add_argument("--info", action="store_true", help="Display MKV info")
    parser.add_argument("--sub-lang", default="nl", help="Preferred subtitle language (default: nl)")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing MKV output")
    parser.add_argument("-r", "--recursive", action="store_true", help="Include subfolders")
    parser.add_argument("-y", "--yes", action="store_true",
                        help="Don't ask for confirmation (for automation)")
    parser.add_argument("path", nargs="?", default=".", type=Path, help="File or directory")
    args = parser.parse_args()

    global ASSUME_YES, ROOT
    ASSUME_YES = args.yes
    if args.recursive and args.path.is_dir():
        ROOT = args.path

    actions = (args.movie_rename, args.series_rename, args.convert, args.set_title, args.fix_title,
               args.check_title, args.check_subs, args.info, args.check)
    if not any(actions):
        parser.print_help()
        sys.exit(1)
    if not args.path.exists():
        parser.error(f"path does not exist: {args.path}")

    preferred = LANG_CODES.get(args.sub_lang.lower(), args.sub_lang.lower())
    LANG_CODES.setdefault(args.sub_lang.lower(), preferred)

    renaming = args.movie_rename or args.series_rename
    if args.movie_rename and args.series_rename:
        parser.error("choose --movie-rename or --series-rename, not both")
    if args.dry_run and (not renaming or args.convert or args.set_title or args.fix_title):
        parser.error("--dry-run only works with a rename option")
    if args.name and not args.series_rename:
        parser.error("--name only works with --series-rename")
    if args.episode_titles and not args.series_rename:
        parser.error("--episode-titles only works with --series-rename")

    ok = True
    if args.movie_rename:
        args.path, ok = movie_rename(args.path, preferred, args.dry_run)
    if args.series_rename:
        titles = read_titles(args.episode_titles) if args.episode_titles else {}
        args.path, ok = series_rename(args.path, preferred, args.dry_run, args.name.strip(), titles)

    if args.check_subs:
        check_subtitles(args.path, preferred)

    needed = []
    if args.convert:
        needed += ["ffmpeg", "mkvpropedit"]
    if args.set_title or args.fix_title:
        needed += ["mkvpropedit", "mkvmerge"]
    if args.check_title or args.info or args.check:
        needed += ["mkvmerge"]
    check_dependencies(list(dict.fromkeys(needed)))

    if args.convert:
        ok &= convert_files(args.path, preferred, args.overwrite)
    # if a single mp4 was converted, there are no mkv files to find below
    if args.set_title or args.fix_title:
        ok &= update_titles(args.path, only_wrong=not args.set_title)
    for enabled, action in ((args.check_title, check_title), (args.info, show_info)):
        if enabled:
            for mkv, info in read_mkvs(find_files(args.path, ".mkv")):
                if not info:
                    print(f"{Y}⚠ Skipping invalid MKV: {label(mkv)}{N}")
                    ok = False
                    continue
                print(f"{Y}▶ {label(mkv)}{N}")
                ok &= action(mkv, info)
    if args.check:
        arguments = ["-r"] if ROOT else []
        if args.sub_lang != parser.get_default("sub_lang"):
            arguments += ["--sub-lang", args.sub_lang]
        ok &= check_all(args.path, preferred, shlex.join([*arguments, str(args.path)]))

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)