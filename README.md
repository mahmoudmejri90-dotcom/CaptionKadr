# CaptionKadr

### Make every word land on cue

CaptionKadr is an open-source caption editor for Windows. Move a word against the waveform, give each line its own style and bring the result into your edit as **editable subtitles** or **animated text with transparency**

**[Download CaptionKadr Setup for Windows x64](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-Setup.exe)**  ·  **[Source ZIP](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-11.15-Windows-Source.zip)**  ·  [Setup](#run-on-windows)  ·  [Français](docs/QUICKSTART_FR.md)  ·  [العربية](docs/QUICKSTART_AR.md)

[![CaptionKadr showing a caption over a trophy, with the waveform and media tracks below](docs/film.jpg)](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest)

**[Watch the 55-second film](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest)**  ·  [Full HD MP4](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-Be-the-Winner.mp4)  ·  [Subtitles and export sample](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-Export-Sample.zip)  ·  [Film credits](docs/Film-Credits.md)

## Run on Windows

1. Download **[CaptionKadr-Setup.exe](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest/download/CaptionKadr-Setup.exe)** on Windows 10 or 11 x64. Keep your internet connection on during setup
2. Leave **Balanced** selected and click **Install CaptionKadr**. Setup gets a private Python runtime, Qt, FFmpeg, FFprobe and the local speech engine with multilingual Whisper Base. No terminal commands, API keys or system PATH changes are needed
3. Click **Open CaptionKadr**. Choose **Examples** for a new editable practice project or start with **New project**. Press **Ctrl+Enter** to play, **Ctrl+P** to explore looks and **Ctrl+E** to export

| Setup choice | Download | Best for |
| --- | ---: | --- |
| Balanced · Base | ~616 MB | Everyday offline transcription |
| Lightweight · Tiny | ~546 MB | Faster CPU transcription with reduced accuracy |
| Editor only | ~375 MB | Editing and exporting without speech recognition |

Allow 2.7 GB of free space. Setup adds a Start menu shortcut and offers a desktop shortcut. Choose another profile by running Setup again. Each profile uses its own folder. After setup, editing and rendering work offline. Translation is optional

**Verification** — The installer is unsigned. Windows may show an unknown publisher warning. Compare the SHA-256 digest with `SHA256SUMS.txt` on the [release page](https://github.com/mahmoudmejri90-dotcom/CaptionKadr/releases/latest). The installer verifies every component against [setup.lock](setup.lock) before use. Retry reuses verified downloads

**Remove** — Close the editor, remove the shortcuts created by Setup and delete only the installed version folder under `%LOCALAPPDATA%\Programs\CaptionKadr`. Keep `%LOCALAPPDATA%\MOTIONTYPE` for projects and recovery data. For manual installation, see [From source](#start-editing)

| Try this | How |
| --- | --- |
| Fix a word that lands early | Open word timing with **Ctrl+W**, or split at the playhead with **Ctrl+K** and drag the new cue |
| Change one caption or a group | Click one cue, or Ctrl-click several, then choose a preset with **Ctrl+P** |
| Compare different looks | Browse 3,340 preset variations including 1,680 with 3D depth |
| Keep editing in another app | Export SRT for text edits or a transparent ProRes 4444 MOV to place above your footage |

Created by **Mahmoud Mejri** · Filmmaker and video editor

[12-second preset reel](docs/demo.mp4) · [JSON formats](docs/FORMATS.md) · [Editor walkthrough](docs/media.png) · [MIT license for the code](LICENSE)

[Transcription](docs/transcribe.png) · [Clips](docs/clips.png) · [Preset browser](docs/gallery.png) · [Word timing](docs/timing.png) · [Default editor](docs/editor.png)

[French portrait view](docs/portrait.png) · [Arabic preview](docs/arabic.png)

## Choose the interface language

Use the globe menu in the top bar to change the interface immediately and remember the preference on this PC. Arabic, Persian and Urdu mirror the panels. The time ruler still runs left to right. The editor opens in English on a new installation

English · Arabic · French · German · Spanish · Portuguese · Italian · Dutch · Turkish · Russian · Polish · Hindi · Bengali · Urdu · Persian · Indonesian · Vietnamese · Chinese · Japanese · Korean

**Project → Examples** loads three editable captions in a chosen language and replaces the track. Use Ctrl+Z to undo. The examples folder includes matching SRT and word JSON for English, Arabic and French. Changing the interface language leaves the captions untouched. A few technical messages and native dialogs may use English or the Windows locale

For unspaced Chinese and Japanese, estimated highlights follow grapheme clusters with attached closing punctuation. For other languages they follow whitespace. These are visual units, without dictionary-based segmentation. Install the relevant Windows language fonts for full coverage. Local Windows testing covers the samples, with no guarantee of every font or character combination

## Choose a project

[Project library](docs/projects-en.png) opens on launch. Double-click a saved project, select one and press Enter or use **Continue editing** to return to the last project. The preview shows a caption from the project, its format, duration and counts. Use the search box for a name, folder or date

**New project** creates an empty timeline in [a new folder](docs/new-en.png). Enter a name, choose the parent folder, aspect ratio and frame rate, then click **Create project**. CaptionKadr creates a project file with the same name. If the folder exists, choose a different name

**Ctrl+Shift+O** reopens the full library while editing. It includes local drafts and projects saved or opened on this PC. Use **Add folder** to include older external projects and their subfolders, or drag in a folder or a single project file. External projects predating the saved list need to be added once. Direct file launches still open the supplied file

## Start editing

**From source** — Install 64-bit [Python](https://www.python.org/downloads/windows/) 3.11–3.14 with pip and the launcher. Run **Setup.cmd** once with internet access, then **Launch.cmd**. The setup script creates a local virtual environment. For media, install [FFmpeg](https://ffmpeg.org/download.html) with ffprobe, prores_ks and libx264, add its bin folder to PATH and restart the app. A Windows terminal option is `winget install --id Gyan.FFmpeg -e`

Qt Multimedia handles playback. Text editing, SRT, WebVTT, ASS and PNG work without the external FFmpeg command. No account, AI service, subscription, GPU or network connection is required to edit or export after setup

1. Use **Project → Examples** to try sample captions and play them with **Ctrl+Enter**. Use **Ctrl+N** for a new project or **Title +** for a composition. Drop an SRT, WebVTT or [timed word file](examples/words.json) to replace the current track. **Ctrl+I** also imports
2. Select a cue to edit its text or adjust start and duration. Drag either edge on the timeline to trim. Hold **Alt** and drag a shared boundary to change both captions together. Use Alt+wheel to zoom at the pointer, Ctrl+wheel or middle drag to pan and Shift+Z to fit or restore the previous view
3. Click a caption and hover over any of the 3,340 presets to preview it. Click a preset to style **This cue**. Pick another caption to see its own settings. The link button returns a caption to the track style. Use **Ctrl+Alt+C** and **Ctrl+Alt+V** to copy and paste a look. Save and reload custom presets as JSON
4. In **Type**, set word and character limits. **Segment** turns long text into consecutive cues of up to two logical lines. Click a word under the monitor to seek or right-click to emphasize. Drag the text on the preview to reposition it. Check **Loop** to replay a cue
5. The mountain, photo and grid icons preview a built-in landscape, your own JPG or PNG and transparency. Click an active background again to disable it. With all three off, the monitor shows the MP4 matte. Reels and TikTok masks are approximate. The scene, reference image and guides stay out of exports. **F11** enlarges the preview and **Esc** returns
6. Use **F8** to flag empty captions, high reading speeds, line length and sub-frame durations. Choose a size, frame rate and format. **Ctrl+E** exports the timeline from zero through the last cue, or through the media sequence for Media + CC or Media only. Progress includes an estimated time remaining. Cancel discards the temporary render. **Ctrl+Shift+E** saves just the current title frame as transparent PNG

## Work on the timeline

Click a block to select it. The playhead, zoom and scroll position stay put. Drag on the time ruler to scrub. Double-click a caption to jump to it and edit the text. Double-click a gap in CC to insert a caption there

[![Selecting captions and shots with a marquee](docs/marquee.png)](docs/marquee.png)

Use **A** to select. Ctrl+click toggles individual captions, shots or voice clips, even across lanes. Shift+click selects a range within a lane. Drag from empty space or the thin gap between lanes to draw a rectangle. Shift adds to the selection and Ctrl toggles the enclosed items. Drag any selected center to move the group. Stops at the first obstruction keep unrelated items in place. Press Esc during a drag to cancel

| With timeline focus | Action |
| --- | --- |
| A / T / B | Selection, trim or blade |
| Ctrl+B | Cut the selected lanes at the playhead. Clear the selection to cut across lanes |
| N | Toggle snapping. Hold Ctrl during a drag to bypass it |
| J / K / L | Reverse, stop or play forward. Repeat J or L for 2× and 4×. Reverse is silent |
| Space / Home / End | Toggle playback, go to the start or go to the last frame |
| Left / Right | Step the playhead one frame |
| Up / Down | Previous or next edit point |
| Comma / period | Move selection one frame, or five with Shift |
| Alt+wheel / Ctrl+wheel / middle drag | Zoom under the pointer or pan the timeline |
| Shift+Z | Fit the sequence, then restore the prior zoom and position |
| Ctrl+C / Ctrl+X / Ctrl+V | Copy, cut or paste selected blocks within the app |
| Alt+drag / Ctrl+D | Copy to the drop point or duplicate after the selection |
| Backspace / Delete | Lift and leave space, or ripple the affected lanes. Shift+Backspace also ripples |
| Ctrl+Z / Ctrl+Y | Undo or redo the entire gesture |

In **T** on V1 or A1, drag the upper half of a trimmed source to slip its contents. Drag the lower half of a clip between two adjacent clips to slide it. Drag directly on a shared boundary to roll both sides, or just inside an edge to ripple that trim. The label over the shot shows which operation will run. The available source footage limits the movement. On CC, T targets the nearest edge and rolls contiguous captions

In **B**, click a shot to cut on a frame or a caption to cut at the nearest word boundary. A caption needs two words. Press **A** to switch back. Paste keeps the source material intact. If a target is occupied it advances to a legal boundary and moves later items to make space. Word blocks are edited individually with **Words**. Ctrl+A remains dedicated to captions

These gestures follow the [DaVinci Resolve Edit workflow](https://www.blackmagicdesign.com/products/davinciresolve/edit/). CaptionKadr uses its own CC, V1, W and A1 lanes. It does not reproduce Resolve’s full track routing, keyboard customization or multi-track mixing

## Style a selection

A single click targets [one caption](docs/independent.png) by default. Its row shows the preset name. When the playhead is elsewhere, the preview label identifies the caption you are styling. Play or scrub to see the timeline again. Preview labels stay out of the export

Try two presets on two captions and return to the first. Each keeps its own settings, even after you reopen the project. A group edit gives each selected caption its own copy, so you can still change any one later. Only choose **Track** to edit the shared default or **All captions** to restyle the whole project

Choose a caption in the list or on CC. Ctrl+click toggles individual captions. Shift+click selects a range, Ctrl+Shift+click adds a range and dragging through the list extends a selection. Ctrl+A selects the entire caption list when it or the timeline has focus. In a text box Ctrl+A selects text. Ctrl+Shift+A always selects the captions. In the list Esc returns to one caption. On the timeline Esc cancels a drag, leaves a tool or clears the selection

[Selected captions](docs/selection.png) light up in both views. A small color mark identifies local looks. Ctrl+Alt+A selects captions with exactly the same style settings as the current one. Click a preset, drop one onto any selected CC block, load a saved JSON style, or paste with Ctrl+Alt+V. An individual setting such as Depth or font size changes just that property across mixed styles. Track updates inherited styling, This cue acts on one caption, Selection affects only the highlighted captions and All captions also replaces earlier local overrides when applying a full preset

Use **Edit → Apply this style to all** to copy the current appearance across the entire track. To [alternate several styles](docs/cycle.png), press Ctrl+P and enable **Cycle styles**. Click tiles in order and choose Apply. A second click removes a numbered tile. The sequence repeats in timeline order, skipping empty drafts. Choose Selection or All captions and check Keep position to preserve each caption’s placement

Drag the middle of a selected block or use comma and period to move the group through available gaps. Backspace leaves a gap. Delete closes the removed duration on each affected timeline lane. The text box edits just the focused caption. Use Ctrl+Z or Ctrl+Y to reverse or repeat an edit in one step. The project stores the style of each caption. The selection is temporary

Hold and drag numeric fields left or right for live adjustment. Shift slows the change for fine tuning and Ctrl accelerates it. Press Esc during a drag to cancel. Click or double-click, type a value and press Enter for precise input

## Transcribe local speech

1. Start a new project or save a copy. Add a video with speech or a voice track
2. Choose **Auto sync** with **Ctrl+Shift+W**. Choose a multilingual Whisper model and a language. Picking the spoken language directly can help on short recordings. Use **Transcribe** to create captions or **Sync existing text** to fit the current script to the audio and retain its wording, punctuation and styles
3. Choose **Analyze**. After analysis, double-click a time to listen or a word to edit it. **Review** jumps to uncertain words. Use the search field, copy the text, or save UTF-8 TXT or word JSON. **Words** changes the maximum words per cue when transcribing. Automatic text omits sentence-ending dots and keeps question and exclamation marks
4. **Apply** replaces the caption track. **Ctrl+Z** undoes the change. The editor marks these timings **Auto**. Try a Karaoke or Pulse look and refine the word boundaries with **Ctrl+W**

This is offline file transcription. It uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with local CTranslate2 weights and CPU inference. No microphone recording or API key is needed. Balanced and Lightweight already include a local model. **For source installs only**, run **Setup.cmd** and **Setup Speech.cmd** from the source directory on a supported Python installation with compatible wheels. Use **…** in Auto sync to choose a trusted local CTranslate2 Whisper folder containing `model.bin`, `tokenizer.json` and `config.json`. The app also looks in the user’s Hugging Face cache, `~/.cache/motiontype/<model>` directory. In a source installation the editor only reads local weights. For non-English speech avoid models ending in `.en`

The language percentage estimates which language was detected. It does not score transcription accuracy. An alert appears on clips shorter than ten seconds or with low language confidence. For a known language select it directly and run again. On unchanged media, the dialog remembers the last successful settings during the session. For script sync, similar words provide timing anchors. The editor estimates gaps and flags them for review. It declines scripts with too few matches. Review names, dialects, overlapping speech, music and pauses before rendering. Long recordings need additional processing time, working memory and temporary storage

## Build a sequence

Open the [Media pool](docs/pool.png) with **Ctrl+Shift+I** and drop in files from Explorer. Select multiple items to append them together or drag from the pool to a precise point on the timeline. Double-click an asset to append it. The down arrow inserts at the playhead. A direct drop over a shot can split it and insert the new clip between its two halves. Removing an item from the pool leaves existing cuts and the disk file intact

Drag the center of a CC block to move it. Adjacent captions make room until a gap absorbs the shift. Crossing another caption's center can change their order. Shift-drag carries all later captions on CC. A normal edge drag trims and Alt rolls a shared cut. Use Ctrl while dragging to bypass snapping to nearby cuts, the playhead or audio onsets. **Ctrl+2** zooms to the selected cue and **Ctrl+0** fits the track

Use **Words** for the individual timing lane. Drag a word or its edges to adjust timing. Right-click to edit, add or delete. Left and Right step the playhead by one frame. Shift with either arrow nudges a selection 10 ms and Ctrl nudges 1 ms. Double-click an empty CC gap to add a cue. On V1 or A1, select a clip and use Ctrl+K, Ctrl+D or Delete to split, duplicate or remove. Double-click a clip to set precise trims, gap or gain. Move captions separately after a recut

Add several videos and photos at once. Photos start at three seconds each. Drag a shot on V1 to move it or double-click it to open [Clips](docs/clips.png) with **Ctrl+Shift+M**. Change the order, trim the source in milliseconds, adjust photo duration, duplicate, replace or remove shots and apply. **Ctrl+Z** reverses an edit. Adding separate narration on A1 replaces all source audio during playback, transcription and Media + CC export. With no A1, videos use their own sound and photos are silent. The last frame holds if narration runs longer. Multi-shot preview creates a temporary scaled copy. The final composite uses the original media. Review captions after changing shots as their times stay in place

Try adding two photos to a new project. Set the first photo to 1600 ms, then drag the second onto the timeline and check where the caption changes

## Work against a reference

Drop media with a subtitle file or project in a single gesture. **Ctrl+M** adds local clips. Try MP4, MOV, MKV, WebM, WAV, MP3, FLAC or M4A. Codec support depends on Qt and your system. Use **Ctrl+Enter** to play, **Alt+Left** and **Alt+Right** to step and **Mute** to silence monitoring. Audio peaks appear under the captions as FFmpeg reads the clip. Use **Ctrl+H** for a new cue at the playhead. Inside an existing cue this trims it and inserts a new one. **Alt+I** and **Alt+O** set the selected cue’s start and end, rolling a shared boundary

Open [the sample word timings](examples/words.json) in a new project. Press **Ctrl+Enter** to play and **Ctrl+W** to adjust the word boundaries

**Ctrl+W** or the **Estimated / Auto / Exact** button opens [Word timing](docs/timing.png). Drag onset markers against the waveform, click a word and nudge with the arrow keys in 10 ms steps, or start playback with **Ctrl+Enter** and tap **Space** at each word. A late tap beyond an unmarked word can redistribute the remaining words. The markers follow speech order from left to right in every language. Apply commits the cue in one step. Undo and redo work both in the timing window and after applying. Exact here means an explicit set of timestamps, supplied or confirmed manually

## Explore looks and depth

**Ctrl+P** opens the [animated gallery](docs/gallery.png). Search by name, font, effect or material. Try `3D, Chrome`, `documentaire` or `موجة`. Search accepts Arabic and French terms with or without diacritics. Filter by collection, save favorites with the star and compare the current and proposed motion against the same paused frame. **Keep position** preserves placement, margins and alignment. Track settings affect cues that have no individual style. The 3,340 presets use 16 motion modes across Original, 3D, Cinema, Kinetic, Social, Karaoke and Editorial

Try **Titanium**, **Amber Alloy** or **Mint Sweep**. In the **3D** tab, positive Z moves the letters toward the viewer. Tilt them around X and Y to reveal the sides. Set depth, bevel, side color and one of ten materials including Prism, Velvet, Ice, Opal, Enamel and Foil. Explore Orbit and Shine with Chroma Flow or First Place. The lower Motion controls add Z travel and angular movement. Reset in this tab clears the 3D settings only. Rendering uses perspective projection of stacked glyph outlines and stylized lighting. The app exports pixels and alpha. There is no mesh or scene interchange. Playback uses a reduced resolution and fewer side samples. Pause for the full render

## Saving and recovery

Use **Ctrl+Shift+S** to name a `.motiontype` project with embedded captions and styles. The editor writes changes every 30 seconds and saves on normal close or switching projects. A separate local recovery snapshot is scheduled about one second after the first pending edit, including during continuous typing. After an interruption, choose the recovered session in the library. If you choose a different project, the app preserves any unsaved recovery state in a separate local draft. Unsaved changes made immediately before a crash can still be lost

**Project → Recent projects** keeps 12 shortcuts. Open **Project library** for the full list. **Project → Open folder** opens the automatic drafts directory under `%LOCALAPPDATA%\MOTIONTYPE\Projects`. Use **Save as** to work on a copy before importing another track. Projects opened by name are autosaved in place. If a file changes on disk, save a new copy. Undo history and backgrounds selected with the photo icon last for the session. Clip order and trims travel in the project. Paths stay in local preferences. Open Clips and choose Replace for each missing file on a new PC. Use × to detach the sequence

| Action | Shortcut |
| --- | --- |
| Search the shortcut list | F1 |
| Undo / redo | Ctrl+Z / Ctrl+Y or Ctrl+Shift+Z |
| Open / save project | Ctrl+O / Ctrl+S |
| Split at nearest word / merge with next | Ctrl+K / Ctrl+J |
| Duplicate / remove cue | Ctrl+D / Ctrl+Delete |
| Find and replace / shift timing | Ctrl+F / Ctrl+T |
| Add media / edit clips | Ctrl+M / Ctrl+Shift+M |
| Auto sync / word timing | Ctrl+Shift+W / Ctrl+W |
| Browse presets | Ctrl+P |
| Media pool / words lane | Ctrl+Shift+I / Ctrl+Shift+T |
| Captions only / selected export | Ctrl+Alt+E / Ctrl+E |
| Step one frame | Alt+Left / Alt+Right |

## Optional translation

Open **Tools → Translate** with **Ctrl+L**. Select the current cue or all cues and choose the language pair. The [translation window](docs/translation.png) offers a locally installed [LibreTranslate](https://docs.libretranslate.com/api/operations/translate/) at `127.0.0.1:5000` or [DeepL API Free](https://developers.deepl.com/api-reference/translate) with your own key. The local service and its language models require separate setup. DeepL sends the selected text to the provider when you click **Translate**. Check provider quotas and supported pairs before use

Review and edit the proposed lines before clicking **Apply**. The change is undoable in one step. Cue times remain intact and changed words get estimated timing. The password field clears when you switch services or leave the dialog. API keys are excluded from project and session files. See [Security](SECURITY.md)

The [Presets panel](docs/looks.png) has 3,000 additional designs. Choose **New** for the full set or pick one of 30 series with 100 designs each. Fifteen series feature 3D type. The rest cover Cinema, Editorial, Karaoke, Kinetic and Social styles. Try **3D · Liquid metal**, **Lyric stage**, **Lower thirds** or **Podcast**. Each series combines ten motion treatments and ten palette variants, with changes in font, size, timing, alignment or depth. All resolved settings travel in the project. Drop a tile on one CC block or on a selected group to apply a local style

## Export captions to another editor

**Captions only** in the top bar or **Ctrl+Alt+E** opens the [dedicated menu](docs/captions-only.png). The eight options here always exclude the source picture and sound, even if a clip is playing or Media + CC was previously selected. Use SRT for editable subtitle text and times. Select MOV for rendered animation, including 3D and per-word effects. Keep the project to edit the animation later

Blank drafts stay in the project. The orange warning jumps to the empty cue. Fill it or choose **Edit → Remove empty** and undo with Ctrl+Z if needed. Export skips blank rows without closing gaps. A fully blank track needs text for a captions-only export. An overlay starts at timeline zero, including initial transparency, and ends at the final cue boundary. Placing it on V2 leaves the original clip available for editing

### Resolve handoff

Match the timeline resolution and frame rate, import the MOV into the Media Pool and place it on V2 above the footage. Align the file's first frame with the source time origin. Check Clip Attributes → Alpha Mode → Straight and view the result on light and dark footage. Try the PNG sequence if the host cannot decode ProRes

| Output | What survives |
| --- | --- |
| MOV | Animated ProRes 4444, straight alpha, BT.709, no sound |
| PNG | Transparent lossless RGBA frames starting at 000000 in a new subfolder. Set the sequence fps in your editor |
| MP4 · H.264 | Solid color matte without alpha or sound |
| MP4 · Media + CC | H.264 with captions baked into the picture and AAC audio when present. The longer of V1 and A1 sets the duration. Video fits the canvas with bars where needed. Audio-only files use the matte. Mute affects monitoring only |
| MP4 · Media only | Cuts, gaps and audio without the caption layer |
| TXT | The current caption text with user punctuation, without timecodes |
| JSON | Word array with start and end in milliseconds, suitable for another timing tool or reimport |
| SRT · One word per cue | A separate entry for every word, including manually adjusted start and end times. Check estimated times against the recording |
| SRT | Cue text, logical wraps and millisecond times only. No motion, styling or individual word timing |
| WebVTT | Plain timed Unicode text for the web. One non-overlapping track, without regions, inline timestamps or styling |
| ASS | Basic font, colors, position, outline and shadow. Centisecond precision. Braces and backslashes use full-width equivalents to avoid control tags. No animated effects or exact visual match |

## Scope and limits

- One track with shared and per-cue styles. Titles, names and role lines reuse the same renderer. V1 and A1 each support multiple sequential items and gaps. A1 replaces embedded audio, including during gaps. Overlapping video layers, transitions and source audio mixing are outside this editor. Variable frame rates and long-GOP codecs may seek imprecisely. Use constant frame rate material and verify the result in your editor
- SRT and typed text use estimated word durations. Exact means imported or manually set word times. Auto indicates machine-generated timing. Retyping words or manually editing time fields resets the affected word timing. Shifts preserve word timing. Edge trims retain it while all supplied words still fit. Spacing is normalized, simple SRT emphasis tags are stripped and explicit newlines are honored
- Unicode layout depends on installed outline fonts. Try Segoe UI for Arabic on Windows. Missing fonts can fall back. Color emoji and bitmap glyphs are unreliable. Each wrapped line resolves direction separately. Use the direction control for ambiguous punctuation
- Pixel-based fit may shrink very long captions. Extreme offsets, rotation, scale or spacing can exceed safe margins. Check the monitor before rendering. Very short cues can fall between frames. Video duration rounds up to the next frame. Playback may skip frames under CPU load
- Targeted at Windows 10/11 x64. Tested locally on Windows 11 with Python 3.14.6, Qt 6.10.2 and FFmpeg 9.0.1. Resolve Studio 21 recognized a 1080p30 sample from v0.1.0 as ProRes 4444 with Straight alpha. Check your own timeline and delivery settings

## Development

```powershell
py -3 -m venv .venv
.venv\Scripts\python -m pip install --only-binary=:all: -r requirements.txt
.venv\Scripts\python main.py
.venv\Scripts\python -m unittest discover -s tests -v
```

Build the online installer with `py -3 build_setup.py` on x64 Windows using the .NET Framework compiler. Start from a clean source tree. It embeds this editor's source, examples, icon, dependency lock and notices. The installer fetches external components during setup. Tests require FFmpeg and ffprobe. Build.cmd makes a local one-folder PyInstaller build after setup. Review [third-party obligations](THIRD_PARTY.md) before redistribution

[Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
