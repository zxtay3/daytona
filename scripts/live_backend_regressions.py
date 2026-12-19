"""Synthetic-only live regression check for the backend review fixes."""
import csv
import io
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
import sandbox_service as service
from sample_data import make_sample_csv
from contracts import CSV_COLUMNS, DEPARTMENT_ERROR, STUDENT_ID_ERROR

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
PLAN = {'operation':'mean','metric':'score','group_by':'department'}


def synthetic(label='Engineering', duplicate=False, notes=False):
    output=io.StringIO(newline='')
    writer=csv.writer(output)
    writer.writerow(list(CSV_COLUMNS)+(['notes'] if notes else []))
    for i in range(5):
        writer.writerow([0 if duplicate else i,'Synthetic','synthetic@example.com',label,80,90]+(['x'*140000] if notes else []))
    return output.getvalue().encode()


def main():
    workspace=None
    try:
        workspace=service.create_workspace(make_sample_csv())
        result=service.run_analysis(workspace,PLAN)
        assert len(result['rows'])==4 and result['suppression_applied']
        print('SAMPLE_AGGREGATION_PASSED',flush=True)
        cases=[('PRIVATE_LABEL',synthetic('synthetic@example.com'),DEPARTMENT_ERROR),
               ('FORMULA_LABEL',synthetic('=1+1'),DEPARTMENT_ERROR),
               ('DUPLICATE_IDS',synthetic(duplicate=True),STUDENT_ID_ERROR),
               ('LONG_FIELD',synthetic(notes=True),None)]
        for label,data,expected_error in cases:
            with service._client() as client:
                sandbox=client.get(workspace,request_timeout=15)
                sandbox.fs.upload_file(data,service.CSV_PATH,timeout=30)
            try:
                result=service.run_analysis(workspace,PLAN)
            except service.DatasetValidationError as exc:
                assert expected_error is not None and str(exc)==expected_error
                print(label,'REJECTED_WITH_SAFE_MESSAGE',flush=True)
            else:
                assert expected_error is None
                assert result['rows']==[{'department':'Engineering','count':5,'value':80}]
                print(label,'AGGREGATION_PASSED',flush=True)
    except service.WorkspaceCreationError as exc:
        workspace=exc.workspace_id
        raise
    finally:
        if workspace:
            deletion=service.delete_workspace(workspace)
            print('CLEANUP',deletion['message'],flush=True)
            if not deletion['deleted']:
                raise RuntimeError('Cleanup unconfirmed; recovery ID: '+workspace)


if __name__=='__main__':
    main()
