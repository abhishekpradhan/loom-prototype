# Loom Language Spec (v0.3.1)

## Design
Loom is an AST-first language for machine generation and deterministic patching.
Every node carries an explicit numeric ID (`@<int>`).

## Primitive Types
- `i64`: signed 64-bit integer
- `i1`: boolean (1-bit)

Only these two types are valid.

## Top-Level Form
A program is either:
- a single function form, or
- a non-empty list of function forms.

Function form:
```lisp
(fn @<id> <name> ((@<id> <param-name> <type>) ...) <return-type> <block>)
```

## Statements
- `let`: `(let @<id> (@<id> <name> <type>) <expr>)`
- `set`: `(set @<id> <name> <expr>)`
- `ret`: `(ret @<id> <expr>)`
- `if`: `(if @<id> <cond-expr> <then-block> <else-block>)`
- `while`: `(while @<id> <cond-expr> <body-block>)`
- `block`: `(block @<id> <stmt>...)`

## Expressions
- `var`: `(var @<id> <name> <type>)`
- `const`: `(const @<id> i64 <int>)` or `(const @<id> i1 <0|1|true|false>)`
- `call`: `(<func-name> @<id> <expr>...)`

Atom shorthand is intentionally unsupported in v0.2.

## Built-ins
- `add_i64(i64, i64) -> i64`
- `sub_i64(i64, i64) -> i64`
- `mul_i64(i64, i64) -> i64`
- `div_i64(i64, i64) -> i64`
- `lt_i64(i64, i64) -> i1`
- `gt_i64(i64, i64) -> i1`
- `print_i64(i64) -> i64`

## Type Rules
- Variables must be declared before use.
- `set` expression type must equal variable type.
- `if` and `while` conditions must be `i1`.
- Function calls must match arity and parameter types.
- `var` annotation type must match declared type.

## Control Flow Rules
- Every function must return on all paths.
- Unreachable statements after a terminating statement are rejected.
- Both branches of `if` must return for the `if` statement to be considered terminating.

## Scope Rules
- Blocks create lexical scopes.
- Shadowing is disallowed: variable names cannot be redeclared in nested scopes.

## Codegen Contract
- Compilation fails if a function can fall through without `ret`.
- No implicit default return values are generated in v0.2.
