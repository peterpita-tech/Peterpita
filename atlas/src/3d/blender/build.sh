# 重建機器人模型（靈巧手用 MODEL=hand bash build.sh）：需要 pip install bpy、npm i meshoptimizer（在這個資料夾）
set -e
cd "$(dirname "$0")"; PY=${PY:-python3}
$PY export.py; node simplify.mjs .0005; $PY bake.py; node simplify.mjs ${ERR:-.002} ao; python3 pack.py
