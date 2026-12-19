"""PERSON 3: Reproducible synthetic data; no real student information."""
import csv
import io
import random

from contracts import CSV_COLUMNS


def make_sample_csv() -> bytes:
    rng = random.Random(42)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_COLUMNS)
    departments = ("Engineering", "Business", "Science", "Arts")
    for index in range(1000):
        department = "Small department" if index < 3 else departments[(index - 3) % 4]
        writer.writerow([
            "SYN-%04d" % index, "Synthetic Student %04d" % index,
            "student%04d@example.com" % index, department,
            rng.randint(40, 100), rng.randint(50, 100),
        ])
    return output.getvalue().encode("utf-8")
