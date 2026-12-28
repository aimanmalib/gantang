# The demo film

One film for the whole entry, 1920 × 1080, with captions. The page in it is the live site, the replies are live replies, and the terminal lines are output of the commands they show.

| File | What it holds |
|---|---|
| `skrip.json` | The words, as shown and as read aloud |
| `fakta.json` | Every figure in the film, with the time it was read from the node, the services and the records of the entry |
| `hakim.json` | The pair of answers in the part about judges |
| `rakaman.json` | What is filmed and asked |
| `rakam.py` | Films the live page and writes `fakta.json` |
| `susun.py` | Lays pictures and figures along the voice: writes `filem.json` |
| `index.tmpl` | The pictures and their movement |
| `render.sh` | Checks and renders the film on another machine |
| `JANA.json` | What the finished file measured: length, loudness, peak, checksum |
| `demo.vtt` | The captions as a file |
| `youtube.md` | Title and description |

Order: `rakam.py --facts`, `rakam.py`, voice, `susun.py`, `render.sh check`, `render.sh render`, loudness. Beside the takes, `video/assets/` needs the two fonts and
`tanda.svg` of `laman/aset/`, the last picture of each take (`fall-end.jpg`, `ask-end.jpg`), `gsap.min.js` 3.15.0 and `bed.m4a`, the music 18 dB under the voice.
Pictures, sound and the film are not in the repository. `ujian/test_video.py` fails when the words say a figure that `fakta.json` does not hold.

The figures are those of the day of the film, and the film says so. The table in the main README is newer.
