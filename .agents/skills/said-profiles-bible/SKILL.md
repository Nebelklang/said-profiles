---
name: said-profiles-bible
description: Add or correct shared franchise Bible entries including localization_decision fields and evidence.
---

For an individual project preference use the local project Bible instead. For a shared decision first confirm the exact edition, target locale and source evidence.

Before editing, inspect git status --short and run the clean baseline once from the repository root. Stop on failure or conflicting edits.

```sh
python -I -B tools/validate.py --structural-only
```

Use the lookup route first. Keep personal notes and project overrides out of the shared catalogue. Follow CONTRIBUTING.md example 2 for the record shape.

1. Read the applicable parents and a sibling under bibles/. Choose the narrowest layer the evidence supports. A formal greeting in one scene does not establish a permanent relationship. Check who is speaking, to whom, at what point, and under what pressure.
2. Preserve an existing ID for a correction of the same claim. Search the entire franchise before adding an ID. Update the changed layer revision.
3. Include id, kind, status, evidence and a source with url or ref. For localization_decision also include locale, localization_line and target. Reserve confirmed with source_backed for direct evidence. Leave uncertain readings as candidates. If a citation is missing, report the gap instead of inventing one.
4. Re-read the parent and child together. Confirm the change does not affect a different edition or language.

After editing, run these checks and inspect new files separately.

```sh
python -I -B tools/validate.py --structural-only --draft
git diff --check
git status --short
git diff
```

On failure, report the first error and stop. On success, report draft-checked, changed IDs, sources and open questions. Leave index.json and SHA256SUMS to the maintainer. A draft pass covers structure only.
