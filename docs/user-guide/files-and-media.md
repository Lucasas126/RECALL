# files and media

What users can attach to a chat and how RECALL turns it into something a model can read. Defaults live in the `video`, `pdf`
and `speech_to_text` blocks of [settings.yaml](../reference/settings-yaml.md). Limits: 10 MB per file, 25 MB per web message,
22 MB per Telegram file. Images are sent as they are to models that declare image input; audio is always transcribed first.

## video input

A video sent to a chat model that declares `image` but not `video` input is
decomposed before the model runs. RECALL uses `ffmpeg` and `ffprobe` from the
`PATH` to sample one frame every `video.frame_interval_seconds` (up to
`video.max_frames`, scaled to `video.max_width` pixels), and sends the frames as
image attachments in order. The audio track, when present, is transcribed with
the speech-to-text flow below. The message carries a note with the frame
timestamps, whether only part of the video was sampled, and whether the video
has an audio track, so the model knows the frames come from a decomposed video.
Models with native `video` input receive the file unchanged. Models without
`image` input still reject videos. Sampling stops after the last frame, and the
audio extraction skips video decoding, to keep CPU use low.

When this happens the web UI and Telegram show a warning above the reply, because
the model sees only the sampled frames and may miss motion or events between them.

The defaults live in `settings.yaml` under `video`. Install `ffmpeg` (which
includes `ffprobe`) on the host running RECALL; a missing binary produces an
explicit error for video messages only.

## pdf input

The web composer and Telegram accept PDFs. RECALL reads them locally before the model runs: PyMuPDF
extracts the selectable text of each page, and a page with fewer than `pdf.ocr_min_chars` non-whitespace
characters (default 25) is rendered at `pdf.ocr_dpi` and read with Tesseract as a whole. A page with enough
text is still read with OCR for each large embedded image (at least 5% of the page area, up to 10 images per
page), because scanned or photographed details such as a card's name and address are often stored only as
images. Small images such as logos are skipped, and pages without large images skip OCR. The OCR text of an image
is added after the page's digital text, so a heading that appears in both may show up twice. The model receives
only text: no PDF file and no page images. Vector graphics and charts are not interpreted, except text Tesseract
recognizes inside images.

The text is added to the user's message under `Attached document: <name>`, with a `[Page N]` marker before each
page (`[Page N, OCR]` for OCR pages) so answers can cite pages. The stored turn keeps this text, not the file,
so later chats can recall it like any other message.

