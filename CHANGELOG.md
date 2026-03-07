# Changelog

## 0.4.0 - 2026-03-06

### Added
- Atomic patch application mode (`mode: "atomic"`) with all-or-nothing semantics.
- CLI support for atomic mode:
  - `loom patch --atomic`
  - `loom validate --atomic`
- Additive CLI response fields for patch workflows:
  - `apply_mode`
  - `committed`
- Integration guide with three automation workflows:
  - safe atomic pipeline
  - expected-hash concurrency safety
  - stable error-code branching
- Focused coverage gates in local/CI quality workflow:
  - `loom/patch.py >= 90%`
  - `loom/cli.py >= 92%`

### Changed
- Project version bumped to `0.4.0`.
- Documentation now explicitly marks Loom as pre-1.0 and fast-evolving.

## 0.3.1 - 2026-03-06

### Added
- Positional statement insertion semantics for patch operations:
  - `position` now offsets `insert_before` / `insert_after` within the containing block.
  - schema validation now rejects invalid `position` usage for non-insert operations and expressions.
- Patch tests covering positional insertion behavior and `position` validation rules.
- Parser rejection for empty program inputs (`()`).
- Builtin arity validation in codegen for:
  - `add_i64`, `sub_i64`, `mul_i64`, `div_i64`, `lt_i64`, `gt_i64` (must be 2 args)
  - `print_i64` (must be 1 arg)

### Changed
- Malformed builtin calls that reach codegen now produce structured `CodeGenError` diagnostics instead of raw index errors.
- Project version bumped to `0.3.1`.

## 0.3.0 - 2026-03-03

### Added
- Release workflow for tagged builds:
  - quality and smoke gates
  - wheel/sdist build
  - GitHub Release artifact upload
- Release checklist doc: `docs/RELEASE.md`.
- Make targets for release hygiene:
  - `venv`
  - `install`
  - `dist`
  - `release-smoke`

### Changed
- CLI is now JSON-only; human mode has been removed.
- Canonical and supported CLI invocation path is now `loom`.
- `Makefile` now resolves Python deterministically:
  - `.venv/bin/python` first, then `python3`.
- CI now runs four jobs:
  - `quality`
  - `source-smoke`
  - `dist-build`
  - `dist-smoke`
- Project version bumped to `0.3.0`.

### Removed
- `--human` CLI flag and rendering path.
- `python -m loom.cli` from documented public workflows.

## 0.2.1 - 2026-03-03

### Added
- Machine-first CLI output contract:
  - JSON is now default output mode.
  - optional `--human` mode for readable output.
  - stable envelope with `schema_version`.
- New CLI command: `validate`
  - dry-run patch validation
  - optional `--typecheck` for semantic validation of patched program
- Stable CLI error taxonomy and patch error code passthrough.
- `Makefile` workflow targets:
  - `test`, `lint`, `coverage`, `check`, `smoke`
- CI quality gates now enforce:
  - Ruff lint
  - coverage threshold
  - tests
  - CLI smoke flow
- New CLI contract documentation in `docs/CLI_SPEC.md`.

### Changed
- `compile --emit llvm-ir` output is normalized for deterministic automation consumption.
- Patch issues now include stable error code metadata.
- Project version bumped to `0.2.1`.

### Removed
- No new legacy pathways or compatibility adapters were introduced.

## 0.2.0 - 2026-03-03

### Added
- Strict parser/type-checker semantics for explicit forms and valid types.
- Mandatory all-path return checking and unreachable-code rejection.
- Lexical block scopes with shadowing prohibition.
- Structured JSON patch system:
  - `PatchDocument`, `PatchOperation`, `PatchResult`
  - ops: `replace`, `delete`, `insert_before`, `insert_after`
  - statement + expression replacement traversal
  - target-kind validation and optional `expected_hash` guard
- CLI entrypoint `loom` with commands:
  - `check`
  - `run`
  - `compile --emit llvm-ir|none`
  - `patch`
- Packaging metadata in `pyproject.toml`.
- CI workflow for tests + CLI smoke checks.
- Documentation for language spec, patch spec, and migration.

### Changed
- Codegen now errors on return fallthrough (no implicit default return insertion).
- Test suite expanded to cover parser/type/check/codegen/patch/CLI behaviors.

### Removed
- Legacy patch API (`Patch`, `apply_patches`) and backward compatibility path.
- Ambiguous atom-shorthand expression parsing.
