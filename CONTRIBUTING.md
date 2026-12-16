# Contributing

- Use canonical IDs, unique entries and resolvable inheritance.
- Use URLs, build IDs, hashes and offsets for evidence.
- Submit JSON and Markdown data in the catalog layout. Use safetensors for checkpoints.
- Resolve privacy and boilerplate matches before committing.
- Rebuild and validate the manifests.

```text
python -I -B tools/build_index.py --patterns <private-pattern-file> --allow <allowlist>
python -I -B tools/validate.py --patterns <private-pattern-file> --allow <allowlist> --self-test --scratch <scratch-directory>
```
