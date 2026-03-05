# Loom Patch Spec (v0.3.0)

## Overview
Patching is document-based and JSON-native.
The canonical API is:
- `patch.patch_document_from_dict(...)`
- `patch.patch_document_from_json(...)`
- `patch.apply_patch_document(program, patch_doc) -> PatchResult`

## PatchDocument Schema
```json
{
  "version": "1",
  "operations": [
    {
      "op": "replace | delete | insert_before | insert_after",
      "target_id": 123,
      "target_kind": "statement | expression",
      "fragment": "( ... )",
      "position": 0,
      "expected_hash": "sha256-hex"
    }
  ]
}
```

### Fields
- `version` (required): must be `"1"`
- `operations` (required): ordered list of operations
- `op` (required): operation type
- `target_id` (required): target node ID
- `target_kind` (required): `statement` or `expression`
- `fragment`:
  - required for `replace`, `insert_before`, `insert_after`
  - forbidden for `delete`
- `position` (optional): non-negative integer used by `insert_before`/`insert_after` to offset insertion location within the containing block
- `expected_hash` (optional): optimistic concurrency check against current target hash

## Semantics
Operations are applied in-order.
Each operation is isolated and yields either:
- applied (mutates working program), or
- skipped with a structured error in `PatchResult.errors`.

`PatchResult` contains:
- `program`: final program after all successful operations
- `applied_ops`: number of successful operations
- `skipped_ops`: number of failed/skipped operations
- `errors`: per-operation diagnostics with stable error `code`

Each `PatchIssue` includes:
- `index`
- `op`
- `target_id`
- `target_kind`
- `code`
- `message`

## Supported Operations
- `replace`:
  - statement target: replace statement with statement fragment
  - expression target: replace expression with expression fragment
- `delete`:
  - statement targets only
- `insert_before` / `insert_after`:
  - statement targets only
  - inserts statement fragment around target statement
  - `position` is optional and defaults to `0`
  - `insert_before`: inserts `position` statements before the target (clamped at block start)
  - `insert_after`: inserts `position` statements after the target (clamped at block end)

`position` constraints:
- accepted only for `insert_before` and `insert_after`
- must be a non-negative integer when provided
- rejected for `replace`, `delete`, and expression operations

## Safety and Validation
Before applying an operation:
1. target ID must exist,
2. target kind must match,
3. target of that kind must be unique,
4. optional `expected_hash` must match.

Any failure is reported and the operation is skipped.

No legacy patch format is supported in v0.2+.

## CLI Usage
Apply a patch document:
```sh
loom patch examples/multi_functions.loom \
  --patch examples/patches/replace_add_rhs.json \
  --out /tmp/patched.loom
```
