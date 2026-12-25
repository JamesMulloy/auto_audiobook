# Exporting a book

Choose **M4B** for one file with a chapter menu. Add a cover and author before
exporting if you want them embedded. Select **Chapter MP3s** for a player that
opens a folder of tracks.

Each export gets its own folder. Keep the whole folder together if you use the
read-along. Cancelling or failing an export discards the unfinished output and
keeps your rendered lines available for another attempt.

| Selection | Files | What to expect |
| --- | --- | --- |
| M4B | Audiobook/*.m4b | Chapter markers, title, author, series when supplied, optional cover and mono AAC at 80 kb/s |
| MP3 | Audiobook/*.mp3 | Whole book at 96 kb/s with ID3 chapter markers for players that support them |
| Chapter MP3s | Chapters/*.mp3 | One numbered track per chapter with its own title, track number and book metadata |
| FLAC | Audiobook/*.flac | Lossless compression of the normalized output |
| WAV | Audiobook/*.wav | Uncompressed 24 kHz, 16-bit mono PCM. Files larger than 4 GiB use RF64, which requires a compatible editor |
| SRT and VTT | Subtitles/Audiobook.srt and .vtt | Timed text for the full book, one cue per spoken line |
| HTML | Read along.html and Audiobook/*.mp3 | Offline playback, highlighted text, speed controls and clickable lines. The MP3 is included automatically |
| CSV | Script/Dialogue.csv | One row per line. Cells that could be spreadsheet formulas get a leading apostrophe |
| JSON | Script/Dialogue.json, Characters.json and Pronunciations.json | The script, voice assignments and dictionary without local media paths |

CSV and JSON work before you generate audio. Other formats need a recording for
every spoken line. Subtitles and highlighting use the script text, so phonetic
respellings stay out of the transcript. Pauses stay in the audio and do not
extend a line's highlight. Timing is per line. Word boundaries within a
recording are unknown.

## Read along offline

Open **Read along.html** in a browser with the **Audiobook** folder beside it.
Choose a line to start playback there. Use **−15 s** and **+15 s** to replay or
skip a passage. The time left accounts for the selected playback speed.

Use the chapter menu or arrows to move through the book. Long chapters appear
in sections of up to 160 lines. **Find in book** searches chapter titles,
speaker names and spoken text across all sections. Enter a phrase, press
**Find**, then choose a result to jump there. If playback was paused, it
stays paused. Turn off **Follow audio** to scroll within the current section
without the highlighted line moving you back.

When the browser allows local storage for files, reopening the same page in
that browser restores the position and speed for this book without autoplay.
Choose **Start over** to return to the beginning. Finishing the book resets
the position. Progress stays in the browser and does not travel with the
export. Moving the folder or clearing browser data can reset it.

## Long books

FFmpeg measures loudness across the whole performance first. One gain adjustment
preserves the relative levels of voices and chapters. The target is −19 LUFS
with at most 15 dB of boost. Folio checks both sample and reconstructed peaks
and leaves 3 dB of headroom before encoding. Very dynamic books can finish
quieter than the target. Lossy encoding can change the final peaks.

The encoder reads the lines in small chunks. It never makes a full-length
temporary WAV. Budget about 36 MB per hour for M4B, 43 MB per hour for each MP3
copy, or 173 MB per hour for WAV, plus your original project audio. Cover size
and encoder overhead can change those figures. A 60-hour WAV uses about 10.4 GB.

If export reports missing or damaged audio, render the named line again.
If a player skips the chapter list, try the chapter MP3s. If the read-along
opens without sound, restore the neighboring Audiobook folder and open the HTML
file again.
