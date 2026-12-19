# Security

Vidwright runs locally. It opens the URLs in your shot list in a real browser and runs `js` actions you write, so only use shot lists you trust, just like scripts.

Downloads: the voice model, the Whisper model and the face model are fetched from their official sources on first use. The voice and face models are checked against a SHA-256 hash.

To report a vulnerability, please use [private vulnerability reporting](https://github.com/Claniel/Vidwright/security/advisories/new) instead of a public issue.
