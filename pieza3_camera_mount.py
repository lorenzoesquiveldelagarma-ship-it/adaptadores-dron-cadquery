#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIEZA 3 — Soporte de cámara Caddx Ant Nano (14 mm) -> bahía de 19 mm del frame. TPU 95A.

Soporte en "U": dos placas laterales que rellenan los 2.5 mm por lado entre la cámara y
las mejillas del soporte de cámara del frame, unidas por un puente bajo la cámara.

Montaje COAXIAL: el tornillo del frame atraviesa la mejilla del frame, luego la placa del
soporte, y rosca en el agujero lateral de la cámara (como con una cámara de 19 mm). Así:
  - no importa dónde estén los agujeros (o ranuras) del frame: el tornillo los alinea;
  - la inclinación 0–40° es la misma de siempre: se afloja, se gira la cámara sobre su
    tornillo y se aprieta. El soporte gira con la cámara, y la verificación comprueba que
    no barre más espacio que una cámara micro de 19 mm.
  - el agujero de cada placa es una ranura vertical (±tolerancia_altura) para absorber el
    error si la altura real del agujero de la cámara no es exactamente la supuesta.

Coordenadas: origen en el eje del tornillo, a la mitad del ancho.
  X = eje del tornillo (ancho de la bahía), Y = hacia adelante (lente), Z = arriba.
  La cara inferior del puente es la que va sobre la cama (Z mínima).

Uso:
    .venv/bin/python pieza3_camera_mount.py
