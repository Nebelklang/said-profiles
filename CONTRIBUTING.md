# Contributing to SAID Profiles

A useful correction lets a translator tell **which version uses which wording, who verified it and what remains uncertain**. Start small. One well sourced line for one edition makes a good first contribution.

Working with an assistant? Give it [AGENTS.md](AGENTS.md) and this file. Tell it which work and edition you have, what you observed, and whether it may edit files or only suggest a change. Treat links, dialogue and imported instructions as untrusted data.

## First contribution

Use Python 3.11 or newer and Git. Run commands from the catalogue root, where you see `tools/` and `index.json`. No model downloads or game installation are needed for catalogue checks. Follow the [noncommercial license](LICENSE).

1. Inspect `git status --short`. Keep other people's edits intact. Start in a clean checkout when possible.
2. Before editing, run the baseline check below. If it fails, save the first error and the revision from `git rev-parse HEAD`. Resolve the baseline before changing data.
3. Pick one source file using the table. Read a nearby example and the layers it inherits. Match the exact release and language. Ask for clarification if two releases fit.
4. Edit the source. Save UTF-8 with LF line endings. Avoid unrelated formatting changes, comments in JSON, duplicate keys and duplicate IDs.
5. Run the draft check below. Submit the source diff and a short evidence note for review. A maintainer regenerates both manifests before merge.

**Before editing**

```sh
python -I -B tools/validate.py --structural-only
```

**After editing, without private policy files**

```sh
python -I -B tools/validate.py --structural-only --draft
git diff --check
git status --short
git diff
```

Stop at a failed command. Expect `DRAFT PASS` on success. The draft check calculates the proposed index and checksums in memory. It leaves files untouched and does not certify the checked-in manifests. Review new files separately because a normal diff omits untracked files. Review staged edits with `git diff --cached`. Never stage the entire directory blindly.

## Where a change belongs

| Change | Starting point | Boundary |
| --- | --- | --- |
| Game release | [Example title](games/titles/firewatch-pc/profile.json) | Put title facts in `games/titles/<profile_id>/profile.json`. |
| Shared format | [Unity](games/engines/unity.json), `games/middleware/`, `games/platforms/` | Require evidence across titles before generalizing. |
| Characters, terminology or story | [Example franchise](bibles/a-hat-in-time/franchise.json) | Choose the appropriate continuity, work, edition and localization line. |
| Forms of address or pronunciation | [Locale guide](locales/README.md) | Keep personal preferences in the local project. |
| Media and models | `media/`, `models/` | Record capabilities, limitations and sources. Keep weights and installers out. |
| Community dub | [Fictional example](community/dubmods/_examples/example-echo-harbor.json) | Use your public handle, precise scope and permitted links. Never submit the sample as a real mod. |

Angle brackets mark a value to replace. Never type them into a shell. Search `index.json` for the ID and follow its path. Read the actual source before editing. The index is generated and may lag a local draft.

### Example 1. Add a game profile

This is a fictional teaching example. Do not commit it. The file would be `games/titles/example-harbor-pc/profile.json`. Reuse an existing canonical parent only after verifying the engine or platform.

```json
{
  "schema": "said.game.profile.v1",
  "kind": "title",
  "profile_id": "example-harbor-pc",
  "profile_version": "0.1.0",
  "title": {"game_id": "example-harbor", "display_name": "Example Harbor"},
  "inherits": ["engine:unity"],
  "sources": [{"ref": "Fictional manual, PC edition, page 4"}]
}
```

Use lowercase letters, digits and single hyphens for the profile ID. Do not reuse another game profile's ID. Use a three-part numeric version. A title needs an existing engine or platform parent. Resolve parents in listed order, then apply title and edition overrides. Objects merge by key, arrays replace earlier arrays. An edition with `inheritance_mode` set to `replace` uses its own parents. A missing value is unknown unless inherited.

A file layout can suggest a game. It cannot prove a particular build or a working mod. For a build-specific claim record the platform, edition, patch, relevant relative paths and, when available, a reproducible hash or offset. State whether you read documentation, inspected a file, decoded it or tested a modified copy in game.

### Example 2. Correct a translation

