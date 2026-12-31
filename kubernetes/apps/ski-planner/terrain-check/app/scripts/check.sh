#!/usr/bin/env bash
# Get the packages and the code at their pinned versions, and run the check
# (tools/terrain_model/run.py in tnwks-ski-planner).
set -euo pipefail

avaframe=https://files.pythonhosted.org/packages/b7/8e/becfa6e9d0cfda4b613a4583f480fd6b5973e7abdfdd05657c0133c0c898/avaframe-1.13-cp312-cp312-manylinux_2_34_x86_64.whl
avaframe_sha256=0305ff972388af5877b3f9882cbcfae2ea1b1d0123fd51e14f6f20852d246f83

cd /work
# The list of packages is in the code, so a small Python comes first.
micromamba create -y -q -p /work/first -c conda-forge python=3.12.11
/work/first/bin/python -I /scripts/fetch.py /work/code
planner=/work/code/planner/tools/terrain_model
micromamba create -y -q -p /work/env -f "${planner}/environment.yaml"
/work/env/bin/python -m pip install -q --no-deps --no-index --no-cache-dir \
  "avaframe @ ${avaframe}#sha256=${avaframe_sha256}"

# The programs of GDAL find their data through these two.
export PATH="/work/env/bin:${PATH}"
export GDAL_DATA=/work/env/share/gdal PROJ_DATA=/work/env/share/proj
rc=0
python "${planner}/run.py" --code /work/code --work /work/run | tee /work/log || rc=$?
# A fail of the check is a result, not a broken run.
if grep -q '^RESULT ' /work/log; then exit 0; fi
exit "${rc}"
