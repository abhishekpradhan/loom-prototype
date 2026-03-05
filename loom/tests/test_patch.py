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


if __name__ == "__main__":
    unittest.main()
