#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIEZA 1 — Adaptador de controladora 20x20 -> 25.5x25.5
Frame "Roma 4in 175 T3" (stack 20x20, M2)  +  SpeedyBee F405 AIO 40A (25.5x25.5, M2)

Bloque elevador con agujeros CIEGOS a distinta altura:
  - Agujeros 20x20 (frame): ciegos desde la cara INFERIOR.
  - Agujeros 25.5 (AIO):    ciegos desde la cara SUPERIOR.
  - Cuatro bosses en forma de estadio (cónico) sobre cada diagonal, unidos por un
    marco cuadrado bajo. Centro abierto. La AIO solo apoya en 4 pads.

Coordenadas: origen en el centro de ambos patrones. Z=0 es la cara inferior (apoya
en la placa inferior del frame). Z=altura_total es la cara superior de los pads.

Uso:
    .venv/bin/python pieza1_fc_adapter.py        # genera STL + STEP de ambas versiones
"""
import math
from pathlib import Path

import cadquery as cq

# =============================================================================
# PARÁMETROS (mm) — edita aquí
# =============================================================================
patron_frame   = 20.0    # stack del frame, centro a centro (M2)
patron_aio     = 25.5    # montaje de la AIO, centro a centro (M2)
aio_lado       = 33.0    # contorno de la AIO: límite duro, nada puede salirse
contorno_ideal = 31.0    # contorno deseado del bloque (~31x31)

altura_total   = 7.0     # de la cara inferior a la cara superior de los pads
prof_inferior  = 3.0     # agujeros 20x20, ciegos desde abajo
prof_superior  = 3.0     # agujeros 25.5, ciegos desde arriba
solido_z_min   = 1.0     # material mínimo en Z entre fondos de agujeros (requisito)

diam_agujero = {
    "inserto":       3.2,   # inserto térmico M2 corto
    "autorroscante": 1.75,  # tornillo M2 directo al plástico
}
pared_min      = 1.2     # pared mínima alrededor de cada agujero

diam_pad       = 5.5     # pad de apoyo de la AIO (gomita). Crece si pared_min lo exige.
alto_pad       = 1.0     # cuánto sobresale el pad sobre el resto del bloque
                         # (despeje bajo la AIO = alto_pad + pestaña inferior de la gomita)

ancho_marco    = 2.5     # ancho del marco cuadrado que une los 4 bosses
alto_marco     = 4.0     # alto del marco, medido desde Z=0
eje_marco      = patron_frame / 2   # el eje del marco pasa por los agujeros 20x20

chaflan_inf    = 0.4     # chaflán 45° en el contorno de la cara inferior (pata de elefante)

# Exportación
tol_stl      = 0.005     # tolerancia lineal de la malla STL
tol_ang_stl  = 0.1       # tolerancia angular de la malla STL (rad)
nombre_base  = "fc_adapter_20_to_25p5"
sufijo       = {"inserto": "insert", "autorroscante": "selftap"}
DIR          = Path(__file__).resolve().parent
dir_stl      = DIR / "stl"
dir_step     = DIR / "step"

MODOS = ("inserto", "autorroscante")


# =============================================================================
# Valores derivados
# =============================================================================
def derivados(modo):
    r = diam_agujero[modo] / 2
    a_f = patron_frame / 2
    a_a = patron_aio / 2
    d = dict(
        modo=modo,
        r_agujero=r,
        a_frame=a_f,
        a_aio=a_a,
        # extremo del boss en el agujero del frame: suma el chaflán inferior para que la
        # pared siga siendo >= pared_min incluso en la primera capa
        r_boss_frame=max(diam_pad / 2, r + pared_min + chaflan_inf),
        # extremo del boss en el agujero de la AIO (= radio del pad)
        r_boss_aio=max(diam_pad / 2, r + pared_min),
        h_cuerpo=altura_total - alto_pad,
        z_techo_inferior=prof_inferior,                 # fondo del agujero de abajo
        z_piso_superior=altura_total - prof_superior,   # fondo del agujero de arriba
    )
    d["r_pad"] = d["r_boss_aio"]
    d["frame_holes"] = [(sx * a_f, sy * a_f) for sx in (1, -1) for sy in (1, -1)]
    d["aio_holes"] = [(sx * a_a, sy * a_a) for sx in (1, -1) for sy in (1, -1)]
    return d


def chequeos_previos(d):
    """Errores de parámetros que harían una pieza inválida (antes de modelar)."""
    errores = []
    if d["z_piso_superior"] - d["z_techo_inferior"] < solido_z_min - 1e-9:
        errores.append(
            f"prof_inferior + prof_superior + {solido_z_min} > altura_total "
            f"({prof_inferior}+{prof_superior}+{solido_z_min} > {altura_total})")
    if alto_marco > d["h_cuerpo"]:
        errores.append("alto_marco no puede ser mayor que altura_total - alto_pad")
    if d["z_piso_superior"] > d["h_cuerpo"]:
        errores.append("prof_superior debe ser >= alto_pad (el agujero debe entrar al cuerpo)")
    ext = d["a_aio"] + d["r_boss_aio"]
    if ext > aio_lado / 2:
        errores.append(f"el bloque ({2*ext:.2f} mm) se sale del contorno de la AIO ({aio_lado} mm)")
    if errores:
        raise ValueError("Parámetros inválidos:\n  - " + "\n  - ".join(errores))


# =============================================================================
# Modelo
# =============================================================================
def estadio(c1, r1, c2, r2, h):
    """Prisma con perfil de estadio cónico: envolvente convexa de dos círculos.

    Se construye con tangentes exactas + arcos por 3 puntos (no con Sketch.hull):
    así los arcos nunca cruzan la costura del cilindro y el STEP queda limpio.
    """
    (x1, y1), (x2, y2) = c1, c2
    D = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / D, (y2 - y1) / D        # eje del estadio
    vx, vy = -uy, ux                             # perpendicular
    s = (r1 - r2) / D                            # sin(alfa) de la tangente exterior
    c = math.sqrt(1 - s * s)
    npx, npy = ux * s + vx * c, uy * s + vy * c  # normal de la tangente "+"
    nmx, nmy = ux * s - vx * c, uy * s - vy * c  # normal de la tangente "-"
    A = (x1 + r1 * npx, y1 + r1 * npy)
    B = (x2 + r2 * npx, y2 + r2 * npy)
    C = (x2 + r2 * nmx, y2 + r2 * nmy)
    E = (x1 + r1 * nmx, y1 + r1 * nmy)
    lejos2 = (x2 + r2 * ux, y2 + r2 * uy)
    lejos1 = (x1 - r1 * ux, y1 - r1 * uy)
    return (cq.Workplane("XY").moveTo(*A).lineTo(*B).threePointArc(lejos2, C)
            .lineTo(*E).threePointArc(lejos1, A).close().extrude(h))


def construir(modo):
    d = derivados(modo)
    chequeos_previos(d)
    r = d["r_agujero"]

    # 1) Bosses: estadio cónico sobre cada diagonal (envolvente de dos círculos)
    cuerpo = None
    for cf, ca in zip(d["frame_holes"], d["aio_holes"]):
        boss = estadio(cf, d["r_boss_frame"], ca, d["r_boss_aio"], d["h_cuerpo"])
        cuerpo = boss if cuerpo is None else cuerpo.union(boss)

    # 2) Marco cuadrado bajo que une los bosses (centro abierto)
    lado_ext = 2 * (eje_marco + ancho_marco / 2)
    lado_int = 2 * (eje_marco - ancho_marco / 2)
    marco = (cq.Workplane("XY").rect(lado_ext, lado_ext).extrude(alto_marco)
             .cut(cq.Workplane("XY").rect(lado_int, lado_int).extrude(alto_marco)))
    cuerpo = cuerpo.union(marco)

    # 3) Chaflán en el contorno inferior (antes de los agujeros: no toca los agujeros)
    cuerpo = cuerpo.faces("<Z").edges().chamfer(chaflan_inf)

    # 4) Pads de apoyo de la AIO
    for (x, y) in d["aio_holes"]:
        pad = (cq.Workplane("XY").workplane(offset=d["h_cuerpo"])
               .center(x, y).circle(d["r_pad"]).extrude(alto_pad))
        cuerpo = cuerpo.union(pad)

    # 5) Agujeros ciegos (el cilindro de corte sobresale 0.5 mm por la cara abierta)
    eps = 0.5
    solido = cuerpo.val()
    for (x, y) in d["frame_holes"]:
        c = cq.Solid.makeCylinder(r, prof_inferior + eps,
                                  cq.Vector(x, y, -eps), cq.Vector(0, 0, 1))
        solido = solido.cut(c)
    for (x, y) in d["aio_holes"]:
        c = cq.Solid.makeCylinder(r, prof_superior + eps,
                                  cq.Vector(x, y, d["z_piso_superior"]), cq.Vector(0, 0, 1))
        solido = solido.cut(c)

    solido = solido.clean()
    if not solido.isValid():
        raise RuntimeError(f"[{modo}] el sólido resultante no es válido")
    if len(solido.Solids()) != 1:
        raise RuntimeError(f"[{modo}] se esperaba 1 sólido, hay {len(solido.Solids())}")
    return cq.Workplane("XY").add(solido), d


def rutas(modo):
    n = f"{nombre_base}_{sufijo[modo]}"
    return dir_stl / f"{n}.stl", dir_step / f"{n}.step"


def exportar(modo):
    wp, d = construir(modo)
    dir_stl.mkdir(exist_ok=True)
    dir_step.mkdir(exist_ok=True)
    stl, step = rutas(modo)
    cq.exporters.export(wp, str(stl), tolerance=tol_stl, angularTolerance=tol_ang_stl)
    cq.exporters.export(wp, str(step))
    bb = wp.val().BoundingBox()
    print(f"[{modo:13s}] {stl.name}  +  {step.name}   "
          f"bbox {bb.xlen:.2f} x {bb.ylen:.2f} x {bb.zlen:.2f} mm, "
          f"vol {wp.val().Volume()/1000:.3f} cm3")
    return stl, step


if __name__ == "__main__":
    for m in MODOS:
        exportar(m)
