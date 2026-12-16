# Grand Theft Auto VI

[Profile](profile.json) · [Evidence](evidence-index.json) · [Model card](../../../models/grand-theft-auto-vi/MODEL-CARD.md) · [Game Bible](../../../bibles/grand-theft-auto/works/grand-theft-auto-6.json)

## Scope and language

The franchise layer groups works. HD continuity and mainline membership are editorial scope choices.
Use game work `grand-theft-auto-6` only. Short films, trailers, nonfiction, Online and earlier games
do not establish VI dialogue or terminology. A video inside the game remains a game asset.

The [UK](https://store.playstation.com/en-gb/product/EP1004-PPSA01547_00-GTAVISTANDARD001)
and [German](https://store.playstation.com/de-de/product/EP1004-PPSA01547_00-GTAVISTANDARD001)
PS5 Standard listings inspected 2026-12-12 identify English voice and German screen text.
For this product the German voice row means absent from the listing. It makes no claim about
Ultimate, Xbox or a particular patch. The paired synopses attest Jason → Jason, Lucia → Lucia
and Leonida → Leonida. These spellings do not establish surname handling, speech or subtitles.
The existing work credit rows assign en to Jason Duval and en to Lucia Caminos at credit level.
They are inherited credits, not new voice identifications. Other roles, language switches,
individual spans and pronunciation require independent evidence. Never infer a speaker from
the language table, channel position, name in a subtitle or the person being addressed.

Export into a new private file in the allocated output directory (PowerShell, repository root).

```powershell
python -B tools/export_bible_context.py --franchise grand-theft-auto --work grand-theft-auto-6 --edition edition-grand-theft-auto-6-ps5-standard --playstation-product EP1004-PPSA01547_00-GTAVISTANDARD001 --voice voice-de-grand-theft-auto-6-ps5-standard --term loc-de-game-jason-duval-ps5-standard --term loc-de-game-lucia-caminos-ps5-standard --term loc-de-game-hd-universe-leonida-ps5-standard --out "$out/context.json"
```

## Historical inventory only

Use the profile's required relative paths, both manifest versions, Scarlett device family and
complete structure hash together. A directory name or an RPF header alone cannot identify
`scarlett-1-0-2-1`. No retail mapping or PS5 installation path is established.
Read an authorized immutable inventory only. See the evidence index by claim ID.

* `awc-inventory` records audio.rpf and three exact pack paths. Keep build, relative archive,
  bank offset, stream and descriptor ordinal together. Validate bank, payload and decoded
  rate/channel/PCM hashes. A repeated stream ID can resolve to different audio.
* `caption-inventory` describes text tables. Table links and timing tags are candidates.
  The historical 2026-11-26 worker audit counted 122007 normal cues, 118747 normal subtitles
  and 779 fixed videos. Of 250 draft cues, 249 spoken drafts were held and zero spoken SRT
  cues had verified source language. These are batch counts only.
* `bink-inventory` separates movies.rpf and pack/story000/story000.rpf. The historical
  coverage report lists 394 audio addresses and 374 distinct PCM signals. MP4 previews
  are viewing aids. Require direct source PCM or a lossless equivalent with a matching hash.

Local report pins (SHA-256, aggregate evidence only)

| Report | Digest |
| --- | --- |
| Source coverage audit, QUELLABDECKUNG.md | 346c5daed77e6d20fb51a1006ed89dbe9249d2b68a043578e94c4ee9b61c987a |
| Worker language audit, PAKETPRUEFUNG.json | 60e6b87112d8861dd39d7cfb30b781c50a1349a057b636a16f2d8c218ac93794 |

### Query the historical catalogues

The historical inventories use different units. Keep the table name and its snapshot pin
with each count. Open the two local databases in SQLite read-only mode.

| Local catalogue | SHA-256 | Verified scope |
| --- | --- | --- |
| inventory.sqlite | 7c1f6334e2077bdba3ef61fa370a24a5eabd0c0eb4963eadbd3de2ef9a974cf4 | 641,428 clip locators, 138,104 parallel subtitle rows, 134,552 rows with German text, 779 Bink entries, 394 Bink track rows |
| archive-audio.sqlite | 821d8f6a5473d026aac3b510464a77d2d488d4fbed33d2b2d0f7402e1e8cebad | 71,676 bank rows and 1,845,109 stream rows across archive content classes |

Use `candidate_links` to look up subtitle candidates by archive, bank and stream.
Keep `line_count` and `clip_count` with the result. Check the original PCM and scene
occurrence even if both counts equal one. German `lines.de` is screen text. Use the
private spoken-reference cache for words and source-relative sample positions, and
keep the German dubbing proposal in the private job linked to that recording.

Use `bink_tracks` for source-file hash, track index, track ID, sample rate, channel
count, sample count and PCM hash. Verify the track role against the original mix
before marking a track as isolated speech. The local video source index
`video-originalton-index.jsonl` (SHA-256
`5a7446290338183e9f8ce6c2f7426ec0da9bd818b5c5ae66f584b6fb03851b36`) has 421 assets
with zero indexed audio tracks, 324 with one, 33 with two and one with four.
All 394 indexed tracks are stereo at 48 kHz. Each has the content status
`unverified`. The 34 multitrack assets have equal sample counts within each asset
and distinct PCM hashes per track. Start role verification with these assets.

## Reader and playback limits

| Route | Local input and binding | Remaining check |
| --- | --- | --- |
| Open world | Authorized voice stem, exact AWC locator, event occurrence and build-bound speaker index | Event, variant, overlap and playback in game |
| Real-time cutscene | Separate dialogue, score and SFX aligned to scene time | Event mapping, lip movement and complete take endings |
| Prerender with a separate voice track | Video payload offset, track ID, frame rate as a fraction and native audio offset | Verify actual track role and preserve picture, duration and other tracks |
| Finished mix | Retain unchanged as comparison, flag any derived separation | No guarantee of clean speech or intact effects. Hold replacement |

[RAD's Bink mixer](https://www.radgametools.com/binkhmab.htm) documents adding or replacing
tracks in a supported standalone file. Multiple tracks can be channel groups. This API gives
no evidence of an archive reader or VI loader. The single historical loose BK2 smoke test
(`bink-runtime`) does not establish a general mount path. The recipe IDs describe formats.
In the inspected SAID source, dialogue readers use the `said.dialogue.readers` plugin
group. No registered VI adapter was established here. Keep text dispatch pending.
Use only supplied decoded material or a verified reader for the exact build. Stop on protected
inputs. Automatic discovery and runtime writes remain off. A ZIP, a source format or legacy
GTA support cannot authorize installation. Before any reversible package, require an intended
versioned loader, documented mount and removal, unchanged originals, successful rollback,
and in-game checks of each route. No such installation is enabled here.

This release contains reference metadata only. Local inventory and playback tools are excluded.
