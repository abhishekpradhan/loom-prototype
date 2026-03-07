"""Structured patching for Loom programs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from . import ast
from .sexpr import parse_sexpr, sexpr_to_string

SUPPORTED_PATCH_VERSION = "1"
SUPPORTED_OPS = {"replace", "delete", "insert_before", "insert_after"}
SUPPORTED_TARGET_KINDS = {"statement", "expression"}
SUPPORTED_PATCH_MODES = {"partial", "atomic"}
DEFAULT_PATCH_MODE = "partial"

PATCH_SCHEMA_ERROR = "PATCH_SCHEMA_ERROR"
PATCH_UNSUPPORTED_VERSION = "PATCH_UNSUPPORTED_VERSION"
PATCH_TARGET_NOT_FOUND = "PATCH_TARGET_NOT_FOUND"
PATCH_TARGET_KIND_MISMATCH = "PATCH_TARGET_KIND_MISMATCH"
PATCH_TARGET_NOT_UNIQUE = "PATCH_TARGET_NOT_UNIQUE"
PATCH_EXPECTED_HASH_MISMATCH = "PATCH_EXPECTED_HASH_MISMATCH"
PATCH_OPERATION_NOT_APPLIED = "PATCH_OPERATION_NOT_APPLIED"
PATCH_INVALID_FRAGMENT = "PATCH_INVALID_FRAGMENT"


class PatchError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "PATCH_ERROR",
        node_id: Optional[int] = None,
        node_kind: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.node_id = node_id
        self.node_kind = node_kind

    def __str__(self) -> str:
        parts = [self.message]
        if self.node_kind is not None:
            parts.append(f"kind={self.node_kind}")
        if self.node_id is not None:
            parts.append(f"id={self.node_id}")
        return " | ".join(parts)


@dataclass(frozen=True)
class PatchOperation:
    op: str
    target_id: int
    target_kind: str
    fragment: Optional[str] = None
    position: Optional[int] = None
    expected_hash: Optional[str] = None


@dataclass(frozen=True)
class PatchDocument:
    version: str
    mode: str
    operations: List[PatchOperation]


@dataclass(frozen=True)
class PatchIssue:
    index: int
    op: str
    target_id: int
    target_kind: str
    code: str
    message: str


@dataclass(frozen=True)
class PatchResult:
    program: ast.Program
    applied_ops: int
    skipped_ops: int
    errors: List[PatchIssue]
    apply_mode: str
    committed: bool


@dataclass(frozen=True)
class NodeRef:
    kind: str
    node: Any


def patch_document_from_dict(raw: dict) -> PatchDocument:
    if not isinstance(raw, dict):
        raise PatchError("Patch document must be an object", code=PATCH_SCHEMA_ERROR)

    version = raw.get("version")
    if version != SUPPORTED_PATCH_VERSION:
        raise PatchError(
            f"Unsupported patch document version '{version}'",
            code=PATCH_UNSUPPORTED_VERSION,
        )

    mode = raw.get("mode", DEFAULT_PATCH_MODE)
    if not isinstance(mode, str) or mode not in SUPPORTED_PATCH_MODES:
        raise PatchError(f"Unsupported patch mode '{mode}'", code=PATCH_SCHEMA_ERROR)

    raw_ops = raw.get("operations")
    if not isinstance(raw_ops, list):
        raise PatchError("Patch document 'operations' must be a list", code=PATCH_SCHEMA_ERROR)

    ops: List[PatchOperation] = []
    for idx, item in enumerate(raw_ops):
        ops.append(_operation_from_dict(item, idx))

    return PatchDocument(version=version, mode=mode, operations=ops)


def patch_document_from_json(raw: str) -> PatchDocument:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PatchError(f"Invalid JSON patch document: {exc}", code=PATCH_SCHEMA_ERROR) from exc
    return patch_document_from_dict(payload)


def apply_patch_document(program: ast.Program, patch_doc: PatchDocument, *, mode: Optional[str] = None) -> PatchResult:
    apply_mode = mode or patch_doc.mode
    if not isinstance(apply_mode, str) or apply_mode not in SUPPORTED_PATCH_MODES:
        raise PatchError(f"Unsupported patch mode '{apply_mode}'", code=PATCH_SCHEMA_ERROR)

    if apply_mode == "atomic":
        return _apply_patch_document_atomic(program, patch_doc.operations)
    return _apply_patch_document_partial(program, patch_doc.operations)


def _apply_patch_document_partial(program: ast.Program, operations: List[PatchOperation]) -> PatchResult:
    working_program = list(program)
    applied_ops = 0
    skipped_ops = 0
    errors: List[PatchIssue] = []

    for index, op in enumerate(operations):
        try:
            working_program = _apply_single_operation(working_program, op)
            applied_ops += 1
        except PatchError as exc:
            skipped_ops += 1
            errors.append(
                PatchIssue(
                    index=index,
                    op=op.op,
                    target_id=op.target_id,
                    target_kind=op.target_kind,
                    code=exc.code,
                    message=str(exc),
                )
            )

    return PatchResult(
        program=working_program,
        applied_ops=applied_ops,
        skipped_ops=skipped_ops,
        errors=errors,
        apply_mode="partial",
        committed=True,
    )


def _apply_patch_document_atomic(program: ast.Program, operations: List[PatchOperation]) -> PatchResult:
    working_program = list(program)

    for index, op in enumerate(operations):
        try:
            working_program = _apply_single_operation(working_program, op)
        except PatchError as exc:
            return PatchResult(
                program=list(program),
                applied_ops=0,
                skipped_ops=len(operations),
                errors=[
                    PatchIssue(
                        index=index,
                        op=op.op,
                        target_id=op.target_id,
                        target_kind=op.target_kind,
                        code=exc.code,
                        message=str(exc),
                    )
                ],
                apply_mode="atomic",
                committed=False,
            )

    return PatchResult(
        program=working_program,
        applied_ops=len(operations),
        skipped_ops=0,
        errors=[],
        apply_mode="atomic",
        committed=True,
    )


def _operation_from_dict(raw: Any, idx: int) -> PatchOperation:
    if not isinstance(raw, dict):
        raise PatchError(f"Operation at index {idx} must be an object", code=PATCH_SCHEMA_ERROR)

    op = raw.get("op")
    target_id = raw.get("target_id")
    target_kind = raw.get("target_kind")
    fragment = raw.get("fragment")
    position = raw.get("position")
    expected_hash = raw.get("expected_hash")

    if op not in SUPPORTED_OPS:
        raise PatchError(f"Unsupported patch op '{op}' at index {idx}", code=PATCH_SCHEMA_ERROR)

    if not isinstance(target_id, int):
        raise PatchError(
            f"Operation at index {idx} has invalid target_id '{target_id}'",
            code=PATCH_SCHEMA_ERROR,
        )

    if target_kind not in SUPPORTED_TARGET_KINDS:
        raise PatchError(
            f"Unsupported target_kind '{target_kind}' at index {idx}",
            code=PATCH_SCHEMA_ERROR,
        )

    if position is not None and not isinstance(position, int):
        raise PatchError(f"Operation at index {idx} has non-integer position", code=PATCH_SCHEMA_ERROR)

    if expected_hash is not None and not isinstance(expected_hash, str):
        raise PatchError(f"Operation at index {idx} has non-string expected_hash", code=PATCH_SCHEMA_ERROR)

    if op in {"replace", "insert_before", "insert_after"}:
        if not isinstance(fragment, str) or not fragment.strip():
            raise PatchError(
                f"Operation '{op}' at index {idx} requires non-empty 'fragment'",
                code=PATCH_SCHEMA_ERROR,
            )

    if op == "delete" and fragment is not None:
        raise PatchError(
            f"Operation 'delete' at index {idx} does not accept 'fragment'",
            code=PATCH_SCHEMA_ERROR,
        )

    if target_kind == "expression" and op != "replace":
        raise PatchError("Expression targets only support 'replace'", code=PATCH_SCHEMA_ERROR)

    if target_kind == "expression" and position is not None:
        raise PatchError("Expression operations do not support 'position'", code=PATCH_SCHEMA_ERROR)

    if op in {"replace", "delete"} and position is not None:
        raise PatchError(f"Operation '{op}' at index {idx} does not accept 'position'", code=PATCH_SCHEMA_ERROR)

    if op in {"insert_before", "insert_after"} and position is not None and position < 0:
        raise PatchError(f"Operation '{op}' at index {idx} requires non-negative 'position'", code=PATCH_SCHEMA_ERROR)

    if target_kind == "statement" and op == "replace" and not isinstance(fragment, str):
        raise PatchError("Statement replace operation requires statement fragment", code=PATCH_SCHEMA_ERROR)

    return PatchOperation(
        op=op,
        target_id=target_id,
        target_kind=target_kind,
        fragment=fragment,
        position=position,
        expected_hash=expected_hash,
    )


def _apply_single_operation(program: ast.Program, op: PatchOperation) -> ast.Program:
    matches = _collect_node_refs(program, op.target_id)
    if not matches:
        raise PatchError(
            "Target ID not found",
            code=PATCH_TARGET_NOT_FOUND,
            node_id=op.target_id,
            node_kind=op.target_kind,
        )

    kinds = sorted({m.kind for m in matches})
    if op.target_kind not in kinds:
        raise PatchError(
            f"Target kind mismatch: id exists as {kinds}, not as {op.target_kind}",
            code=PATCH_TARGET_KIND_MISMATCH,
            node_id=op.target_id,
            node_kind=op.target_kind,
        )

    same_kind = [m for m in matches if m.kind == op.target_kind]
    if len(same_kind) != 1:
        raise PatchError(
            f"Target is not unique for kind '{op.target_kind}' (matches={len(same_kind)})",
            code=PATCH_TARGET_NOT_UNIQUE,
            node_id=op.target_id,
            node_kind=op.target_kind,
        )

    target_ref = same_kind[0]
    if op.expected_hash is not None:
        actual_hash = _hash_node(target_ref)
        if actual_hash != op.expected_hash:
            raise PatchError(
                f"expected_hash mismatch: expected {op.expected_hash}, got {actual_hash}",
                code=PATCH_EXPECTED_HASH_MISMATCH,
                node_id=op.target_id,
                node_kind=op.target_kind,
            )

    if op.target_kind == "statement":
        return _apply_statement_operation(program, op)

    if op.target_kind == "expression":
        return _apply_expression_replace(program, op)

    raise PatchError(
        f"Unsupported target kind '{op.target_kind}'",
        code=PATCH_SCHEMA_ERROR,
        node_id=op.target_id,
        node_kind=op.target_kind,
    )


def _apply_statement_operation(program: ast.Program, op: PatchOperation) -> ast.Program:
    replacement_stmt = _parse_statement_fragment(op.fragment) if op.op in {"replace", "insert_before", "insert_after"} else None

    changed = False
    new_program: ast.Program = []

    for fn in program:
        new_body, applied_here = _apply_stmt_op_block(fn.body, op, replacement_stmt)
        changed = changed or applied_here
        new_program.append(ast.Function(id=fn.id, name=fn.name, params=fn.params, return_type=fn.return_type, body=new_body))

    if not changed:
        raise PatchError(
            "Statement target not applied",
            code=PATCH_OPERATION_NOT_APPLIED,
            node_id=op.target_id,
            node_kind="statement",
        )

    return new_program


def _apply_stmt_op_block(block: ast.Block, op: PatchOperation, replacement_stmt: Optional[ast.Stmt]) -> Tuple[ast.Block, bool]:
    target_index = next((idx for idx, stmt in enumerate(block.statements) if stmt.id == op.target_id), None)
    if target_index is not None:
        new_statements = list(block.statements)
        if op.op == "replace":
            new_statements[target_index] = replacement_stmt
        elif op.op == "delete":
            del new_statements[target_index]
        elif op.op == "insert_before":
            offset = op.position or 0
            insert_index = max(0, target_index - offset)
            new_statements.insert(insert_index, replacement_stmt)
        elif op.op == "insert_after":
            offset = op.position or 0
            insert_index = min(len(new_statements), target_index + 1 + offset)
            new_statements.insert(insert_index, replacement_stmt)
        else:
            raise PatchError(
                f"Unsupported statement op '{op.op}'",
                code=PATCH_SCHEMA_ERROR,
                node_id=op.target_id,
                node_kind="statement",
            )
        return ast.Block(id=block.id, statements=new_statements), True

    applied = False
    new_statements: List[ast.Stmt] = []
    for stmt in block.statements:
        rewritten_stmt, child_applied = _apply_stmt_op_stmt(stmt, op, replacement_stmt)
        applied = applied or child_applied
        new_statements.append(rewritten_stmt)

    return ast.Block(id=block.id, statements=new_statements), applied


def _apply_stmt_op_stmt(stmt: ast.Stmt, op: PatchOperation, replacement_stmt: Optional[ast.Stmt]) -> Tuple[ast.Stmt, bool]:
    if isinstance(stmt, ast.If):
        new_then, applied_then = _apply_stmt_op_block(stmt.then_block, op, replacement_stmt)
        new_else, applied_else = _apply_stmt_op_block(stmt.else_block, op, replacement_stmt)
        return (
            ast.If(id=stmt.id, cond=stmt.cond, then_block=new_then, else_block=new_else),
            applied_then or applied_else,
        )

    if isinstance(stmt, ast.While):
        new_body, applied_body = _apply_stmt_op_block(stmt.body, op, replacement_stmt)
        return ast.While(id=stmt.id, cond=stmt.cond, body=new_body), applied_body

    return stmt, False


def _apply_expression_replace(program: ast.Program, op: PatchOperation) -> ast.Program:
    replacement_expr = _parse_expression_fragment(op.fragment)

    changed = False
    new_program: ast.Program = []

    for fn in program:
        new_body, applied_here = _replace_expr_in_block(fn.body, op.target_id, replacement_expr)
        changed = changed or applied_here
        new_program.append(ast.Function(id=fn.id, name=fn.name, params=fn.params, return_type=fn.return_type, body=new_body))

    if not changed:
        raise PatchError(
            "Expression target not applied",
            code=PATCH_OPERATION_NOT_APPLIED,
            node_id=op.target_id,
            node_kind="expression",
        )

    return new_program


def _replace_expr_in_block(block: ast.Block, target_id: int, replacement: ast.Expr) -> Tuple[ast.Block, bool]:
    applied = False
    new_statements: List[ast.Stmt] = []

    for stmt in block.statements:
        new_stmt, stmt_applied = _replace_expr_in_stmt(stmt, target_id, replacement)
        applied = applied or stmt_applied
        new_statements.append(new_stmt)

    return ast.Block(id=block.id, statements=new_statements), applied


def _replace_expr_in_stmt(stmt: ast.Stmt, target_id: int, replacement: ast.Expr) -> Tuple[ast.Stmt, bool]:
    if isinstance(stmt, ast.Let):
        new_expr, applied = _replace_expr_in_expr(stmt.expr, target_id, replacement)
        return ast.Let(id=stmt.id, var=stmt.var, expr=new_expr), applied

    if isinstance(stmt, ast.Set):
        new_expr, applied = _replace_expr_in_expr(stmt.expr, target_id, replacement)
        return ast.Set(id=stmt.id, name=stmt.name, expr=new_expr), applied

    if isinstance(stmt, ast.Return):
        new_expr, applied = _replace_expr_in_expr(stmt.expr, target_id, replacement)
        return ast.Return(id=stmt.id, expr=new_expr), applied

    if isinstance(stmt, ast.If):
        new_cond, applied_cond = _replace_expr_in_expr(stmt.cond, target_id, replacement)
        new_then, applied_then = _replace_expr_in_block(stmt.then_block, target_id, replacement)
        new_else, applied_else = _replace_expr_in_block(stmt.else_block, target_id, replacement)
        return (
            ast.If(id=stmt.id, cond=new_cond, then_block=new_then, else_block=new_else),
            applied_cond or applied_then or applied_else,
        )

    if isinstance(stmt, ast.While):
        new_cond, applied_cond = _replace_expr_in_expr(stmt.cond, target_id, replacement)
        new_body, applied_body = _replace_expr_in_block(stmt.body, target_id, replacement)
        return ast.While(id=stmt.id, cond=new_cond, body=new_body), applied_cond or applied_body

    return stmt, False


def _replace_expr_in_expr(expr: ast.Expr, target_id: int, replacement: ast.Expr) -> Tuple[ast.Expr, bool]:
    if expr.id == target_id:
        return replacement, True

    if isinstance(expr, ast.Call):
        applied = False
        new_args: List[ast.Expr] = []
        for arg in expr.args:
            new_arg, arg_applied = _replace_expr_in_expr(arg, target_id, replacement)
            new_args.append(new_arg)
            applied = applied or arg_applied
        new_call = ast.Call(id=expr.id, func_name=expr.func_name, args=new_args)
        new_call.type = expr.type
        return new_call, applied

    return expr, False


def _collect_node_refs(program: ast.Program, target_id: int) -> List[NodeRef]:
    refs: List[NodeRef] = []

    for fn in program:
        if fn.id == target_id:
            refs.append(NodeRef(kind="function", node=fn))

        for param in fn.params:
            if param.id == target_id:
                refs.append(NodeRef(kind="var_decl", node=param))

        refs.extend(_collect_from_block(fn.body, target_id))

    return refs


def _collect_from_block(block: ast.Block, target_id: int) -> List[NodeRef]:
    refs: List[NodeRef] = []
    if block.id == target_id:
        refs.append(NodeRef(kind="block", node=block))

    for stmt in block.statements:
        if stmt.id == target_id:
            refs.append(NodeRef(kind="statement", node=stmt))

        if isinstance(stmt, ast.Let):
            if stmt.var.id == target_id:
                refs.append(NodeRef(kind="var_decl", node=stmt.var))
            refs.extend(_collect_from_expr(stmt.expr, target_id))
        elif isinstance(stmt, ast.Set):
            refs.extend(_collect_from_expr(stmt.expr, target_id))
        elif isinstance(stmt, ast.Return):
            refs.extend(_collect_from_expr(stmt.expr, target_id))
        elif isinstance(stmt, ast.If):
            refs.extend(_collect_from_expr(stmt.cond, target_id))
            refs.extend(_collect_from_block(stmt.then_block, target_id))
            refs.extend(_collect_from_block(stmt.else_block, target_id))
        elif isinstance(stmt, ast.While):
            refs.extend(_collect_from_expr(stmt.cond, target_id))
            refs.extend(_collect_from_block(stmt.body, target_id))

    return refs


def _collect_from_expr(expr: ast.Expr, target_id: int) -> List[NodeRef]:
    refs: List[NodeRef] = []
    if expr.id == target_id:
        refs.append(NodeRef(kind="expression", node=expr))

    if isinstance(expr, ast.Call):
        for arg in expr.args:
            refs.extend(_collect_from_expr(arg, target_id))

    return refs


def _hash_node(ref: NodeRef) -> str:
    node_repr = _node_to_canonical_string(ref)
    return hashlib.sha256(node_repr.encode("utf-8")).hexdigest()


def _node_to_canonical_string(ref: NodeRef) -> str:
    node = ref.node
    if ref.kind in {"function", "block", "statement", "expression"}:
        return sexpr_to_string(node.to_sexpr())
    if ref.kind == "var_decl":
        return sexpr_to_string([f"@{node.id}", node.name, node.type])
    raise PatchError(f"Unsupported node kind for hashing: {ref.kind}", code=PATCH_SCHEMA_ERROR)


def _parse_statement_fragment(fragment: Optional[str]) -> ast.Stmt:
    if fragment is None:
        raise PatchError(
            "Statement operation requires a fragment",
            code=PATCH_INVALID_FRAGMENT,
            node_kind="statement",
        )
    try:
        return ast.parse_statement(parse_sexpr(fragment))
    except Exception as exc:
        raise PatchError(
            f"Failed to parse statement fragment: {exc}",
            code=PATCH_INVALID_FRAGMENT,
            node_kind="statement",
        ) from exc


def _parse_expression_fragment(fragment: Optional[str]) -> ast.Expr:
    if fragment is None:
        raise PatchError(
            "Expression operation requires a fragment",
            code=PATCH_INVALID_FRAGMENT,
            node_kind="expression",
        )
    try:
        return ast.parse_expr(parse_sexpr(fragment))
    except Exception as exc:
        raise PatchError(
            f"Failed to parse expression fragment: {exc}",
            code=PATCH_INVALID_FRAGMENT,
            node_kind="expression",
        ) from exc
