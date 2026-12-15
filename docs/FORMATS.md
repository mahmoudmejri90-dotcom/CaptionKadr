# Interchange formats

## Word timing

```json
{"words":[
  {"text":"كيف", "start":0, "end":460},
  {"text":"حالك؟", "start":460, "end":1100}
]}
```

Use UTF-8 in speech order. Each entry is one whitespace-free token. Attach punctuation as desired. Use integer milliseconds from timeline zero, with start inclusive and end exclusive. End must exceed start. Keep entries ordered with no overlap and the timeline shorter than 100 hours. A gap of at least 500 ms starts a cue. Groups also split after 80 words and at the editor's two-line limits. Gaps between supplied words keep their timing. Exact refers to supplied data, without verifying speech

SRT timestamps use HH:MM:SS,mmm. Estimated word durations share the cue in proportion to token length with a minimum weight of two. Estimated unspaced Chinese and Japanese use grapheme boundaries. Exact JSON tokens are joined with spaces, so supply an entire unspaced phrase as one token to preserve continuous text. No automatic final punctuation is inserted

## Preset schema v1

A preset is one UTF-8 JSON object. Only `name` and `effect` are required. Unknown fields fail validation. Load via **Load style** or place additional JSON files next to the 340 file-based presets in `motiontype/presets` before starting the source app. Leave the original filenames in place. The other 3,000 presets come from the deterministic series in collections_pack.py. Saving a preset writes its complete JSON definition

```json
{"name":"Mint slide","effect":"kinetic","ease":"Ease Out","travel_x":-56,"active":"#83edd4","emphasis":"تونس Paris"}
```

| Field group | Values |
| --- | --- |
| effect | cinematic, viral, pop, kinetic, box, karaoke, underline, pulse, reveal, wave, wipe, lift, track, build, trail, flip |
| collection | Gallery group, defaults to Original |
| z, travel_z | Placement −2400 to 1050 px and motion −2500 to 1100 px |
| tilt_x, tilt_y, swing_x, swing_y | Static tilt ±78° and angular animation ±90° |
| orbit, sheen | Angular motion from −35 to 35 and moving highlight strength from 0 to 100 |
| depth, bevel | Extrusion 0–96 px and edge highlight 0–10 px |
| material, side_color | Flat, Satin, Chrome, Glass, Opal, Velvet, Enamel, Prism, Ice or Foil and a #RRGGBB side color |
| ease | Linear, Ease In, Ease Out, Ease In Out, Back Out, Bounce |
| font, weight, size | Installed family, integer 100–900, pixels 12–320 |
| align, direction | Left / Center / Right and Auto / LTR / RTL |
| words, chars | Integer limits 1–40 and 4–140 per line |
| color, active, outline_color, background, canvas | #RRGGBB strings. Canvas controls the MP4 matte |
| opacity, background_opacity, y, margin | Percentages 0–100, margin 0–35. Y is the vertical center |
| spacing, scale, speed, intensity | Percentages 70–200, 20–200, 10–400, 0–200 |
| x, travel_x, travel_y | Pixel offsets ±1000 for placement and ±500 for motion |
| rotation, spin | Degrees ±180 and ±90 |
| outline, shadow, padding, radius, glow, blur | Nonnegative pixels up to 20, 30, 64, 90, 30 and 24 respectively |
| duration, exit, delay, stagger | Milliseconds 1–3000, 0–2000, 0–3000 and 0–500 |
| emphasis | Space-separated tokens, case-insensitive including punctuation |

Defaults and validation live in [styles.py](../motiontype/styles.py). String values are limited to 256 characters. Stagger controls Pop and Kinetic entrances. Duration also sets the moving box transition. Very short cues compress transitions. Emphasis uses the active color, so choose a readable color against both the image and the box

## Text interchange

The Captions only menu exports editable text, individual word times or transparent overlays. TXT retains typed punctuation. JSON uses the words schema above. Exact word timestamps take priority, followed by the current estimated positions. One-word SRT writes these times as separate cues. Grouping, line breaks and styles require the native project for an exact round trip. Blank drafts never receive invented text. In a MOV or PNG sequence their time remains transparent

## Project and WebVTT files

A `.motiontype` file uses UTF-8 JSON with schema `motiontype/1`. Each cue has integer start and end milliseconds and logical Unicode text. Optional words store explicit timings and optional style holds a complete override. A cue with `automatic` set to true has machine-generated word times. The project includes the shared style, output, guide, built-in scene and grid choices, zoom, selected cue and playhead. Fonts must be installed separately. Media paths, preview stills, credentials and the undo stack are excluded. The optional `clips` array records a 32-character hexadecimal uid, kind (video, photo or voice), source duration, trim start, duration and audio availability for each item. Durations and offsets use integer milliseconds. A photo uses the maximum duration as its source span. Pictures and videos run sequentially. A1 voice clips follow V1 in storage and use their own timeline. The optional `gap` is milliseconds of space before an item on its lane. `gain` is a percentage from 0 to 300 and defaults to 100. `assets` stores the independent Media pool using the same path-free records. A missing `assets` list on an older project falls back to its clips. An explicit empty list stays empty. The local media map connects each uid to a file for playback and review. Use Clips → Replace to reconnect it elsewhere. Manually timed continuous CJK cues may use the same grapheme units as the editor. Old styles load with zero depth and motion on the Z axis. Save a copy before upgrading if you still need to open a project in an earlier version

The [WebVTT](https://www.w3.org/TR/webvtt1/) reader supports plain text cues, optional identifiers and dot-separated milliseconds. It flattens inline tags and skips NOTE, STYLE and REGION blocks. Times must be increasing without overlap. Export writes UTF-8 with a WEBVTT header and escapes markup characters
