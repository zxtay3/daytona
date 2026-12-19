"""Live synthetic-only acceptance checks; run from the repository root."""
import contextlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
import sandbox_service as service
from daytona.v0 import DaytonaNotFoundError
from daytona.v0._sync.filesystem import FileSystem

HEADER = "student_id,name,email,department,score,attendance\n"
PLAN = {"operation": "mean", "metric": "score", "group_by": "department"}
COUNT = {"operation": "count", "metric": None, "group_by": "department"}
created = []
original_client = service._client


@contextlib.contextmanager
def observed_client():
    with original_client() as client:
        original_create = client.create

        def create(*args, **kwargs):
            sandbox = original_create(*args, **kwargs)
            created.append(sandbox.id)
            return sandbox

        with patch.object(client, "create", side_effect=create):
            yield client


def verify_case(label, csv_bytes, plan, expected=None, rejected=False):
    workspace = None
    try:
        workspace = service.create_workspace(csv_bytes)
        if rejected:
            try:
                service.run_analysis(workspace, plan)
            except RuntimeError as exc:
                assert "secret" not in str(exc).lower()
                print(label, "REJECTED_WITH_SANITIZED_ERROR", flush=True)
            else:
                raise AssertionError("Malformed input accepted")
        else:
            result = service.run_analysis(workspace, plan)
            assert result == expected
            print(label, "VERIFIED", flush=True)
    finally:
        if workspace:
            deletion = service.delete_workspace(workspace)
            assert deletion["deleted"], "Deletion unconfirmed; recovery ID: " + workspace
            print(label, "DELETION_CONFIRMED", flush=True)


def main():
    small = (HEADER + "".join(f"{i},Synthetic,synthetic@example.com,Arts,80,90\n" for i in range(4))).encode()
    expected = {"rows": [], "operation": "count", "metric": None, "suppression_applied": True}
    verify_case("ALL_SUPPRESSED", small, COUNT, expected=expected)
    malformed = (HEADER + "".join(f"{i},Synthetic,synthetic@example.com,Engineering,80,90\n" for i in range(5))
                 + "9,Secret record,secret@example.com,Arts,NaN,90\n").encode()
    verify_case("INVALID_SUPPRESSED_ROW", malformed, COUNT, rejected=True)

    # Force a client-side failure AFTER the real CSV upload, then verify the
    # create failure path deletes the actual provider sandbox.
    original_upload = FileSystem.upload_file

    def fail_after_upload(self, src, dst, timeout=30):
        original_upload(self, src, dst, timeout=timeout)
        if dst == service.CSV_PATH:
            raise RuntimeError("Simulated transport error containing secret records")

    with patch.object(FileSystem, "upload_file", new=fail_after_upload):
        try:
            service.create_workspace(small)
        except service.WorkspaceCreationError as exc:
            assert exc.workspace_id is None, "Cleanup unconfirmed: " + str(exc.workspace_id)
            assert str(exc) == "Workspace setup failed. The temporary workspace was deleted."
            print("PARTIAL_SETUP_FAILURE", "REAL_DELETION_CONFIRMED", flush=True)
        else:
            raise AssertionError("Expected forced upload failure")


with patch.object(service, "_client", new=observed_client):
    try:
        main()
    finally:
        for workspace_id in created:
            # Retry cleanup even when an assertion fails.
            result = service.delete_workspace(workspace_id)
            print("FINAL_CLEANUP", workspace_id, json.dumps(result), flush=True)
        with original_client() as client:
            for workspace_id in created:
                try:
                    sandbox = client.get(workspace_id, request_timeout=15)
                    assert service._destroyed(sandbox), "Sandbox remains: " + workspace_id
                except DaytonaNotFoundError:
                    pass
            print("ALL_TEST_SANDBOXES_CONFIRMED_ABSENT_OR_DESTROYED", flush=True)
