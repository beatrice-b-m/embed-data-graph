"""Load results must not depend on Python's string hash seed."""

import os
import subprocess
import sys

SCRIPT = """
from embed_data_graph import load_embed
rows = [{"empi_anon": "P", "acc_anon": a, "numfind": "1", "type": "biopsy"} for a in ("A1", "A2", "A3", "A4")]
graph = load_embed(procedures=rows, pathology=[dict(r, path1="ADH") for r in rows]).graph
print([(r.kind, r.accession_number) for r in graph.patient("P").unresolved_clinical_records])
print(list(graph.unresolved_records))
"""


def test_unresolved_record_order_is_independent_of_hash_seed():
    outputs = set()
    for seed in ("1", "2", "3"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        result = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, check=True)
        outputs.add(result.stdout)
    assert len(outputs) == 1
