# Importing a book

Use an unlocked EPUB if you have one. It usually supplies the reading order, title, author, chapter headings and cover. After import, check the first and last lines of each chapter. Some publishers put the title page, contents and closing notes in the reading order.

| Source | What to check |
| --- | --- |
| EPUB | Files follow the book’s reading order. Printed headings take priority over table-of-contents labels. The importer reads available alt text without following external links. Check illustrations separately. |
| TXT or pasted text | Put chapter titles on their own lines. “Chapter One”, “Chapter II — The Crossing” and “Prologue” work. Bare numbers work when the book contains both 1 and 2 or both I and II on separate lines. A line of three asterisks starts a new scene. |
| Markdown | Use level one or two headings for chapters. Check horizontal rules, tables and emphasized thoughts. The script reads link labels and leaves out the destinations. |
| DOCX | Use Word’s Heading 1 or Heading 2 styles. Manual line and page breaks stay visible in the source. The script keeps prose and dialogue together across breaks within a paragraph. Use a Verse or Poem style to keep verse lines separate. Check text boxes and tables. Footnotes and endnotes appear after the body for review. Deleted text is omitted and moved text is read at its destination. |
| PDF | Check line order, headers, footers, page numbers and columns. The importer tries local OCR on pages without selectable text and pages dominated by a scan with very little selectable text. Scanned passages are flagged for review. |

If an EPUB stores several chapters in one file, links in its table of contents can mark chapter starts. Check links that point into the middle of a paragraph, since the importer keeps that paragraph intact. In the EPUB navigation document, explicitly marked contents, page and landmark lists are skipped. Other text in that document remains available for review.

For plain text, use UTF-8 if possible. UTF-16 and UTF-32 need byte order marks. A Windows-1252 fallback displays a warning. Scanned pages use the models bundled with RapidOCR. Fine print, curved pages and unusual alphabets may need correction. The app cannot infer a story from illustrations.

## Choosing a profile

The standard fiction profile identifies named speech next to common reporting verbs. In a two-person scene, it suggests alternating speakers and flags those guesses. It keeps an inner quotation with the person speaking and flags it for review. Check the names before recording, especially for pronouns, aliases and interruptions. A confidence score is a rule-based estimate.

| Profile | How it changes the first script |
| --- | --- |
| Fantasy | Flags possible songs and unusual speech markers. |
| Science fiction | Flags unusual speech markers such as angle brackets. |
| First person | Assigns explicit “I said” dialogue to the narrator. |
| Detective | Leaves unattributed exchanges unidentified to avoid guessing identities. |
| Letters | Flags the reader of each passage. |
| Drama | Recognizes speaker labels followed by a colon. Labels remain separate for review. |
| Nonfiction | Keeps quoted material with the narrator. |
| Poetry | Preserves verse lines and lengthens pauses at blank lines. |
| Experimental | Keeps line breaks and flags the reading order for manual review. |

Chapter source text stays separate from editable script lines. The importer groups likely hard wraps and divides speech at sentence or clause boundaries, with a maximum of 260 characters per spoken line. Symbols that cannot be read aloud become editable pauses. The original file remains available in the local library.

## Limits

For very large books, import one volume at a time. The importer accepts up to 16 million text characters, 250,000 script lines and 20,000 PDF pages. EPUB and DOCX file entries are read directly from the archive. Reading is limited to 30,000 entries, 48 MiB per entry and 256 MiB in total. Encrypted text requires an unlocked copy.
