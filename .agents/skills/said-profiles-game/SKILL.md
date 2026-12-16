---
name: said-profiles-game
description: Place build-specific game evidence in the shared catalogue and check edition inheritance.
---

For one build, use games/titles/<profile_id>/profile.json with the exact edition and platform. Keep the claim scoped to that build. Do not promote it to a shared engine rule. A format observation alone cannot establish in-game compatibility.

Before editing, inspect git status --short and run the clean baseline once from the repository root. Stop on failure or conflicting edits.

```sh
python -I -B tools/validate.py --structural-only
```

Identify the exact build, edition, language and platform first. Read CONTRIBUTING.md example 1 and one matching sibling.

1. Check index.json for an existing profile_id. Edit games/titles/<profile_id>/profile.json for a title-specific change. Preserve the ID on corrections. Record version and evidence according to the existing schema.
2. Resolve every parent, including edition parents. Reject cycles. Check other titles independently before proposing a shared rule.
3. Cite a reproducible build ID, offset, digest or public URL. Exclude game files, personal paths and raw logs. Distinguish an archive signature from decoded playback, modified export and in-game acceptance.
4. Check an adjacent edition still resolves to its own evidence. Report unknown formats and tests still needed.

After editing, run these checks and inspect new files separately.

```sh
python -I -B tools/validate.py --structural-only --draft
git diff --check
git status --short
git diff
```

On failure, report the first error and stop. On success, report draft-checked, changed IDs, sources and open questions. Leave index.json and SHA256SUMS to the maintainer. A draft pass covers structure only.
