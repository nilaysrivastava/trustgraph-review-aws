"""Pack the scripts into one Kaggle notebook, so the dataset never leaves Kaggle.

python notebook.py final_test.py OUT.ipynb
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPOSITORY = "https://github.com/nilaysrivastava/trustgraph-review-aws"
COMMIT = "6520246"  # the model code that was tested
FILES = ("real_data.py", "followup.py", "evidence_model.py", "round_two.py", "final_test.py")
SETUP = f"""!git clone -q {REPOSITORY} /tmp/trustgraph && git -C /tmp/trustgraph checkout -q {COMMIT}
import glob
DATA = glob.glob("/kaggle/input/**/train_transaction.csv", recursive=True)[0].rsplit("/", 1)[0]"""


def cell(source: str) -> dict[str, object]:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": source.splitlines(keepends=True)}


def notebook(script: str) -> dict[str, object]:
    if script not in FILES:
        raise SystemExit(f"choose one of {', '.join(FILES)}")
    run = f'!cd /kaggle/working && PYTHONPATH=/tmp/trustgraph python -u {script} "{{DATA}}" {Path(script).stem}.json'
    copies = [cell(f"%%writefile /kaggle/working/{name}\n{(HERE / name).read_text()}") for name in FILES]
    metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True, "language": "python"},
    }
    return {"cells": [cell(SETUP), *copies, cell(run)], "metadata": metadata, "nbformat": 4, "nbformat_minor": 4}


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(notebook(sys.argv[1]), indent=1))
