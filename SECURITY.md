# Security

Report vulnerabilities privately through GitHub Security Advisories when enabled. If unavailable, request a private contact from the maintainer without disclosing exploitation details

Include the app version, operating system, minimal sanitized input, impact and reproduction steps. Do not send credentials or private media

Use trusted Python, FFmpeg and font installations. Treat untrusted or very large subtitles as potentially resource intensive. Presets are JSON data. The editor never executes scripts from a preset or project

Editing and rendering work offline after setup. The optional Translate dialog contacts a provider when you press Translate. LibreTranslate uses HTTP on 127.0.0.1 port 5000. Only use that endpoint with a trusted local installation. DeepL API Free uses HTTPS to api-free.deepl.com and receives caption text and the language selections. Check the provider’s privacy terms before sending confidential text. Cancelling stops future batches. A request in flight may complete

The editor keeps a translation key in memory during the dialog and excludes it from saved data. Do not paste keys into captions or presets. Media links and favorites stay in local preferences. A shared project does not cause a media path from another computer to load automatically. Open only media you trust and use an up-to-date decoder. Projects, drafts, recent paths, session snapshots and backups are ordinary local files containing readable text. Protect your Windows account and review %LOCALAPPDATA%\MOTIONTYPE before sharing data

## Local speech and media

Auto sync uses an external local Python worker, a trusted model on disk and a temporary 16 kHz mono recording. The speech worker disables online model access. The editor may create a temporary video with audio for a multi-shot sequence. The app attempts to remove these files on normal completion or close. A crash or locked file can leave temporary data behind. Review sensitive media before sharing machine access. User-saved transcripts, caption projects and word timing files are readable text. Only load trusted models and dependencies
