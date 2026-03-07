import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loom import ast, sexpr


class ParserTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        source = """
        (fn @1 add
            ((@2 a i64) (@3 b i64))
            i64
            (block @4
                (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))
            )
        )
        """
        sx = sexpr.parse_sexpr(source)
        program = ast.parse_program(sx)
        sx2 = ast.ast_to_sexpr(program)
        pretty = sexpr.sexpr_to_string(sx2)
        program2 = ast.parse_program(sexpr.parse_sexpr(pretty))

        self.assertEqual(len(program2), 1)
        fn = program2[0]
        self.assertEqual(fn.name, "add")
        self.assertEqual(fn.return_type, "i64")
        self.assertEqual([p.name for p in fn.params], ["a", "b"])
        self.assertEqual(fn.id, 1)
        self.assertEqual(fn.params[0].id, 2)
        self.assertEqual(fn.params[1].id, 3)

    def test_rejects_atom_expression_shorthand(self) -> None:
        source = """
        (fn @1 bad ((@2 x i64)) i64
          (block @3
            (ret @4 x)
          )
        )
        """
        with self.assertRaises(ast.ParseError):
            ast.parse_program(sexpr.parse_sexpr(source))

    def test_rejects_unknown_types(self) -> None:
        source = """
        (fn @1 bad ((@2 x i32)) i64
          (block @3
            (ret @4 (var @5 x i32))
          )
        )
        """
        with self.assertRaises(ast.ParseError):
            ast.parse_program(sexpr.parse_sexpr(source))

    def test_rejects_empty_program(self) -> None:
        with self.assertRaises(ast.ParseError) as ctx:
            ast.parse_program(sexpr.parse_sexpr("()"))
        self.assertEqual(ctx.exception.node_kind, "program")


if __name__ == "__main__":
    unittest.main()
