"""
S‑expression parser and pretty printer.

The surface syntax of the language is based on parenthesised
S‑expressions. Each form begins with a symbol (e.g. `fn`, `let`,
`ret`) followed by an identifier in the form `@<number>` and then
zero or more arguments. Atoms may be symbols, numeric literals or
types (`i64` and `i1`).

Parsing produces a nested list structure that can be further
converted into typed AST nodes by `loom.ast`.
"""

import re
from typing import List, Tuple, Union


Token = str
SExpr = Union[Token, List['SExpr']]


def tokenize(src: str) -> List[Token]:
    """Splits the input string into a stream of tokens.

    Tokens include parentheses, quoted strings, numeric literals and
    symbols. Whitespace separates tokens.
    """
    # Regex splits on parentheses and whitespace, preserving
    # parentheses as separate tokens.
    token_pattern = re.compile(r"\(|\)|[^\s()]+")
    return token_pattern.findall(src)


def parse_tokens(tokens: List[Token], idx: int = 0) -> Tuple[SExpr, int]:
    """Recursive descent parser for S‑expressions.

    Returns a tuple of (parsed expression, next token index).
    """
    if idx >= len(tokens):
        raise ValueError("Unexpected end of input")
    token = tokens[idx]
    if token == '(':  # begin list
        lst: List[SExpr] = []
        idx += 1
        while True:
            if idx >= len(tokens):
                raise ValueError("Unterminated list")
            if tokens[idx] == ')':
                idx += 1
                return lst, idx
            expr, idx = parse_tokens(tokens, idx)
            lst.append(expr)
    elif token == ')':
        raise ValueError("Unexpected ')'")
    else:
        # Atom: return token as is. Numeric literals remain as strings
        # to allow AST layer to decide whether to parse them into ints
        return token, idx + 1


def parse_sexpr(src: str) -> SExpr:
    """Parses the given S‑expression string into a nested list.

    The result is a nested Python list/atom structure. For example:
        "(fn @1 add ((@2 a i64) (@3 b i64)) i64 (block @4 (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))))"

    becomes
        ['fn', '@1', 'add', [['@2', 'a', 'i64'], ['@3', 'b', 'i64']], 'i64', ['block', '@4', ['ret', '@5', ['add_i64', '@6', ['var', '@7', 'a', 'i64'], ['var', '@8', 'b', 'i64']]]]]

    Raises ValueError on parse errors.
    """
    tokens = tokenize(src)
    expr, next_idx = parse_tokens(tokens, 0)
    if next_idx != len(tokens):
        raise ValueError(f"Unparsed tokens remaining at index {next_idx}: {tokens[next_idx:]}")
    return expr


def sexpr_to_string(expr: SExpr, indent: int = 0) -> str:
    """Pretty prints a nested S‑expression back into a string.

    Indents nested lists with two spaces per level. Atoms are
    separated by spaces. This function is primarily used in tests to
    verify round‑trip parsing and printing.
    """
    if not isinstance(expr, list):
        return str(expr)
    # Print lists
    if not expr:
        return '()'
    inner = []
    for item in expr:
        if isinstance(item, list):
            inner.append('\n' + '  ' * (indent + 1) + sexpr_to_string(item, indent + 1))
        else:
            inner.append(str(item))
    # Join items with spaces. If any item contains a newline, we start
    # a new line after the opening paren.
    if any('\n' in x for x in inner):
        # Compose multi‑line expression
        parts = []
        # first element on same line
        parts.append('(' + inner[0])
        for part in inner[1:]:
            parts.append(' ' + part)
        return ''.join(parts) + ')'
    else:
        return '(' + ' '.join(inner) + ')'
