## convert.py

**convert.py** renames movie and series files, puts them in folders for Plex, and combines MP4, MKV and SRT files into MKV (Matroska).

### Features:
- Convert MP4 + SRT to MKV without re-encoding video or audio, and optionally MKV + SRT too
- Add all matching subtitles, with language, default, forced and hearing-impaired flags
- Bulk rename movies and series episodes, including their subtitles
- Move movies and series into the folders that Plex expects
- Check what still needs to be done in a folder
- Check which subtitle files belong to which video
- Set, check and fix MKV titles
- Display MKV information (title, duration, size, tracks, languages)

### Usage:
```bash
./convert.py --check [path]            # Show what still needs to be done
./convert.py --convert [path]          # Convert MP4+SRT to MKV
./convert.py --convert --also-mkv [path] # Also convert MKV files
./convert.py --movie-rename [path]     # Rename movies and subtitles
./convert.py --series-rename [path]    # Rename episodes and subtitles
./convert.py --organize [path]         # Move MKV files into movie and season folders
./convert.py --check-subs [path]       # Check subtitle filenames
./convert.py --set-title [path]        # Set the MKV title to the filename
./convert.py --fix-title [path]        # Set the MKV title only where it differs from the filename
./convert.py --check-title [path]      # Compare the MKV title with the filename
./convert.py --info [path]             # Display MKV information
```

`path` is a file or a directory (default: the current directory). Subdirectories are only searched with `--recursive`, which works for every action:
```bash
./convert.py --fix-title --recursive [path]
```

For many files, use `--fix-title` instead of `--set-title`: it only lists and changes the files that need it.

Actions can be combined. For example, to rename a series and then convert it:
```bash
./convert.py --series-rename --name "Some Show" --convert [path]
```

Or to do everything for a movie folder:
```bash
./convert.py --movie-rename --convert --organize [path]
```

### Options:
| Option | Description |
|---|---|
| `--sub-lang LANG` | Preferred subtitle language, becomes the default track (default: `nl`) |
| `--also-mkv` | With `--convert`: also convert MKV files, replacing the originals. With `--check`: also show which ones |
| `--overwrite` | With `--convert`: also convert files that are already done (otherwise they are skipped) |
| `--name NAME` | With `--series-rename`: series name to use |
| `--episode-titles FILE` | With `--series-rename`: add episode titles from a text file |
| `--types LIST` | With `--organize`: file types to move, such as `srt` or `mkv,srt` (default: `mkv`) |
| `--year YEAR` | With `--organize`: first year of the series, for the folder name |
| `--dry-run` | With a rename option or `--organize`: only show the changes. Can't be combined with `--convert`, `--set-title` or `--fix-title` |
| `-r`, `--recursive` | Include subdirectories |
| `-y`, `--yes` | Don't ask for confirmation (for automation) |

### Checking a folder:
`--check` shows what still needs to be done, without changing anything:

| Check | Reports |
|---|---|
| MKV files | Damaged files |
| Recognised names | Videos without a year (movie) or a series, season and episode |
| Unique names | Files that can't be renamed because the new name is already taken |
| Movie names, Episode names | Files that a rename option would change |
| Episode titles | Episodes without a title in the filename |
| Subtitle names | Subtitles with an unknown tag or without a matching video |
| Subtitles | Videos without subtitles. For MP4, only `.srt` files are checked |
| Converted | MP4 files without an MKV. With `--also-mkv`, also MKV files that are not converted yet or have new subtitles |
| MKV titles | Titles that differ from the filename. MKVs that still need renaming are left out, because renaming sets the title |
| Folders | MKV files that are not in their movie or season folder, and MP4 files whose MKV will have to go there |

It ends with the steps to take, in the right order, for example:
```
To do, in this order:
  1. ./convert.py --series-rename --episode-titles titles.txt -r 'Some Show'
  2. ./convert.py --convert -r 'Some Show'
  3. ./convert.py --fix-title -r 'Some Show'
  4. ./convert.py --organize -r 'Some Show'
```

The exit code is 0 if there is nothing to do, and 1 otherwise.

### Confirmation:
The script first shows everything it is going to change, and then asks once:
```
  Obsession (2026).mkv
    (no title) → Obsession (2026)
  Some Movie (2025).mkv
    Old Title → Some Movie (2025)
  ? Set 2 title(s)? [y]es/[N]o/[o]ne by one/[q]uit:
```

`y` = yes to the whole list, `n` or Enter = no, `o` = ask for each file, `q` = quit. When asked for each file, `a` = yes to all remaining files.

### Converting:
`--convert` copies the video and audio into a new MKV, adds the matching subtitles and sets the title. Nothing is re-encoded, so there is no quality loss, and the file doesn't get smaller.

| Source | Option | Tool | Result |
|---|---|---|---|
| MP4 | `--convert` | FFmpeg | A new MKV next to the MP4. The MP4 is kept |
| MKV | `--convert --also-mkv` | mkvmerge | **Replaces the original MKV.** All tracks, chapters and fonts are kept |

There must be enough free space for a copy of the largest file. SRT files are kept.

With `--also-mkv`:
- An original MKV is only replaced if the new file has all tracks and the full length. Otherwise it is kept and reported as failed, for example because it is damaged.
- Every MKV is converted once: `--convert` marks the files it made. After that, an MKV is only converted again if there is a new `.srt` for it, or with `--overwrite`.
- A subtitle is not added if the MKV already has a text subtitle with the same language and flags.
- A new subtitle becomes the default track if it is in the preferred language (`--sub-lang`), or if the MKV had no subtitles.

