# Loom Integration Guide (v0.4.0)

This guide is for automation systems integrating with the `loom` CLI.
Each workflow is copy-pasteable and uses machine-readable JSON outputs.

## Workflow 1: Safe Atomic Patch Pipeline

1) Validate the patch in atomic mode:
```sh
loom validate examples/multi_functions.loom \
  --patch examples/patches/replace_add_rhs.json \
  --atomic \
  --typecheck
```

Expected success JSON:
```json
{"command":"validate","data":{"applied_ops":1,"apply_mode":"atomic","committed":true,"skipped_ops":0,"typecheck_ok":true,"typecheck_requested":true},"errors":[],"ok":true,"schema_version":"1"}
```

2) Apply the patch in atomic mode:
```sh
loom patch examples/multi_functions.loom \
  --patch examples/patches/replace_add_rhs.json \
  --atomic \
  --out /tmp/patched-atomic.loom
```

Expected success JSON:
```json
{"command":"patch","data":{"applied_ops":1,"apply_mode":"atomic","committed":true,"output_path":"/tmp/patched-atomic.loom","skipped_ops":0},"errors":[],"ok":true,"schema_version":"1"}
```

## Workflow 2: Concurrency-Safe Patching (`expected_hash`)

Use `expected_hash` when generating patch operations to avoid stale writes.

Patch document example:
```json
{
  "version": "1",
  "mode": "atomic",
  "operations": [
    {
      "op": "replace",
      "target_id": 8,
      "target_kind": "expression",
      "fragment": "(const @8 i64 200)",
      "expected_hash": "aa3c5a1d09e36e02fcd9f6d976cc0bc07d0f9f8820367a1f4933ba565da484bf"
    }
  ]
}
```

On stale input, expected failure JSON:
```json
{"command":"validate","data":{"apply_mode":"atomic","committed":false},"errors":[{"code":"PATCH_EXPECTED_HASH_MISMATCH","message":"...","node_id":8,"node_kind":"expression","op_index":0}],"ok":false,"schema_version":"1"}
```

## Workflow 3: Failure Handling by Error Codes

Apply in atomic mode and branch on `errors[0].code`.

```sh
loom patch examples/multi_functions.loom \
  --patch /tmp/patch-fail-atomic.json \
  --out /tmp/patched-fail.loom
```

Where `/tmp/patch-fail-atomic.json` contains a missing target operation.

Expected failure JSON:
```json
{"command":"patch","data":{"apply_mode":"atomic","committed":false},"errors":[{"code":"PATCH_TARGET_NOT_FOUND","message":"...","node_id":999,"node_kind":"statement","op_index":0}],"ok":false,"schema_version":"1"}
```

Recommended branching:
- `PATCH_EXPECTED_HASH_MISMATCH`: refresh source snapshot and regenerate patch.
- `PATCH_TARGET_NOT_FOUND` / `PATCH_TARGET_KIND_MISMATCH`: treat patch as stale or incompatible.
- `PATCH_INVALID_FRAGMENT` / `PATCH_SCHEMA_ERROR`: treat patch payload as malformed and fail fast.