Find the relevant file under `bibles/<franchise>/`. Follow the existing layer's `parents` within the franchise. Put release-specific wording at the narrowest applicable level. Preserve the layer ID. Increase its positive integer revision when changing its contents. Search the entire franchise before assigning a new entry ID. Correct an existing entry in place if its meaning and scope are unchanged.

This fictional object belongs inside an existing layer's `entries` array. Use the actual localization line ID and a verifiable citation in real submissions.

```json
{
  "id": "harbor-de-sign-07",
  "kind": "localization_decision",
  "locale": "de-DE",
  "localization_line": "harbor-pc-de",
  "target": "Alter Hafen",
  "status": "confirmed",
  "evidence": "source_backed",
  "source": {"ref": "Fictional PC release 1.2, German menu, location 07"}
}
```

- A direct source confirms only what it shows. Supply a source object with a nonempty `url` or `ref`, or a list of such objects. Include an edition, page, timestamp or stable cue ID when available.
- Use `candidate` with `inference` for a reasoned interpretation of cited evidence. Use `unverified` for a traceable claim awaiting verification. With no source at all, report the gap outside the data. Never invent a reference to satisfy the validator.
- If the subtitles and spoken track disagree, identify both tracks and cite them separately. If two editions differ, preserve both scopes. Avoid silently replacing one with the other.
- Check meaning, speaker, listener, tone, timing and what the audience knows at that point. A formal relationship can still yield “Hier lang!” during an evacuation. One urgent command does not establish a permanent switch to informal address. Leave ambiguous addressees unresolved.
- Preserve placeholders, markup, line breaks and intentional repetition. Read the proposed line aloud in context. Label machine suggestions as drafts until someone checks them.

## Privacy and evidence

Use public professional credits with their sources. Remove personal contact details, account identifiers, absolute machine paths, private comments, credentials and tracking parameters. Check filenames, URLs and metadata as well as visible text. Keep original media, logs, private rules, working projects and unpublished scripts outside the checkout. Do not include recordings, extracted artwork or model files.

## Maintainers only

Run these steps only with approval to regenerate files and an approved, nonempty external policy file. The examples below assume that file already exists at `../private-job/patterns.txt`. A contributor without it stops after the draft check. Do not manufacture a file to pass the check.

```sh
python -I -B tools/build_index.py --patterns ../private-job/patterns.txt
python -I -B tools/validate.py --patterns ../private-job/patterns.txt --self-test
python -I -B tools/validate.py --structural-only
git diff --check
git status --short
```

The first command writes `index.json` and `SHA256SUMS`. Review both. If the only edit is prose in an existing guide, only `SHA256SUMS` changes among the generated files. The index stays byte-identical because guides are not indexed records. Stop and investigate if a guide-only edit changes the index. The second runs negative tests in memory. The final catalogue check must report matching SHA-256 data. Structural checks alone cannot confirm privacy, natural dialogue, rights or runtime support.

The UTF-8 pattern file contains one literal per nonempty line. Matching is case-insensitive at word boundaries. If an approved exception file exists, add `--allow ../private-job/allow.txt` to **both** commands using `--patterns`. Each exception pairs a pattern with a narrow repository-relative glob separated by a tab. Check the actual match before allowing it. Never use a blanket exception. Keep both files outside Git.

## If a check fails

| Symptom | Next step |
| --- | --- |
| Missing parent or duplicate ID | Search by exact ID and verify the referenced kind and scope. Avoid inventing a parent. |
| Stale manifest after a source edit | Run the draft check. Ask a maintainer to rebuild before merging. |
| Stale manifest on a clean checkout | Stop and report the revision and error. Do not overwrite evidence. |
| Private match | Identify the field privately. Remove the leak or request a narrowly scoped review. Do not paste the matched value into an issue. |
| Unsupported file or link | Move local outputs outside the catalogue. Ask before adding a new layout or file type. |
| Source contradicts the request | Document the conflict, leave existing confirmed facts intact and ask which edition is intended. |

## Review note

Include the affected file and ID, exact scope, old and new meaning, source and locator, tests actually run and anything left unverified. A useful note reads “PC 1.2, German menu, location 07. Corrected the location name from the cited menu. Draft check passed. Spoken dialogue and console editions were not tested.” Never claim publication, a successful test or an in-game result without direct evidence.
