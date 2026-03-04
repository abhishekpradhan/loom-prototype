"""Type checker for the Loom language."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .ast import (
    Program,
    Function,
    VarDecl,
    Block,
    Let,
    Set,
    Return,
    If,
    While,
    Var,
    Const,
    Call,
    Expr,
)


class TypeCheckError(Exception):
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


class TypeEnv:
    def __init__(self, parent: Optional["TypeEnv"] = None) -> None:
        self.parent = parent
        self.vars: Dict[str, str] = {}

    def child(self) -> "TypeEnv":
        return TypeEnv(parent=self)

    def _contains_in_chain(self, name: str) -> bool:
        if name in self.vars:
            return True
        if self.parent is None:
            return False
        return self.parent._contains_in_chain(name)

    def declare(self, var: VarDecl) -> None:
        if self._contains_in_chain(var.name):
            raise TypeCheckError(
                f"Variable '{var.name}' redeclared (shadowing is disallowed)",
                node_id=var.id,
                node_kind="var_decl",
            )
        self.vars[var.name] = var.type

    def lookup(self, name: str, *, node_id: Optional[int], node_kind: str) -> str:
        if name in self.vars:
            return self.vars[name]
        if self.parent is not None:
            return self.parent.lookup(name, node_id=node_id, node_kind=node_kind)
        raise TypeCheckError(f"Variable '{name}' not declared", node_id=node_id, node_kind=node_kind)

    def assign(self, name: str, ty: str, *, node_id: Optional[int], node_kind: str) -> None:
        expected = self.lookup(name, node_id=node_id, node_kind=node_kind)
        if expected != ty:
            raise TypeCheckError(
                f"Type mismatch in assignment to '{name}': expected {expected}, got {ty}",
                node_id=node_id,
                node_kind=node_kind,
            )


@dataclass
class BlockResult:
    always_returns: bool


def get_builtin_signatures() -> Dict[str, Tuple[List[str], str]]:
    return {
        "add_i64": (["i64", "i64"], "i64"),
        "sub_i64": (["i64", "i64"], "i64"),
        "mul_i64": (["i64", "i64"], "i64"),
        "div_i64": (["i64", "i64"], "i64"),
        "lt_i64": (["i64", "i64"], "i1"),
        "gt_i64": (["i64", "i64"], "i1"),
        "print_i64": (["i64"], "i64"),
    }


def build_function_signatures(program: Program) -> Dict[str, Tuple[List[str], str]]:
    signatures: Dict[str, Tuple[List[str], str]] = {}
    signatures.update(get_builtin_signatures())
    for fn in program:
        if fn.name in signatures:
            raise TypeCheckError(f"Function '{fn.name}' redeclared", node_id=fn.id, node_kind="function")
        signatures[fn.name] = ([param.type for param in fn.params], fn.return_type)
    return signatures


def check_program(program: Program) -> None:
    signatures = build_function_signatures(program)
    for fn in program:
        check_function(fn, signatures)


def check_function(fn: Function, signatures: Dict[str, Tuple[List[str], str]]) -> None:
    env = TypeEnv()
    for param in fn.params:
        env.declare(param)

    result = check_block(fn.body, env, signatures, fn.return_type)
    if not result.always_returns:
        raise TypeCheckError(
            f"Function '{fn.name}' does not return on all control-flow paths",
            node_id=fn.id,
            node_kind="function",
        )


def check_block(
    block: Block,
    outer_env: TypeEnv,
    signatures: Dict[str, Tuple[List[str], str]],
    return_type: str,
) -> BlockResult:
    env = outer_env.child()
    always_returns = False

    for stmt in block.statements:
        if always_returns:
            raise TypeCheckError("Unreachable code after terminating statement", node_id=stmt.id, node_kind="statement")

        if isinstance(stmt, Let):
            expr_ty = check_expr(stmt.expr, env, signatures)
            if expr_ty != stmt.var.type:
                raise TypeCheckError(
                    f"Type mismatch in let for '{stmt.var.name}': declared {stmt.var.type}, got {expr_ty}",
                    node_id=stmt.id,
                    node_kind="let",
                )
            env.declare(stmt.var)
            continue

        if isinstance(stmt, Set):
            expr_ty = check_expr(stmt.expr, env, signatures)
            env.assign(stmt.name, expr_ty, node_id=stmt.id, node_kind="set")
            continue

        if isinstance(stmt, Return):
            expr_ty = check_expr(stmt.expr, env, signatures)
            if expr_ty != return_type:
                raise TypeCheckError(
                    f"Return type mismatch: expected {return_type}, got {expr_ty}",
                    node_id=stmt.id,
                    node_kind="ret",
                )
            always_returns = True
            continue

        if isinstance(stmt, If):
            cond_ty = check_expr(stmt.cond, env, signatures)
            if cond_ty != "i1":
                raise TypeCheckError("Condition in if must be i1", node_id=stmt.id, node_kind="if")

            then_result = check_block(stmt.then_block, env, signatures, return_type)
            else_result = check_block(stmt.else_block, env, signatures, return_type)
            if then_result.always_returns and else_result.always_returns:
                always_returns = True
            continue

        if isinstance(stmt, While):
            cond_ty = check_expr(stmt.cond, env, signatures)
            if cond_ty != "i1":
                raise TypeCheckError("Condition in while must be i1", node_id=stmt.id, node_kind="while")
            _ = check_block(stmt.body, env, signatures, return_type)
            continue

        raise TypeCheckError(f"Unknown statement type: {type(stmt)}", node_id=stmt.id, node_kind="statement")

    return BlockResult(always_returns=always_returns)


def check_expr(expr: Expr, env: TypeEnv, signatures: Dict[str, Tuple[List[str], str]]) -> str:
    if isinstance(expr, Var):
        ty = env.lookup(expr.name, node_id=expr.id, node_kind="var")
        if expr.annotated_type != ty:
            raise TypeCheckError(
                f"Variable annotation mismatch for '{expr.name}': expected {ty}, got {expr.annotated_type}",
                node_id=expr.id,
                node_kind="var",
            )
        expr.type = ty
        return ty

    if isinstance(expr, Const):
        return expr.type

    if isinstance(expr, Call):
        arg_types: List[str] = [check_expr(arg, env, signatures) for arg in expr.args]
        if expr.func_name not in signatures:
            raise TypeCheckError(
                f"Call to unknown function or builtin: {expr.func_name}",
                node_id=expr.id,
                node_kind="call",
            )
        param_types, ret_ty = signatures[expr.func_name]
        if len(param_types) != len(arg_types):
            raise TypeCheckError(
                f"Function '{expr.func_name}' expects {len(param_types)} arguments, got {len(arg_types)}",
                node_id=expr.id,
                node_kind="call",
            )

        for idx, (expected, got) in enumerate(zip(param_types, arg_types)):
            if expected != got:
                raise TypeCheckError(
                    f"Type mismatch in argument {idx} of '{expr.func_name}': expected {expected}, got {got}",
                    node_id=expr.id,
                    node_kind="call",
                )

        expr.type = ret_ty
        return ret_ty

    raise TypeCheckError(f"Unknown expression type: {type(expr)}", node_id=getattr(expr, "id", None), node_kind="expr")