Limits: `pdf.max_pages` (default 30) per PDF; longer documents are rejected. Files are subject to the channel
size limits (10 MB per file and 25 MB per web message, 22 MB per Telegram file). Password-protected and invalid
files are rejected with an explicit error. Tesseract must be installed as a system program (see
[Tesseract OCR](#tesseract-ocr)); without it, PDFs with selectable text still work, and a scanned
page fails with an error that names the fix. `pdf.ocr_languages` must match the installed language packs.

The defaults live in `settings.yaml` under `pdf`.

## tesseract ocr

Scanned PDF pages are read with the Tesseract OCR program. The Python package `pytesseract` only wraps
the program, and `uv sync` does not install it, so install it on the machine that runs RECALL (the web UI
and the Telegram bot). PDFs with selectable text do not need it.

Windows (PowerShell or Command Prompt):

```
winget install --id UB-Mannheim.TesseractOCR -e
```

The installer is also available from the [UB-Mannheim Tesseract page](https://github.com/UB-Mannheim/tesseract/wiki).
In its component list, select the Spanish language data if you want Spanish OCR.

macOS (Homebrew):

```
brew install tesseract tesseract-lang
```

Debian or Ubuntu:

```
sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-spa
```

Fedora:

```
sudo dnf install tesseract tesseract-langpack-eng tesseract-langpack-spa
```

Check the installation in a new terminal:

```
tesseract --version
tesseract --list-langs
```

The language list must include every code in `pdf.ocr_languages` (default `eng+spa`). To use other
languages, install their packs and change `pdf.ocr_languages` in `settings.yaml`.

RECALL finds the executable in this order: `pdf.tesseract_cmd` in `settings.yaml` (full path), then the
`PATH`, then `C:\Program Files\Tesseract-OCR\tesseract.exe` on Windows. Restart the web UI and the Telegram
bot after installing, so they see the new `PATH`. If Tesseract is missing, a scanned page fails with an
error that names this section; PDFs with selectable text still work.

### windows notes

- `winget` may install Tesseract per user, in `%LOCALAPPDATA%\Programs\Tesseract-OCR`, instead of
  `C:\Program Files\Tesseract-OCR`. RECALL does not search that folder, so add it to the user `PATH`
  (PowerShell; open a new terminal afterwards):

  ```
  [Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path','User') + ';' + "$env:LOCALAPPDATA\Programs\Tesseract-OCR", 'User')
  ```

  Check whether it is already there first: `[Environment]::GetEnvironmentVariable('Path','User') -split ';'`.
- A terminal or process started before the `PATH` change does not see it. Open a new terminal, or reload
  the variable in the current one with `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`.
  Then restart the web UI and the Telegram bot from that terminal.
- The installer's Spanish data may be missing. Download it into the `tessdata` folder of the installation,
  then check with `tesseract --list-langs`:

  ```
  Invoke-WebRequest -Uri 'https://github.com/tesseract-ocr/tessdata/raw/main/spa.traineddata' -OutFile "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tessdata\spa.traineddata"
  ```

  Use the same folder for other languages, for example `eng.traineddata`. Pack files from other sources must
  match the Tesseract version; use the `tessdata` repository above.

## message tags and timestamps

Each user turn is sent to the model prefixed with its local timestamp and the channel
it was written from (for example `[2026-10-31 14:01+01:00 via telegram]` or
`[2026-10-31 14:01+01:00 via web UI]`), taken from the `ts` and `channel` stored with
the turn, so reloaded chats keep the same dates and channels. Turns stored before the
channel was recorded, and turns written by the system, carry only the timestamp. Assistant replies are not prefixed. Text derived from
audio starts with `[AUDIO]`, and text describing a video starts with `[VIDEO]`.
Stored conversations keep the original message text; the prefixes are added only
to the context sent to the model.

## voice messages in the web UI

The microphone button in the web composer records from the browser's microphone. Press it to start
(it turns red and shows the elapsed time), press it again to stop: the recording is attached as an
audio file and sent like any other audio, so it is transcribed first (see below) and the model
receives the `[AUDIO]` text, the same as a Telegram voice note. Browsers allow the microphone only
on HTTPS or `localhost`; where it is unavailable the button stays disabled.

**Transcribe voice notes as soon as I record them** (Settings > Models, under the voice language; off by default) sends
a recording to speech-to-text as soon as you stop it, before you send the message. The recording waiting in the
composer shows "Transcribing…" and then what was heard, in a box you can correct; the message is sent with that text.
It is off by default because it spends your speech-to-text quota and sends the audio to the provider even if you remove
the recording or never send the message. Removing the recording cancels the upload or forgets the result. When you send,
the message names the early transcription: if it is still running the send waits for it; if it failed, expired (after 30
minutes) or is unknown, the recording is transcribed on send as before, so nothing is lost. The original audio is saved
with the turn either way. With the setting off, nothing changes.

The web UI uses `POST /api/agents/<agent>/voice/transcriptions?format=<fmt>` (raw `application/octet-stream` body, at
most 10 MB; returns `{id, status: "pending", text}` at once), `GET .../voice/transcriptions/<id>` (`pending`, `done` or
`failed` plus `text`) and `DELETE .../voice/transcriptions/<id>`. A message attachment of kind `audio` may carry
`transcript_id` and, optionally, `transcript` (the heard text as corrected). Results are kept in memory per person and
agent (at most 8 per person, 30 minutes), never visible to anyone else, and are lost on a restart (the send then
transcribes again).

## attachments in the web UI

- **Paste:** Ctrl+V in the composer attaches a copied image or file (PDF, audio, video) like the
  paperclip, with the same type and size limits (10 MB per file, 25 MB in total). Pasted
  screenshots are named `pasted-<date>-<time>.png`. If the clipboard also holds text, only the
  text is pasted.
- **Long pasted text becomes a file:** a plain text you paste into the composer that is longer than
  5000 characters or 50 lines (whichever is reached first) is attached as `pasted-<date>-<time>.txt`
  instead of filling the message. It is a data file like any other `.txt`: it is uploaded and the agent
  gets its path, the text does not enter the model's context. **Ctrl+Shift+V** (Cmd+Shift+V on a Mac)
  pastes the text as it is. Both limits are in **Settings > General > Pasting** (0 turns a limit off, both
  at 0 turns the feature off). With no chat open the text pastes normally.
- **Preview:** images show as thumbnails, audio with a player and video with controls inside the
  message. The original audio and video are stored in the turn (`media`) and survive a reload;
  they take disk space in the chat file and are not indexed for memory search.
- **Where the files of a message live:** the transcript keeps only a reference (`media[]` entries `{name, modality, mime_type, size, ref}`); the bytes are in `data/<user_id>/<agent_id>/.chat_media/<chat_id>/<sha256 prefix>.<ext>`, a folder that lasts as long as the chat (unlike `.uploads`, which expires) and that no agent tool can read. The web UI loads them from `GET /api/agents/<agent>/chats/<chat>/media/<ref>`. Rewinding or editing keeps the files (the removed turns stay in the `.removed.json` sidecar); deleting the chat deletes them. Transcripts written before this keep working with the inline `data_url`; `python -m src.admin chat-media migrate` (also run once at start) moves them out. See the [admin CLI](admin-cli.md).
- **Transcripts:** each voice note keeps its transcript (`media[].transcript`), shown under the
  player after a reload too. If the transcription comes back empty the message is not sent and
  the audio is not stored; the error says no speech was detected. Each transcription is logged
  with file name, format, MIME type, size, model, language and characters returned.

## saved copies of your files

Every file you send in a chat (image, PDF, audio, video or any document, from the web or Telegram) is also saved as it
arrived, before RECALL converts it: the PDF itself, the original recording, the original video. Copies live in
`data/<user_id>/.uploads/<chat_id>/<timestamp>-<name>`; names are cleaned (no folders, no leading dots, at most 80
characters) and an existing file is never overwritten. Data files have their own limit, see below.

- **What the agent sees:** one line per file appended to your message for the model, such as
  `[FILE] Original of 'report.pdf' saved at /abs/path/... (read-only source address: uploads:<chat_id>/<file>)`. The
  absolute path works with a `local` terminal backend; the `uploads:` address works with `read` and `send_file`. The line
  is part of the stored message text, so it is visible in the chat history.
- **Who can read them:** every agent of the same user whose level and tool groups allow reading files (`memory_read` or
  `files_send`) gets the read-only source `uploads`, which is not indexed. Agents cannot write or delete copies, and other
  users never see them. To use a file on another machine, the agent copies it with the terminal tool.
- **Retention:** `uploads.retention_days` in [settings.yaml](../reference/settings-yaml.md) (default 30, for every file type).
  Expired copies are removed at start-up and then daily. A chat that mentions a removed file still opens: the message keeps
  its own attachment, only the saved copy is gone. Deleting a chat does not remove its copies; the retention does.

## data files

Besides images, audio, video and PDFs, the web UI accepts data files: CSV, TSV, JSON, JSONL/NDJSON, XLSX, Parquet, TXT,
YAML/YML, XML, LOG and ZIP (matched by file extension, since browsers report unreliable MIME types for them). A data file
is **not** processed as model content: the model never receives its bytes. It is only saved on the server (see above) and
the agent is given its path to work with through scripts, for example with the terminal.

- **Upload:** the page streams each data file to `POST /api/agents/<agent_id>/chats/<chat_id>/uploads?name=<file name>`
  (raw `application/octet-stream` body written to disk in chunks, so the file never travels inside the message JSON).
  The reply carries a reference (`<chat_id>/<stored file>`) and the message only carries that reference. A reference can
  only name a file in the sender's own uploads of that chat; anything else is refused. The page shows the progress.
- **Limit:** `uploads.max_data_file_mib` in [settings.yaml](../reference/settings-yaml.md) (default 100 MiB per file),
  enforced while streaming: an upload over it is stopped, nothing is kept and the answer is `413`. The 10 MB / 25 MB limits
  of images, audio, video and PDFs are unchanged, and data files do not count towards them.
- **What the agent sees:** the usual `[FILE]` line plus one `[DATA]` line with the size and, for CSV/TSV/JSONL, the row
  count and the header (truncated when long); for TXT, JSON, YAML, XML and LOG the line count; for XLSX, Parquet and ZIP only
  the size. The summary reads the stored file in a stream; nothing is executed and archives are never unpacked.
- **In the page:** a data file waiting to be sent shows a "Data" badge; hover it for "Data file: saved on the server and
  passed to the agent as a path, not processed directly".
- **Retention:** the same `uploads.retention_days` as every saved copy (default 30), counted from the upload; a file
  uploaded but never sent is removed the same way. To keep a file longer, ask the agent to copy it elsewhere.
- **Telegram:** not supported yet; data documents are still refused there.

## files and notices from the agent

An agent can hand you a file and message you on Telegram, with two tool groups you pick per agent (see [tools](../reference/tools.md#files_send)):

- `files_send` (level `reader`): `send_file` sends a file the agent can already read, for example a note from your Obsidian folder. It shows in the web chat (images,
  audio and video are previewed, other files are a download link), is kept with the reply so it is still there after a reload, and, in a Telegram chat, arrives as a
  photo, audio, video or document. Up to 10 MB a file and 25 MB a reply. It opens no new access: a file on a terminal machine (`<machine>:<path>`) is fetched through the terminal and asks for the same approval card as reading it there,
  and if you are not there to answer it the send fails after the card's timeout and the agent is told.
- `viewer` (level `assistant`): `show_file` opens a file the agent can already read in your side panel, as a card in the web chat. Nothing is copied into the chat, and it needs no download.
- `notify` (level `assistant`): `notify_telegram` sends you a short message on Telegram, for example "tell me when you finish". It needs the bot token on the server and
  your user linked in `TELEGRAM_ALLOWED_USERS`; at most 30 an hour per agent.

## pdf files made by the agent

With the `memory_edit` group an agent has `make_pdf`: it describes the document (title, then headings, paragraphs, bullet and numbered lists, tables, images from a source it can read, spacers and page breaks; `**bold**` and `*italic*` work in the text) and RECALL lays it out and saves the PDF.

- **Where it goes:** the agent can name the place as `<source>:<path>.pdf` in any source it may write (its mind palace, or a folder that is not read-only). Without a path it saves to `mind_palace:documents/<title>.pdf`. A name that is taken gets a number (`-2`, `-3`) unless the agent asks to overwrite. The agent can move the file afterwards with `move` or `folder_move`.
- **Sending it to you:** `make_pdf` only saves the file; to receive it the agent also needs `files_send` (`send_file`).
- **Reading it back:** `read` and `folder_read` return a PDF as text with a `[Page N]` marker per page (digital text, no OCR), and `view_image` lets a model that accepts images *look* at pages (one page, or up to 6 as a contact sheet), which is how an agent checks the layout of what it made. The picture is shrunk, shown to the model once and removed from its context at your next message; at most 6 per message. The index does not read PDFs.
- **Limits:** standard fonts only, so accents and the usual Western punctuation work but arrows, check marks and similar symbols cannot be drawn: the agent gets a warning naming them. At most 500 elements, 2000 table cells, 200,000 characters of text and 10 MB per file.

## charts and diagrams made by the agent

With the opt-in `charts` group an agent has `render_chart` (Vega-Lite charts) and `render_diagram` (Graphviz or Mermaid) and saves PNG images like `make_pdf` saves PDFs (default `mind_palace:charts/`). It can look at the result with `view_image`; to receive it you also need `files_send`. Graphviz diagrams need Graphviz and Mermaid diagrams need Chromium on the machine (both included in the Docker image; otherwise `apt install graphviz chromium-headless-shell`). Details: [tools](../reference/tools.md#charts).

## speech-to-text

Audio is always transcribed before the chat model is invoked. RECALL uses
OpenRouter's `/api/v1/audio/transcriptions` endpoint with the configured model
and routing policy, then stores the transcription as text in the conversation.
This keeps later model changes independent of whether the selected chat model
supports audio input.

The transcription model is a single user setting, the **Default STT model** in
web **Settings** or Telegram `/settings`; it is shared by all chats and agents.
The initial default is `openai/whisper-large-v3-turbo`.
The spoken language is `models.stt_language` in `user.yaml` (a code such as `es` or `es-ES`; set it with
`python -m src.admin user set --user U --set models.stt_language=es`, no restart). Precedence: the user's
`models.stt_language`, then `speech_to_text.language` in `settings.yaml` (instance default), then the
provider's auto-detection, which can misread short clips. To help with unusual words, set a vocabulary or context text
(at most 1000 characters; web Settings > Models > **Voice vocabulary and context**, or `models.stt_prompt` in `user.yaml`):
it is sent two ways with every transcription and is never logged: as free-text context (`prompt`, used by OpenAI and
Whisper-type models) and as a list of words (`keyterms`, used by for example Mistral Voxtral and ElevenLabs Scribe; the
list is the part after `Terms:`/`Términos:` if present, else the text split at commas, semicolons and line breaks).
Models that support neither ignore it. A short comma-separated list of the unusual words and names works best on every
model, for example `Terms: Alice, Springfield, invoice`. Empty means nothing is sent.
When ZDR applies
(`speech_to_text.zdr`, else the user's `require_zdr`) the model must have an
active ZDR transcription endpoint and requests carry `provider: {"zdr": true}`;
otherwise audio requests fail explicitly. Without ZDR the plain public
transcription catalog is used and no `provider` field is sent.
OpenRouter's current transcription catalog can be queried through
`GET /api/speech-to-text/models?q=<query>&zdr=true`; without `zdr` the endpoint follows
that policy. Telegram `/stt` shows the
current default.
