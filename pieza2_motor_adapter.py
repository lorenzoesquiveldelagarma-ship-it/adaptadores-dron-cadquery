#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PIEZA 2 — Adaptador de motor 9x9 -> 12x12 (imprimir 4, + 1 o 2 de repuesto)
iFlight XING2 1404 (9x9, M2)  sobre el brazo del Roma 4in 175 T3 (12x12, M2).

Los patrones se miden en DIAGONAL (convención FPV): los 4 agujeros del motor están en
un círculo de Ø9 y los del brazo en uno de Ø12. Con la primera impresión, hecha con
medidas entre agujeros vecinos, ningún patrón coincidía (2026-11-18).

Disco espaciador:
  - Patrón del motor ROTADO 45° respecto al del brazo: agujeros pasantes Ø2.2 con
    avellanado de 90° en la cara INFERIOR para M2 de cabeza plana (la cabeza queda al ras
    o un poco hundida).
  - Patrón del brazo: agujeros CIEGOS desde la cara INFERIOR (no salen arriba).
  - Centro: alojamiento abierto arriba para el eje y el clip del motor, y un pasante
    chico para la punta del eje. No cabe un agujero de Ø5.5 completo: los tornillos del
    motor están a solo 4.5 mm del centro.
  - Rebaje opcional para el cable en la cara superior, del lado del brazo (solo si el
    disco sale de la campana del motor).

Coordenadas: origen en el eje del motor. Z=0 es la cara INFERIOR (apoya en el brazo).
Z=espesor es la cara SUPERIOR (apoya la base del motor). El brazo va hacia -X (180°) y
el patrón del brazo tiene los lados paralelos al brazo (agujeros a 45°, 135°...).

Uso:
    .venv/bin/python pieza2_motor_adapter.py      # genera STL + STEP
