# Loom CLI Spec (v0.4.0)

## Scope
This document defines the current machine-facing contract for `loom` CLI output.

## Invocation policy
- Supported public entrypoint: `loom`
- `python -m loom.cli` is internal and may change without notice.

## Output policy
- JSON is the only supported output mode.
- `--human` is not supported and is rejected as CLI usage error.

## Commands
- `check`
- `run`
- `compile`
- `patch`
- `validate`

Atomic mode options:
- `patch --atomic`
- `validate --atomic`

`--atomic` forces all-or-nothing patch semantics and overrides patch document `mode`.

## JSON envelope (current)
All command responses:

```json
{
  "ok": true,
  "command": "check|run|compile|patch|validate|cli",
  "schema_version": "1",
  "data": {},
  "errors": []
}
```

`schema_version` is currently fixed at `"1"`.
`command` is `"cli"` for pre-dispatch parser/usage failures (for example unknown subcommands or invalid global flags).

Patch/validate data fields:
- `apply_mode`: `"partial"` or `"atomic"`
- `committed`: `true|false`

## Error object
```json
{
  "code": "TYPECHECK_ERROR",
  "message": "Return type mismatch: expected i64, got i1 | kind=ret | id=5",
  "node_id": 5,
  "node_kind": "ret",
  "op_index": 0
}
```

Optional fields:
- `node_id`
- `node_kind`
- `op_index` (for patch operation diagnostics)

## Exit codes
- `0`: success
- `1`: domain, validation, or usage failure
- `2`: internal error

## Error codes
Core codes:
- `PARSE_ERROR`
- `TYPECHECK_ERROR`
- `CODEGEN_ERROR`
- `CLI_USAGE_ERROR`
- `IO_ERROR`
- `INTERNAL_ERROR`
- `PATCH_APPLY_FAILED`

Patch-specific passthrough codes:
- `PATCH_SCHEMA_ERROR`
- `PATCH_UNSUPPORTED_VERSION`
- `PATCH_TARGET_NOT_FOUND`
- `PATCH_TARGET_KIND_MISMATCH`
- `PATCH_TARGET_NOT_UNIQUE`
- `PATCH_EXPECTED_HASH_MISMATCH`
- `PATCH_OPERATION_NOT_APPLIED`
- `PATCH_INVALID_FRAGMENT`

## Determinism guarantees
JSON output is deterministic for the same input and runtime:
- no timestamps
- no random IDs
- stable key ordering in emitted JSON
- patch errors sorted deterministically
- `compile --emit llvm-ir` output normalized to remove host-specific target lines

## Pre-1.0 evolution policy
- Loom is pre-1.0 and interfaces can change between minor versions.
- Breaking and behavioral changes are tracked in `CHANGELOG.md`.
