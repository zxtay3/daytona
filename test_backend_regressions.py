"""Synthetic regression tests for the four backend review findings."""
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import contextlib

import planner
import sandbox_service as service
import sandbox_worker as worker
from contracts import CSV_COLUMNS, APPROVED_DEPARTMENTS

PLAN = {"operation": "mean", "metric": "score", "group_by": "department"}
COUNT = {"operation": "count", "metric": None, "group_by": "department"}


def fixture(department="Engineering", ids=None, notes=None):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(list(CSV_COLUMNS) + (["notes"] if notes is not None else []))
    for student in (ids if ids is not None else range(5)):
        writer.writerow([student, "Synthetic", "synthetic@example.com", department, 80, 90]
                        + ([notes] if notes is not None else []))
    return buf.getvalue().encode()


def analyze(data, plan=PLAN):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic.csv"
        path.write_bytes(data)
        return worker.analyze_csv(str(path), plan)


class BackendRegressionTests(unittest.TestCase):
    def test_private_and_formula_labels_rejected_even_in_small_groups(self):
        for label in ["synthetic@example.com", "Jane Student", "=1+1", "+1+1", "-1+1", "@SUM(1)", "\t=1+1"]:
            for size in [1, 5]:
                for plan in [PLAN, COUNT]:
                    with self.subTest(label=label, size=size, plan=plan):
                        with self.assertRaises(RuntimeError) as exc:
                            analyze(fixture(label, range(size)), plan)
                        self.assertEqual(str(exc.exception), worker.DEPARTMENT_ERROR)
                        self.assertNotIn(label.strip(), str(exc.exception))

    def test_public_labels_are_canonicalized_and_combined(self):
        data = fixture(ids=range(3)).decode().splitlines()
        data += fixture(' engineering ', ids=[3, 4]).decode().splitlines()[1:]
        result = analyze(('\n'.join(data)+'\n').encode(), COUNT)
        self.assertEqual(result['rows'], [{'department':'Engineering', 'count':5, 'value':5}])
        for label in APPROVED_DEPARTMENTS:
            self.assertEqual(analyze(fixture(label.lower()))['rows'][0]['department'], label)

    def test_blank_duplicate_and_whitespace_duplicate_ids_rejected(self):
        for ids in [[1,1,1,1,1], [1,2,3,4,''], [1,2,3,4,' '], ['A',' A ',2,3,4]]:
            for plan in [PLAN, COUNT]:
                with self.assertRaisesRegex(RuntimeError, 'nonempty and unique'):
                    analyze(fixture(ids=ids), plan)

    def test_duplicates_across_departments_rejected(self):
        a = fixture(ids=range(5)).decode().splitlines()
        a += fixture('Arts', ids=[0,5,6]).decode().splitlines()[1:]
        with self.assertRaisesRegex(RuntimeError, 'nonempty and unique'):
            analyze(('\n'.join(a)+'\n').encode())

    def test_long_unused_field_and_csv_limit_restoration(self):
        previous = csv.field_size_limit()
        result = analyze(fixture(notes='x'*140000))
        self.assertEqual(result['rows'][0]['value'], 80)
        self.assertEqual(csv.field_size_limit(), previous)
        with self.assertRaises(RuntimeError):
            analyze(fixture('private label', notes='x'*140000))
        self.assertEqual(csv.field_size_limit(), previous)

    def test_near_limit_field_succeeds_and_oversize_is_explicit(self):
        data = fixture(ids=[1], notes='x'*(worker.MAX_UPLOAD_BYTES-1024))
        self.assertLess(len(data), worker.MAX_UPLOAD_BYTES)
        self.assertEqual(analyze(data)['rows'], [])
        with self.assertRaises(RuntimeError) as exc:
            analyze(b'x'*(worker.MAX_UPLOAD_BYTES+1))
        self.assertEqual(str(exc.exception), worker.CSV_SIZE_ERROR)

    def test_service_rejects_unapproved_output_labels(self):
        for label in ['synthetic@example.com','=1+1',' engineering ']:
            result = {'rows':[{'department':label,'count':5,'value':80}],
                      'operation':'mean','metric':'score','suppression_applied':False}
            with self.assertRaises(ValueError):
                service._filtered_result(json.dumps(result), PLAN)

    def test_only_allowlisted_worker_errors_reach_caller(self):
        client = MagicMock()
        for message in [worker.STUDENT_ID_ERROR, worker.DEPARTMENT_ERROR, worker.CSV_SIZE_ERROR, 'raw secret@example.com']:
            client.get.return_value.process.exec.return_value = SimpleNamespace(exit_code=1, result=json.dumps({'error':message}))
            with patch.object(service,'_client',lambda:contextlib.nullcontext(client)):
                with self.assertRaises(RuntimeError) as exc:
                    service.run_analysis('00000000-0000-0000-0000-000000000001', PLAN)
            if message in worker.CSV_VALIDATION_ERRORS:
                self.assertEqual(str(exc.exception), message)
            else:
                self.assertNotIn('secret@example.com', str(exc.exception))

    def test_worker_cli_returns_safe_validation_message(self):
        output = io.StringIO()
        with patch.dict(os.environ, {'VEIL_PLAN_JSON':json.dumps(PLAN)}), patch.object(worker,'analyze_csv',side_effect=worker.CsvValidationError(worker.STUDENT_ID_ERROR)), contextlib.redirect_stdout(output):
            self.assertEqual(worker.main(), 1)
        self.assertEqual(json.loads(output.getvalue()), {'error':worker.STUDENT_ID_ERROR})

    def test_malformed_qwen_envelopes_use_codex_fallback(self):
        malformed = [None, [], {}, {'choices':None}, {'choices':{}}, {'choices':[]}, {'choices':[None]},
                     {'choices':['bad']}, {'choices':[{'finish_reason':'stop','message':None}]},
                     {'choices':[{'finish_reason':'stop','message':{'content':[]}}]}]
        with patch.dict(os.environ, {'PLANNER_PROVIDER':'auto','QWEN_API_KEY':'test-only'},clear=True):
            for payload in malformed:
                opener=MagicMock()
                opener.open.return_value.__enter__.return_value.read.return_value=json.dumps(payload).encode()
                with self.subTest(payload=payload), patch.object(planner.request,'build_opener',return_value=opener), patch.object(planner,'_call_codex',return_value=json.dumps({'supported':True,'plan':PLAN})) as fallback:
                    result=planner.make_plan('Average score by department')
                    self.assertTrue(result['ok'])
                    fallback.assert_called_once()
                    self.assertNotIn('test-only',json.dumps(result))

    def test_malformed_qwen_without_fallback_is_structured_error(self):
        opener=MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value=b'{"choices":[null]}'
        with patch.dict(os.environ, {'PLANNER_PROVIDER':'qwen','QWEN_API_KEY':'test-only'},clear=True), patch.object(planner.request,'build_opener',return_value=opener):
            result=planner.make_plan('Average score by department')
        self.assertFalse(result['ok'])
        self.assertIsNone(result['plan'])
        self.assertIn('invalid response',result['error'])


if __name__ == '__main__':
    unittest.main()