"""
import math
from pathlib import Path

import cadquery as cq

# =============================================================================
# PARÁMETROS (mm) — edita aquí
# =============================================================================
# Patrones de agujeros M2
patron_motor   = 9.0     # XING2 1404
patron_brazo   = 12.0    # brazo del frame (instructivo: "Motors: M2 (D12mm)")
medida_patron  = "diagonal"   # "diagonal": entre agujeros OPUESTOS (convención FPV)
                              # "vecinos":  entre agujeros vecinos (la primera versión)
rotacion_motor = 45.0    # grados; rotar 45° aleja los agujeros del motor de los del brazo

# Brazo
grosor_brazo               = 3.0    # instructivo del frame: "Arm board: 3mm"
                                    # (solo afecta el largo de los tornillos)
diam_agujero_central_brazo = 5.5    # confirmado (solo para el dibujo)
diam_pad_motor_brazo       = None   # PENDIENTE: medir. Con un número, el script exige
                                    # diam_exterior <= diam_pad_motor_brazo + 1

# Disco
espesor              = 4.0          # elegido 4.0 (default original 3.5): tapa de 1.0 mm
                                    # sobre los ciegos y M2x6 entra 2.1 mm en el motor
diam_exterior        = None         # None = mínimo que cumple pared_min (redondeado a 0.1)
pared_min            = 1.2
chaflan_inf          = 0.4          # chaflán 45° del borde inferior (pata de elefante)
compensar_chaflan    = False        # True: agranda el disco 2·chaflán para que la pared
                                    # siga en pared_min también en la primera capa

# Centro: alojamiento para el eje y el clip del motor (abierto arriba) + pasante chico
diam_alojamiento_clip = None        # None = el máximo con pared_min a los tornillos del motor
prof_alojamiento_clip = None        # None = el máximo con pared_min a los avellanados
diam_central_pasante  = 2.0         # deja pasar la punta del eje (Ø1.5 en el XING2 1404)

# Agujeros del motor (pasantes, avellanados abajo)
diam_agujero_motor = 2.2
diam_avellanado    = None           # Ø del avellanado en la cara inferior. None = el máximo que
                                    # deja pared_avellanado_brazo al agujero del brazo (4.2 con el
                                    # agujero de Ø1.9). v2 tenía 4.0 y las cabezas quedaban salidas
pared_avellanado_brazo = pared_min  # material mínimo entre el avellanado y el agujero del brazo.
                                    # v5 aceptó 1.05 (Ø4.35 + Ø2.0); el usuario pidió volver a 1.2
prof_rebaje_avellanado = 0.5        # cilindro del Ø del avellanado bajo el cono: la cabeza se
                                    # hunde esto de más. 0 = solo cono (v3)
diam_cabeza_plana  = 3.8            # cabeza M2 plana más chica esperada (DIN 965; DIN 7991 = 4.0).
                                    # Peor caso para cuánto entra el tornillo en el motor
angulo_avellanado  = 90.0

# Agujeros del brazo (el tornillo M2 sube desde abajo del brazo y rosca en el plástico)
diam_agujero_brazo = {
    "inserto":       3.2,   # inserto térmico M2 (ya no cabe con los patrones en diagonal)
    "autorroscante": 1.9,   # M2 directo al plástico. v4: 1.75 salía muy chico; v5: 2.0 obligaba
                            # a bajar la pared del avellanado a 1.075
}
agujero_brazo_pasante = True        # True: atraviesa todo el disco (v5). False: ciego
prof_agujero_brazo    = 3.0         # solo si no es pasante
margen_punta_arriba   = 0.5         # pasante: la punta queda al menos esto bajo la cara superior
                                    # (ahí apoya el motor)

# Rebaje para el cable (cara superior, centrado en la dirección del brazo)
ranura_cable       = True
ranura_prof        = 1.0
diam_campana_motor = 19.9           # XING2 1404: φ19.9 x 13.5 según las tiendas. El rebaje
holgura_campana    = 0.3            # solo se hace fuera de la campana

# Tornillería
rosca_max_motor  = 2.5              # máximo dentro del motor (bobinado)
rosca_min_brazo  = 2.0              # rosca mínima útil en el adaptador
margen_fondo     = 0.2              # el tornillo no debe tocar el fondo del agujero ciego
largos_m2        = (3, 4, 5, 6, 8, 10, 12)

# Exportación
tol_stl      = 0.005
tol_ang_stl  = 0.1
nombre_base  = "motor_adapter_9_to_12"
sufijo       = {"inserto": "insert", "autorroscante": "selftap"}
DIR          = Path(__file__).resolve().parent
dir_stl      = DIR / "stl"
dir_step     = DIR / "step"

# Solo autorroscante: con los patrones en diagonal, un inserto de Ø3.2 quedaría a 0.65 mm
# del avellanado del motor (el script lo rechaza si lo agregas).
MODOS = ("autorroscante",)


# =============================================================================
# Valores derivados
# =============================================================================
def polar(r, ang_deg):
    a = math.radians(ang_deg)
    return (r * math.cos(a), r * math.sin(a))


def radio_patron(p):
    """Radio del círculo de agujeros de un patrón cuadrado de 4 agujeros."""
    if medida_patron == "diagonal":
        return p / 2
    if medida_patron == "vecinos":
        return p / 2 * math.sqrt(2)
    raise ValueError(f"medida_patron debe ser 'diagonal' o 'vecinos', no {medida_patron!r}")


def agujeros_motor():
    """Patrón del motor: cuadrado con lados paralelos a los ejes, rotado rotacion_motor."""
    R = radio_patron(patron_motor)
    return [polar(R, 45 + rotacion_motor + 90 * k) for k in range(4)]


def agujeros_brazo():
    """Patrón del brazo: lados paralelos al brazo -> agujeros a 45°, 135°, 225°, 315°."""
    R = radio_patron(patron_brazo)
    return [polar(R, 45 + 90 * k) for k in range(4)]


def dist_punto_segmento(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def derivados(modo):
    r = diam_agujero_brazo[modo] / 2
    r_m = diam_agujero_motor / 2
    R_brazo = radio_patron(patron_brazo)
    R_motor = radio_patron(patron_motor)
    r_min = R_brazo + r + pared_min + (chaflan_inf if compensar_chaflan else 0.0)
    od_min_exacto = 2 * r_min
    od_min = math.ceil(od_min_exacto * 10 - 1e-9) / 10
    od = diam_exterior if diam_exterior else od_min
    half = math.radians(angulo_avellanado / 2)
    mh, bh = agujeros_motor(), agujeros_brazo()
    sep = min(math.hypot(a[0] - b[0], a[1] - b[1]) for a in mh for b in bh)
    # Avellanado: el mayor Ø (en pasos de 0.05) con pared al agujero del brazo y al pasante
    # central, medidos en la cara inferior, donde es más ancho
    r_cs_max = min(sep - r - pared_avellanado_brazo, R_motor - diam_central_pasante / 2 - pared_min)
    d_cs_max = math.floor(2 * r_cs_max * 20 + 1e-9) / 20
    d_cs = diam_avellanado if diam_avellanado else d_cs_max
    prof_cs = (d_cs - diam_agujero_motor) / 2 / math.tan(half)
    z_cs = prof_rebaje_avellanado              # base del cono (arriba del rebaje cilíndrico)
    hundimiento_cabeza = z_cs + (d_cs - diam_cabeza_plana) / 2 / math.tan(half)
    # Material entre el avellanado y el agujero del brazo, y hasta qué altura queda < pared_min
    pared_cs_brazo = sep - d_cs / 2 - r
    z_pared_ok = (z_cs + (pared_min - pared_cs_brazo) / math.tan(half)
                  if pared_cs_brazo < pared_min - 1e-9 else 0.0)
    prof_brazo = espesor if agujero_brazo_pasante else prof_agujero_brazo

    # Centro. Alojamiento: el mayor Ø con pared_min a los agujeros del motor...
    d_aloj_max = math.floor(2 * (R_motor - r_m - pared_min) * 10 + 1e-9) / 10
    d_aloj = diam_alojamiento_clip if diam_alojamiento_clip else d_aloj_max
    # ...y el fondo lo más bajo posible con pared_min al rebaje y al cono del avellanado
    # (medido en el plano radial que pasa por el eje de un tornillo del motor).
    rho = R_motor - d_aloj / 2
    z_fondo_min = None
    for k in range(0, int(espesor * 10) + 1):
        z = k / 10
        dmin = min(dist_punto_segmento((rho, z), (d_cs / 2, 0.0), (d_cs / 2, z_cs)),
                   dist_punto_segmento((rho, z), (d_cs / 2, z_cs), (r_m, z_cs + prof_cs)))
        if dmin >= pared_min - 1e-9:
            z_fondo_min = z
            break
    prof_aloj_max = espesor - z_fondo_min if z_fondo_min is not None else 0.0
    prof_aloj = prof_alojamiento_clip if prof_alojamiento_clip else prof_aloj_max

    d = dict(
        modo=modo, r_agujero=r, R_brazo=R_brazo, R_motor=R_motor,
        vec_brazo=R_brazo * math.sqrt(2), vec_motor=R_motor * math.sqrt(2),
        od_min_exacto=od_min_exacto, od_min=od_min, od=od,
        d_cs=d_cs, d_cs_max=d_cs_max, prof_cs=prof_cs, z_cs=z_cs,
        hundimiento_cabeza=hundimiento_cabeza,
        tapa=espesor - prof_brazo, prof_brazo=prof_brazo, pasante_brazo=agujero_brazo_pasante,
        pared_cs_brazo=pared_cs_brazo, z_pared_ok=z_pared_ok,
        motor_holes=mh, brazo_holes=bh, sep_motor_brazo=sep,
        d_aloj=d_aloj, d_aloj_max=d_aloj_max, prof_aloj=prof_aloj, prof_aloj_max=prof_aloj_max,
        z_aloj=espesor - prof_aloj, d_pasante=diam_central_pasante,
    )
    # Rebaje del cable: sector centrado en 180° (brazo), entre los dos agujeros del
    # brazo de ese lado (135° y 225°), con pared_min de separación a ellos. Solo si el
    # disco sale de la campana del motor.
    d["ranura"] = None
    if ranura_cable:
        R_in = diam_campana_motor / 2 + holgura_campana
        R_out = od / 2 + 1.0
        if R_in < od / 2 - 0.5:
            sep_r = r + pared_min + 0.05
            c135 = polar(R_brazo, 135)
            delta = None
            for k in range(0, 451):
                dl = k / 10
                a1 = 135 + dl
                if dist_punto_segmento(c135, polar(R_in, a1), polar(R_out, a1)) >= sep_r:
                    delta = dl
                    break
            if delta is not None and 180 - (135 + delta) > 2:
                d["ranura"] = dict(R_in=R_in, R_out=R_out, a1=135 + delta, a2=225 - delta,
                                   z0=espesor - ranura_prof)
    return d


def chequeos_previos(d):
    err = []
    r, r_m, rcs = d["r_agujero"], diam_agujero_motor / 2, d["d_cs"] / 2
    if not agujero_brazo_pasante and prof_agujero_brazo >= espesor:
        err.append("prof_agujero_brazo debe ser menor que espesor (agujero ciego)")
    if d["od"] < d["od_min_exacto"] - 1e-9:
        err.append(f"diam_exterior {d['od']} < mínimo {d['od_min_exacto']:.2f} "
                   f"(radio del brazo + agujero + pared_min)")
    if diam_pad_motor_brazo is not None and d["od"] > diam_pad_motor_brazo + 1 + 1e-9:
        err.append(f"AVISO: el adaptador (Ø{d['od']}) pasa del pad del brazo + 1 mm "
                   f"(Ø{diam_pad_motor_brazo + 1}). Revisar antes de seguir.")
    if d["z_cs"] < 0:
        err.append("prof_rebaje_avellanado no puede ser negativa")
    if d["z_cs"] + d["prof_cs"] >= espesor:
        err.append("el avellanado es más profundo que el disco")
    if d["d_cs"] < diam_cabeza_plana:
        err.append(f"avellanado Ø{d['d_cs']} más chico que la cabeza Ø{diam_cabeza_plana}: sobresale")
    # motor contra brazo
    if d["pared_cs_brazo"] < pared_avellanado_brazo - 1e-9:
        err.append(f"[{d['modo']}] entre el avellanado del motor y el agujero del brazo quedan "
                   f"{d['pared_cs_brazo']:.3f} mm < {pared_avellanado_brazo} (excepción aceptada)")
    if d["sep_motor_brazo"] - r_m - r < pared_min - 1e-9:
        err.append(f"[{d['modo']}] agujero del motor a {d['sep_motor_brazo'] - r_m - r:.2f} mm del "
                   f"agujero del brazo < pared_min {pared_min}")
    # centro
    if d["d_aloj"] > d["d_aloj_max"] + 1e-9:
        err.append(f"alojamiento Ø{d['d_aloj']} > máximo Ø{d['d_aloj_max']} "
                   f"(pared a los tornillos del motor)")
    if d["prof_aloj"] <= 0 or d["prof_aloj"] > d["prof_aloj_max"] + 1e-9:
        err.append(f"prof. del alojamiento {d['prof_aloj']} fuera de 0…{d['prof_aloj_max']:.1f}")
    if d["d_pasante"] >= d["d_aloj"]:
        err.append("el pasante central debe ser menor que el alojamiento")
    if d["R_motor"] - d["d_pasante"] / 2 - rcs < pared_min - 1e-9:
        err.append(f"pasante central Ø{d['d_pasante']} demasiado cerca de los avellanados")
    if d["R_brazo"] - r - d["d_aloj"] / 2 < pared_min - 1e-9:
        err.append("alojamiento central demasiado cerca de los agujeros del brazo")
    if err:
        raise ValueError("Parámetros inválidos:\n  - " + "\n  - ".join(err))


def tornilleria(modo):
    """Largos recomendados (M2 estándar) y lo que entra en cada lado."""
    d = derivados(modo)
    # motor: cabeza plana, el largo nominal incluye la cabeza; la punta queda en
    # z = hundimiento + L. Dentro del motor = punta - espesor.
    mot = []
    for L in largos_m2:
        dentro = d["hundimiento_cabeza"] + L - espesor
        if dentro > 0:
            mot.append((L, dentro))
    mot_ok = [m for m in mot if m[1] <= rosca_max_motor + 0.15]
    motor = max(mot_ok, key=lambda m: m[1]) if mot_ok else None
    # brazo: allen desde abajo; rosca dentro del adaptador. La punta no debe llegar al fondo
    # del ciego, o (pasante) a la cara superior, donde apoya el motor
    tope = espesor - margen_punta_arriba if agujero_brazo_pasante else prof_agujero_brazo - margen_fondo
    bra = [(L, L - grosor_brazo) for L in largos_m2 if rosca_min_brazo - 1e-9 <= L - grosor_brazo <= tope + 1e-9]
    brazo = max(bra, key=lambda b: b[1]) if bra else None
    return dict(motor=motor, motor_opciones=mot, brazo=brazo, tope_rosca_brazo=tope)


# =============================================================================
# Modelo
# =============================================================================
def sector(R_in, R_out, a1, a2, z0, h):
    am = (a1 + a2) / 2
    return (cq.Workplane("XY").workplane(offset=z0)
            .moveTo(*polar(R_in, a1)).lineTo(*polar(R_out, a1))
            .threePointArc(polar(R_out, am), polar(R_out, a2))
            .lineTo(*polar(R_in, a2))
            .threePointArc(polar(R_in, am), polar(R_in, a1))
            .close().extrude(h)).val()


def construir(modo):
    d = derivados(modo)
    chequeos_previos(d)
    eps = 0.5
    Z = cq.Vector(0, 0, 1)

    # 1) Disco con chaflán inferior (antes de cualquier agujero)
    disco = cq.Workplane("XY").circle(d["od"] / 2).extrude(espesor)
    disco = disco.faces("<Z").edges().chamfer(chaflan_inf)
    S = disco.val()

    # 2) Rebaje del cable en la cara superior
    rr = d["ranura"]
    if rr:
        S = S.cut(sector(rr["R_in"], rr["R_out"], rr["a1"], rr["a2"], rr["z0"], ranura_prof + 1))

    # 3) Centro: pasante chico + alojamiento del clip abierto arriba
    S = S.cut(cq.Solid.makeCylinder(d["d_pasante"] / 2, espesor + 2 * eps,
                                    cq.Vector(0, 0, -eps), Z))
    S = S.cut(cq.Solid.makeCylinder(d["d_aloj"] / 2, d["prof_aloj"] + eps,
                                    cq.Vector(0, 0, d["z_aloj"]), Z))

    # 4) Motor: pasantes + (rebaje cilíndrico) + avellanado 90° en la cara inferior
    t = math.tan(math.radians(angulo_avellanado / 2))
    z_cs = d["z_cs"]
    for (x, y) in d["motor_holes"]:
        S = S.cut(cq.Solid.makeCylinder(diam_agujero_motor / 2, espesor + 2 * eps,
                                        cq.Vector(x, y, -eps), Z))
        if z_cs > 1e-9:
            hueco = cq.Solid.makeCylinder(d["d_cs"] / 2, z_cs + eps, cq.Vector(x, y, -eps), Z).fuse(
                cq.Solid.makeCone(d["d_cs"] / 2, diam_agujero_motor / 2, d["prof_cs"],
                                  cq.Vector(x, y, z_cs), Z)).clean()
        else:
            hueco = cq.Solid.makeCone(d["d_cs"] / 2 + eps * t, diam_agujero_motor / 2,
                                      d["prof_cs"] + eps, cq.Vector(x, y, -eps), Z)
        S = S.cut(hueco)

    # 5) Brazo: pasantes (o ciegos) desde la cara inferior
    alto = d["prof_brazo"] + (2 * eps if d["pasante_brazo"] else eps)
    for (x, y) in d["brazo_holes"]:
        S = S.cut(cq.Solid.makeCylinder(d["r_agujero"], alto, cq.Vector(x, y, -eps), Z))

    S = S.clean()
    if not S.isValid():
        raise RuntimeError(f"[{modo}] el sólido resultante no es válido")
    if len(S.Solids()) != 1:
        raise RuntimeError(f"[{modo}] se esperaba 1 sólido, hay {len(S.Solids())}")
    return cq.Workplane("XY").add(S), d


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
    tor = tornilleria(modo)
    print(f"[{modo:13s}] {stl.name} + {step.name}   Ø{d['od']:.1f} x {espesor} mm, "
          f"vol {wp.val().Volume()/1000:.3f} cm3 | motor M2x{tor['motor'][0]} cab. plana "
          f"({tor['motor'][1]:.2f} dentro) | brazo M2x{tor['brazo'][0]} ({tor['brazo'][1]:.1f} rosca)")
    print(f"{'':16s}patrones ({medida_patron}): motor r={d['R_motor']:.3f} "
          f"(vecinos {d['vec_motor']:.2f}), brazo r={d['R_brazo']:.3f} (vecinos {d['vec_brazo']:.2f}), "
          f"motor-brazo {d['sep_motor_brazo']:.2f} | centro Ø{d['d_aloj']:g} x {d['prof_aloj']:.1f} "
          f"+ pasante Ø{d['d_pasante']:g} | avellanado Ø{d['d_cs']:g} x {d['prof_cs']:.3f} "
          f"sobre rebaje de {d['z_cs']:g} (cabeza Ø{diam_cabeza_plana} hundida "
          f"{d['hundimiento_cabeza']:.3f})")
    print(f"{'':16s}brazo: Ø{diam_agujero_brazo[modo]:g} {'pasante' if d['pasante_brazo'] else 'ciego'}"
          f" | avellanado ↔ brazo {d['pared_cs_brazo']:.3f} mm"
          + (f" (< {pared_min} hasta z={d['z_pared_ok']:.2f})" if d["z_pared_ok"] > 0 else ""))
    if d["ranura"]:
        rr = d["ranura"]
        print(f"{'':16s}rebaje cable: {rr['a1']:.1f}°–{rr['a2']:.1f}°, r >= {rr['R_in']:.2f}, "
              f"prof {ranura_prof}")
    return stl, step


if __name__ == "__main__":
    for m in MODOS:
        exportar(m)
