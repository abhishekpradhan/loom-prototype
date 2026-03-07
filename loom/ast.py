"""
AST definitions and strict parser for the Loom language.

This module converts S-expressions into typed AST nodes with explicit IDs.
Parsing is intentionally strict: expressions and statements must use explicit
forms; ambiguous atom shorthand is rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Union

from .sexpr import SExpr

Type = str
VALID_TYPES = {"i64", "i1"}


class ParseError(Exception):
    def __init__(
        self,
        message: str,
        *,
        node_id: Optional[int] = None,
        node_kind: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.node_id = node_id
        self.node_kind = node_kind

    def __str__(self) -> str:
        parts = [self.message]
        if self.node_kind is not None:
            parts.append(f"kind={self.node_kind}")
        if self.node_id is not None:
            parts.append(f"id={self.node_id}")
        return " | ".join(parts)


@dataclass
class Node:
    id: int


@dataclass
class VarDecl(Node):
    name: str
    type: Type


class Stmt(Node):
    pass


class Expr(Node):
    type: Type


@dataclass
class Function(Node):
    name: str
    params: List[VarDecl]
    return_type: Type
    body: "Block"

    def to_sexpr(self) -> SExpr:
        return [
            "fn",
            f"@{self.id}",
            self.name,
            [[f"@{p.id}", p.name, p.type] for p in self.params],
            self.return_type,
            self.body.to_sexpr(),
        ]


@dataclass
class Block(Stmt):
    statements: List[Stmt]

    def to_sexpr(self) -> SExpr:
        return ["block", f"@{self.id}"] + [stmt.to_sexpr() for stmt in self.statements]


@dataclass
class Let(Stmt):
    var: VarDecl
    expr: Expr

    def to_sexpr(self) -> SExpr:
        return ["let", f"@{self.id}", [f"@{self.var.id}", self.var.name, self.var.type], self.expr.to_sexpr()]


@dataclass
class Set(Stmt):
    name: str
    expr: Expr

    def to_sexpr(self) -> SExpr:
        return ["set", f"@{self.id}", self.name, self.expr.to_sexpr()]


@dataclass
class Return(Stmt):
    expr: Expr

    def to_sexpr(self) -> SExpr:
        return ["ret", f"@{self.id}", self.expr.to_sexpr()]


@dataclass
class If(Stmt):
    cond: Expr
    then_block: Block
    else_block: Block

    def to_sexpr(self) -> SExpr:
        return ["if", f"@{self.id}", self.cond.to_sexpr(), self.then_block.to_sexpr(), self.else_block.to_sexpr()]


@dataclass
class While(Stmt):
    cond: Expr
    body: Block

    def to_sexpr(self) -> SExpr:
        return ["while", f"@{self.id}", self.cond.to_sexpr(), self.body.to_sexpr()]


@dataclass
class Var(Expr):
    name: str
    annotated_type: Type

    def to_sexpr(self) -> SExpr:
        return ["var", f"@{self.id}", self.name, self.annotated_type]


@dataclass
class Const(Expr):
    value: Union[int, bool]

    def to_sexpr(self) -> SExpr:
        return ["const", f"@{self.id}", self.type, str(int(self.value))]


@dataclass
class Call(Expr):
    func_name: str
    args: List[Expr]

    def to_sexpr(self) -> SExpr:
        return [self.func_name, f"@{self.id}"] + [arg.to_sexpr() for arg in self.args]


Program = List[Function]


def _expect(condition: bool, msg: str, *, node_id: Optional[int] = None, node_kind: Optional[str] = None) -> None:
    if not condition:
        raise ParseError(msg, node_id=node_id, node_kind=node_kind)


def _parse_id(token: str, *, node_kind: Optional[str] = None) -> int:
    _expect(isinstance(token, str) and token.startswith("@"), f"Expected ID token, got {token}", node_kind=node_kind)
    try:
        return int(token[1:])
    except ValueError as exc:
        raise ParseError(f"Invalid ID token: {token}", node_kind=node_kind) from exc


def _parse_type(token: str, *, node_id: Optional[int] = None, node_kind: Optional[str] = None) -> Type:
    _expect(isinstance(token, str), f"Type token must be a string, got {token}", node_id=node_id, node_kind=node_kind)
    _expect(token in VALID_TYPES, f"Unknown type '{token}'", node_id=node_id, node_kind=node_kind)
    return token


def parse_program(sexpr: SExpr) -> Program:
    if isinstance(sexpr, list) and sexpr and sexpr[0] == "fn":
        forms = [sexpr]
    elif isinstance(sexpr, list):
        _expect(len(sexpr) > 0, "Program must contain at least one function", node_kind="program")
        forms = sexpr
    else:
        raise ParseError("Program must be a list or a single function form", node_kind="program")

    functions: Program = []
    for form in forms:
        _expect(isinstance(form, list) and form, f"Unexpected top-level form: {form}", node_kind="program")
        _expect(form[0] == "fn", f"Unknown top-level form: {form[0]}", node_kind="program")
        functions.append(parse_function(form))
    return functions


def parse_function(form: SExpr) -> Function:
    _expect(isinstance(form, list) and len(form) == 6, f"fn form requires 6 elements, got {form}", node_kind="function")
    _, id_token, name, params_sexpr, ret_type, body_sexpr = form
    fid = _parse_id(id_token, node_kind="function")

    _expect(isinstance(name, str) and name, "Function name must be a non-empty symbol", node_id=fid, node_kind="function")
    _expect(isinstance(params_sexpr, list), "Function parameters must be a list", node_id=fid, node_kind="function")

    params: List[VarDecl] = []
    for p in params_sexpr:
        _expect(isinstance(p, list) and len(p) == 3, f"Parameter must be (@id name type), got {p}", node_id=fid, node_kind="function")
        pid_token, pname, ptype = p
        pid = _parse_id(pid_token, node_kind="param")
        _expect(isinstance(pname, str) and pname, "Parameter name must be a non-empty symbol", node_id=pid, node_kind="param")
        params.append(VarDecl(id=pid, name=pname, type=_parse_type(ptype, node_id=pid, node_kind="param")))

    return Function(
        id=fid,
        name=name,
        params=params,
        return_type=_parse_type(ret_type, node_id=fid, node_kind="function"),
        body=parse_block(body_sexpr),
    )


def parse_block(sexpr: SExpr) -> Block:
    _expect(isinstance(sexpr, list) and len(sexpr) >= 2, f"Invalid block form: {sexpr}", node_kind="block")
    _expect(sexpr[0] == "block", f"Expected block, got {sexpr[0]}", node_kind="block")
    _, id_token, *stmts_sexpr = sexpr
    bid = _parse_id(id_token, node_kind="block")
    statements: List[Stmt] = [parse_statement(stmt) for stmt in stmts_sexpr]
    return Block(id=bid, statements=statements)


def parse_statement(sexpr: SExpr) -> Stmt:
    _expect(isinstance(sexpr, list) and sexpr, f"Statement must be a non-empty list, got {sexpr}", node_kind="statement")
    head = sexpr[0]

    if head == "let":
        _expect(len(sexpr) == 4, f"let form must have 4 elements, got {sexpr}", node_kind="let")
        _, id_token, var_sexpr, expr_sexpr = sexpr
        sid = _parse_id(id_token, node_kind="let")
        _expect(isinstance(var_sexpr, list) and len(var_sexpr) == 3, "Variable declaration must be (@id name type)", node_id=sid, node_kind="let")
        var_id_token, var_name, var_type = var_sexpr
        vid = _parse_id(var_id_token, node_kind="var_decl")
        _expect(isinstance(var_name, str) and var_name, "Variable name must be a non-empty symbol", node_id=vid, node_kind="var_decl")
        return Let(
            id=sid,
            var=VarDecl(id=vid, name=var_name, type=_parse_type(var_type, node_id=vid, node_kind="var_decl")),
            expr=parse_expr(expr_sexpr),
        )

    if head == "set":
        _expect(len(sexpr) == 4, f"set form must have 4 elements, got {sexpr}", node_kind="set")
        _, id_token, name, expr_sexpr = sexpr
        sid = _parse_id(id_token, node_kind="set")
        _expect(isinstance(name, str) and name, "set target name must be a non-empty symbol", node_id=sid, node_kind="set")
        return Set(id=sid, name=name, expr=parse_expr(expr_sexpr))

    if head == "ret":
        _expect(len(sexpr) == 3, f"ret form must have 3 elements, got {sexpr}", node_kind="ret")
        _, id_token, expr_sexpr = sexpr
        sid = _parse_id(id_token, node_kind="ret")
        return Return(id=sid, expr=parse_expr(expr_sexpr))

    if head == "if":
        _expect(len(sexpr) == 5, f"if form must have 5 elements, got {sexpr}", node_kind="if")
        _, id_token, cond_sexpr, then_sexpr, else_sexpr = sexpr
        sid = _parse_id(id_token, node_kind="if")
        return If(id=sid, cond=parse_expr(cond_sexpr), then_block=parse_block(then_sexpr), else_block=parse_block(else_sexpr))

    if head == "while":
        _expect(len(sexpr) == 4, f"while form must have 4 elements, got {sexpr}", node_kind="while")
        _, id_token, cond_sexpr, body_sexpr = sexpr
        sid = _parse_id(id_token, node_kind="while")
        return While(id=sid, cond=parse_expr(cond_sexpr), body=parse_block(body_sexpr))

    raise ParseError(f"Unknown statement form: {sexpr}", node_kind="statement")


def parse_expr(sexpr: SExpr) -> Expr:
    _expect(isinstance(sexpr, list) and len(sexpr) >= 2, f"Expression must be a non-empty list form, got {sexpr}", node_kind="expression")
    head = sexpr[0]

    if head == "var":
        _expect(len(sexpr) == 4, f"var form must have 4 elements, got {sexpr}", node_kind="var")
        _, id_token, name, ty = sexpr
        eid = _parse_id(id_token, node_kind="var")
        _expect(isinstance(name, str) and name, "Variable reference must have a non-empty name", node_id=eid, node_kind="var")
        parsed_ty = _parse_type(ty, node_id=eid, node_kind="var")
        var_node = Var(id=eid, name=name, annotated_type=parsed_ty)
        var_node.type = parsed_ty
        return var_node

    if head == "const":
        _expect(len(sexpr) == 4, f"const form must have 4 elements, got {sexpr}", node_kind="const")
        _, id_token, ty, value_token = sexpr
        eid = _parse_id(id_token, node_kind="const")
        parsed_ty = _parse_type(ty, node_id=eid, node_kind="const")

        if parsed_ty == "i64":
            _expect(isinstance(value_token, str), "i64 constant value must be a token", node_id=eid, node_kind="const")
            try:
                value = int(value_token)
            except ValueError as exc:
                raise ParseError(f"Invalid i64 constant value: {value_token}", node_id=eid, node_kind="const") from exc
            const_node = Const(id=eid, value=value)
            const_node.type = "i64"
            return const_node

        _expect(isinstance(value_token, str), "i1 constant value must be a token", node_id=eid, node_kind="const")
        if value_token in ("0", "1"):
            bool_value = value_token == "1"
        elif value_token in ("true", "false"):
            bool_value = value_token == "true"
        else:
            raise ParseError(f"Invalid boolean constant value: {value_token}", node_id=eid, node_kind="const")
        const_node = Const(id=eid, value=bool_value)
        const_node.type = "i1"
        return const_node

    # Generic call expression: (<func> @id <arg>...)
    _expect(isinstance(head, str) and head, f"Call head must be a symbol, got {head}", node_kind="call")
    id_token = sexpr[1]
    eid = _parse_id(id_token, node_kind="call")
    args = [parse_expr(arg) for arg in sexpr[2:]]
    call_node = Call(id=eid, func_name=head, args=args)
    call_node.type = "unknown"
    return call_node


def ast_to_sexpr(program: Program) -> SExpr:
    return [fn.to_sexpr() for fn in program]
