"""LLVM code generator and JIT compiler for Loom."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from llvmlite import binding, ir

from .ast import (
    Block,
    Call,
    Const,
    Expr,
    Function,
    If,
    Let,
    Program,
    Return,
    Set,
    Var,
    While,
)


class CodeGenError(Exception):
    def __init__(self, message: str, *, node_id: Optional[int] = None, node_kind: Optional[str] = None) -> None:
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


class CodegenEnv:
    def __init__(self, parent: Optional["CodegenEnv"] = None) -> None:
        self.parent = parent
        self.locals: Dict[str, ir.AllocaInstr] = {}

    def child(self) -> "CodegenEnv":
        return CodegenEnv(parent=self)

    def _contains_in_chain(self, name: str) -> bool:
        if name in self.locals:
            return True
        if self.parent is None:
            return False
        return self.parent._contains_in_chain(name)

    def declare(self, name: str, ptr: ir.AllocaInstr, *, node_id: Optional[int] = None) -> None:
        if self._contains_in_chain(name):
            raise CodeGenError(
                f"Variable '{name}' redeclared (shadowing is disallowed)",
                node_id=node_id,
                node_kind="var_decl",
            )
        self.locals[name] = ptr

    def resolve(self, name: str, *, node_id: Optional[int], node_kind: str) -> ir.AllocaInstr:
        if name in self.locals:
            return self.locals[name]
        if self.parent is not None:
            return self.parent.resolve(name, node_id=node_id, node_kind=node_kind)
        raise CodeGenError(f"Use of undeclared variable '{name}'", node_id=node_id, node_kind=node_kind)


@dataclass
class LoweredProgram:
    module_ir: str
    llvm_functions: Dict[str, ir.Function]


class Compiler:
    def __init__(self) -> None:
        binding.initialize_native_target()
        binding.initialize_native_asmprinter()

        self.module = ir.Module(name="loom_module")
        default_triple = binding.get_default_triple()
        target = binding.Target.from_triple(default_triple)
        self.target_machine = target.create_target_machine()
        self.module.triple = default_triple
        self.module.data_layout = self.target_machine.target_data

        self.printf_func: Optional[ir.Function] = None
        self.fmt_int_global: Optional[ir.GlobalVariable] = None

    def compile(self, program: Program) -> Dict[str, Callable]:
        lowered = self._lower_program(program)

        mod = binding.parse_assembly(lowered.module_ir)
        mod.verify()

        engine = binding.create_mcjit_compiler(mod, self.target_machine)
        engine.finalize_object()

        python_funcs: Dict[str, Callable] = {}
        import ctypes

        for name, llvm_fn in lowered.llvm_functions.items():
            addr = engine.get_function_address(name)
            ret_ty = self._ctypes_type_for_int(llvm_fn.function_type.return_type, fn_name=name, role="return")
            arg_types = [self._ctypes_type_for_int(arg_ty, fn_name=name, role="argument") for arg_ty in llvm_fn.function_type.args]
            cfunctype = ctypes.CFUNCTYPE(ret_ty, *arg_types)
            pyfn = cfunctype(addr)
            pyfn._engine = engine  # type: ignore[attr-defined]
            python_funcs[name] = pyfn

        return python_funcs

    def emit_llvm_ir(self, program: Program) -> str:
        return self._lower_program(program).module_ir

    def _lower_program(self, program: Program) -> LoweredProgram:
        func_map: Dict[str, ir.Function] = {}

        for fn in program:
            func_type = ir.FunctionType(self._llvm_type(fn.return_type), [self._llvm_type(p.type) for p in fn.params])
            func_map[fn.name] = ir.Function(self.module, func_type, name=fn.name)

        for fn in program:
            self._compile_function(fn, func_map[fn.name], func_map)

        return LoweredProgram(module_ir=str(self.module), llvm_functions=func_map)

    def _llvm_type(self, ty: str) -> ir.Type:
        if ty == "i64":
            return ir.IntType(64)
        if ty == "i1":
            return ir.IntType(1)
        raise CodeGenError(f"Unknown type: {ty}", node_kind="type")

    def _ctypes_type_for_int(self, ty: ir.Type, *, fn_name: str, role: str) -> type:
        import ctypes

        if not isinstance(ty, ir.IntType):
            raise CodeGenError(f"Unsupported {role} type in '{fn_name}': {ty}", node_kind="ctype")
        if ty.width == 64:
            return ctypes.c_longlong
        if ty.width == 1:
            return ctypes.c_bool
        raise CodeGenError(
            f"Unsupported {role} integer width {ty.width} in '{fn_name}'",
            node_kind="ctype",
        )

    def _get_or_declare_printf(self) -> ir.Function:
        if self.printf_func is None:
            printf_ty = ir.FunctionType(ir.IntType(32), [ir.IntType(8).as_pointer()], var_arg=True)
            self.printf_func = ir.Function(self.module, printf_ty, name="printf")

        if self.fmt_int_global is None:
            fmt_bytes = bytearray("%ld\\n\\0", encoding="ascii")
            const_array = ir.Constant(ir.ArrayType(ir.IntType(8), len(fmt_bytes)), fmt_bytes)
            self.fmt_int_global = ir.GlobalVariable(self.module, const_array.type, name="fmt_int")
            self.fmt_int_global.linkage = "internal"
            self.fmt_int_global.global_constant = True
            self.fmt_int_global.initializer = const_array

        return self.printf_func

    def _compile_function(self, fn: Function, llvm_fn: ir.Function, func_map: Dict[str, ir.Function]) -> None:
        entry_block = llvm_fn.append_basic_block("entry")
        builder = ir.IRBuilder(entry_block)

        env = CodegenEnv()
        for arg_val, param in zip(llvm_fn.args, fn.params):
            ptr = builder.alloca(self._llvm_type(param.type), name=param.name)
            builder.store(arg_val, ptr)
            env.declare(param.name, ptr, node_id=param.id)

        self._compile_block(fn.body, builder, env, llvm_fn, func_map)

        if builder.block.terminator is None:
            raise CodeGenError(
                f"Function '{fn.name}' can fall through without return",
                node_id=fn.id,
                node_kind="function",
            )

    def _compile_block(
        self,
        block: Block,
        builder: ir.IRBuilder,
        outer_env: CodegenEnv,
        llvm_fn: ir.Function,
        func_map: Dict[str, ir.Function],
    ) -> None:
        env = outer_env.child()

        for stmt in block.statements:
            if builder.block.is_terminated:
                break

            if isinstance(stmt, Let):
                val = self._compile_expr(stmt.expr, builder, env, llvm_fn, func_map)
                ptr = builder.alloca(self._llvm_type(stmt.var.type), name=stmt.var.name)
                builder.store(val, ptr)
                env.declare(stmt.var.name, ptr, node_id=stmt.var.id)
                continue

            if isinstance(stmt, Set):
                val = self._compile_expr(stmt.expr, builder, env, llvm_fn, func_map)
                ptr = env.resolve(stmt.name, node_id=stmt.id, node_kind="set")
                builder.store(val, ptr)
                continue

            if isinstance(stmt, Return):
                val = self._compile_expr(stmt.expr, builder, env, llvm_fn, func_map)
                builder.ret(val)
                continue

            if isinstance(stmt, If):
                self._compile_if(stmt, builder, env, llvm_fn, func_map)
                continue

            if isinstance(stmt, While):
                self._compile_while(stmt, builder, env, llvm_fn, func_map)
                continue

            raise CodeGenError(f"Unknown statement type: {type(stmt)}", node_id=stmt.id, node_kind="statement")

    def _compile_if(
        self,
        stmt: If,
        builder: ir.IRBuilder,
        env: CodegenEnv,
        llvm_fn: ir.Function,
        func_map: Dict[str, ir.Function],
    ) -> None:
        cond_val = self._compile_expr(stmt.cond, builder, env, llvm_fn, func_map)

        then_bb = llvm_fn.append_basic_block("if_then")
        else_bb = llvm_fn.append_basic_block("if_else")
        builder.cbranch(cond_val, then_bb, else_bb)

        builder.position_at_end(then_bb)
        self._compile_block(stmt.then_block, builder, env, llvm_fn, func_map)
        then_terminated = builder.block.is_terminated

        builder.position_at_end(else_bb)
        self._compile_block(stmt.else_block, builder, env, llvm_fn, func_map)
        else_terminated = builder.block.is_terminated

        if then_terminated and else_terminated:
            return

        cont_bb = llvm_fn.append_basic_block("if_end")

        if not then_terminated:
            builder.position_at_end(then_bb)
            builder.branch(cont_bb)

        if not else_terminated:
            builder.position_at_end(else_bb)
            builder.branch(cont_bb)

        builder.position_at_end(cont_bb)

    def _compile_while(
        self,
        stmt: While,
        builder: ir.IRBuilder,
        env: CodegenEnv,
        llvm_fn: ir.Function,
        func_map: Dict[str, ir.Function],
    ) -> None:
        cond_bb = llvm_fn.append_basic_block("while_cond")
        body_bb = llvm_fn.append_basic_block("while_body")
        after_bb = llvm_fn.append_basic_block("while_after")

        builder.branch(cond_bb)

        builder.position_at_end(cond_bb)
        cond_val = self._compile_expr(stmt.cond, builder, env, llvm_fn, func_map)
        builder.cbranch(cond_val, body_bb, after_bb)

        builder.position_at_end(body_bb)
        self._compile_block(stmt.body, builder, env, llvm_fn, func_map)
        if not builder.block.is_terminated:
            builder.branch(cond_bb)

        builder.position_at_end(after_bb)

    def _compile_expr(
        self,
        expr: Expr,
        builder: ir.IRBuilder,
        env: CodegenEnv,
        llvm_fn: ir.Function,
        func_map: Dict[str, ir.Function],
    ) -> ir.Value:
        if isinstance(expr, Var):
            ptr = env.resolve(expr.name, node_id=expr.id, node_kind="var")
            return builder.load(ptr, name=f"load_{expr.name}")

        if isinstance(expr, Const):
            if expr.type == "i64":
                return ir.Constant(ir.IntType(64), expr.value)
            if expr.type == "i1":
                return ir.Constant(ir.IntType(1), 1 if expr.value else 0)
            raise CodeGenError(f"Unsupported constant type '{expr.type}'", node_id=expr.id, node_kind="const")

        if isinstance(expr, Call):
            builtin_arity = {
                "add_i64": 2,
                "sub_i64": 2,
                "mul_i64": 2,
                "div_i64": 2,
                "lt_i64": 2,
                "gt_i64": 2,
                "print_i64": 1,
            }
            expected_arity = builtin_arity.get(expr.func_name)
            if expected_arity is not None and len(expr.args) != expected_arity:
                raise CodeGenError(
                    f"Builtin '{expr.func_name}' expects {expected_arity} arguments, got {len(expr.args)}",
                    node_id=expr.id,
                    node_kind="call",
                )

            arg_vals = [self._compile_expr(arg, builder, env, llvm_fn, func_map) for arg in expr.args]

            if expr.func_name == "add_i64":
                return builder.add(arg_vals[0], arg_vals[1], name="addtmp")
            if expr.func_name == "sub_i64":
                return builder.sub(arg_vals[0], arg_vals[1], name="subtmp")
            if expr.func_name == "mul_i64":
                return builder.mul(arg_vals[0], arg_vals[1], name="multmp")
            if expr.func_name == "div_i64":
                return builder.sdiv(arg_vals[0], arg_vals[1], name="divtmp")
            if expr.func_name == "lt_i64":
                return builder.icmp_signed("<", arg_vals[0], arg_vals[1], name="lttmp")
            if expr.func_name == "gt_i64":
                return builder.icmp_signed(">", arg_vals[0], arg_vals[1], name="gttmp")
            if expr.func_name == "print_i64":
                printf = self._get_or_declare_printf()
                fmt_ptr = builder.bitcast(self.fmt_int_global, ir.IntType(8).as_pointer(), name="fmtptr")
                builder.call(printf, [fmt_ptr, arg_vals[0]])
                return arg_vals[0]

            if expr.func_name not in func_map:
                raise CodeGenError(f"Call to unknown function '{expr.func_name}'", node_id=expr.id, node_kind="call")
            return builder.call(func_map[expr.func_name], arg_vals, name=f"call_{expr.func_name}")

        raise CodeGenError(f"Unknown expression node type: {type(expr)}", node_id=getattr(expr, "id", None), node_kind="expr")


def compile_program(program: Program) -> Dict[str, Callable]:
    compiler = Compiler()
    return compiler.compile(program)


def generate_llvm_ir(program: Program) -> str:
    compiler = Compiler()
    return compiler.emit_llvm_ir(program)


def compile_program_with_ir(program: Program) -> Tuple[Dict[str, Callable], str]:
    compile_compiler = Compiler()
    emit_compiler = Compiler()
    return compile_compiler.compile(program), emit_compiler.emit_llvm_ir(program)
