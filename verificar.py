#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Verificación geométrica de las piezas exportadas.

Lee el STEP FINAL de cada pieza (no el modelo en memoria) y mide sobre la B-rep:
  - centros y diámetros de agujeros (a partir de las caras cilíndricas reales)
  - distancias centro a centro de los patrones
  - profundidades, que sean ciegos, y material en Z entre fondos
  - paredes mínimas: distancia exacta (BRepExtrema) de cada agujero a toda cara
    no adyacente
  - espesores/alturas, contorno, chaflán, pads de apoyo, centro abierto
Imprime un reporte y termina con código 1 si algo falla.

Uso:
    .venv/bin/python verificar.py            # todas las piezas disponibles
    .venv/bin/python verificar.py --pieza 1
"""
import argparse
import math
import sys
from collections import defaultdict

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp_Face
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Pnt, gp_Vec

TOL = 2e-3          # tolerancia de comparación (mm)
PETG_DENS = 1.27    # g/cm3


# =============================================================================
# Utilidades de medición
# =============================================================================
class Reporte:
    def __init__(self, titulo):
        self.titulo = titulo
        self.fallas = 0
        self.avisos = 0
        print("\n" + "=" * 78)
        print(titulo)
        print("=" * 78)

    def seccion(self, t):
        print(f"\n-- {t}")

    def check(self, nombre, medido, criterio, ok, aviso=False):
        if ok:
            tag = " OK "
        elif aviso:
            tag = "AVISO"
            self.avisos += 1
        else:
            tag = "FALLA"
            self.fallas += 1
        print(f"  [{tag:^5}] {nombre:<46} {medido:<22} {criterio}")
        return ok

    def info(self, nombre, valor):
        print(f"  [ i ] {nombre:<46} {valor}")

    def cierre(self):
        estado = "APROBADA" if self.fallas == 0 else "RECHAZADA"
        print(f"\n  >>> {estado}: {self.fallas} falla(s), {self.avisos} aviso(s)")
        return self.fallas == 0


def cargar_step(path):
    wp = cq.importers.importStep(str(path))
    solidos = wp.solids().vals()
    return solidos


def bbox_exacta(shape):
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, b, False, False)
    xmin, ymin, zmin, xmax, ymax, zmax = b.Get()
    return xmin, ymin, zmin, xmax, ymax, zmax


def info_cilindro(f):
    s = BRepAdaptor_Surface(f.wrapped)
    c = s.Cylinder()
    loc, dr = c.Axis().Location(), c.Axis().Direction()
    umin, umax, vmin, vmax = BRepTools.UVBounds_s(f.wrapped)
    zmin = bbox_exacta(f)[2]
    zmax = bbox_exacta(f)[5]
    return dict(face=f, r=c.Radius(), x=loc.X(), y=loc.Y(),
                vertical=abs(abs(dr.Z()) - 1) < 1e-9,
                span=umax - umin, zmin=zmin, zmax=zmax)


def es_plano_horizontal(f):
    if f.geomType() != "PLANE":
        return False
    n = f.normalAt()
    return abs(abs(n.z) - 1) < 1e-9


def es_concava(f, x_eje, y_eje):
    """Cara cilíndrica cóncava (agujero): su normal saliente apunta hacia el eje."""
    umin, umax, vmin, vmax = BRepTools.UVBounds_s(f.wrapped)
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(f.wrapped).Normal((umin + umax) / 2, (vmin + vmax) / 2, p, n)
    return n.X() * (p.X() - x_eje) + n.Y() * (p.Y() - y_eje) < 0


def agujeros_verticales(solido, solo_completos=False):
    """Agrupa caras cilíndricas cóncavas por eje -> agujeros.

    solo_completos=True descarta cilindros cóncavos parciales (p. ej. la pared curva
    de un rebaje), que no son agujeros.
    """
    grupos = defaultdict(list)
    for f in solido.Faces():
        if f.geomType() != "CYLINDER":
            continue
        c = info_cilindro(f)
        if not c["vertical"]:
            continue
        if not es_concava(f, c["x"], c["y"]):
            continue  # convexo (boss/pad), no es agujero
        k = (round(c["x"], 3), round(c["y"], 3), round(c["r"], 3))
        grupos[k].append(c)
    agujeros = []
    for (x, y, r), cs in grupos.items():
        zmin = min(c["zmin"] for c in cs)
        zmax = max(c["zmax"] for c in cs)
        span = sum(c["span"] for c in cs)
        if solo_completos and span < 2 * math.pi - 1e-6:
            continue
        agujeros.append(dict(x=cs[0]["x"], y=cs[0]["y"], r=cs[0]["r"], d=2 * cs[0]["r"],
                             zmin=zmin, zmax=zmax, span=span,
                             caras=[c["face"] for c in cs]))
    return agujeros


def caras_adyacentes(solido, caras):
    """Caras del sólido que comparten alguna arista con 'caras'."""
    aristas = [e for f in caras for e in f.Edges()]
    out = []
    for f in solido.Faces():
        if any(f.isSame(c) for c in caras):
            continue
        if any(e.isSame(a) for e in f.Edges() for a in aristas):
            out.append(f)
    return out


def tapa_agujero(solido, h, z):
    """Cara plana horizontal que cierra el agujero h en la cota z (fondo del ciego)."""
    for f in solido.Faces():
        if not es_plano_horizontal(f):
            continue
        b = bbox_exacta(f)
        if abs(b[2] - z) > TOL:
            continue
        cx, cy = (b[0] + b[3]) / 2, (b[1] + b[4]) / 2
        if math.hypot(cx - h["x"], cy - h["y"]) < 0.01 and abs((b[3] - b[0]) - h["d"]) < 0.01:
            return f
    return None


def dist_min(caras_a, caras_b):
    best = (math.inf, None)
    caras_a = [c for c in caras_a if c is not None]
    caras_b = [c for c in caras_b if c is not None]
    for a in caras_a:
        for b in caras_b:
            dd = a.distance(b)
            if dd < best[0]:
                best = (dd, b)
    return best


def transiciones(f_dentro, a, b, n=400, iters=40):
    """Puntos de cambio dentro/fuera de f_dentro(t) en [a, b] (refinados por bisección)."""
    ts = [a + (b - a) * i / n for i in range(n + 1)]
    vals = [f_dentro(t) for t in ts]
    out = []
    for i in range(n):
        if vals[i] != vals[i + 1]:
            lo, hi, vlo = ts[i], ts[i + 1], vals[i]
            for _ in range(iters):
                m = (lo + hi) / 2
                if f_dentro(m) == vlo:
                    lo = m
                else:
                    hi = m
            out.append(((lo + hi) / 2, vlo, not vlo))
    return out


def robustez_step(S):
    """El STEP reimportado debe poder transformarse y cortarse (como en Fusion).

    Devuelve (n_caras_que_fallan_al_rotar, error_del_corte_de_prueba_en_%).
    """
    O, Z = cq.Vector(0, 0, 0), cq.Vector(0, 0, 1)
    malas = 0
    for f in S.Faces():
        try:
            f.rotate(O, Z, 37)
        except Exception:
            malas += 1
    try:
        Sr = S.rotate(O, Z, 37).rotate(O, Z, -37)
        caja = cq.Solid.makeBox(200, 200, 200, pnt=cq.Vector(-100, 0, -100))
        mitad = Sr.cut(caja).Volume() + Sr.intersect(caja).Volume()
        err = abs(mitad - S.Volume()) / S.Volume() * 100
    except Exception:
        err = math.inf
    return malas, err


def verificar_stl(R, stl, S):
    """El STL (lo que se imprime) debe ser cerrado y coincidir con el STEP."""
    import trimesh
    m = trimesh.load_mesh(str(stl))
    R.check("STL hermético (watertight)", str(m.is_watertight), "True", m.is_watertight)
    R.check("STL orientación de normales consistente", str(m.is_winding_consistent), "True",
            m.is_winding_consistent)
    err = abs(m.volume - S.Volume()) / S.Volume() * 100
    R.check("STL volumen vs STEP", f"{m.volume/1000:.4f} cm3 ({err:.2f} %)", "< 0.5 %", err < 0.5)
    b = bbox_exacta(S)
    db = max(abs(m.bounds[0][i] - b[i]) for i in range(3)) + \
        max(abs(m.bounds[1][i] - b[i + 3]) for i in range(3))
    R.check("STL caja envolvente vs STEP", fmt(db), "< 0.02 mm", db < 0.02)
    R.info("STL triángulos / tamaño", f"{len(m.faces)} / {stl.stat().st_size/1024:.0f} kB")


def fmt(v, u="mm", n=3):
    return f"{v:.{n}f} {u}"


def casi(a, b, tol=TOL):
    return abs(a - b) <= tol


def distancias_patron(pts):
    """Lados (vecinos) y diagonales de 4 puntos en cuadrado."""
    pares = []
    for i in range(4):
        for j in range(i + 1, 4):
            dx, dy = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
            pares.append(math.hypot(dx, dy))
    pares.sort()
    return pares[:4], pares[4:]


# =============================================================================
# PIEZA 1
# =============================================================================
def verificar_pieza1():
    import pieza1_fc_adapter as P

    ok_total = True
    for modo in P.MODOS:
        stl, step = P.rutas(modo)
        d = P.derivados(modo)
        R = Reporte(f"PIEZA 1 — {step.name}   (modo: {modo})")

        if not step.exists() or not stl.exists():
            R.check("archivos STL y STEP existen", "no", "ejecuta pieza1_fc_adapter.py", False)
            ok_total &= R.cierre()
            continue

        solidos = cargar_step(step)
        R.seccion("Sólido")
        R.check("número de sólidos en el STEP", str(len(solidos)), "= 1", len(solidos) == 1)
        S = solidos[0]
        R.check("sólido válido (BRepCheck)", str(S.isValid()), "True", S.isValid())
        malas, err = robustez_step(S)
        R.check("STEP: caras transformables (rotar)", f"{malas} con error", "= 0", malas == 0)
        R.check("STEP: corte booleano de prueba", f"err {err:.4f} %", "< 0.01 %", err < 0.01)
        vol = S.Volume() / 1000
        R.info("volumen / masa estimada PETG", f"{vol:.3f} cm3  /  {vol*PETG_DENS:.2f} g")
        verificar_stl(R, stl, S)

        # ---------------------------------------------------------------- contorno
        R.seccion("Contorno y alturas")
        xmin, ymin, zmin, xmax, ymax, zmax = bbox_exacta(S)
        lx, ly, lz = xmax - xmin, ymax - ymin, zmax - zmin
        R.info("caja envolvente", f"{lx:.3f} x {ly:.3f} x {lz:.3f} mm")
        R.check("centrado en el origen (X,Y)", f"{(xmax+xmin)/2:+.3f}, {(ymax+ymin)/2:+.3f}",
                "= 0, 0", casi((xmax + xmin) / 2, 0) and casi((ymax + ymin) / 2, 0))
        lim = P.aio_lado / 2
        R.check("dentro del contorno de la AIO", f"{max(lx, ly):.3f} mm",
                f"<= {P.aio_lado} mm", max(abs(xmin), abs(xmax), abs(ymin), abs(ymax)) <= lim + TOL)
        R.check("contorno ideal ~31x31", f"{max(lx, ly):.3f} mm",
                f"<= {P.contorno_ideal} mm (+0.2)", max(lx, ly) <= P.contorno_ideal + 0.2, aviso=True)
        R.check("margen al borde de la AIO (por lado)", fmt(lim - max(xmax, ymax)),
                ">= 0.5 mm", lim - max(xmax, ymax) >= 0.5)
        R.check("altura total", fmt(lz), f"= {P.altura_total} mm",
                casi(zmin, 0) and casi(lz, P.altura_total))

        # caras horizontales hacia arriba (tapas)
        tapas = defaultdict(list)
        for f in S.Faces():
            if es_plano_horizontal(f) and f.normalAt().z > 0:
                tapas[round(bbox_exacta(f)[2], 3)].append(f)
        niveles = sorted(tapas)
        R.info("niveles de caras superiores (Z)", ", ".join(f"{z:g}" for z in niveles))

        # ---------------------------------------------------------------- agujeros
        hs = agujeros_verticales(S)
        inf = [h for h in hs if casi(h["zmin"], 0)]
        sup = [h for h in hs if casi(h["zmax"], P.altura_total)]
        otros = [h for h in hs if h not in inf and h not in sup]
        R.seccion("Agujeros detectados en la B-rep")
        R.check("agujeros que abren abajo (20x20)", str(len(inf)), "= 4", len(inf) == 4)
        R.check("agujeros que abren arriba (25.5)", str(len(sup)), "= 4", len(sup) == 4)
        R.check("agujeros pasantes o no esperados", str(len(otros)), "= 0", len(otros) == 0)
        for h in hs:
            R.check(f"agujero ({h['x']:+.2f},{h['y']:+.2f}) cilindro completo",
                    f"{math.degrees(h['span']):.1f} deg", "= 360", casi(h["span"], 2 * math.pi, 1e-6))

        for nombre, grupo, patron, prof in (
                ("FRAME 20x20 (abajo)", inf, P.patron_frame, P.prof_inferior),
                ("AIO 25.5 (arriba)", sup, P.patron_aio, P.prof_superior)):
            R.seccion(f"Patrón {nombre}")
            if len(grupo) != 4:
                continue
            pts = sorted([(h["x"], h["y"]) for h in grupo])
            lados, diags = distancias_patron(pts)
            for i, L in enumerate(lados):
                R.check(f"distancia entre vecinos #{i+1}", fmt(L), f"= {patron} mm", casi(L, patron))
            for i, L in enumerate(diags):
                R.check(f"diagonal #{i+1}", fmt(L), f"= {patron*math.sqrt(2):.3f} mm",
                        casi(L, patron * math.sqrt(2)))
            cx = sum(p[0] for p in pts) / 4
            cy = sum(p[1] for p in pts) / 4
            R.check("centro del patrón", f"{cx:+.3f}, {cy:+.3f}", "= 0, 0", casi(cx, 0) and casi(cy, 0))
            # alineado con los ejes (sin rotación)
            ang = max(abs(abs(h["x"]) - abs(h["y"])) for h in grupo)
            R.check("patrón alineado a ejes (|x|=|y|)", fmt(ang), "= 0", casi(ang, 0))
            for h in grupo:
                tag = f"({h['x']:+.2f},{h['y']:+.2f})"
                R.check(f"Ø agujero {tag}", fmt(h["d"]), f"= {P.diam_agujero[modo]} mm",
                        casi(h["d"], P.diam_agujero[modo]))
                R.check(f"profundidad {tag}", fmt(h["zmax"] - h["zmin"]), f"= {prof} mm",
                        casi(h["zmax"] - h["zmin"], prof))
                # ciego: material inmediatamente más allá del fondo
                if grupo is inf:
                    dentro = S.isInside(cq.Vector(h["x"], h["y"], h["zmax"] + 0.05))
                    vacio = not S.isInside(cq.Vector(h["x"], h["y"], h["zmax"] - 0.05))
                else:
                    dentro = S.isInside(cq.Vector(h["x"], h["y"], h["zmin"] - 0.05))
                    vacio = not S.isInside(cq.Vector(h["x"], h["y"], h["zmin"] + 0.05))
                R.check(f"ciego (fondo cerrado) {tag}", "sí" if dentro and vacio else "NO",
                        "fondo con material", dentro and vacio)

        # ------------------------------------------------- pares por esquina (Z)
        R.seccion("Pares de agujeros por esquina (misma diagonal)")
        for hi in inf:
            hsup = min(sup, key=lambda h: math.hypot(h["x"] - hi["x"], h["y"] - hi["y"]))
            tag = f"esq ({'+' if hi['x']>0 else '-'},{'+' if hi['y']>0 else '-'})"
            dxy = math.hypot(hsup["x"] - hi["x"], hsup["y"] - hi["y"])
            R.check(f"{tag} distancia XY entre centros", fmt(dxy),
                    f"= {(P.patron_aio-P.patron_frame)/math.sqrt(2):.3f} mm",
                    casi(dxy, (P.patron_aio - P.patron_frame) / math.sqrt(2)))
            gap_z = hsup["zmin"] - hi["zmax"]
            R.check(f"{tag} material en Z entre fondos", fmt(gap_z),
                    f">= {P.solido_z_min} mm", gap_z >= P.solido_z_min - TOL)
            tap_i = tapa_agujero(S, hi, hi["zmax"])
            tap_s = tapa_agujero(S, hsup, hsup["zmin"])
            d3, _ = dist_min(hi["caras"] + [tap_i], hsup["caras"] + [tap_s])
            R.check(f"{tag} distancia 3D mínima entre vacíos", fmt(d3),
                    f">= {P.pared_min} mm", d3 >= P.pared_min - TOL)

        # ---------------------------------------------------------- paredes
        R.seccion("Paredes mínimas (BRepExtrema, cara del agujero -> caras no adyacentes)")
        todas_caras_hueco = []
        for h in hs:
            z_fondo = h["zmax"] if h in inf else h["zmin"]
            h["tapa"] = tapa_agujero(S, h, z_fondo)
            todas_caras_hueco += h["caras"] + ([h["tapa"]] if h["tapa"] else [])
        pared_global = math.inf
        for h in hs:
            tag = f"{'abajo ' if h in inf else 'arriba'} ({h['x']:+.2f},{h['y']:+.2f})"
            R.check(f"tapa del fondo encontrada {tag}", "sí" if h["tapa"] else "no", "",
                    h["tapa"] is not None)
            propias = h["caras"] + ([h["tapa"]] if h["tapa"] else [])
            excl = propias + caras_adyacentes(S, h["caras"])
            exteriores = [f for f in S.Faces()
                          if not any(f.isSame(e) for e in excl)
                          and not any(f.isSame(c) for c in todas_caras_hueco)]
            w_lat, f_lat = dist_min(h["caras"], exteriores)
            pared_global = min(pared_global, w_lat)
            R.check(f"pared lateral {tag}", fmt(w_lat), f">= {P.pared_min} mm "
                    f"(vs {f_lat.geomType().lower()})", w_lat >= P.pared_min - TOL)
            if h["tapa"] is not None:
                w_fondo, _ = dist_min([h["tapa"]], exteriores)
                R.check(f"fondo -> superficie más cercana {tag}", fmt(w_fondo),
                        f">= {P.pared_min} mm", w_fondo >= P.pared_min - TOL)
            # material sobre el eje, más allá del fondo ciego
            tz_ax = transiciones(lambda z, h=h: S.isInside(cq.Vector(h["x"], h["y"], z)),
                                 -0.5, zmax + 0.5, n=300)
            zs = [t[0] for t in tz_ax]
            if h in inf:
                sig = [z for z in zs if z > h["zmax"] + 0.01]
                axial = (sig[0] - h["zmax"]) if sig else 0
            else:
                ant = [z for z in zs if z < h["zmin"] - 0.01]
                axial = (h["zmin"] - ant[-1]) if ant else 0
            R.check(f"material en el eje tras el fondo {tag}", fmt(axial),
                    f">= {P.solido_z_min} mm", axial >= P.solido_z_min - TOL)
        R.info("pared mínima global", fmt(pared_global))

        # ------------------------------------------------- pads / apoyo de la AIO
        R.seccion("Apoyo de la AIO (cara superior)")
        top = tapas.get(round(zmax, 3), [])
        R.check("caras de apoyo en Z máx.", str(len(top)), "= 4 (solo pads)", len(top) == 4)
        for f in top:
            b = bbox_exacta(f)
            cx, cy = (b[0] + b[3]) / 2, (b[1] + b[4]) / 2
            dpad = b[3] - b[0]
            en_agujero = min(math.hypot(cx - h["x"], cy - h["y"]) for h in sup) if sup else 9
            R.check(f"pad ({cx:+.2f},{cy:+.2f}) centrado en agujero AIO", fmt(en_agujero), "= 0",
                    en_agujero < 0.01)
            R.check(f"pad ({cx:+.2f},{cy:+.2f}) diámetro", fmt(dpad),
                    f"~{P.diam_pad} (>= Øag+2·pared)", casi(dpad, 2 * d["r_pad"]) and dpad <= 6.5)
            R.check(f"pad ({cx:+.2f},{cy:+.2f}) pared", fmt((dpad - P.diam_agujero[modo]) / 2),
                    f">= {P.pared_min} mm", (dpad - P.diam_agujero[modo]) / 2 >= P.pared_min - TOL)
        if len(niveles) >= 2:
            z2 = niveles[-2]
            R.check("despeje pads -> resto del bloque", fmt(zmax - z2),
                    f"= {P.alto_pad} mm", casi(zmax - z2, P.alto_pad))
            R.info("despeje bajo PCB (+ gomita ~1 mm)", fmt(zmax - z2 + 1.0))

        # ------------------------------------------------------- marco y centro
        R.seccion("Marco y centro abierto")
        xm = P.eje_marco
        tz = transiciones(lambda z: S.isInside(cq.Vector(xm, 0, z)), -0.5, zmax + 0.5)
        alto_m = tz[-1][0] - tz[0][0] if len(tz) >= 2 else 0
        R.check("alto del marco (en x=eje, y=0)", fmt(alto_m), f"= {P.alto_marco} mm (>= 3)",
                casi(alto_m, P.alto_marco, 1e-3) and alto_m >= 3)
        tx = transiciones(lambda x: S.isInside(cq.Vector(x, 0, P.alto_marco / 2)), 0, lim + 1)
        if len(tx) == 2:
            ancho = tx[1][0] - tx[0][0]
            R.check("ancho del marco (a media altura)", fmt(ancho), f"= {P.ancho_marco} mm",
                    casi(ancho, P.ancho_marco, 1e-3))
            R.check("ventana central libre", f"{2*tx[0][0]:.3f} x {2*tx[0][0]:.3f} mm",
                    "centro abierto", tx[0][0] > 5)
        else:
            R.check("perfil del marco en y=0", f"{len(tx)} transiciones", "= 2", False)
        centro_libre = not any(S.isInside(cq.Vector(0, 0, z / 10)) for z in range(0, 71))
        R.check("eje central sin material (0,0,z)", "libre" if centro_libre else "OCUPADO",
                "libre", centro_libre)
        # chaflán 45°: sondeo a z0 sobre la cara inferior y se suma z0 de vuelta
        z0 = 0.002
        tx0 = transiciones(lambda x: S.isInside(cq.Vector(x, 0, z0)), 0, lim + 1)
        if len(tx0) == 2 and len(tx) == 2:
            ch = (tx0[0][0] - tx[0][0]) + z0
            R.check("chaflán inferior (en el marco, Z=0)", fmt(ch), f"= {P.chaflan_inf} mm",
                    casi(ch, P.chaflan_inf, 0.005))
        # chaflán en el contorno exterior (punta del estadio, sobre la diagonal)
        ext0 = transiciones(lambda t: S.isInside(cq.Vector(t, t, z0)), 10, lim * 1.5)
        ext1 = transiciones(lambda t: S.isInside(cq.Vector(t, t, 1.0)), 10, lim * 1.5)
        if ext0 and ext1:
            ch2 = (ext1[-1][0] - ext0[-1][0]) * math.sqrt(2) + z0
            R.check("chaflán inferior (contorno exterior)", fmt(ch2), f"= {P.chaflan_inf} mm",
                    casi(ch2, P.chaflan_inf, 0.005))

        ok_total &= R.cierre()
    return ok_total


# =============================================================================
# PIEZA 2
# =============================================================================
def circulos_de_cara(f):
    """[(radio, z, cx, cy)] de las aristas circulares de una cara."""
    out = []
    for e in f.Edges():
        if e.geomType() == "CIRCLE":
            c = e.Center()
            out.append((e.radius(), e.positionAt(0).z, c.x, c.y))
    return out


def verificar_pieza2():
    import pieza2_motor_adapter as P

    ok_total = True
    for modo in P.MODOS:
        stl, step = P.rutas(modo)
        d = P.derivados(modo)
        tor = P.tornilleria(modo)
        R = Reporte(f"PIEZA 2 — {step.name}   (modo: {modo})")
        if not step.exists() or not stl.exists():
            R.check("archivos STL y STEP existen", "no", "ejecuta pieza2_motor_adapter.py", False)
            ok_total &= R.cierre()
            continue

        solidos = cargar_step(step)
        R.seccion("Sólido")
        R.check("número de sólidos en el STEP", str(len(solidos)), "= 1", len(solidos) == 1)
        S = solidos[0]
        R.check("sólido válido (BRepCheck)", str(S.isValid()), "True", S.isValid())
        malas, err = robustez_step(S)
        R.check("STEP: caras transformables (rotar)", f"{malas} con error", "= 0", malas == 0)
        R.check("STEP: corte booleano de prueba", f"err {err:.4f} %", "< 0.01 %", err < 0.01)
        vol = S.Volume() / 1000
        R.info("volumen / masa estimada PETG", f"{vol:.3f} cm3  /  {vol*PETG_DENS:.2f} g (x4)")
        verificar_stl(R, stl, S)

        # ---------------------------------------------------------- disco
        R.seccion("Disco")
        xmin, ymin, zmin, xmax, ymax, zmax = bbox_exacta(S)
        esp = zmax - zmin
        ext = [info_cilindro(f) for f in S.Faces() if f.geomType() == "CYLINDER"]
        ext = [c for c in ext if c["vertical"] and math.hypot(c["x"], c["y"]) < 1e-6
               and not es_concava(c["face"], c["x"], c["y"])]
        od = 2 * max(c["r"] for c in ext) if ext else xmax - xmin
        R.check("Ø exterior (cilindro exterior)", fmt(od), f"= {d['od']} mm", casi(od, d["od"]))
        R.check("Ø exterior >= mínimo teórico", fmt(od),
                f">= {d['od_min_exacto']:.3f} ({d['R_brazo']:.3f} + r + {P.pared_min})",
                od >= d["od_min_exacto"] - TOL)
        R.check("centrado en el eje del motor", f"{(xmax+xmin)/2:+.3f}, {(ymax+ymin)/2:+.3f}",
                "= 0, 0", casi((xmax + xmin) / 2, 0) and casi((ymax + ymin) / 2, 0))
        R.check("espesor", fmt(esp), f"= {P.espesor} mm", casi(zmin, 0) and casi(esp, P.espesor))
        if P.diam_pad_motor_brazo is None:
            R.check("pad del brazo medido", "NO MEDIDO",
                    f"requiere pad >= Ø{od-1:.1f} (Øext - 1)", False, aviso=True)
        else:
            R.check("Ø exterior <= pad del brazo + 1", fmt(od),
                    f"<= {P.diam_pad_motor_brazo + 1:.2f} mm", od <= P.diam_pad_motor_brazo + 1 + TOL)

        # ---------------------------------------------------------- agujeros
        hs = agujeros_verticales(S, solo_completos=True)
        for h in hs:
            h["rc"] = math.hypot(h["x"], h["y"])
        cen = [h for h in hs if h["rc"] < 0.01]
        en_motor = [h for h in hs if abs(h["rc"] - d["R_motor"]) < 0.01]
        mot = [h for h in en_motor if abs(h["d"] - P.diam_agujero_motor) < 0.01]
        reb = [h for h in en_motor if abs(h["d"] - d["d_cs"]) < 0.01]
        bra = [h for h in hs if abs(h["rc"] - d["R_brazo"]) < 0.01]
        otros = [h for h in hs if h not in cen + mot + reb + bra]
        R.seccion("Agujeros detectados en la B-rep")
        R.check("central (pasante + alojamiento del clip)", str(len(cen)), "= 2", len(cen) == 2)
        R.check(f"motor (radio {d['R_motor']:.3f})", str(len(mot)), "= 4", len(mot) == 4)
        n_reb = 4 if d["z_cs"] > 1e-9 else 0
        R.check("rebajes cilíndricos bajo el avellanado", str(len(reb)), f"= {n_reb}", len(reb) == n_reb)
        R.check(f"brazo (radio {d['R_brazo']:.3f})", str(len(bra)), "= 4", len(bra) == 4)
        R.check("agujeros no esperados", str(len(otros)), "= 0", len(otros) == 0)

        R.seccion("Centro: eje y clip del motor")
        pas = [h for h in cen if casi(h["d"], d["d_pasante"])]
        alo = [h for h in cen if casi(h["d"], d["d_aloj"])]
        if len(pas) == 1 and len(alo) == 1:
            pas, alo = pas[0], alo[0]
            R.check("Ø alojamiento (abierto arriba)", fmt(alo["d"]), f"= {d['d_aloj']:g} mm",
                    casi(alo["d"], d["d_aloj"]))
            R.check("alojamiento: profundidad desde arriba", fmt(alo["zmax"] - alo["zmin"]),
                    f"= {d['prof_aloj']:.1f} mm (z {d['z_aloj']:.1f} → {P.espesor:g})",
                    casi(alo["zmin"], d["z_aloj"]) and casi(alo["zmax"], P.espesor))
            R.check("Ø pasante central", fmt(pas["d"]), f"= {d['d_pasante']:g} mm",
                    casi(pas["d"], d["d_pasante"]))
            R.check("pasante central: de la cara inferior al alojamiento",
                    f"z {pas['zmin']:.2f}→{pas['zmax']:.2f}", f"0 → {d['z_aloj']:.1f}",
                    casi(pas["zmin"], 0) and casi(pas["zmax"], d["z_aloj"]))
            abierto = not S.isInside(cq.Vector(0, 0, 0.02)) and \
                not S.isInside(cq.Vector(0, 0, P.espesor - 0.02))
            R.check("centro abierto en ambas caras", "sí" if abierto else "NO", "eje pasa", abierto)
            R.info("clip del motor", f"debe caber en Ø{d['d_aloj']:g} y sobresalir <= "
                   f"{d['prof_aloj']:.1f} mm bajo la base del motor")
        else:
            R.check("pasante y alojamiento identificados", f"{len(pas)} / {len(alo)}", "1 / 1", False)

        R.seccion(f"Patrón del MOTOR {P.patron_motor:g} ({P.medida_patron}) rotado "
                  f"{P.rotacion_motor:g}°")
        if len(mot) == 4:
            pts = [(h["x"], h["y"]) for h in mot]
            lados, diags = distancias_patron(pts)
            for i, L in enumerate(lados):
                R.check(f"distancia entre vecinos #{i+1}", fmt(L), f"= {d['vec_motor']:.3f} mm",
                        casi(L, d["vec_motor"]))
            for i, L in enumerate(diags):
                R.check(f"diagonal #{i+1}", fmt(L), f"= {2*d['R_motor']:.3f} mm",
                        casi(L, 2 * d["R_motor"]))
            for h in mot:
                ang = math.degrees(math.atan2(h["y"], h["x"])) % 360
                esperado = (45 + P.rotacion_motor) % 90
                rot_ok = abs(((ang - esperado + 45) % 90) - 45) < 0.01
                tag = f"({h['x']:+.3f},{h['y']:+.3f})"
                R.check(f"ángulo {tag}", f"{ang:.2f}°", f"≡ {esperado:g}° (mód 90)", rot_ok)
                R.check(f"Ø agujero {tag}", fmt(h["d"]), f"= {P.diam_agujero_motor} mm",
                        casi(h["d"], P.diam_agujero_motor))
                abierto_abajo = not S.isInside(cq.Vector(h["x"], h["y"], 0.02))
                abierto_arriba = not S.isInside(cq.Vector(h["x"], h["y"], P.espesor - 0.02))
                R.check(f"pasante {tag}", "sí" if abierto_abajo and abierto_arriba else "NO",
                        "abre en ambas caras", abierto_abajo and abierto_arriba)

        R.seccion("Avellanado (cara inferior, M2 cabeza plana)")
        conos = [f for f in S.Faces() if f.geomType() == "CONE"]
        for h in mot:
            tag = f"({h['x']:+.2f},{h['y']:+.2f})"
            cs = [f for f in conos if any(math.hypot(cx - h["x"], cy - h["y"]) < 1e-3
                                          for (_, _, cx, cy) in circulos_de_cara(f))]
            if len(cs) != 1:
                R.check(f"cono del avellanado {tag}", f"{len(cs)} caras", "= 1", False)
                continue
            circ = sorted(circulos_de_cara(cs[0]), key=lambda c: c[1])
            (rb, zb, _, _), (rt, zt, _, _) = circ[0], circ[-1]
            ang = 2 * math.degrees(math.atan2(rb - rt, zt - zb))
            R.check(f"ángulo incluido {tag}", f"{ang:.2f}°", f"= {P.angulo_avellanado:g}°",
                    casi(ang, P.angulo_avellanado, 0.05))
            R.check(f"Ø en la base del cono {tag}", fmt(2 * rb),
                    f"= {d['d_cs']:.2f} a z={d['z_cs']:g} (>= cabeza {P.diam_cabeza_plana})",
                    casi(zb, d["z_cs"]) and casi(2 * rb, d["d_cs"]) and 2 * rb >= P.diam_cabeza_plana)
            R.check(f"profundidad del cono {tag}", fmt(zt - zb), f"= {d['prof_cs']:.3f}",
                    casi(zt - zb, d["prof_cs"]) and casi(2 * rt, P.diam_agujero_motor))
            rr_ = [g for g in reb if math.hypot(g["x"] - h["x"], g["y"] - h["y"]) < 1e-3]
            z_base = 0.0
            if d["z_cs"] > 1e-9:
                ok_r = len(rr_) == 1 and casi(rr_[0]["zmin"], 0) and casi(rr_[0]["zmax"], d["z_cs"])
                R.check(f"rebaje cilíndrico {tag}",
                        f"Ø{rr_[0]['d']:.3f}, z {rr_[0]['zmin']:.2f}→{rr_[0]['zmax']:.2f}" if rr_ else "no",
                        f"Ø{d['d_cs']:g}, z 0 → {d['z_cs']:g}", ok_r)
                z_base = rr_[0]["zmax"] if ok_r else 0.0
            hund = z_base + (2 * rb - P.diam_cabeza_plana) / 2 / math.tan(math.radians(ang / 2))
            R.check(f"cabeza Ø{P.diam_cabeza_plana} hundida {tag}", fmt(hund),
                    f"= {d['hundimiento_cabeza']:.3f} (nunca sobresale)",
                    hund >= -TOL and casi(hund, d["hundimiento_cabeza"]))
        tcs = math.tan(math.radians(P.angulo_avellanado / 2))
        R.info("cabeza hundida según el Ø de cabeza",
               "  ".join(f"Ø{c:g}: {d['z_cs'] + (d['d_cs'] - c) / 2 / tcs:+.3f}"
                         for c in (3.8, 4.0, 4.2) if c <= d["d_cs"] + 1e-9))
        R.info("Ø de cabeza que entra", f"hasta {d['d_cs']:g} mm; "
               f"más grande queda salida aunque el rebaje sea más hondo")

        tipo_b = "pasantes" if d["pasante_brazo"] else "ciegos desde abajo"
        R.seccion(f"Patrón del BRAZO {P.patron_brazo:g} ({P.medida_patron}), {tipo_b}")
        if len(bra) == 4:
            pts = [(h["x"], h["y"]) for h in bra]
            lados, diags = distancias_patron(pts)
            for i, L in enumerate(lados):
                R.check(f"distancia entre vecinos #{i+1}", fmt(L), f"= {d['vec_brazo']:.3f} mm",
                        casi(L, d["vec_brazo"]))
            for i, L in enumerate(diags):
                R.check(f"diagonal #{i+1}", fmt(L), f"= {2*d['R_brazo']:.3f} mm",
                        casi(L, 2 * d["R_brazo"]))
            ang = max(abs(abs(h["x"]) - abs(h["y"])) for h in bra)
            R.check("patrón alineado al brazo (|x|=|y|)", fmt(ang), "= 0", casi(ang, 0))
            for h in bra:
                tag = f"({h['x']:+.2f},{h['y']:+.2f})"
                R.check(f"Ø agujero {tag}", fmt(h["d"]), f"= {P.diam_agujero_brazo[modo]} mm",
                        casi(h["d"], P.diam_agujero_brazo[modo]))
                R.check(f"abre abajo, profundidad {tag}", fmt(h["zmax"] - h["zmin"]),
                        f"= {d['prof_brazo']:g} desde Z=0",
                        casi(h["zmin"], 0) and casi(h["zmax"], d["prof_brazo"]))
                if d["pasante_brazo"]:
                    abierto = not S.isInside(cq.Vector(h["x"], h["y"], 0.02)) and \
                        not S.isInside(cq.Vector(h["x"], h["y"], P.espesor - 0.02))
                    R.check(f"pasante, abre en ambas caras {tag}", "sí" if abierto else "NO",
                            "atraviesa", abierto)
                else:
                    cerrado = S.isInside(cq.Vector(h["x"], h["y"], h["zmax"] + 0.05)) and \
                        S.isInside(cq.Vector(h["x"], h["y"], P.espesor - 0.02))
                    R.check(f"ciego, no sale arriba {tag}", "sí" if cerrado else "NO",
                            "material encima", cerrado)

        # ------------------------------------------------- conflicto de patrones
        R.seccion("Separación entre patrones (motor rotado vs brazo)")
        sin_rot = abs(d["R_brazo"] - d["R_motor"])
        R.info("si NO se rotara el motor (referencia)", f"{sin_rot:.3f} mm entre centros -> conflicto")
        if mot and bra:
            dmin = min(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for a in mot for b in bra)
            R.check("distancia mínima motor-brazo (centros)", fmt(dmin),
                    f"= {d['sep_motor_brazo']:.3f} mm", casi(dmin, d["sep_motor_brazo"]))

        # ---------------------------------------------------------- paredes
        R.seccion("Paredes mínimas (BRepExtrema a caras no adyacentes)")
        tapas_sup = [f for f in S.Faces() if es_plano_horizontal(f) and f.normalAt().z > 0
                     and casi(bbox_exacta(f)[2], P.espesor)]
        chaflan = [f for f in conos if math.hypot(*circulos_de_cara(f)[0][2:4]) < 1e-3]

        def es_de(f, lista):
            return any(f.isSame(g) for g in lista)

        for h in hs:
            h["tapa"] = tapa_agujero(S, h, h["zmax"]) if (h in bra and not d["pasante_brazo"]) else None
            h["cono"] = None
            h["avell"] = []
            if h in mot:
                cs = [f for f in conos if any(math.hypot(cx - h["x"], cy - h["y"]) < 1e-3
                                              for (_, _, cx, cy) in circulos_de_cara(f))]
                h["cono"] = cs[0] if cs else None
                for g in reb:
                    if math.hypot(g["x"] - h["x"], g["y"] - h["y"]) < 1e-3:
                        h["avell"] = list(g["caras"])
                h["avell"] += [h["cono"]] if h["cono"] else []
                h["propias"] = h["caras"] + h["avell"]
            else:
                h["propias"] = [c for c in h["caras"] + [h["tapa"]] if c is not None]
        caras_avell = [f for h in mot for f in h["avell"]]
        caras_brazo = [f for h in bra for f in h["caras"]]

        # El centro escalonado (pasante + alojamiento + escalón) se mide como un solo hueco
        cen_feat = cen
        if isinstance(alo, dict) and isinstance(pas, dict):
            escalon = tapa_agujero(S, alo, alo["zmin"])
            cen_feat = [dict(x=0.0, y=0.0, propias=[c for c in pas["caras"] + alo["caras"] + [escalon]
                                                   if c is not None])]

        # La pareja avellanado del motor <-> agujero del brazo es la excepción aceptada: se mide
        # aparte (abajo) y aquí no cuenta
        pared_global = math.inf
        for grupo, nombre in ((cen_feat, "central"), (mot, "motor"), (bra, "brazo")):
            for h in grupo:
                tag = f"{nombre:7s} ({h['x']:+.2f},{h['y']:+.2f})"
                excl = h["propias"] + caras_adyacentes(S, h["propias"])
                if nombre == "motor":
                    excl = excl + caras_brazo
                if nombre == "brazo":
                    excl = excl + caras_avell
                resto = [f for f in S.Faces() if not es_de(f, excl)]
                generales = [f for f in resto if not es_de(f, tapas_sup) and not es_de(f, chaflan)]
                w, fw = dist_min(h["propias"], generales)
                pared_global = min(pared_global, w)
                R.check(f"pared {tag}", fmt(w), f">= {P.pared_min} (vs {fw.geomType().lower() if fw else '-'})",
                        w >= P.pared_min - TOL)
                if nombre == "brazo":
                    if h["tapa"] is not None:
                        wt, _ = dist_min([h["tapa"]], [f for f in resto if es_de(f, tapas_sup)])
                        R.check(f"tapa sobre el ciego {tag}", fmt(wt),
                                f">= {P.pared_min} ({P.espesor:g} − {P.prof_agujero_brazo:g})",
                                wt >= P.pared_min - TOL, aviso=True)
                    wc, _ = dist_min(h["caras"], [f for f in resto if es_de(f, chaflan)])
                    R.check(f"pared en 1ª capa (chaflán) {tag}", fmt(wc),
                            f">= {P.pared_min} (compensar_chaflan=False)", wc >= P.pared_min - TOL,
                            aviso=True)
        R.info("pared mínima (fuera de tapa y chaflán)", fmt(pared_global))

        R.seccion("Avellanado del motor ↔ agujero del brazo"
                  + (" (excepción aceptada)" if P.pared_avellanado_brazo < P.pared_min else ""))
        for h in mot:
            tag = f"({h['x']:+.2f},{h['y']:+.2f})"
            wb, _ = dist_min([c for c in h["caras"] if not es_de(c, h["avell"])], caras_brazo)
            R.check(f"agujero del motor ↔ brazo {tag}", fmt(wb), f">= {P.pared_min}",
                    wb >= P.pared_min - TOL)
            wa, _ = dist_min(h["avell"], caras_brazo)
            R.check(f"avellanado ↔ brazo, mínimo pedido {tag}", fmt(wa),
                    f">= {P.pared_avellanado_brazo} (= {d['pared_cs_brazo']:.3f})",
                    wa >= P.pared_avellanado_brazo - TOL and casi(wa, d["pared_cs_brazo"]))
            R.check(f"avellanado ↔ brazo vs pared_min {tag}", fmt(wa),
                    f">= {P.pared_min}" + (f" (menos solo de z=0 a {d['z_pared_ok']:.2f})"
                                           if d["z_pared_ok"] > 0 else ""),
                    wa >= P.pared_min - TOL, aviso=True)

        # ---------------------------------------------- cara superior (motor)
        R.seccion("Cara superior: apoyo del motor")
        R.check("nada sobresale de la cara superior", fmt(zmax), f"= {P.espesor}", casi(zmax, P.espesor))
        r_ap = min(P.diam_campana_motor / 2, od / 2 - 0.05)
        malos, n = 0, 0
        abiertos_arriba = cen + mot + (bra if d["pasante_brazo"] else [])
        evitar = [(h["x"], h["y"], h["r"] + 0.05) for h in abiertos_arriba]
        for i in range(1, 41):
            rr = r_ap * i / 40
            for k in range(0, 360, 6):
                x, y = polar_xy(rr, k)
                if any(math.hypot(x - a, y - b) < ra for a, b, ra in evitar):
                    continue
                n += 1
                if not S.isInside(cq.Vector(x, y, P.espesor - 0.02)):
                    malos += 1
        R.check(f"apoyo continuo hasta r={r_ap:.2f} (campana o borde del disco)",
                f"{n-malos}/{n} puntos", "todos con material", malos == 0)

        # ---------------------------------------------------------- rebaje
        R.seccion("Rebaje para el cable")
        rr = d["ranura"]
        if not P.ranura_cable:
            R.info("rebaje", "desactivado (ranura_cable=False)")
        elif rr is None and P.diam_campana_motor / 2 + P.holgura_campana >= od / 2 - 0.5:
            R.info("rebaje", f"no hace falta: el disco (Ø{od:.1f}) queda dentro de la campana "
                   f"(Ø{P.diam_campana_motor:g}); el cable baja por fuera del disco")
        elif rr is None:
            R.check("rebaje generado", "no", "cabe entre agujeros", False, aviso=True)
        else:
            pisos = [f for f in S.Faces() if es_plano_horizontal(f) and f.normalAt().z > 0
                     and casi(bbox_exacta(f)[2], P.espesor - P.ranura_prof)]
            R.check("piso del rebaje", f"{len(pisos)} cara(s) a Z={P.espesor-P.ranura_prof:g}",
                    f"prof {P.ranura_prof} mm", len(pisos) == 1)
            if pisos:
                b = bbox_exacta(pisos[0])
                c = pisos[0].Center()
                ang_c = math.degrees(math.atan2(c.y, c.x)) % 360
                R.check("centrado en la dirección del brazo", f"{ang_c:.2f}°", "= 180°",
                        casi(ang_c, 180, 0.01))
                r_in = min(math.hypot(v.X, v.Y) for v in pisos[0].Vertices())
                R.check("borde interior fuera de la campana", fmt(r_in), f">= {r_ap:.2f}",
                        r_in >= r_ap - TOL)
                R.info("sector / ancho radial", f"{rr['a1']:.1f}°–{rr['a2']:.1f}° / "
                       f"{od/2 - r_in:.2f} mm (r {r_in:.2f}→{od/2:.2f})")
                R.info("salida del cable del motor", "135° o 225° (entre dos tornillos del motor)")

        # ---------------------------------------------------------- tornillos
        R.seccion("Tornillería calculada")
        m = tor["motor"]
        R.check("motor: M2 cabeza plana", f"M2x{m[0]} -> {m[1]:.2f} mm dentro",
                f"<= {P.rosca_max_motor} mm en el motor", m[1] <= P.rosca_max_motor + TOL, aviso=True)
        b = tor["brazo"]
        R.check("brazo: M2 allen desde abajo", f"M2x{b[0]} -> {b[1]:.2f} mm de rosca",
                f"{P.rosca_min_brazo} … {tor['tope_rosca_brazo']:.1f} "
                f"({'punta >= ' + str(P.margen_punta_arriba) + ' bajo la cara superior' if d['pasante_brazo'] else 'fondo a ' + str(P.prof_agujero_brazo)})",
                P.rosca_min_brazo - TOL <= b[1] <= tor["tope_rosca_brazo"] + TOL)

        ok_total &= R.cierre()
    return ok_total


def polar_xy(r, ang_deg):
    a = math.radians(ang_deg)
    return r * math.cos(a), r * math.sin(a)


# =============================================================================
# PIEZA 3
# =============================================================================
TPU_DENS = 1.21     # g/cm3


def cilindro_eje(f):
    """Cilindro con eje arbitrario: radio, punto del eje, dirección y si es cóncavo."""
    c = BRepAdaptor_Surface(f.wrapped).Cylinder()
    ax = c.Axis()
    loc = (ax.Location().X(), ax.Location().Y(), ax.Location().Z())
    dr = (ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
    umin, umax, vmin, vmax = BRepTools.UVBounds_s(f.wrapped)
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(f.wrapped).Normal((umin + umax) / 2, (vmin + vmax) / 2, p, n)
    v = [p.X() - loc[0], p.Y() - loc[1], p.Z() - loc[2]]
    k = sum(v[i] * dr[i] for i in range(3))
    v = [v[i] - k * dr[i] for i in range(3)]
    concava = n.X() * v[0] + n.Y() * v[1] + n.Z() * v[2] < 0
    return dict(face=f, r=c.Radius(), loc=loc, dir=dr, concava=concava)


def normales_muestreadas(f, n=7):
    """Normales salientes de la cara en una malla n x n de su dominio UV."""
    umin, umax, vmin, vmax = BRepTools.UVBounds_s(f.wrapped)
    prop = BRepGProp_Face(f.wrapped)
    out = []
    for i in range(n):
        for j in range(n):
            u = umin + (umax - umin) * (i + 0.5) / n
            v = vmin + (vmax - vmin) * (j + 0.5) / n
            p, nv = gp_Pnt(), gp_Vec()
            prop.Normal(u, v, p, nv)
            m = nv.Magnitude()
            if m > 1e-12:
                out.append((p.Z(), nv.Z() / m))
    return out


def verificar_pieza3():
    import pieza3_camera_mount as P

    stl, step = P.rutas()
    d = P.derivados()
    R = Reporte(f"PIEZA 3 — {step.name}   (TPU 95A)")
    if not step.exists() or not stl.exists():
        R.check("archivos STL y STEP existen", "no", "ejecuta pieza3_camera_mount.py", False)
        return R.cierre()

    solidos = cargar_step(step)
    R.seccion("Sólido")
    R.check("número de sólidos en el STEP", str(len(solidos)), "= 1", len(solidos) == 1)
    S = solidos[0]
    R.check("sólido válido (BRepCheck)", str(S.isValid()), "True", S.isValid())
    malas, err = robustez_step(S)
    R.check("STEP: caras transformables (rotar)", f"{malas} con error", "= 0", malas == 0)
    R.check("STEP: corte booleano de prueba", f"err {err:.4f} %", "< 0.01 %", err < 0.01)
    vol = S.Volume() / 1000
    R.info("volumen / masa estimada TPU", f"{vol:.3f} cm3  /  {vol*TPU_DENS:.2f} g")
    verificar_stl(R, stl, S)

    planas = [f for f in S.Faces() if f.geomType() == "PLANE"]
    xmin, ymin, zmin, xmax, ymax, zmax = bbox_exacta(S)

    # ------------------------------------------------------------ anchos
    R.seccion("Anchos (eje del tornillo = X)")
    ancho = xmax - xmin
    R.check("ancho exterior", fmt(ancho), f"= bahía {P.ancho_bahia:g} − {P.holgura_bahia:g}",
            casi(ancho, P.ancho_bahia - P.holgura_bahia))
    caras_x = [f for f in planas if abs(abs(f.normalAt().x) - 1) < 1e-9]
    ext = {+1: None, -1: None}
    inte = {+1: None, -1: None}
    for f in caras_x:
        x = f.Center().x
        lado = 1 if x > 0 else -1
        hacia_afuera = f.normalAt().x * lado > 0
        if hacia_afuera:
            ext[lado] = f
        else:
            inte[lado] = f
    ok_caras = all(ext.values()) and all(inte.values())
    R.check("caras interiores y exteriores de las placas", "4 encontradas" if ok_caras else "faltan",
            "2 + 2", ok_caras)
    if ok_caras:
        hueco = inte[1].Center().x - inte[-1].Center().x
        R.check("hueco para la cámara (entre placas)", fmt(hueco),
                f"= {P.ancho_camara:g} + {P.holgura_camara:g} de holgura",
                casi(hueco, P.ancho_camara + P.holgura_camara))
        R.check("holgura por lado con la cámara", fmt((hueco - P.ancho_camara) / 2),
                "0.05 … 0.25 (ajuste firme en TPU)", 0.05 - TOL <= (hueco - P.ancho_camara) / 2 <= 0.25)
        for lado, nombre in ((-1, "izquierda (−X)"), (1, "derecha (+X)")):
            e = inte[lado].distance(ext[lado])
            R.check(f"espesor placa {nombre}", fmt(e), f"= {d['espesor_placa']:.2f} y >= {P.pared_min}",
                    casi(e, d["espesor_placa"]) and e >= P.pared_min - TOL)

    # ------------------------------------------------------------ ranuras
    R.seccion("Ranuras del tornillo (coaxiales con el agujero de la cámara)")
    cil = [cilindro_eje(f) for f in S.Faces() if f.geomType() == "CYLINDER"]
    ejes_x = [c for c in cil if abs(abs(c["dir"][0]) - 1) < 1e-9]
    ran = [c for c in ejes_x if c["concava"]]
    arcos = [c for c in ejes_x if not c["concava"]]
    otras = [c for c in cil if c not in ejes_x]
    R.check("superficies cilíndricas fuera del eje X", str(len(otras)), "= 0", len(otras) == 0)
    n_esp = 4 if P.tolerancia_altura > 1e-9 else 2
    R.check("caras cilíndricas de las ranuras", str(len(ran)), f"= {n_esp} (2 placas)", len(ran) == n_esp)
    centros = {}
    for lado, nombre in ((-1, "izquierda"), (1, "derecha")):
        cs = [c for c in ran if (bbox_exacta(c["face"])[0] + bbox_exacta(c["face"])[3]) / 2 * lado > 0]
        if not cs:
            R.check(f"ranura placa {nombre}", "no encontrada", "", False)
            continue
        diam = 2 * max(c["r"] for c in cs)
        R.check(f"ancho ranura placa {nombre}", fmt(diam), f"= Ø{P.diam_agujero:g}",
                all(casi(2 * c["r"], P.diam_agujero) for c in cs))
        zs = [c["loc"][2] for c in cs]
        ys = [c["loc"][1] for c in cs]
        largo = max(zs) - min(zs) + diam
        R.check(f"largo ranura placa {nombre} (vertical)", fmt(largo),
                f"= Ø + 2×{P.tolerancia_altura:g} = {d['largo_ranura']:.2f}", casi(largo, d["largo_ranura"]))
        cy, cz = sum(ys) / len(ys), (max(zs) + min(zs)) / 2
        centros[lado] = (cy, cz)
        bx = [bbox_exacta(c["face"]) for c in cs]
        pasa = all(casi(b[3] - b[0], d["espesor_placa"]) for b in bx)
        R.check(f"ranura {nombre} atraviesa la placa", "sí" if pasa else "no",
                f"largo = {d['espesor_placa']:.2f}", pasa)
    if len(centros) == 2:
        (y1, z1), (y2, z2) = centros[-1], centros[1]
        R.check("ranuras coaxiales (izq. vs der.)", fmt(math.hypot(y1 - y2, z1 - z2)), "= 0",
                math.hypot(y1 - y2, z1 - z2) < TOL)
        R.check("centro de ranura en el eje (Y, Z)", f"({y1:+.3f}, {z1:+.3f})", "(0, 0)",
                abs(y1) < TOL and abs(z1) < TOL)
    # paso libre del tornillo en todo el rango de la ranura
    dt = P.diam_tornillo_camara
    peor = 0.0
    for s in (-P.tolerancia_altura, 0.0, P.tolerancia_altura):
        t = cq.Solid.makeCylinder(dt / 2, d["ancho_ext"] + 4, cq.Vector(-d["x_out"] - 2, 0, s),
                                  cq.Vector(1, 0, 0))
        peor = max(peor, S.intersect(t).Volume())
    R.check(f"paso libre de un M{dt:g} en Z = 0 y ±{P.tolerancia_altura:g}", f"choque {peor:.5f} mm3",
            "= 0", peor < 1e-6)

    # ------------------------------------------------------------ paredes
    R.seccion("Paredes")
    caras_ranura = [c["face"] for c in ran]
    caras_ranura += [f for f in planas if abs(abs(f.normalAt().y) - 1) < 1e-9
                     and abs(abs(f.Center().y) - d["r"]) < 1e-6]
    excl = caras_adyacentes(S, caras_ranura)
    resto = [f for f in S.Faces() if not any(f.isSame(c) for c in caras_ranura + excl)]
    pm, _ = dist_min(caras_ranura, resto)
    R.check("pared mínima alrededor de las ranuras", fmt(pm), f">= {P.pared_min}", pm >= P.pared_min - TOL)
    R.info("pared teórica arriba / adelante / atrás", f"{d['pared_ranura']:.2f} mm (radio {P.radio_placa:g} − {d['r']:.2f})")
    fondo = [f for f in planas if f.normalAt().z < -1 + 1e-9 and casi(f.Center().z, zmin)]
    techo = [f for f in planas if f.normalAt().z > 1 - 1e-9 and abs(f.Center().x) < 1e-6
             and casi(f.Center().z, d["z_puente_sup"])]
    R.check("cara de cama (abajo) y asiento de la cámara", f"{len(fondo)} / {len(techo)}", "1 / 1",
            len(fondo) == 1 and len(techo) == 1)
    if fondo and techo:
        ep = techo[0].Center().z - zmin
        R.check("espesor del puente", fmt(ep), f"= {P.espesor_puente:g} y >= {P.pared_min}",
                casi(ep, P.espesor_puente) and ep >= P.pared_min - TOL)
        bt = bbox_exacta(techo[0])
        R.check("ancho del asiento (entre placas)", fmt(bt[3] - bt[0]), f"= hueco {d['hueco']:.2f}",
                casi(bt[3] - bt[0], d["hueco"]))
        bf = bbox_exacta(fondo[0])
        ch_x = (ancho - (bf[3] - bf[0])) / 2
        ch_y = ((ymax - ymin) - (bf[4] - bf[1])) / 2
        R.check("chaflán de la cara de cama (X / Y)", f"{ch_x:.3f} / {ch_y:.3f}", f"= {P.chaflan_inf}",
                casi(ch_x, P.chaflan_inf) and casi(ch_y, P.chaflan_inf))

    # ------------------------------------------------------------ cámara
    R.seccion("Ajuste de la cámara (cuerpo 14×14, agujero a la altura nominal)")
    if techo:
        h = 0 - techo[0].Center().z
        R.check("centro de ranura → asiento de la cámara", fmt(h),
                f"= altura del agujero {P.altura_agujero_camara:g} (no medida)",
                casi(h, P.altura_agujero_camara))
    cam = cq.Solid.makeBox(P.ancho_camara, P.largo_camara, P.alto_camara,
                           pnt=cq.Vector(-P.ancho_camara / 2, P.dist_agujero_frente - P.largo_camara,
                                         -P.altura_agujero_camara))
    choque = S.intersect(cam).Volume()
    R.check("choque soporte ↔ cuerpo de la cámara", f"{choque:.5f} mm3", "= 0", choque < 1e-6)
    R.check("la placa no pasa de la cara frontal", f"Y máx {ymax:.2f}",
            f"<= {P.dist_agujero_frente:g} (no medido)", ymax <= P.dist_agujero_frente + TOL, aviso=True)
    R.info("margen detrás de la cara frontal", fmt(P.dist_agujero_frente - ymax))

    # ------------------------------------------------------------ inclinación
    R.seccion(f"Inclinación 0–{P.inclinacion_max:g}° (el soporte gira con la cámara sobre el tornillo)")
    tol = P.tolerancia_altura
    semi = d["semi_envolvente"]
    ext_y = max(abs(ymin), abs(ymax))
    ext_z = max(zmax + tol, -(zmin - tol))
    R.check("dentro de una cámara micro 19×19 centrada en el tornillo",
            f"|Y| {ext_y:.2f}, |Z| {ext_z:.2f}", f"<= {semi:g} (incl. ranura ±{tol:g})",
            ext_y <= semi + TOL and ext_z <= semi + TOL)
    V = [(v.x, v.y, v.z) for v in S.tessellate(0.01, 0.1)[0]]
    filas = []
    ok_ang = True
    for th in range(0, int(P.inclinacion_max) + 1, 10):
        a = math.radians(th)
        bajo = min(y * math.sin(a) + (z - tol) * math.cos(a) for (x, y, z) in V)
        micro = -semi * (math.cos(a) + math.sin(a))
        ok_ang &= bajo >= micro - TOL
        filas.append(f"{th}°: {bajo:.1f} (19 mm: {micro:.1f})")
    R.check("punto más bajo vs cámara de 19 mm, 0–40°", "ver detalle", "nunca más bajo", ok_ang)
    R.info("detalle (Z bajo el tornillo)", " | ".join(filas[:3]))
    R.info("", " | ".join(filas[3:]))

    # ------------------------------------------------------------ impresión
    R.seccion("Impresión (puente sobre la cama, placas hacia arriba)")
    R.check("cara de cama en Z mínima", f"Z = {zmin:.2f}", "una cara plana", len(fondo) == 1)
    volados = set()
    for f in S.Faces():
        if fondo and f.isSame(fondo[0]):
            continue
        for (z, nz) in normales_muestreadas(f):
            if nz < -0.75 and z > zmin + 0.01:
                volados.add(f)
                break
    solo_ranura = all(any(v.isSame(c) for c in caras_ranura) for v in volados)
    R.check("voladizos de más de 45°", f"{len(volados)} cara(s)",
            f"solo el techo de la ranura (puente Ø{P.diam_agujero:g})", solo_ranura)
    R.info("soportes", "no necesita" if solo_ranura else "REVISAR")

    # ------------------------------------------------------------ tornillos
    R.seccion("Tornillería calculada (M2 desde fuera de la mejilla del frame)")
    t = P.tornilleria()
    R.check(f"mejilla del frame de {P.grosor_mejilla:g} mm (no medida)",
            f"M2x{t[0]} -> {t[1]:.1f} en la cámara" if t else "ninguno",
            f"{P.rosca_min_camara} … {P.rosca_max_camara} mm en la cámara", t is not None)
    tabla = []
    for g in (1.5, 2.0, 2.5, 3.0, 3.5):
        tt = P.tornilleria(g)
        tabla.append(f"{g:g}→M2x{tt[0]} ({tt[1]:.1f})" if tt else f"{g:g}→—")
    R.info("según la mejilla (rosca en cámara)", "  ".join(tabla))

    # ------------------------------------------------------------ pendientes
    R.seccion("Medidas por confirmar (pon medido[...] = True al tenerlas)")
    textos = {
        "grosor_mejilla": (f"{P.grosor_mejilla:g} mm", "solo cambia el largo del tornillo"),
        "altura_agujero_camara": (f"{P.altura_agujero_camara:g} mm",
                                  f"la ranura absorbe ±{P.tolerancia_altura:g}"),
        "dist_agujero_frente": (f"{P.dist_agujero_frente:g} mm", f">= {ymax:.1f} para no asomar"),
        "diam_tornillo_camara": (f"M{P.diam_tornillo_camara:g}", "M2 o M1.4"),
    }
    for k, (val, crit) in textos.items():
        ok = P.medido.get(k, False)
        R.check(f"{k}", val + (" (confirmado)" if ok else " (supuesto)"), crit, ok, aviso=True)

    return R.cierre()


PIEZAS = {1: verificar_pieza1, 2: verificar_pieza2, 3: verificar_pieza3}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pieza", type=int, nargs="*", choices=sorted(PIEZAS), default=None)
    a = ap.parse_args()
    sel = a.pieza if a.pieza else sorted(PIEZAS)
    ok = all([PIEZAS[p]() for p in sel])
    print("\n" + ("TODAS LAS VERIFICACIONES PASARON" if ok else "HAY FALLAS — NO IMPRIMIR"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
