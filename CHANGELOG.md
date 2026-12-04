# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - 2026-12-04

### Added

- `engineering-method` skill: planning, debugging, refactoring, verification, Git discipline, reporting, task-book template.
- `code-review` skill: review checklist, severity levels, evidence format, conclusion and task-book templates.
- `scripts/build.py` single-source build with `build` / `check` / `install`.
- `tests/` with 26 unittest cases for injection and build consistency.
- CI workflow (`.github/workflows/ci.yml`).
- `vendor/skills/` as the source of truth for third-party skills.
- `bin/SHA256SUMS` and `build.py manifest` for binary integrity.
- Version marker `<!-- rules:vX.Y.Z -->` in the injected persona block.
- README, LICENSE, NOTICE, CHANGELOG.

### Changed

- `assets/` is now the only hand-written source; `custom/` is generated.
- Persona gate ④ points to `shell-execution` instead of duplicating syntax bans.
- Persona gate ⑤ clarifies that coding-task processes, ports and builds stay in `shell-execution`.
- `opencode-mind` no longer duplicates shell syntax rules; it points to `shell-execution`.
- `pwsh` installation now requires explicit consent, official GitHub Releases, hash + Authenticode verification, and falls back to route B on any failure.

### Removed

- `custom/marvis-persona-inject/` duplicated package snapshot.
- Personal persona backups from the repository.
- Duplicate `opencode-tools-mcp.exe.zip` copy.
- `always_on: true` dead field from skill frontmatter.

### Fixed

- `inject_persona.py` no longer deletes trailing content when the legacy tail anchor is missing.
- Half or duplicate marker blocks are rejected instead of silently appended.
- `restore` validates `description` and source DB.
- `build.py` catches generated and vendor drift in CI.
- `build.py check` validates root `SKILL.md` frontmatter, the composed persona byte budget, and `bin/SHA256SUMS`.
- `build.py install` warns before deleting extra files in managed skill directories.

## [0.1.0] - 2026-12-04

### Added

- Initial import from `marvis-persona-inject-skill-full.zip` (`1745fd5`).
- Three-layer persona design, `opencode-mind` / `shell-execution` skills, MCP binary and source.
