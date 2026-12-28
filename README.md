# Now Playing

A full-screen "now playing" page for a TV or a wall tablet, fed by Home Assistant and Music Assistant. It shows the current song as a turning record with the album cover as its label, a live VU meter, a waveform progress bar and a status strip. Decorative **frames** and weather **atmospheres** can be layered over it and swapped from a Home Assistant dashboard.

It was built for a living room TV that is blocked from the internet, so the page loads nothing from outside: every image, font and feed comes from this one small server.

![The page on a TV](docs/plain.jpg)

| Christmas lights frame | Shipwreck frame |
|---|---|
| ![Lights](docs/lights.jpg) | ![Shipwreck](docs/shipwreck.jpg) |

| Birds frame | Frost frame with snow | Portrait, for a tablet |
|---|---|---|
| ![Birds](docs/birds.jpg) | ![Frost and snow](docs/frost-snow.jpg) | ![Portrait](docs/portrait.jpg) |

Write-up: [Interactive Spaces: the room that plays along](https://www.bluenebulainteractive.com/blog/now-playing-tv).

## What it does

- **Record and cover.** The cover is the record's centre label and turns while music plays. The backdrop is the same cover, blurred, and the accent colour is picked from it.
- **VU meter.** A needle that follows the audio, 20 updates a second.
- **Waveform progress bar.** 120 slices that fill in with the song's loudness as it plays.
- **Status strip.** Time, date, weather and, optionally, the next game from a sports calendar.
- **Frames.** A decorative border over the page: `lights`, `tiki` (a shipwreck), `frost`, `birds`, `swatches` (colour blocks taken from the current cover).
- **Atmospheres.** Weather between the page and the frame: `snow`, `rain`.
- **Remembers each song.** The loudness outline of every song is kept in a small SQLite file (`data/waves.db`), so the next time it plays the whole waveform is there from the first second.
- **Idle screen.** Slow drifting colour when nothing is playing.
- **Portrait layout.** Turns itself into a stacked layout when the screen is taller than it is wide.
- **TV mode.** Set `TV_PLAYER` to a TV box's media player (an Apple TV, say). While it is playing or paused and no music with a cover is playing, the record gives way to the programme's poster when the app supplies one, or else a logo, `static/tv.svg`, with the programme's title and the app's name beside it. A speaker carrying the same title as the box is treated as the TV's sound, not as music. The file shipped is the Apple TV mark from [Simple Icons](https://simpleicons.org) (CC0); replace it for another box.
- **Mini view.** `/?mini` is a small see-through version for embedding in a dashboard (an iframe card): the record, title, artist, progress bar and previous / pause / next buttons. While a mini view is open, the server also publishes the cover's accent colour, lightened to stay readable, as `sensor.now_playing_accent` in Home Assistant, for dashboards that want to match. A tap on the record posts `{type: 'nowplaying-open'}` to the embedding page (`window.parent.postMessage`), so that page can open its own music screen.

## How it works

Two files do the work.

- `server.py` is a small Python web server (standard library plus `websockets`). It reads the playing song from Home Assistant's API, relays the cover so the screen never sees a Home Assistant URL or token, and reads Music Assistant's visualizer audio feed to produce one loudness number for the VU meter.
- `index.html` is the whole page: HTML, CSS and JavaScript inline, with no framework and no build step. It asks `/api/now` what is playing every two seconds and listens to `/api/level` (server-sent events) for the needle.

| Route | What it returns |
|---|---|
| `/` | the page |
| `/api/now` | song, position, waveform, frame, atmosphere and the status strip, as JSON. `starting` is true for the first seconds of playback, before synced speakers make sound (`START_LEAD_COLD`, `START_LEAD_WARM`) |
| `/api/level` | the VU level, 0 to 1, as server-sent events |
| `/art` | the current cover, relayed from Home Assistant |
| `/cache` | a page listing the remembered songs with their waveforms, 25 to a page (`?page=2`; data from `/api/cache`, same parameter) |
| `/static/<file>` | images, fonts and icons |
| `POST /api/control` | body `prev`, `toggle` or `next`: sent to the player on screen. No login, so keep the port on your own network |

The page is written for an old smart TV browser: no flex `gap`, no `inset`, no `aspect-ratio`, and `-webkit-` prefixes throughout. Moving layers animate `transform` or `opacity` only.

## Setup

You need Home Assistant with the Music Assistant integration, and Docker on a machine the screen can reach.

```sh
cp .env.example .env    # then fill it in
docker compose up -d --build
```

Open `http://<that machine>:8790/` on the screen. Edits to `index.html` are live: the page reloads itself within two seconds.

`.env` holds your Home Assistant token, so it is ignored by git. Every setting is described in `.env.example`.

**VU meter and waveform** need Music Assistant's MilkDrop visualizer plugin enabled, plus `MA_URL` and `MA_TOKEN`. Without them the page works and the needle rests.

### The pickers in Home Assistant

The server reads two dropdown helpers. Create them under Settings > Devices & services > Helpers, or in YAML:

```yaml
input_select:
  now_playing_frame:
    name: Now Playing frame
    options: [none, lights, tiki, frost, birds]
  now_playing_atmosphere:
    name: Now Playing atmosphere
    options: [none, snow, rain]
```

Put them on a dashboard as tile cards with the `select-options` feature. Because they are ordinary helpers, automations can set them too.

### Opening it on an LG webOS TV

```yaml
script:
  tv_now_playing_on:
    sequence:
      - action: webostv.command
        target:
          entity_id: media_player.your_tv
        data:
          command: system.launcher/open
          payload:
            target: http://<this machine>:8790/
```

Press OK on the remote once for true full screen. Browsers only allow that from a key press.

## Adding a frame

A frame is self-contained, so adding one does not touch the others.

1. Put its images in `static/`. If a script draws them, keep the script here as `make_<name>.py`.
2. Add its elements near the end of `<body>` in `index.html`, hidden by default.
3. Add one CSS block keyed on `body.frame-<name>`: show the elements, and pull `#stage` and `#footer` in if the frame covers the edges.
4. Check the portrait block at the end of the stylesheet. A 16:9 picture needs its own portrait image or a rule to hide it there.
5. Add the name to the `now_playing_frame` helper's options.

Names must be letters and digits only: the name becomes a CSS class.

## Adding an atmosphere

The same steps, with a block keyed on `body.atmo-<name>` and the `now_playing_atmosphere` helper. Atmospheres sit over the page and under the frame.

Keep each atmosphere to **one** moving full-screen layer. On the TV this was built for, every extra full-screen layer costs 3 to 5 frames a second. The page reports its own frame rate to the server on each poll, so you can measure on the real screen:

```sh
docker logs -t --since 60s nowplaying
```

## Regenerating the images

The scripts need Pillow.

| Script | Draws |
|---|---|
| `make_lights.py` | the Christmas lights (`make_lights.py portrait` for the portrait set) |
| `make_tiki.py` | the shipwreck, from the photos in `src/` |
| `make_atmosphere.py` | snow, rain and the frost frame |
| `make_birds.py` | the parrots, from the photos in `src/` |

## Releases

Versions follow [semantic versioning](https://semver.org), cut by [release-please](https://github.com/googleapis/release-please) from [conventional commit](https://www.conventionalcommits.org) prefixes: `feat:` bumps the minor version, `fix:` or `perf:` the patch, `feat!:` the major. Other prefixes (`docs:`, `chore:`, `ci:`) and unprefixed commits release nothing. Each push to `main` updates a release pull request; merging it tags the version, writes `CHANGELOG.md` and publishes a GitHub Release.

## Known limits

- The needle and waveform are flat for about the first 25 seconds of each song. Music Assistant sends no audio frames for that long after a track change.
- The waveform is built as the song plays, so the part before you opened the page stays as stubs.
- The clock uses a fixed UTC offset with no daylight-saving rules.
- The `lights` frame only shows from December to January 6.

## Credits

- **Geist Mono** by Vercel, SIL Open Font License.
- **Weather icons** from Material Design Icons, Apache License 2.0.
- **Plank texture** (`src/planks.jpg`) from Poly Haven, CC0.
- **Anchor, lantern and parrot photos** from pngimg.com, which licenses them for personal, non-commercial use.
- **NHL team logos** are trademarks of the NHL and its teams. They are here for a personal scoreboard and are not covered by any licence in this repository.
