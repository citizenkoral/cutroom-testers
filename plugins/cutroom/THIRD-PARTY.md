# Third-party software

Cutting Room uses the software below. Setup downloads each piece from its own publisher, pinned to one version and one
checksum; two small programs are built from public source when the plugin is packaged and ship inside it.

## Downloaded by setup, from the publisher

| What | Version | From | Licence |
|---|---|---|---|
| Python (python-build-standalone) | 3.12.16 (python-build-standalone 20261211) | github.com/astral-sh/python-build-standalone | PSF-2.0 and others (see the project's licence files, unpacked with it) |
| numpy, Pillow, scipy, opencv-python-headless | numpy 2.0.2, pillow 10.4.0, scipy 1.13.1, opencv-python-headless 4.13.0.92 | pypi.org | BSD-3-Clause, MIT-CMU, BSD-3-Clause, Apache-2.0 |
| Node.js | 24.14.0 | nodejs.org | MIT |
| puppeteer-core and its dependencies | puppeteer-core 23.11.1 + 83 packages | registry.npmjs.org | Apache-2.0 and the licences named in each package |
| ffmpeg and ffprobe (static build) | 9.1 | ffmpeg.martin-riedl.de | GPL-3.0-or-later; source at ffmpeg.org and the builder's site |
| Whisper speech model, small.en | whisper small.en (Hugging Face ggerganov/whisper.cpp @ 5359861c) | huggingface.co/ggerganov/whisper.cpp | MIT (OpenAI Whisper) |
| Silero voice-activity model | silero v5.1.2 (Hugging Face ggml-org/whisper-vad @ 9ffd54a1) | huggingface.co/ggml-org/whisper-vad | MIT |
| Chrome for Testing (only when the Mac has no Google Chrome) | 159.0.8154.59 | Google's chrome-for-testing-public storage | Google Chrome terms; open-source parts under their own licences |

## Shipped inside the plugin

| What | Version | Built from | Licence |
|---|---|---|---|
| whisper-cli | 1.9.6 | github.com/ggml-org/whisper.cpp at that tag, unmodified | MIT (text in payload/vendor/whisper.cpp-LICENSE.txt) |
| person_mask, face_rects, subject_mask | - | the Swift sources in payload/kit/scripts, using Apple's Vision framework | part of Cutting Room |

## Not included

The editor can also use tools the person adds themselves; none of them ship here: yt-dlp, the Higgsfield command-line
tool (paid), Giphy and Pexels keys, earshot, Voicebox.