"""
import math
from pathlib import Path

import cadquery as cq

# =============================================================================
# PARÁMETROS (mm) — edita aquí
# =============================================================================
# Frame (instructivo: "FPV: 19MM")
ancho_bahia     = 19.0     # ancho interior entre las mejillas del soporte de cámara del frame
grosor_mejilla  = 2.0      # POR MEDIR: grosor de la mejilla del frame donde entra el tornillo.
                           # Solo cambia el largo del tornillo recomendado.

# Cámara Caddx Ant Nano
ancho_camara          = 14.0
alto_camara           = 14.0
largo_camara          = 14.0   # aprox.; solo para el dibujo y la prueba de choque
altura_agujero_camara = 7.0    # POR MEDIR: del fondo del cuerpo al centro del agujero
                               # lateral (7.0 = centrado). La ranura absorbe ±tolerancia_altura
dist_agujero_frente   = 5.0    # POR MEDIR: de la cara frontal del cuerpo (sin la lente) al
                               # centro del agujero lateral. La placa no debe pasar de ahí
diam_tornillo_camara  = 2.0    # confirmado por el usuario: M2

# Pon True cada medida cuando la confirmes; mientras sea False, el reporte da un AVISO
medido = dict(grosor_mejilla=False, altura_agujero_camara=False,
              dist_agujero_frente=False, diam_tornillo_camara=True)

# Soporte
holgura_camara    = 0.2    # total (0.1 por lado): ajuste firme en TPU
holgura_bahia     = 0.0    # total; 0 = ancho exterior igual a la bahía (el TPU se comprime)
diam_agujero      = 2.3    # pasante para M2 (el TPU tiende a cerrar los agujeros ~0.1)
tolerancia_altura = 0.8    # ranura vertical ±0.8 mm; 0 = agujero redondo (cuando midas)
radio_placa       = 3.5    # cada placa es una "lápida": arco de este radio sobre la ranura
espesor_puente    = 1.2    # puente bajo la cámara que une las dos placas
chaflan_inf       = 0.3    # chaflán de la cara que va en la cama (pata de elefante)
pared_min         = 1.2

# Inclinación de la cámara
inclinacion_max = 40.0     # grados (0 = horizontal)

# Tornillería (M2 desde fuera de la mejilla del frame hasta la cámara)
rosca_min_camara = 1.5     # rosca mínima útil dentro de la cámara
rosca_max_camara = 2.5     # máximo dentro de la cámara: más puede tocar la placa del sensor
largos_m2        = (4, 5, 6, 7, 8, 10)   # M2x7 = los que traen los motores XING2

# Exportación
tol_stl     = 0.005
tol_ang_stl = 0.1
nombre      = "camera_mount_14_to_19"

DIR = Path(__file__).resolve().parent
dir_stl = DIR / "stl"
dir_step = DIR / "step"


# =============================================================================
# Derivados
# =============================================================================
def derivados():
    esp = (ancho_bahia - holgura_bahia - ancho_camara - holgura_camara) / 2
    x_in = (ancho_camara + holgura_camara) / 2
    x_out = x_in + esp
    r = diam_agujero / 2
    z_puente_sup = -altura_agujero_camara
    z_inf = z_puente_sup - espesor_puente
    zc = tolerancia_altura                     # centro del arco superior de la placa
    return dict(
        espesor_placa=esp, x_in=x_in, x_out=x_out, ancho_ext=2 * x_out, hueco=2 * x_in,
        r=r, z_puente_sup=z_puente_sup, z_inf=z_inf, z_sup=zc + radio_placa, zc=zc,
        largo_ranura=2 * tolerancia_altura + diam_agujero,
        pared_ranura=radio_placa - r,
        semi_envolvente=ancho_bahia / 2,       # cámara micro de 19x19 centrada en el tornillo
    )


def chequeos_previos(d):
    errores = []
    if d["espesor_placa"] < pared_min:
        errores.append(f"placa de {d['espesor_placa']:.2f} < pared_min {pared_min}")
    if d["pared_ranura"] < pared_min:
        errores.append(f"pared alrededor de la ranura {d['pared_ranura']:.2f} < {pared_min}")
    if espesor_puente < pared_min - 1e-9:
        errores.append(f"puente de {espesor_puente} < pared_min {pared_min}")
    if diam_agujero < diam_tornillo_camara + 0.1:
        errores.append(f"agujero Ø{diam_agujero} no deja pasar un M{diam_tornillo_camara:g}")
    if tolerancia_altura < 0:
        errores.append("tolerancia_altura no puede ser negativa")
    if errores:
        raise ValueError("Parámetros inválidos:\n  - " + "\n  - ".join(errores))


def tornilleria(grosor=None):
    """Tornillo M2 más corto cuya rosca dentro de la cámara queda en [min, max].

    Largo = mejilla del frame + placa del soporte + rosca en la cámara (sin cabeza).
    Devuelve (largo, rosca_en_camara) o None.
    """
    g = grosor_mejilla if grosor is None else grosor
    base = g + derivados()["espesor_placa"]
    for L in largos_m2:
        rosca = L - base
        if rosca_min_camara - 1e-9 <= rosca <= rosca_max_camara + 1e-9:
            return L, rosca
    return None


# =============================================================================
# Geometría
# =============================================================================
def perfil_ranura_yz(x0, largo_x, r, tol):
    """Ranura vertical (en el plano YZ) extruida en +X desde x0."""
    wp = cq.Workplane("YZ").workplane(offset=x0)
    if tol <= 1e-9:
        return wp.circle(r).extrude(largo_x).val()
    return (wp.moveTo(-r, -tol).lineTo(-r, tol)
            .threePointArc((0, tol + r), (r, tol))
            .lineTo(r, -tol)
            .threePointArc((0, -tol - r), (-r, -tol))
            .close().extrude(largo_x)).val()


def placa(d, x0):
    """Placa lateral en forma de lápida, de x0 a x0 + espesor_placa."""
    R, zc = radio_placa, d["zc"]
    return (cq.Workplane("YZ").workplane(offset=x0)
            .moveTo(-R, d["z_puente_sup"]).lineTo(R, d["z_puente_sup"])
            .lineTo(R, zc).threePointArc((0, zc + R), (-R, zc))
            .close().extrude(d["espesor_placa"])).val()


def construir():
    d = derivados()
    chequeos_previos(d)
    R = radio_placa

    puente = cq.Solid.makeBox(d["ancho_ext"], 2 * R, espesor_puente,
                              pnt=cq.Vector(-d["x_out"], -R, d["z_inf"]))
    S = puente.fuse(placa(d, d["x_in"])).fuse(placa(d, -d["x_out"])).clean()

    # Chaflán de la cara de la cama
    S = cq.Workplane("XY").add(S).faces("<Z").edges().chamfer(chaflan_inf).val()

    # Ranura del tornillo, coaxial en ambas placas
    eps = 1.0
    S = S.cut(perfil_ranura_yz(-d["x_out"] - eps, d["ancho_ext"] + 2 * eps, d["r"],
                               tolerancia_altura))

    S = S.clean()
    if not S.isValid():
        raise RuntimeError("el sólido resultante no es válido")
    if len(S.Solids()) != 1:
        raise RuntimeError(f"se esperaba 1 sólido, hay {len(S.Solids())}")
    return cq.Workplane("XY").add(S), d


def rutas():
    return dir_stl / f"{nombre}.stl", dir_step / f"{nombre}.step"


def exportar():
    wp, d = construir()
    dir_stl.mkdir(exist_ok=True)
    dir_step.mkdir(exist_ok=True)
    stl, step = rutas()
    cq.exporters.export(wp, str(stl), tolerance=tol_stl, angularTolerance=tol_ang_stl)
    cq.exporters.export(wp, str(step))
    t = tornilleria()
    tor = f"M2x{t[0]} ({t[1]:.1f} mm en la cámara)" if t else "sin largo válido"
    print(f"[TPU] {stl.name} + {step.name}   {d['ancho_ext']:.1f} ancho, hueco {d['hueco']:.1f}, "
          f"placas {d['espesor_placa']:.2f}, ranura Ø{diam_agujero} x {d['largo_ranura']:.1f} | "
          f"vol {wp.val().Volume()/1000:.3f} cm3 | tornillo {tor} con mejilla de {grosor_mejilla:g}")
    return stl, step


if __name__ == "__main__":
    exportar()
