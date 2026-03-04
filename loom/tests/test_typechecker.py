import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loom import ast, sexpr, type_checker


class TypeCheckerTests(unittest.TestCase):
    def test_valid_functions(self) -> None:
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
        for src in (add_src, max_src):
            program = ast.parse_program(sexpr.parse_sexpr(src))
            type_checker.check_program(program)

    def test_invalid_return_type(self) -> None:
        bad_src = """
        (fn @1 bad ((@2 a i64) (@3 b i64)) i1
          (block @4
            (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(bad_src))
        with self.assertRaises(type_checker.TypeCheckError):
            type_checker.check_program(program)

    def test_requires_return_on_all_paths(self) -> None:
        bad_src = """
        (fn @1 maybe ((@2 a i64) (@3 b i64)) i64
          (block @4
            (if @5
              (lt_i64 @6 (var @7 a i64) (var @8 b i64))
              (block @9 (ret @10 (var @11 b i64)))
              (block @12)
            )
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(bad_src))
        with self.assertRaises(type_checker.TypeCheckError):
            type_checker.check_program(program)

    def test_rejects_unreachable_code(self) -> None:
        bad_src = """
        (fn @1 dead ((@2 a i64)) i64
          (block @3
            (ret @4 (var @5 a i64))
            (ret @6 (const @7 i64 0))
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(bad_src))
        with self.assertRaises(type_checker.TypeCheckError):
            type_checker.check_program(program)

    def test_rejects_shadowing(self) -> None:
        bad_src = """
        (fn @1 shadow ((@2 x i64)) i64
          (block @3
            (if @4
              (const @5 i1 1)
              (block @6
                (let @7 (@8 x i64) (const @9 i64 1))
                (ret @10 (var @11 x i64))
              )
              (block @12
                (ret @13 (var @14 x i64))
              )
            )
          )
        )
        """
        program = ast.parse_program(sexpr.parse_sexpr(bad_src))
        with self.assertRaises(type_checker.TypeCheckError):
            type_checker.check_program(program)


if __name__ == "__main__":
    unittest.main()
