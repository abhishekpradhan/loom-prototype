"""
Simple demonstration of the Loom prototype compiler.

This script parses, type‑checks and compiles a few example
programs defined in the Loom S‑expression syntax, then invokes them.
Run this file directly with:

    python main.py

The example includes an `add` function, a `max` function and a
`sum_to` function that uses a loop. The results of calling these
functions are printed to standard output.
"""

from loom import sexpr, ast, type_checker, codegen


def run_example(name: str, source: str, calls):
    """Compile the given source and call functions specified in `calls`.

    `calls` should be a dict mapping function names to a list of
    argument tuples. The results of each call are printed.
    """
    print(f"\n=== Example: {name} ===")
    sx = sexpr.parse_sexpr(source)
    program = ast.parse_program(sx)
    type_checker.check_program(program)
    funcs = codegen.compile_program(program)
    for func_name, arglists in calls.items():
        fn = funcs[func_name]
        for args in arglists:
            result = fn(*args)
            arg_str = ", ".join(str(a) for a in args)
            print(f"{func_name}({arg_str}) = {result}")


def main():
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
    # Run examples
    run_example('add', add_src, {'add': [(1, 2), (10, -4)]})
    run_example('max', max_src, {'max': [(5, 3), (3, 7)]})
    run_example('sum_to', sum_to_src, {'sum_to': [(0,), (1,), (5,), (10,)]})


if __name__ == '__main__':
    main()