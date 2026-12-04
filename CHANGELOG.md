# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - 2026-12-04

### Added

- `engineering-method` skill: planning, debugging, refactoring, verification, Git discipline, reporting, task-book template.
- `code-review` skill: review checklist, severity levels, evidence format, conclusion and task-book templates.
- `skills/` as the single skill tree (17 skills: 1 injector, 4 behavior skills, 12 third-party), consumed directly by Marvis.
- `scripts/build.py check` / `manifest` for structure, frontmatter, budget and binary integrity.
- `tests/` with 28 unittest cases for injection and repository consistency.
- CI workflow (`.github/workflows/ci.yml`).
- `skills/marvis-persona-inject/bin/SHA256SUMS` and `build.py manifest` for binary integrity.
- Version marker `<!-- rules:vX.Y.Z -->` in the injected persona block.
- README, LICENSE, NOTICE, CHANGELOG.

### Changed

- `skills/<name>/SKILL.md` is now the only source for each skill; there is no source-to-generated copy.
- The injector moved to `skills/marvis-persona-inject/` (`SKILL.md`, `assets/`, `scripts/`, `bin/`, `source/`), so syncing `skills/` carries every skill.
- `assets/` now holds only `persona-rules-compact.md`, which is not a skill.
- Persona gate ④ points to `shell-execution` instead of duplicating syntax bans.
- Persona gate ⑤ clarifies that coding-task processes, ports and builds stay in `shell-execution`.
- `opencode-mind` no longer duplicates shell syntax rules; it points to `shell-execution`.
- `pwsh` installation now requires explicit consent, official GitHub Releases, hash + Authenticode verification, and falls back to route B on any failure.
- `verify --skills-root` checks that each skill exists and has a valid `name` / `description`, instead of byte-comparing against `assets/`.

### Removed

- `custom/` generated tree and the duplicated `custom/marvis-persona-inject/` snapshot.
- `vendor/skills/`; third-party skills now live directly under `skills/`.
- `assets/` copies of the four skill bodies.
- `build.py build` and `build.py install`; the repository is the skill source.
- Personal persona backups from the repository.
- Duplicate `opencode-tools-mcp.exe.zip` copy.
- `always_on: true` dead field from skill frontmatter.

### Fixed

- `inject_persona.py` no longer deletes trailing content when the legacy tail anchor is missing.
- Half or duplicate marker blocks are rejected instead of silently appended.
- `restore` validates `description` and source DB.
- `build.py check` rejects missing `SKILL.md`, frontmatter key drift, `name` / directory mismatch, over-budget persona blocks and checksum mismatches.

## [0.1.0] - 2026-12-04

### Added

- Initial import from `marvis-persona-inject-skill-full.zip` (`1745fd5`).
- Three-layer persona design, `opencode-mind` / `shell-execution` skills, MCP binary and source.
