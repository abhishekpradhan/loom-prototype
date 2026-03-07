import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from loom import cli


class CLITests(unittest.TestCase):
    def _write_add_source(self, path: Path) -> None:
        path.write_text(
            """
(fn @1 add ((@2 a i64) (@3 b i64)) i64
  (block @4
    (ret @5 (add_i64 @6 (var @7 a i64) (var @8 b i64)))
  )
)
""".strip()
            + "\n",
            encoding="utf-8",
        )

    def _write_identity_source(self, path: Path) -> None:
        path.write_text(
            """
(fn @1 id ((@2 x i64)) i64
  (block @3
    (ret @4 (var @5 x i64))
  )
)
""".strip()
            + "\n",
            encoding="utf-8",
        )

    def _run_cli(self, *args: str):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def _json_out(self, stdout: str) -> dict:
        self.assertNotEqual(stdout.strip(), "")
        return json.loads(stdout)

    def test_json_default_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code, out, err = self._run_cli("check", str(source))
            self.assertEqual(code, 0)
            self.assertEqual(err, "")
            payload = self._json_out(out)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["command"], "check")
            self.assertEqual(payload["schema_version"], "1")
            self.assertEqual(payload["errors"], [])
            self.assertEqual(payload["data"]["status"], "ok")

    def test_human_flag_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code, out, err = self._run_cli("--human", "run", str(source), "--fn", "add", "--args", "10", "32")
            self.assertEqual(code, 1)
            self.assertEqual(err, "")
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "cli")
            self.assertEqual(payload["errors"][0]["code"], "CLI_USAGE_ERROR")

    def test_json_run_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code, out, _ = self._run_cli("run", str(source), "--fn", "add", "--args", "10", "32")
            self.assertEqual(code, 0)
            payload = self._json_out(out)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["command"], "run")
            self.assertEqual(payload["data"]["function"], "add")
            self.assertEqual(payload["data"]["result"], 42)

    def test_run_invalid_i64_argument_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)
            code, out, _ = self._run_cli("run", str(source), "--fn", "add", "--args", "x", "2")
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertEqual(payload["errors"][0]["code"], "CLI_USAGE_ERROR")

    def test_run_invalid_i1_argument_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "bool.loom"
            source.write_text(
                """
(fn @1 pick ((@2 flag i1)) i64
  (block @3
    (if @4
      (var @5 flag i1)
      (block @6 (ret @7 (const @8 i64 1)))
      (block @9 (ret @10 (const @11 i64 0)))
    )
  )
)
""".strip()
                + "\n",
                encoding="utf-8",
            )
            code, out, _ = self._run_cli("run", str(source), "--fn", "pick", "--args", "maybe")
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertEqual(payload["errors"][0]["code"], "CLI_USAGE_ERROR")

    def test_run_fn_not_found_and_wrong_arg_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code_missing, out_missing, _ = self._run_cli("run", str(source), "--fn", "missing", "--args", "1", "2")
            self.assertEqual(code_missing, 1)
            payload_missing = self._json_out(out_missing)
            self.assertEqual(payload_missing["errors"][0]["code"], "CLI_USAGE_ERROR")

            code_arity, out_arity, _ = self._run_cli("run", str(source), "--fn", "add", "--args", "1")
            self.assertEqual(code_arity, 1)
            payload_arity = self._json_out(out_arity)
            self.assertEqual(payload_arity["errors"][0]["code"], "CLI_USAGE_ERROR")

    def test_compile_emit_llvm_ir_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code, out, _ = self._run_cli("compile", str(source), "--emit", "llvm-ir")
            self.assertEqual(code, 0)
            payload = self._json_out(out)
            self.assertEqual(payload["command"], "compile")
            self.assertEqual(payload["data"]["emit"], "llvm-ir")
            self.assertIn('define i64 @"add"', payload["data"]["llvm_ir"])
            self.assertNotIn("target triple", payload["data"]["llvm_ir"])

    def test_compile_emit_none_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code, out, _ = self._run_cli("compile", str(source))
            self.assertEqual(code, 0)
            payload = self._json_out(out)
            self.assertEqual(payload["data"]["emit"], "none")

    def test_patch_command_json_and_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            out = Path(tmpdir) / "patched.loom"
            self._write_add_source(source)

            patch_json.write_text(
                """
{
  "version": "1",
  "operations": [
    {
      "op": "replace",
      "target_id": 8,
      "target_kind": "expression",
      "fragment": "(const @8 i64 100)"
    }
  ]
}
""".strip()
                + "\n",
                encoding="utf-8",
            )

            code, out_json, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(out))
            self.assertEqual(code, 0)
            payload = self._json_out(out_json)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["command"], "patch")
            self.assertEqual(payload["data"]["applied_ops"], 1)
            self.assertEqual(payload["data"]["skipped_ops"], 0)
            self.assertTrue(out.exists())

            run_code, run_out, _ = self._run_cli("run", str(out), "--fn", "add", "--args", "10", "1")
            self.assertEqual(run_code, 0)
            run_payload = self._json_out(run_out)
            self.assertEqual(run_payload["data"]["result"], 110)

    def test_patch_default_partial_reports_apply_mode_and_committed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            out = Path(tmpdir) / "patched.loom"
            self._write_add_source(source)

            patch_json.write_text(
                '{"version":"1","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 101)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out_json, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(out))
            self.assertEqual(code, 0)
            payload = self._json_out(out_json)
            self.assertEqual(payload["data"]["apply_mode"], "partial")
            self.assertTrue(payload["data"]["committed"])

    def test_patch_atomic_success_from_document_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_atomic.json"
            out = Path(tmpdir) / "patched.loom"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","mode":"atomic","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 9)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out_json, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(out))
            self.assertEqual(code, 0)
            payload = self._json_out(out_json)
            self.assertEqual(payload["data"]["apply_mode"], "atomic")
            self.assertTrue(payload["data"]["committed"])

    def test_patch_atomic_flag_overrides_document_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_partial.json"
            out = Path(tmpdir) / "patched.loom"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","mode":"partial","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 17)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out_json, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--atomic", "--out", str(out))
            self.assertEqual(code, 0)
            payload = self._json_out(out_json)
            self.assertEqual(payload["data"]["apply_mode"], "atomic")
            self.assertTrue(payload["data"]["committed"])

    def test_patch_atomic_failure_rolls_back_and_reports_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_atomic_bad.json"
            out = Path(tmpdir) / "patched.loom"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","mode":"atomic","operations":['
                '{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 5)"},'
                '{"op":"delete","target_id":999,"target_kind":"statement"}'
                ']}'
                + "\n",
                encoding="utf-8",
            )

            code, out_json, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(out))
            self.assertEqual(code, 1)
            payload = self._json_out(out_json)
            self.assertEqual(payload["errors"][0]["code"], "PATCH_TARGET_NOT_FOUND")
            self.assertEqual(payload["data"]["apply_mode"], "atomic")
            self.assertFalse(payload["data"]["committed"])
            self.assertFalse(out.exists())

    def test_validate_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            self._write_add_source(source)

            patch_json.write_text(
                '{"version":"1","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 7)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out, _ = self._run_cli("validate", str(source), "--patch", str(patch_json), "--typecheck")
            self.assertEqual(code, 0)
            payload = self._json_out(out)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["command"], "validate")
            self.assertEqual(payload["data"]["applied_ops"], 1)
            self.assertTrue(payload["data"]["typecheck_requested"])
            self.assertTrue(payload["data"]["typecheck_ok"])
            self.assertEqual(payload["data"]["apply_mode"], "partial")
            self.assertTrue(payload["data"]["committed"])

    def test_validate_atomic_flag_overrides_document_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","mode":"partial","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 12)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out, _ = self._run_cli("validate", str(source), "--patch", str(patch_json), "--atomic")
            self.assertEqual(code, 0)
            payload = self._json_out(out)
            self.assertEqual(payload["data"]["apply_mode"], "atomic")
            self.assertTrue(payload["data"]["committed"])

    def test_validate_patch_failure_uses_patch_apply_failed_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_bad.json"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","operations":[{"op":"delete","target_id":999,"target_kind":"statement"}]}' + "\n",
                encoding="utf-8",
            )

            code, out, _ = self._run_cli("validate", str(source), "--patch", str(patch_json))
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertEqual(payload["command"], "validate")
            self.assertEqual(payload["errors"][0]["code"], "PATCH_TARGET_NOT_FOUND")

    def test_validate_typecheck_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            self._write_identity_source(source)

            patch_json.write_text(
                '{"version":"1","operations":[{"op":"insert_after","target_id":4,"target_kind":"statement","fragment":"(ret @10 (const @11 i64 1))"}]}'
                + "\n",
                encoding="utf-8",
            )

            code, out, _ = self._run_cli("validate", str(source), "--patch", str(patch_json), "--typecheck")
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "validate")
            self.assertEqual(payload["errors"][0]["code"], "TYPECHECK_ERROR")

    def test_check_rejects_empty_program(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "empty.loom"
            source.write_text("()\n", encoding="utf-8")

            code, out, _ = self._run_cli("check", str(source))
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "check")
            self.assertEqual(payload["errors"][0]["code"], "PARSE_ERROR")

    def test_compile_reports_codegen_error_for_builtin_wrong_arity_when_codegen_reached(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "bad.loom"
            source.write_text(
                """
(fn @1 bad ((@2 a i64)) i64
  (block @3
    (ret @4 (add_i64 @5 (var @6 a i64)))
  )
)
""".strip()
                + "\n",
                encoding="utf-8",
            )
            with mock.patch("loom.cli.type_checker.check_program", return_value=None):
                code, out, _ = self._run_cli("compile", str(source), "--emit", "llvm-ir")

            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "compile")
            self.assertEqual(payload["errors"][0]["code"], "CODEGEN_ERROR")

    def test_run_reports_codegen_error_for_builtin_wrong_arity_when_codegen_reached(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "bad.loom"
            source.write_text(
                """
(fn @1 bad ((@2 a i64)) i64
  (block @3
    (ret @4 (print_i64 @5 (var @6 a i64) (const @7 i64 0)))
  )
)
""".strip()
                + "\n",
                encoding="utf-8",
            )
            with mock.patch("loom.cli.type_checker.check_program", return_value=None):
                code, out, _ = self._run_cli("run", str(source), "--fn", "bad", "--args", "1")

            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "run")
            self.assertEqual(payload["errors"][0]["code"], "CODEGEN_ERROR")

    def test_invalid_patch_schema_error_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_bad.json"
            self._write_add_source(source)
            patch_json.write_text('{"version":"2","operations":[]}' + "\n", encoding="utf-8")

            code, out, _ = self._run_cli("validate", str(source), "--patch", str(patch_json))
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["errors"][0]["code"], "PATCH_UNSUPPORTED_VERSION")

    def test_missing_target_patch_error_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_bad.json"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","operations":[{"op":"delete","target_id":999,"target_kind":"statement"}]}' + "\n",
                encoding="utf-8",
            )

            code, out, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(Path(tmpdir) / "out.loom"))
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["errors"][0]["code"], "PATCH_TARGET_NOT_FOUND")
            self.assertEqual(payload["errors"][0]["op_index"], 0)

    def test_patch_error_order_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch_bad.json"
            out = Path(tmpdir) / "out.loom"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","operations":['
                '{"op":"delete","target_id":999,"target_kind":"statement"},'
                '{"op":"replace","target_id":5,"target_kind":"expression","fragment":"(const @5 i64 0)"}'
                ']}'
                + "\n",
                encoding="utf-8",
            )

            code, json_out, _ = self._run_cli("patch", str(source), "--patch", str(patch_json), "--out", str(out))
            self.assertEqual(code, 1)
            payload = self._json_out(json_out)
            self.assertEqual([err["op_index"] for err in payload["errors"]], [0, 1])

    def test_default_output_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            code1, out1, _ = self._run_cli("check", str(source))
            code2, out2, _ = self._run_cli("check", str(source))
            self.assertEqual(code1, 0)
            self.assertEqual(code2, 0)
            self.assertEqual(out1, out2)

    def test_atomic_validate_output_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            patch_json = Path(tmpdir) / "patch.json"
            self._write_add_source(source)
            patch_json.write_text(
                '{"version":"1","mode":"atomic","operations":[{"op":"replace","target_id":8,"target_kind":"expression","fragment":"(const @8 i64 7)"}]}'
                + "\n",
                encoding="utf-8",
            )

            code1, out1, _ = self._run_cli("validate", str(source), "--patch", str(patch_json), "--typecheck")
            code2, out2, _ = self._run_cli("validate", str(source), "--patch", str(patch_json), "--typecheck")
            self.assertEqual(code1, 0)
            self.assertEqual(code2, 0)
            self.assertEqual(out1, out2)

    def test_unknown_command_rejected(self) -> None:
        code, out, _ = self._run_cli("apply-patch")
        self.assertEqual(code, 1)
        payload = self._json_out(out)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["command"], "cli")
        self.assertEqual(payload["errors"][0]["code"], "CLI_USAGE_ERROR")

    def test_io_and_internal_error_mappings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "missing.loom"
            code_missing, out_missing, _ = self._run_cli("check", str(missing))
            self.assertEqual(code_missing, 1)
            payload_missing = self._json_out(out_missing)
            self.assertEqual(payload_missing["errors"][0]["code"], "IO_ERROR")

            with mock.patch("loom.cli._load_program", side_effect=OSError("boom")):
                code_os, out_os, _ = self._run_cli("check", str(missing))
            self.assertEqual(code_os, 1)
            payload_os = self._json_out(out_os)
            self.assertEqual(payload_os["errors"][0]["code"], "IO_ERROR")

            with mock.patch("loom.cli._load_program", side_effect=RuntimeError("boom")):
                code_internal, out_internal, _ = self._run_cli("check", str(missing))
            self.assertEqual(code_internal, 2)
            payload_internal = self._json_out(out_internal)
            self.assertEqual(payload_internal["errors"][0]["code"], "INTERNAL_ERROR")

    def test_run_user_defined_function_mismatch_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir) / "prog.loom"
            self._write_add_source(source)

            with mock.patch("loom.cli.codegen.compile_program", return_value={"ghost": lambda *_: 0}):
                code, out, _ = self._run_cli("run", str(source), "--fn", "ghost", "--args", "1", "2")
            self.assertEqual(code, 1)
            payload = self._json_out(out)
            self.assertEqual(payload["errors"][0]["code"], "CLI_USAGE_ERROR")


if __name__ == "__main__":
    unittest.main()
