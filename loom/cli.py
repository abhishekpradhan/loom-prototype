"""Command-line interface for Loom."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import ast, codegen, patch, sexpr, type_checker

SCHEMA_VERSION = "1"

PARSE_ERROR = "PARSE_ERROR"
TYPECHECK_ERROR = "TYPECHECK_ERROR"
CODEGEN_ERROR = "CODEGEN_ERROR"
CLI_USAGE_ERROR = "CLI_USAGE_ERROR"
IO_ERROR = "IO_ERROR"
INTERNAL_ERROR = "INTERNAL_ERROR"
PATCH_APPLY_FAILED = "PATCH_APPLY_FAILED"


@dataclass(frozen=True)
class CommandResult:
    command: str
    data: Dict[str, Any]


@dataclass(frozen=True)
class CLIIssue:
    code: str
    message: str
    node_id: Optional[int] = None
    node_kind: Optional[str] = None
    op_index: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "code": self.code,
            "message": self.message,
        }
        if self.node_id is not None:
            data["node_id"] = self.node_id
        if self.node_kind is not None:
            data["node_kind"] = self.node_kind
        if self.op_index is not None:
            data["op_index"] = self.op_index
        return data


class CLIExecutionError(Exception):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        exit_code: int = 1,
        node_id: Optional[int] = None,
        node_kind: Optional[str] = None,
        op_index: Optional[int] = None,
        issues: Optional[List[CLIIssue]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.node_id = node_id
        self.node_kind = node_kind
        self.op_index = op_index
        self.issues = issues or []
        self.data = data or {}


class LoomArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # pragma: no cover - exercised via CLI behavior tests
        raise CLIExecutionError(code=CLI_USAGE_ERROR, message=message, exit_code=1)


def _emit_json(payload: Dict[str, Any]) -> None:
    print(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True))


def _success_payload(command: str, data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "ok": True,
        "command": command,
        "schema_version": SCHEMA_VERSION,
        "data": data,
        "errors": [],
    }


def _failure_payload(command: str, data: Dict[str, Any], issues: List[CLIIssue]) -> Dict[str, Any]:
    sorted_issues = sorted(
        issues,
        key=lambda issue: (
            issue.op_index if issue.op_index is not None else -1,
            issue.code,
            issue.message,
            issue.node_kind or "",
            issue.node_id if issue.node_id is not None else -1,
        ),
    )
    return {
        "ok": False,
        "command": command,
        "schema_version": SCHEMA_VERSION,
        "data": data,
        "errors": [issue.to_dict() for issue in sorted_issues],
    }


def _load_program(path: Path) -> ast.Program:
    source = path.read_text(encoding="utf-8")
    sx = sexpr.parse_sexpr(source)
    return ast.parse_program(sx)


def _coerce_arg(raw: str, expected_type: str) -> object:
    if expected_type == "i64":
        try:
            return int(raw)
        except ValueError as exc:
            raise CLIExecutionError(code=CLI_USAGE_ERROR, message=f"Invalid i64 argument '{raw}'", exit_code=1) from exc
    if expected_type == "i1":
        if raw in {"1", "true", "True"}:
            return True
        if raw in {"0", "false", "False"}:
            return False
        raise CLIExecutionError(code=CLI_USAGE_ERROR, message=f"Invalid i1 argument '{raw}'", exit_code=1)
    raise CLIExecutionError(code=CLI_USAGE_ERROR, message=f"Unsupported argument type '{expected_type}'", exit_code=1)


def _normalize_llvm_ir(ir_text: str) -> str:
    lines = []
    for line in ir_text.splitlines():
        if line.startswith("target triple =") or line.startswith("target datalayout ="):
            continue
        lines.append(line)
    return "\n".join(lines)


def _cmd_check(args: argparse.Namespace) -> CommandResult:
    program = _load_program(Path(args.file))
    type_checker.check_program(program)
    return CommandResult(command="check", data={"status": "ok"})


def _cmd_run(args: argparse.Namespace) -> CommandResult:
    program = _load_program(Path(args.file))
    type_checker.check_program(program)
    funcs = codegen.compile_program(program)

    if args.fn not in funcs:
        raise CLIExecutionError(code=CLI_USAGE_ERROR, message=f"Function '{args.fn}' not found in program", exit_code=1)

    fn_sig = next((fn for fn in program if fn.name == args.fn), None)
    if fn_sig is None:
        raise CLIExecutionError(code=CLI_USAGE_ERROR, message=f"Function '{args.fn}' is not a user-defined function", exit_code=1)

    if len(args.args) != len(fn_sig.params):
        raise CLIExecutionError(
            code=CLI_USAGE_ERROR,
            message=f"Function '{args.fn}' expects {len(fn_sig.params)} args, got {len(args.args)}",
            exit_code=1,
        )

    parsed_args = [_coerce_arg(raw, param.type) for raw, param in zip(args.args, fn_sig.params)]
    result = funcs[args.fn](*parsed_args)

    return CommandResult(
        command="run",
        data={"function": args.fn, "result": result},
    )


def _cmd_compile(args: argparse.Namespace) -> CommandResult:
    program = _load_program(Path(args.file))
    type_checker.check_program(program)

    if args.emit == "llvm-ir":
        llvm_ir = _normalize_llvm_ir(codegen.generate_llvm_ir(program))
        return CommandResult(command="compile", data={"emit": "llvm-ir", "llvm_ir": llvm_ir})

    return CommandResult(command="compile", data={"emit": "none"})


def _patch_issues_from_result(result: patch.PatchResult) -> List[CLIIssue]:
    issues: List[CLIIssue] = []
    for issue in result.errors:
        issues.append(
            CLIIssue(
                code=issue.code,
                message=issue.message,
                node_id=issue.target_id,
                node_kind=issue.target_kind,
                op_index=issue.index,
            )
        )
    return issues


def _cmd_patch(args: argparse.Namespace) -> CommandResult:
    program = _load_program(Path(args.file))
    patch_doc = patch.patch_document_from_json(Path(args.patch).read_text(encoding="utf-8"))
    apply_mode = "atomic" if args.atomic else patch_doc.mode

    result = patch.apply_patch_document(program, patch_doc, mode=apply_mode)
    if result.errors:
        raise CLIExecutionError(
            code=PATCH_APPLY_FAILED,
            message="Patch application failed",
            exit_code=1,
            issues=_patch_issues_from_result(result),
            data={"apply_mode": result.apply_mode, "committed": result.committed},
        )

    Path(args.out).write_text(sexpr.sexpr_to_string(ast.ast_to_sexpr(result.program)) + "\n", encoding="utf-8")

    return CommandResult(
        command="patch",
        data={
            "applied_ops": result.applied_ops,
            "skipped_ops": result.skipped_ops,
            "output_path": str(args.out),
            "apply_mode": result.apply_mode,
            "committed": result.committed,
        },
    )


def _cmd_validate(args: argparse.Namespace) -> CommandResult:
    program = _load_program(Path(args.file))
    patch_doc = patch.patch_document_from_json(Path(args.patch).read_text(encoding="utf-8"))
    apply_mode = "atomic" if args.atomic else patch_doc.mode

    result = patch.apply_patch_document(program, patch_doc, mode=apply_mode)

    typecheck_ok: Optional[bool] = None
    if args.typecheck and not result.errors:
        type_checker.check_program(result.program)
        typecheck_ok = True

    if result.errors:
        raise CLIExecutionError(
            code=PATCH_APPLY_FAILED,
            message="Patch validation failed",
            exit_code=1,
            issues=_patch_issues_from_result(result),
            data={"apply_mode": result.apply_mode, "committed": result.committed},
        )

    return CommandResult(
        command="validate",
        data={
            "applied_ops": result.applied_ops,
            "skipped_ops": result.skipped_ops,
            "typecheck_requested": bool(args.typecheck),
            "typecheck_ok": typecheck_ok,
            "apply_mode": result.apply_mode,
            "committed": result.committed,
        },
    )


def build_parser() -> argparse.ArgumentParser:
    parser = LoomArgumentParser(prog="loom", description="Loom language toolchain")

    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="Type-check a Loom source file")
    check_parser.add_argument("file", help="Path to .loom source")
    check_parser.set_defaults(func=_cmd_check)

    run_parser = subparsers.add_parser("run", help="Compile and run a function")
    run_parser.add_argument("file", help="Path to .loom source")
    run_parser.add_argument("--fn", required=True, help="Function name to invoke")
    run_parser.add_argument("--args", nargs="*", default=[], help="Function arguments")
    run_parser.set_defaults(func=_cmd_run)

    compile_parser = subparsers.add_parser("compile", help="Compile Loom source")
    compile_parser.add_argument("file", help="Path to .loom source")
    compile_parser.add_argument("--emit", choices=["none", "llvm-ir"], default="none")
    compile_parser.set_defaults(func=_cmd_compile)

    patch_parser = subparsers.add_parser("patch", help="Apply JSON patch document")
    patch_parser.add_argument("file", help="Path to .loom source")
    patch_parser.add_argument("--patch", required=True, help="Path to JSON patch document")
    patch_parser.add_argument("--out", required=True, help="Output path for patched source")
    patch_parser.add_argument("--atomic", action="store_true", help="Apply patch in atomic all-or-nothing mode")
    patch_parser.set_defaults(func=_cmd_patch)

    validate_parser = subparsers.add_parser("validate", help="Validate a patch against source without writing output")
    validate_parser.add_argument("file", help="Path to .loom source")
    validate_parser.add_argument("--patch", required=True, help="Path to JSON patch document")
    validate_parser.add_argument("--typecheck", action="store_true", help="Type-check the patched program if patch validation succeeds")
    validate_parser.add_argument("--atomic", action="store_true", help="Apply validation in atomic all-or-nothing mode")
    validate_parser.set_defaults(func=_cmd_validate)

    return parser


def _map_exception(exc: Exception) -> CLIExecutionError:
    if isinstance(exc, CLIExecutionError):
        return exc
    if isinstance(exc, (ast.ParseError, ValueError)):
        return CLIExecutionError(
            code=PARSE_ERROR,
            message=str(exc),
            exit_code=1,
            node_id=getattr(exc, "node_id", None),
            node_kind=getattr(exc, "node_kind", None),
        )
    if isinstance(exc, type_checker.TypeCheckError):
        return CLIExecutionError(
            code=TYPECHECK_ERROR,
            message=str(exc),
            exit_code=1,
            node_id=getattr(exc, "node_id", None),
            node_kind=getattr(exc, "node_kind", None),
        )
    if isinstance(exc, codegen.CodeGenError):
        return CLIExecutionError(
            code=CODEGEN_ERROR,
            message=str(exc),
            exit_code=1,
            node_id=getattr(exc, "node_id", None),
            node_kind=getattr(exc, "node_kind", None),
        )
    if isinstance(exc, patch.PatchError):
        return CLIExecutionError(
            code=getattr(exc, "code", patch.PATCH_SCHEMA_ERROR),
            message=str(exc),
            exit_code=1,
            node_id=getattr(exc, "node_id", None),
            node_kind=getattr(exc, "node_kind", None),
        )
    if isinstance(exc, FileNotFoundError):
        return CLIExecutionError(code=IO_ERROR, message="Input file not found", exit_code=1)
    if isinstance(exc, OSError):
        return CLIExecutionError(code=IO_ERROR, message="I/O error", exit_code=1)
    return CLIExecutionError(code=INTERNAL_ERROR, message="Internal error", exit_code=2)


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()

    try:
        args = parser.parse_args(argv)
        result = args.func(args)
        payload = _success_payload(result.command, result.data)
        _emit_json(payload)
        return 0
    except Exception as exc:  # pragma: no cover - handled by CLI behavior tests
        mapped = _map_exception(exc)
        issues = mapped.issues or [
            CLIIssue(
                code=mapped.code,
                message=mapped.message,
                node_id=mapped.node_id,
                node_kind=mapped.node_kind,
                op_index=mapped.op_index,
            )
        ]

        command = "cli"
        if "args" in locals() and getattr(args, "command", None):
            command = str(args.command)

        _emit_json(_failure_payload(command, mapped.data, issues))
        return mapped.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
