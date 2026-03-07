import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loom import ast, codegen, sexpr, type_checker


class CodeGenTests(unittest.TestCase):
    def compile_and_run(self, src: str):
        program = ast.parse_program(sexpr.parse_sexpr(src))
        type_checker.check_program(program)
        return codegen.compile_program(program)

    def test_add_and_max(self) -> None:
        add_src = """
        (fn @1 add ((@2 a i64) (@3 b i64)) i64
          (block @4
            (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))
          )
        )
        """
        max_src = """
        (fn @1 max ((@2 a i64) (@3 b i64)) i64
          (block @4
            (if @5
              (lt_i64 @6 (var @7 a i64) (var @8 b i64))
              (block @9 (ret @10 (var @11 b i64)))
              (block @12 (ret @13 (var @14 a i64)))
            )
          )
        )
        """
        program = ast.parse_program([sexpr.parse_sexpr(add_src), sexpr.parse_sexpr(max_src)])
        type_checker.check_program(program)
        funcs = codegen.compile_program(program)

        self.assertEqual(funcs["add"](1, 2), 3)
        self.assertEqual(funcs["add"](10, -4), 6)
        self.assertEqual(funcs["max"](5, 3), 5)
        self.assertEqual(funcs["max"](-2, 7), 7)

    def test_sum_to(self) -> None:
        sum_to_src = """
        (fn @1 sum_to ((@2 n i64)) i64
          (block @3
            (let @4 (@5 acc i64) (const @9 i64 0))
            (let @6 (@7 i i64) (const @10 i64 1))
            (while @8
              (lt_i64 @11 (var @12 i i64) (add_i64 @13 (var @14 n i64) (const @15 i64 1)))
              (block @16
                (set @17 acc (add_i64 @18 (var @19 acc i64) (var @20 i i64)))
                (set @21 i (add_i64 @22 (var @23 i i64) (const @24 i64 1)))
              )
            )
            (ret @25 (var @26 acc i64))
          )
        )
        """
        funcs = self.compile_and_run(sum_to_src)
        self.assertEqual(funcs["sum_to"](0), 0)
        self.assertEqual(funcs["sum_to"](1), 1)
        self.assertEqual(funcs["sum_to"](5), 15)
        self.assertEqual(funcs["sum_to"](10), 55)

    def test_codegen_rejects_fallthrough_without_typecheck(self) -> None:
        bad_src = """
        (fn @1 bad ((@2 x i64)) i64
          (block @3
            (let @4 (@5 y i64) (var @6 x i64))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(bad_src))
        with self.assertRaises(codegen.CodeGenError):
            codegen.compile_program(program)

    def test_generate_llvm_ir(self) -> None:
        src = """
        (fn @1 add ((@2 a i64) (@3 b i64)) i64
          (block @4
            (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(src))
        type_checker.check_program(program)
        ir = codegen.generate_llvm_ir(program)
        self.assertIn('define i64 @"add"', ir)

    def test_builtin_wrong_arity_raises_codegen_error_for_binary_builtin(self) -> None:
        src = """
        (fn @1 bad ((@2 a i64)) i64
          (block @3
            (ret @4 (add_i64 @5 (var @6 a i64)))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(src))
        with self.assertRaises(codegen.CodeGenError) as ctx:
            codegen.compile_program(program)
        self.assertIn("expects 2 arguments, got 1", str(ctx.exception))
        self.assertEqual(ctx.exception.node_kind, "call")
        self.assertEqual(ctx.exception.node_id, 5)

    def test_builtin_wrong_arity_raises_codegen_error_for_print(self) -> None:
        src = """
        (fn @1 bad ((@2 a i64) (@3 b i64)) i64
          (block @4
            (ret @5 (print_i64 @6 (var @7 a i64) (var @8 b i64)))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(src))
        with self.assertRaises(codegen.CodeGenError) as ctx:
            codegen.compile_program(program)
        self.assertIn("expects 1 arguments, got 2", str(ctx.exception))
        self.assertEqual(ctx.exception.node_kind, "call")
        self.assertEqual(ctx.exception.node_id, 6)


if __name__ == "__main__":
    unittest.main()
