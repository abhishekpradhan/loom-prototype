# Loom CLI Spec (v0.3.0)

## Scope
This document defines the stable machine-facing contract for `loom` CLI output.

## Invocation policy
- Supported public entrypoint: `loom`
- `python -m loom.cli` is internal/non-contractual and may change without notice.

## Output policy
- JSON is the only supported output mode.
- `--human` is not supported and is rejected as CLI usage error.

## Commands
- `check`
- `run`
- `compile`
- `patch`
- `validate`

## JSON envelope (stable)
All command responses:

```json
{
  "ok": true,
  "command": "check|run|compile|patch|validate",
  "schema_version": "1",
  "data": {},
  "errors": []
}
```

`schema_version` is currently fixed at `"1"`.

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

## Semver stability policy
- JSON envelope fields and error-code meanings are semver-stable.
- Breaking changes require a major version bump.
- Additive non-breaking fields may appear in minor versions.
