## convert.py

**convert.py** renames movie and series files, and combines MP4 + SRT files into MKV (Matroska).

### Features:
- Convert MP4 + SRT to MKV without re-encoding video or audio
- Add all matching subtitles, with language, default, forced and hearing-impaired flags
- Bulk rename movies and series episodes, including their subtitles
- Check what still needs to be done in a folder
- Check which subtitle files belong to which video
- Set, check and fix MKV titles
- Display MKV information (title, duration, size, tracks, languages)

### Usage:
```bash
./convert.py --check [path]            # Show what still needs to be done
./convert.py --convert [path]          # Convert MP4+SRT to MKV
./convert.py --movie-rename [path]     # Rename movies and subtitles
./convert.py --series-rename [path]    # Rename episodes and subtitles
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

### Options:
| Option | Description |
|---|---|
| `--sub-lang LANG` | Preferred subtitle language, becomes the default track (default: `nl`) |
| `--overwrite` | With `--convert`: replace existing MKV files (otherwise they are skipped) |
| `--name NAME` | With `--series-rename`: series name to use |
| `--episode-titles FILE` | With `--series-rename`: add episode titles from a text file |
| `--dry-run` | With a rename option: only show the new names. Can't be combined with `--convert`, `--set-title` or `--fix-title` |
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
| Converted to MKV | MP4 files without an MKV |
| MKV titles | Titles that differ from the filename. MKVs that still need renaming are left out, because renaming sets the title |

It ends with the steps to take, in the right order, for example:
```
To do, in this order:
  1. ./convert.py --series-rename --episode-titles titles.txt -r 'Some Show'
  2. ./convert.py --convert -r 'Some Show'
  3. ./convert.py --fix-title -r 'Some Show'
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

### Renaming:
| Option | Before | After |
|---|---|---|
| `--movie-rename` | `Some.Movie.2025.1080p.BluRay.mp4` | `Some Movie (2025).mp4` |
| `--series-rename` | `Some.Show.S01E02.1080p.WEB.mp4` | `Some Show - S01E02.mp4` |
| `--series-rename` | `Some Show 1x03 - The Title.mp4` | `Some Show - S01E03 - The Title.mp4` |
| `--series-rename` | `[S1.Ep4] Some Show - Pilot.mp4` | `Some Show - S01E04 - Pilot.mp4` |

Language and flag tags of subtitles are kept: `Some.Movie.2025.1080p.nl.srt` becomes `Some Movie (2025).nl.srt`. Files that don't match a pattern are skipped.

Renaming an MKV also sets its title to the new name.

`--convert` also applies the `[S1.Ep4]` rename to the MKV it creates. The original MP4 and SRT files are kept.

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

Renaming and `--check-subs` only need Python. Without `mkvpropedit`, renaming doesn't change the MKV titles.
