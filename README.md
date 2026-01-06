## convert.py

**convert.py** is a media conversion and management tool for MKV (Matroska) video files.

### Features:
- Convert MP4 + SRT to MKV containers
- Rename files based on episode information pattern: `[S##.Ep##] Show Name - Episode Title`
- Set and validate MKV title metadata
- Display detailed MKV file information (tracks, duration, size, languages)
- Batch process entire directories

### Usage:
```bash
./convert.py --convert [path]          # Convert MP4+SRT to MKV
./convert.py --set-title [path]        # Update MKV titles
./convert.py --info [path]             # Display MKV information
./convert.py --check-title [path]      # Verify MKV titles
./convert.py --sub-lang de --convert   # Specify subtitle language (default: nl)
```

### Dependencies:
- FFmpeg
- mkvpropedit
- mkvinfo
