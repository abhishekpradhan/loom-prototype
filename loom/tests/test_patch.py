import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loom import ast, codegen, patch, sexpr, type_checker


class PatchTests(unittest.TestCase):
    def test_legacy_patch_api_absent(self) -> None:
        self.assertFalse(hasattr(patch, "Patch"))
        self.assertFalse(hasattr(patch, "apply_patches"))

    def _base_program(self):
        src = """
        (fn @1 const_sum ((@2 a i64) (@3 b i64)) i64
          (block @4
            (let @40 (@41 tmp i64) (const @42 i64 0))
            (ret @5 (add_i64 @6 (const @7 i64 1) (const @8 i64 2)))
          )
        )
        """
        return ast.parse_program(sexpr.parse_sexpr(src))

    def _nested_program(self):
        src = """
        (fn @1 loop_calc ((@2 n i64)) i64
          (block @3
            (let @4 (@5 i i64) (const @6 i64 0))
            (let @7 (@8 acc i64) (const @9 i64 0))
            (while @10
              (lt_i64 @11 (var @12 i i64) (var @13 n i64))
              (block @14
                (if @15
                  (lt_i64 @16 (var @17 i i64) (var @18 n i64))
                  (block @19 (set @20 acc (add_i64 @21 (var @22 acc i64) (const @23 i64 1))))
                  (block @24 (set @25 acc (const @26 i64 0)))
                )
                (set @27 i (add_i64 @28 (var @29 i i64) (const @30 i64 1)))
              )
            )
            (ret @31 (var @32 acc i64))
          )
        )
        """
        return ast.parse_program(sexpr.parse_sexpr(src))

    def test_replace_statement(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "replace",
                        "target_id": 5,
                        "target_kind": "statement",
                        "fragment": "(ret @5 (add_i64 @6 (const @7 i64 1) (const @8 i64 3)))",
                    }
                ],
            }
        )

        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.applied_ops, 1)
        self.assertEqual(result.skipped_ops, 0)

        type_checker.check_program(result.program)
        funcs = codegen.compile_program(result.program)
        self.assertEqual(funcs["const_sum"](0, 0), 4)

    def test_replace_nested_expression(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "replace",
                        "target_id": 8,
                        "target_kind": "expression",
                        "fragment": "(const @8 i64 5)",
                    }
                ],
            }
        )

        result = patch.apply_patch_document(program, doc)
        type_checker.check_program(result.program)
        funcs = codegen.compile_program(result.program)
        self.assertEqual(funcs["const_sum"](0, 0), 6)

    def test_insert_before_and_after(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "insert_before",
                        "target_id": 5,
                        "target_kind": "statement",
                        "fragment": "(set @50 tmp (const @51 i64 10))",
                    },
                    {
                        "op": "insert_after",
                        "target_id": 5,
                        "target_kind": "statement",
                        "fragment": "(ret @60 (const @61 i64 999))",
                    },
                ],
            }
        )

        result = patch.apply_patch_document(program, doc)
        # second insert creates unreachable code, but patching should still succeed
        self.assertEqual(result.applied_ops, 2)
        self.assertEqual(result.skipped_ops, 0)
        with self.assertRaises(type_checker.TypeCheckError):
            type_checker.check_program(result.program)

    def test_insert_position_offsets_within_block(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "insert_after",
                        "target_id": 40,
                        "target_kind": "statement",
                        "position": 1,
                        "fragment": "(set @70 tmp (const @71 i64 5))",
                    },
                    {
                        "op": "insert_before",
                        "target_id": 5,
                        "target_kind": "statement",
                        "position": 1,
                        "fragment": "(set @72 tmp (const @73 i64 6))",
                    },
                ],
            }
        )

        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.applied_ops, 2)
        body = result.program[0].body.statements
        self.assertEqual([stmt.id for stmt in body], [72, 40, 5, 70])

    def test_position_restrictions(self) -> None:
        with self.assertRaises(patch.PatchError) as replace_ctx:
            patch.patch_document_from_dict(
                {
                    "version": "1",
                    "operations": [
                        {
                            "op": "replace",
                            "target_id": 5,
                            "target_kind": "statement",
                            "position": 0,
                            "fragment": "(ret @5 (const @8 i64 0))",
                        }
                    ],
                }
            )
        self.assertEqual(replace_ctx.exception.code, "PATCH_SCHEMA_ERROR")

        with self.assertRaises(patch.PatchError) as expr_ctx:
            patch.patch_document_from_dict(
                {
                    "version": "1",
                    "operations": [
                        {
                            "op": "replace",
                            "target_id": 8,
                            "target_kind": "expression",
                            "position": 1,
                            "fragment": "(const @8 i64 5)",
                        }
                    ],
                }
            )
        self.assertEqual(expr_ctx.exception.code, "PATCH_SCHEMA_ERROR")

        with self.assertRaises(patch.PatchError) as negative_ctx:
            patch.patch_document_from_dict(
                {
                    "version": "1",
                    "operations": [
                        {
                            "op": "insert_after",
                            "target_id": 5,
                            "target_kind": "statement",
                            "position": -1,
                            "fragment": "(ret @9 (const @10 i64 1))",
                        }
                    ],
                }
            )
        self.assertEqual(negative_ctx.exception.code, "PATCH_SCHEMA_ERROR")

    def test_delete_statement(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [{"op": "delete", "target_id": 40, "target_kind": "statement"}],
            }
        )

        result = patch.apply_patch_document(program, doc)
        type_checker.check_program(result.program)
        funcs = codegen.compile_program(result.program)
        self.assertEqual(funcs["const_sum"](0, 0), 3)

    def test_kind_mismatch_and_missing_target_reported(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "replace",
                        "target_id": 5,
                        "target_kind": "expression",
                        "fragment": "(const @5 i64 0)",
                    },
                    {
                        "op": "delete",
                        "target_id": 999,
                        "target_kind": "statement",
                    },
                ],
            }
        )

        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.applied_ops, 0)
        self.assertEqual(result.skipped_ops, 2)
        self.assertEqual(len(result.errors), 2)

    def test_expected_hash_guard(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "replace",
                        "target_id": 8,
                        "target_kind": "expression",
                        "fragment": "(const @8 i64 9)",
                        "expected_hash": "deadbeef",
                    }
                ],
            }
        )
        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.applied_ops, 0)
        self.assertEqual(result.skipped_ops, 1)
        self.assertIn("expected_hash mismatch", result.errors[0].message)
        self.assertEqual(result.errors[0].code, "PATCH_EXPECTED_HASH_MISMATCH")

    def test_unsupported_patch_version_rejected(self) -> None:
        with self.assertRaises(patch.PatchError) as ctx:
            patch.patch_document_from_dict({"version": "2", "operations": []})
        self.assertEqual(ctx.exception.code, "PATCH_UNSUPPORTED_VERSION")

    def test_schema_rejects_invalid_document_shape(self) -> None:
        with self.assertRaises(patch.PatchError) as doc_ctx:
            patch.patch_document_from_dict([])  # type: ignore[arg-type]
        self.assertEqual(doc_ctx.exception.code, "PATCH_SCHEMA_ERROR")

        with self.assertRaises(patch.PatchError) as ops_ctx:
            patch.patch_document_from_dict({"version": "1", "operations": {}})  # type: ignore[arg-type]
        self.assertEqual(ops_ctx.exception.code, "PATCH_SCHEMA_ERROR")

    def test_schema_rejects_invalid_mode(self) -> None:
        with self.assertRaises(patch.PatchError) as ctx:
            patch.patch_document_from_dict({"version": "1", "mode": "transactional", "operations": []})
        self.assertEqual(ctx.exception.code, "PATCH_SCHEMA_ERROR")

        with self.assertRaises(patch.PatchError) as non_string_ctx:
            patch.patch_document_from_dict({"version": "1", "mode": [], "operations": []})  # type: ignore[list-item]
        self.assertEqual(non_string_ctx.exception.code, "PATCH_SCHEMA_ERROR")

    def test_schema_rejects_invalid_operation_fields(self) -> None:
        invalid_docs = [
            {"version": "1", "operations": [1]},
            {"version": "1", "operations": [{"op": "move", "target_id": 1, "target_kind": "statement"}]},
            {"version": "1", "operations": [{"op": "delete", "target_id": "1", "target_kind": "statement"}]},
            {"version": "1", "operations": [{"op": "delete", "target_id": 1, "target_kind": "node"}]},
            {"version": "1", "operations": [{"op": "insert_after", "target_id": 1, "target_kind": "statement", "position": "1", "fragment": "(ret @2 (const @3 i64 0))"}]},
            {"version": "1", "operations": [{"op": "replace", "target_id": 1, "target_kind": "statement", "expected_hash": 3, "fragment": "(ret @2 (const @3 i64 0))"}]},
            {"version": "1", "operations": [{"op": "replace", "target_id": 1, "target_kind": "statement"}]},
            {"version": "1", "operations": [{"op": "delete", "target_id": 1, "target_kind": "statement", "fragment": "(ret @2 (const @3 i64 0))"}]},
            {"version": "1", "operations": [{"op": "insert_after", "target_id": 1, "target_kind": "expression", "fragment": "(const @4 i64 1)"}]},
        ]
        for doc in invalid_docs:
            with self.assertRaises(patch.PatchError):
                patch.patch_document_from_dict(doc)

    def test_invalid_json_patch_document(self) -> None:
        with self.assertRaises(patch.PatchError) as ctx:
            patch.patch_document_from_json("{")
        self.assertEqual(ctx.exception.code, "PATCH_SCHEMA_ERROR")

    def test_invalid_fragment_reports_patch_invalid_fragment(self) -> None:
        program = self._base_program()
        statement_doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [{"op": "replace", "target_id": 5, "target_kind": "statement", "fragment": "(ret @5"}],
            }
        )
        expr_doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [{"op": "replace", "target_id": 8, "target_kind": "expression", "fragment": "(const @8 i64"}],
            }
        )

        statement_result = patch.apply_patch_document(program, statement_doc)
        expr_result = patch.apply_patch_document(program, expr_doc)
        self.assertEqual(statement_result.errors[0].code, "PATCH_INVALID_FRAGMENT")
        self.assertEqual(expr_result.errors[0].code, "PATCH_INVALID_FRAGMENT")

    def test_target_not_unique_reports_error(self) -> None:
        src = """
        (
          (fn @1 first ((@2 a i64)) i64
            (block @3
              (ret @5 (var @6 a i64))
            )
          )
          (fn @10 second ((@11 b i64)) i64
            (block @12
              (ret @5 (var @13 b i64))
            )
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(src))
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [{"op": "delete", "target_id": 5, "target_kind": "statement"}],
            }
        )
        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.errors[0].code, "PATCH_TARGET_NOT_UNIQUE")

    def test_atomic_mode_applies_all_or_rolls_back(self) -> None:
        program = self._base_program()
        success_doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "mode": "atomic",
                "operations": [
                    {"op": "replace", "target_id": 8, "target_kind": "expression", "fragment": "(const @8 i64 5)"},
                    {"op": "replace", "target_id": 7, "target_kind": "expression", "fragment": "(const @7 i64 4)"},
                ],
            }
        )
        success_result = patch.apply_patch_document(program, success_doc)
        self.assertEqual(success_result.apply_mode, "atomic")
        self.assertTrue(success_result.committed)
        self.assertEqual(success_result.applied_ops, 2)
        self.assertEqual(success_result.skipped_ops, 0)
        funcs = codegen.compile_program(success_result.program)
        self.assertEqual(funcs["const_sum"](0, 0), 9)

        rollback_doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "mode": "atomic",
                "operations": [
                    {"op": "replace", "target_id": 8, "target_kind": "expression", "fragment": "(const @8 i64 9)"},
                    {"op": "delete", "target_id": 999, "target_kind": "statement"},
                ],
            }
        )
        rollback_result = patch.apply_patch_document(program, rollback_doc)
        self.assertEqual(rollback_result.apply_mode, "atomic")
        self.assertFalse(rollback_result.committed)
        self.assertEqual(rollback_result.applied_ops, 0)
        self.assertEqual(rollback_result.skipped_ops, 2)
        self.assertEqual(len(rollback_result.errors), 1)
        self.assertEqual(rollback_result.errors[0].index, 1)
        self.assertEqual(rollback_result.errors[0].code, "PATCH_TARGET_NOT_FOUND")
        original_funcs = codegen.compile_program(program)
        rollback_funcs = codegen.compile_program(rollback_result.program)
        self.assertEqual(original_funcs["const_sum"](0, 0), rollback_funcs["const_sum"](0, 0))

    def test_apply_mode_override_rejected_when_invalid(self) -> None:
        program = self._base_program()
        doc = patch.patch_document_from_dict({"version": "1", "operations": []})
        with self.assertRaises(patch.PatchError) as ctx:
            patch.apply_patch_document(program, doc, mode="invalid")
        self.assertEqual(ctx.exception.code, "PATCH_SCHEMA_ERROR")

    def test_nested_statement_and_expression_rewrite_paths(self) -> None:
        program = self._nested_program()
        doc = patch.patch_document_from_dict(
            {
                "version": "1",
                "operations": [
                    {
                        "op": "replace",
                        "target_id": 23,
                        "target_kind": "expression",
                        "fragment": "(const @23 i64 2)",
                    },
                    {
                        "op": "replace",
                        "target_id": 20,
                        "target_kind": "statement",
                        "fragment": "(set @20 acc (add_i64 @21 (var @22 acc i64) (const @23 i64 2)))",
                    },
                ],
            }
        )
        result = patch.apply_patch_document(program, doc)
        self.assertEqual(result.applied_ops, 2)
        funcs = codegen.compile_program(result.program)
        self.assertEqual(funcs["loop_calc"](3), 6)

    def test_private_error_paths_and_collectors(self) -> None:
        program = self._base_program()
        with self.assertRaises(patch.PatchError):
            patch._parse_statement_fragment(None)
        with self.assertRaises(patch.PatchError):
            patch._parse_expression_fragment(None)

        refs_for_function = patch._collect_node_refs(program, 1)
        self.assertTrue(any(ref.kind == "function" for ref in refs_for_function))
        refs_for_param = patch._collect_node_refs(program, 2)
        self.assertTrue(any(ref.kind == "var_decl" for ref in refs_for_param))
        refs_for_block = patch._collect_node_refs(program, 4)
        self.assertTrue(any(ref.kind == "block" for ref in refs_for_block))

        param_ref = next(ref for ref in refs_for_param if ref.kind == "var_decl")
        param_repr = patch._node_to_canonical_string(param_ref)
        self.assertIn("@2", param_repr)
        with self.assertRaises(patch.PatchError):
            patch._node_to_canonical_string(patch.NodeRef(kind="unknown", node=object()))

    def test_private_apply_operation_guards(self) -> None:
        program = self._base_program()

        with self.assertRaises(patch.PatchError):
            patch._apply_statement_operation(
                program,
                patch.PatchOperation(op="delete", target_id=999, target_kind="statement"),
            )

        with self.assertRaises(patch.PatchError):
            patch._apply_expression_replace(
                program,
                patch.PatchOperation(
                    op="replace",
                    target_id=999,
                    target_kind="expression",
                    fragment="(const @999 i64 0)",
                ),
            )

        with self.assertRaises(patch.PatchError):
            patch._apply_single_operation(
                program,
                patch.PatchOperation(
                    op="replace",
                    target_id=1,
                    target_kind="function",
                    fragment="(const @1 i64 0)",
                ),
            )

        with self.assertRaises(patch.PatchError):
            patch._apply_statement_operation(
                program,
                patch.PatchOperation(op="noop", target_id=5, target_kind="statement"),
            )


if __name__ == "__main__":
    unittest.main()
