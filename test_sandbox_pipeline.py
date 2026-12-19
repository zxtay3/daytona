"""Synthetic-only regression checks; kept outside teammates' owned files."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path.cwd()))
import sandbox_service as service
import sandbox_worker as worker
from daytona.v0 import DaytonaNotFoundError

PLAN = {"operation": "mean", "metric": "score", "group_by": "department"}
COUNT = {"operation": "count", "metric": None, "group_by": "department"}
ID = "00000000-0000-0000-0000-000000000001"
HEADER = "student_id,name,email,department,score,attendance\n"


def fixture(big=5, small=3):
    return (HEADER + "".join(f"{i},Synthetic,synthetic@example.com,Engineering,{60+10*i},90\n" for i in range(big))
            + "".join(f"{big+i},Hidden,hidden@example.com,Arts,10,80\n" for i in range(small))).encode()


class WorkerTests(unittest.TestCase):
    def analyze(self, data, plan=PLAN):
        # Test fixtures are synthetic; production uploads never take this path.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.csv"
            path.write_bytes(data)
            return worker.analyze_csv(str(path), plan)

    def test_mean_and_suppression(self):
        result = self.analyze(fixture())
        self.assertEqual(result, {"rows": [{"department": "Engineering", "count": 5, "value": 80}],
                                  "operation": "mean", "metric": "score", "suppression_applied": True})
        self.assertNotIn("secret", json.dumps(result))
        self.assertNotIn("example.com", json.dumps(result))

    def test_duplicate_students_are_rejected(self):
        for plan in (PLAN, COUNT):
            with self.assertRaisesRegex(RuntimeError, "nonempty and unique"):
                self.analyze(fixture().replace(b"1,Synthetic", b"0,Synthetic"), plan)

    def test_attendance(self):
        result = self.analyze(fixture(), dict(PLAN, metric="attendance"))
        self.assertEqual(result["rows"][0]["value"], 90)

    def test_thresholds(self):
        self.assertEqual(self.analyze(fixture(4, 0))["rows"], [])
        self.assertTrue(self.analyze(fixture(4, 0))["suppression_applied"])
        self.assertFalse(self.analyze(fixture(5, 0))["suppression_applied"])

    def test_malformed_data_is_generic(self):
        samples = [b"", HEADER.encode(), b"wrong\nsecret\n", b"\xff", fixture()+b"\n",
                   fixture().replace(b",90\n", b",NaN\n"),
                   fixture().replace(b",90\n", b",inf\n"),
                   fixture().replace(b",90\n", b",1e999\n"),
                   fixture().replace(b",90\n", b",\n"),
                   fixture().replace(b",Engineering,", b",   ,"),
                   fixture()+b"too,few,cells\n", fixture()+b'1,"unclosed',
                   fixture().replace(b"student_id,name", b"name,name"),
                   fixture().replace(b"Synthetic", b"\x00Sensitive"),
                   fixture().replace(b",60,", b",private-cell-value,")]
        for data in samples:
            for plan in (PLAN, COUNT):
                with self.subTest(case=samples.index(data), operation=plan["operation"]):
                    with self.assertRaises(RuntimeError) as raised:
                        self.analyze(data, plan)
                    self.assertEqual(str(raised.exception), worker.CSV_SIZE_ERROR if not data else worker.DATA_ERROR)

    def test_size_limit_in_worker(self):
        with self.assertRaises(RuntimeError):
            self.analyze(b"x" * (worker.MAX_UPLOAD_BYTES + 1))

    def test_extreme_finite_mean(self):
        data = (HEADER + "".join(f"{i},A,a@example.com,Engineering,1e308,90\n" for i in range(5))).encode()
        self.assertEqual(self.analyze(data)["rows"][0]["value"], 1e308)
        data = (HEADER + "".join(f"{i},A,a@example.com,Engineering,5e-324,90\n" for i in range(5))).encode()
        self.assertEqual(self.analyze(data)["rows"][0]["value"], 5e-324)

    def test_bom_and_quoted_fields(self):
        self.assertEqual(self.analyze(b"\xef\xbb\xbf"+fixture().replace(b"Synthetic", b'"Synthetic, name"'))["rows"][0]["value"], 80)

    def test_worker_revalidates_plan(self):
        for plan in (None, {}, dict(PLAN, metric="email"), dict(PLAN, code="secret"), dict(COUNT, metric="score")):
            with self.assertRaises(RuntimeError) as raised:
                self.analyze(fixture(), plan)
            self.assertEqual(str(raised.exception), "Analysis plan is not supported.")

    def test_cli_no_error_details(self):
        output = io.StringIO()
        with patch.dict("os.environ", {"VEIL_PLAN_JSON": '{"secret":"raw record"}'}), contextlib.redirect_stdout(output):
            self.assertEqual(worker.main(), 1)
        self.assertEqual(json.loads(output.getvalue()), {"error": "Analysis rejected invalid input."})


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.sandbox = Mock(id=ID, state="started")
        self.client.get.return_value = self.sandbox
        self.client.create.return_value = self.sandbox
        self.sandbox.process.exec.return_value = SimpleNamespace(exit_code=0, result="")
        self.manager = patch.object(service, "_client", lambda: contextlib.nullcontext(self.client))
        self.manager.start()
        self.addCleanup(self.manager.stop)

    def test_memory_upload_and_lifecycle(self):
        data = fixture()
        self.assertEqual(service.create_workspace(data), ID)
        params = self.client.create.call_args.args[0]
        self.assertEqual(params.auto_stop_interval, 5)
        self.assertEqual(params.auto_delete_interval, 0)
        self.assertEqual(params.ttl_minutes, 30)
        self.assertEqual(params.env_vars, {})
        self.assertEqual(params.volumes, [])
        self.assertTrue(params.network_block_all)
        self.sandbox.fs.upload_file.assert_any_call(data, service.CSV_PATH, timeout=30)
        self.assertEqual(len(self.sandbox.fs.upload_file.call_args_list), 3)

    def test_size_limit_before_sdk(self):
        for data in (b"", "bad type", b"x"*(service.MAX_UPLOAD_BYTES+1)):
            with self.assertRaises(RuntimeError):
                service.create_workspace(data)
        self.client.create.assert_not_called()

    def test_plan_never_in_shell(self):
        result = {"rows": [{"department": "Engineering", "count": 5, "value": 80.0}],
                  "operation": "mean", "metric": "score", "suppression_applied": True}
        self.sandbox.process.exec.return_value = SimpleNamespace(exit_code=0, result=json.dumps(result))
        self.assertEqual(service.run_analysis(ID, PLAN), result)
        args = self.sandbox.process.exec.call_args
        self.assertEqual(args.args, (service.WORKER_COMMAND,))
        self.assertEqual(json.loads(args.kwargs["env"]["VEIL_PLAN_JSON"]), PLAN)
        self.assertEqual(args.kwargs["timeout"], 30)

    def test_invalid_plan_no_remote_call(self):
        with self.assertRaises(RuntimeError):
            service.run_analysis(ID, dict(PLAN, metric="score;cat /tmp/veil/students.csv"))
        self.client.get.assert_not_called()

    def test_filtered_output_rejects_raw_or_small_groups(self):
        base = {"rows": [], "operation": "mean", "metric": "score", "suppression_applied": True}
        bad = [dict(base, raw="secret"), dict(base, rows=[{"department":"Secret", "count": 4, "value": 80}]),
               dict(base, rows=[{"department":"Engineering", "count": 5, "value": float("nan")}]),
               dict(base, rows=[{"department":"Engineering", "count": 5, "value": 80, "email":"secret"}])]
        for result in bad:
            self.sandbox.process.exec.return_value = SimpleNamespace(exit_code=0, result=json.dumps(result))
            with self.assertRaises(RuntimeError) as raised:
                service.run_analysis(ID, PLAN)
            self.assertNotIn("secret", str(raised.exception).lower())

    def test_exec_error_sanitized(self):
        self.sandbox.process.exec.side_effect = Exception("raw records secret@example.com")
        with self.assertRaises(RuntimeError) as raised:
            service.run_analysis(ID, PLAN)
        self.assertNotIn("secret", str(raised.exception))

    def test_delete_requires_confirmation(self):
        self.assertFalse(service.delete_workspace(ID)["deleted"])
        self.sandbox.delete.assert_called_once_with(timeout=45, wait=True)

    def test_delete_confirmed_destroyed(self):
        self.client.get.side_effect = [self.sandbox, SimpleNamespace(state="destroyed")]
        self.assertEqual(service.delete_workspace(ID), {"deleted": True, "message": "Workspace deletion confirmed"})

    def test_delete_absence_idempotent(self):
        self.client.get.side_effect = DaytonaNotFoundError("not found")
        self.assertTrue(service.delete_workspace(ID)["deleted"])
        self.assertTrue(service.delete_workspace(ID)["deleted"])

    def test_delete_auth_failure_not_success(self):
        self.client.get.side_effect = Exception("credential secret")
        result = service.delete_workspace(ID)
        self.assertFalse(result["deleted"])
        self.assertNotIn("secret", result["message"])

    def test_unresolved_creation_name_not_confirmed_absent(self):
        self.client.get.side_effect = DaytonaNotFoundError("not found")
        self.assertFalse(service.delete_workspace("veil-" + "a" * 32)["deleted"])

    def test_delete_timeout_then_absence(self):
        self.sandbox.delete.side_effect = TimeoutError("raw secret")
        self.client.get.side_effect = [self.sandbox, DaytonaNotFoundError("gone")]
        self.assertTrue(service.delete_workspace(ID)["deleted"])

    def test_partial_upload_cleanup(self):
        self.sandbox.fs.upload_file.side_effect = Exception("raw data secret")
        self.client.get.side_effect = [self.sandbox, DaytonaNotFoundError("gone")]
        with self.assertRaises(service.WorkspaceCreationError) as raised:
            service.create_workspace(fixture())
        self.sandbox.delete.assert_called_once()
        self.assertIsNone(raised.exception.workspace_id)
        self.assertNotIn("secret", str(raised.exception))

    def test_partial_failure_preserves_id(self):
        self.sandbox.fs.upload_file.side_effect = Exception("raw data secret")
        self.sandbox.delete.side_effect = Exception("raw error secret")
        with self.assertLogs(service._LOGGER, level="WARNING") as logs:
            with self.assertRaises(service.WorkspaceCreationError) as raised:
                service.create_workspace(fixture())
        self.assertEqual(raised.exception.workspace_id, ID)
        self.assertNotIn("secret", str(raised.exception))
        self.assertNotIn("secret", str(logs.output))

    def test_lost_creation_response_recovery_by_name(self):
        self.client.create.side_effect = TimeoutError("secret")
        self.client.get.side_effect = [self.sandbox, self.sandbox, DaytonaNotFoundError("gone")]
        with self.assertRaises(service.WorkspaceCreationError):
            service.create_workspace(fixture())
        self.assertTrue(self.client.get.call_args_list[0].args[0].startswith("veil-"))
        self.sandbox.delete.assert_called_once()

    def test_lost_response_and_early_404_is_not_confirmed(self):
        self.client.create.side_effect = TimeoutError("secret")
        self.client.get.side_effect = DaytonaNotFoundError("gone")
        with self.assertLogs(service._LOGGER, level="WARNING"):
            with self.assertRaises(service.WorkspaceCreationError) as raised:
                service.create_workspace(fixture())
        self.assertTrue(raised.exception.workspace_id.startswith("veil-"))
        self.assertIn("could not be confirmed", str(raised.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