### Renaming:
| Option | Before | After |
|---|---|---|
| `--movie-rename` | `Some.Movie.2025.1080p.BluRay.mp4` | `Some Movie (2025).mp4` |
| `--series-rename` | `Some.Show.S01E02.1080p.WEB.mp4` | `Some Show - S01E02.mp4` |
| `--series-rename` | `Some Show 1x03 - The Title.mp4` | `Some Show - S01E03 - The Title.mp4` |
| `--series-rename` | `[S1.Ep4] Some Show - Pilot.mp4` | `Some Show - S01E04 - Pilot.mp4` |

Language and flag tags of subtitles are kept: `Some.Movie.2025.1080p.nl.srt` becomes `Some Movie (2025).nl.srt`. Files that don't match a pattern are skipped.

Renaming an MKV also sets its title to the new name.

`--convert` also applies the `[S1.Ep4]` rename to the MKV it creates from an MP4. An existing MKV keeps its filename.

### Episode titles:
Make a text file with one episode per line, for example copied from a season page on [TheTVDB](https://thetvdb.com/):
```
S01E01 Pilot
S01E02 Part 1: The Start
```
```bash
./convert.py --series-rename --episode-titles titles.nl.txt --dry-run [path]   # Preview
./convert.py --series-rename --episode-titles titles.nl.txt [path]             # Rename, and set the MKV titles
```

`Some.Show.S01E02.1080p.mp4` becomes `Some Show - S01E02 - Part 1 - The Start.mp4`, and its subtitles are renamed too.

- Use one file per series and language, such as `titles.txt`.
- A title in the file replaces the title in the filename. Episodes that are not in the file keep their current title.
- Other text in the file, such as air dates, is ignored.
- Characters that are not allowed in filenames are replaced or removed.

### Folders for Plex:
`--organize` moves MKV files into this layout:
```
Some Movie (2025)/
    Some Movie (2025).mkv
Some Show (2019)/
    Season 01/
        Some Show - S01E01 - Pilot.mkv
    Season 02/
        Some Show - S02E01.mkv
```
```bash
./convert.py --organize --dry-run [path]             # Preview
./convert.py --organize [path]                       # Move the files in this folder
./convert.py --organize --recursive [path]           # Also files in subfolders, such as Some.Movie.2025.1080p/
./convert.py --organize --year 2019 [path]           # Give the first year of the series
./convert.py --organize --types mkv,srt [path]       # Move MKV files and subtitles
./convert.py --organize --types srt [path]           # Move only subtitles
```

- **File types:** only MKV files are moved, unless you use `--types`. If an MKV has separate `.srt` files, the script tells you that they stay behind. After `--convert` you don't need them, because the subtitles are in the MKV.
- MP4 files that stay behind are not converted again if their MKV is in its movie or season folder.
- Filenames are not changed. Add `--movie-rename` or `--series-rename` to do that first.
- **Year of a series:** taken from the filename (`Some Show (2019) - S01E01`) or an existing `Some Show (2019)` folder. Otherwise the script asks for it. With `--yes` it can't ask, so it skips the series unless you use `--year`.
- The new folders are made next to the files. Files that already are in a folder of their own, such as `Some.Movie.2025.1080p/` or `Some Show/Season 1/`, move to a new folder next to that one.
- Old folders are removed if they are empty afterwards. If other files stay behind, such as an `.mp4` or `.nfo`, their folder stays too.
- Skipped, with a message: files without a recognised name, extras such as `Trailers/` or `Sample/` in a movie folder, and files whose name is already taken in the new folder.

`--organize` runs after the other actions and can't be combined with `--check`.

### Subtitles:
A subtitle belongs to a video if it has the same name, optionally followed by tags:
```
Some Movie (2025).mp4
Some Movie (2025).nl.srt          # Dutch
Some Movie (2025).nl.forced.srt   # Dutch, forced
Some Movie (2025).en.sdh.srt      # English, hearing-impaired
Some Movie (2025).srt             # No language tag: assumed to be English
```

- **Languages:** Dutch, English, German, French, Spanish, Italian, Portuguese, Swedish, Norwegian, Danish, Polish and Turkish, as a code (`nl`, `dut`, `nld`) or name (`dutch`)
- **Flags:** `forced`, and `cc`, `sdh` or `hi` for hearing-impaired

Subtitles with an unknown tag are not added. Use `--check-subs` to find them.

The rename options skip a subtitle, with a warning, if renaming would remove a possible unknown tag (such as `.fi` in `Some.Movie.2025.1080p.fi.srt`). Use `--sub-lang fi` to have the tag recognised, or rename the file yourself.

This can also happen to a subtitle without a language tag whose name differs from the video's, such as `Some.Movie.2025.1080p.BluRay.srt`. Add a language tag (`.en.srt`) to have it renamed.

### Dependencies:
- Python 3.10+
- [FFmpeg](https://ffmpeg.org/): for `--convert`
- [MKVToolNix](https://mkvtoolnix.download/) (`mkvpropedit`, `mkvmerge`): for `--convert`, `--set-title`, `--fix-title`, `--check-title`, `--check` and `--info`

Renaming, `--organize` and `--check-subs` only need Python. Without `mkvpropedit`, renaming doesn't change the MKV titles.
