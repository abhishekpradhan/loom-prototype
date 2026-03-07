# Migration Guide: v0.1 -> v0.2

This guide is historical reference only. Loom does not provide runtime
compatibility adapters for removed legacy APIs.

## v0.3.1 policy note
- No compatibility mode exists for removed CLI surfaces.
- `loom` is the only supported CLI invocation path.
- `--human` output mode is removed.

## Breaking Changes

### 1) Patch API replaced
Removed:
- `patch.Patch`
- `patch.apply_patches(...)`

New API:
- `patch.PatchDocument`
- `patch.PatchOperation`
- `patch.apply_patch_document(...)`

### 2) No legacy patch format
v0.2 accepts only JSON patch documents in the canonical schema (`version: "1"`).

### 3) Parser is stricter
Removed shorthand parsing for expression atoms.
Examples that are now invalid:
- `(ret @4 x)` (must use `(var @id x i64)`)
- implicit boolean/integer atom expressions without `const` forms

### 4) Stronger type/control-flow checks
- Functions must return on all paths.
- Unreachable code is rejected.
- Shadowing is rejected across nested scopes.
- `var` annotation type must match declared type.

### 5) Codegen no longer inserts implicit default returns
Compilation fails if a function can fall through.

## Old vs New patch example

Old (removed):
```python
p = patch.Patch(op="replace", target_id=5, fragment="(ret @5 ...)")
patched = patch.apply_patches(program, [p])
```

New:
```python
patch_doc = patch.patch_document_from_dict({
  "version": "1",
  "operations": [
    {
      "op": "replace",
      "target_id": 5,
      "target_kind": "statement",
      "fragment": "(ret @5 ...)"
    }
  ]
})
result = patch.apply_patch_document(program, patch_doc)
patched = result.program
```
