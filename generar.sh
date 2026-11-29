#!/bin/bash
# Genera STL/STEP, verifica sobre el STEP exportado y renderiza.
# Uso:  ./generar.sh          -> Piezas 2 y 3 (las que se usan)
#       ./generar.sh 1 2      -> piezas indicadas
# Si la verificación falla, se detiene antes de renderizar: en ese caso no imprimas.
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/bin/python
if [ $# -eq 0 ]; then set -- 2 3; fi
mkdir -p reportes

for p in "$@"; do
  case "$p" in
    1) $PY pieza1_fc_adapter.py ;;
    2) $PY pieza2_motor_adapter.py ;;
    3) $PY pieza3_camera_mount.py ;;
    *) echo "Pieza desconocida: $p"; exit 2 ;;
  esac
  $PY verificar.py --pieza "$p" | tee "reportes/verificacion_pieza$p.txt"
  $PY render.py --pieza "$p"
done
echo "Listo: stl/, step/, renders/, reportes/"
