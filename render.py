#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Renders PNG de las piezas (lee el STEP exportado).

Rasterizador z-buffer propio (numpy) con sombreado + aristas B-rep visibles, para no
depender de OpenGL. Genera una hoja por pieza/versión en renders/.

Uso:
    .venv/bin/python render.py            # todas las piezas disponibles
    .venv/bin/python render.py --pieza 1
"""
import argparse
import math
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from matplotlib.collections import PolyCollection   # noqa: E402
from matplotlib.patches import Rectangle, Circle    # noqa: E402

import cadquery as cq                                # noqa: E402

DIR = Path(__file__).resolve().parent
DIR_RENDERS = DIR / "renders"

COLOR_PIEZA = np.array([0.93, 0.56, 0.26])   # naranja PETG
COLOR_CORTE = np.array([0.80, 0.30, 0.20])
FONDO = np.array([1.0, 1.0, 1.0])


# =============================================================================
# Rasterizador
# =============================================================================
def malla(shape, tol=0.02, ang=0.15):
    vs, ts = shape.tessellate(tol, ang)
    return np.array([(v.x, v.y, v.z) for v in vs]), np.array(ts, dtype=int)


def camara(azim, elev):
    a, e = math.radians(azim), math.radians(elev)
    d = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    f = -d
    if abs(math.sin(e)) > 0.999:
        up = np.array([-math.cos(a), -math.sin(a), 0.0])
    else:
        up = np.array([0.0, 0.0, 1.0])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.stack([r, u, d])        # filas: x pantalla, y pantalla, profundidad (+ = cerca)


def ventana_auto(V, M, margen=1.5):
    P = np.einsum("ij,kj->ik", V, M)
    xmin, ymin = P[:, 0].min(), P[:, 1].min()
    xmax, ymax = P[:, 0].max(), P[:, 1].max()
    return (xmin - margen, xmax + margen, ymin - margen, ymax + margen)


def rasterizar(V, T, M, ventana, px_mm=22, ss=2, colores=None, base=COLOR_PIEZA):
    xmin, xmax, ymin, ymax = ventana
    s = px_mm * ss
    W, H = int(round((xmax - xmin) * s)), int(round((ymax - ymin) * s))
    P = np.einsum("ij,kj->ik", V, M)
    px = (P[:, 0] - xmin) * s
    py = (ymax - P[:, 1]) * s
    pz = P[:, 2]

    tri = V[T]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-15
    n = np.nan_to_num(n)
    d = M[2]

    def dot(a, b):
        return np.einsum("ij,j->i", a, b)

    n[dot(n, d) < 0] *= -1
    r, u = M[0], M[1]
    L1 = -0.45 * r + 0.65 * u + 0.62 * d
    L1 /= np.linalg.norm(L1)
    L2 = 0.70 * r - 0.10 * u + 0.70 * d
    L2 /= np.linalg.norm(L2)
    Hh = (L1 + d) / np.linalg.norm(L1 + d)
    dif = 0.70 * np.clip(dot(n, L1), 0, 1) + 0.22 * np.clip(dot(n, L2), 0, 1)
    spec = 0.22 * np.clip(dot(n, Hh), 0, 1) ** 40
    if colores is None:
        colores = np.tile(base, (len(T), 1))
    col = np.clip(colores * (0.28 + dif)[:, None] + spec[:, None], 0, 1)

    zbuf = np.full((H, W), -np.inf)
    img = np.ones((H, W, 3)) * FONDO
    X0, X1, X2 = px[T[:, 0]], px[T[:, 1]], px[T[:, 2]]
    Y0, Y1, Y2 = py[T[:, 0]], py[T[:, 1]], py[T[:, 2]]
    Z0, Z1, Z2 = pz[T[:, 0]], pz[T[:, 1]], pz[T[:, 2]]
    bx0 = np.clip(np.floor(np.minimum(np.minimum(X0, X1), X2)).astype(int), 0, W)
    bx1 = np.clip(np.ceil(np.maximum(np.maximum(X0, X1), X2)).astype(int) + 1, 0, W)
    by0 = np.clip(np.floor(np.minimum(np.minimum(Y0, Y1), Y2)).astype(int), 0, H)
    by1 = np.clip(np.ceil(np.maximum(np.maximum(Y0, Y1), Y2)).astype(int) + 1, 0, H)
    for i in range(len(T)):
        if bx1[i] <= bx0[i] or by1[i] <= by0[i]:
            continue
        x0, x1, x2 = X0[i], X1[i], X2[i]
        y0, y1, y2 = Y0[i], Y1[i], Y2[i]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        xs = np.arange(bx0[i], bx1[i]) + 0.5
        ys = np.arange(by0[i], by1[i]) + 0.5
        Xg, Yg = np.meshgrid(xs, ys)
        w0 = ((y1 - y2) * (Xg - x2) + (x2 - x1) * (Yg - y2)) / den
        w1 = ((y2 - y0) * (Xg - x2) + (x0 - x2) * (Yg - y2)) / den
        w2 = 1 - w0 - w1
        m = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not m.any():
            continue
        z = w0 * Z0[i] + w1 * Z1[i] + w2 * Z2[i]
        sub = zbuf[by0[i]:by1[i], bx0[i]:bx1[i]]
        upd = m & (z > sub)
        sub[upd] = z[upd]
        img[by0[i]:by1[i], bx0[i]:bx1[i]][upd] = col[i]
    return img, zbuf, (xmin, ymax, s)


def aristas_visibles(shape, M, zbuf, geo, tol_z=0.06, paso=0.12):
    """Segmentos 2D (coordenadas de pantalla en mm) de aristas B-rep visibles."""
    xmin, ymax, s = geo
    H, W = zbuf.shape
    segs = []
    for e in shape.Edges():
        L = e.Length()
        if L < 1e-6:
            continue
        n = max(2, int(L / paso) + 1)
        pts = np.array([tuple(e.positionAt(t)) for t in np.linspace(0, 1, n)])
        P = np.einsum("ij,kj->ik", pts, M)
        ix = np.clip(((P[:, 0] - xmin) * s).astype(int), 0, W - 1)
        iy = np.clip(((ymax - P[:, 1]) * s).astype(int), 0, H - 1)
        # visible si no hay nada claramente delante (vecindad 3x3)
        vis = np.zeros(n, bool)
        for k in range(n):
            y0, y1 = max(iy[k] - 1, 0), min(iy[k] + 2, H)
            x0, x1 = max(ix[k] - 1, 0), min(ix[k] + 2, W)
            zz = zbuf[y0:y1, x0:x1]
            vis[k] = P[k, 2] >= zz.min() - tol_z or P[k, 2] >= zbuf[iy[k], ix[k]] - tol_z
        for k in range(n - 1):
            if vis[k] and vis[k + 1]:
                segs.append([(P[k, 0], P[k, 1]), (P[k + 1, 0], P[k + 1, 1])])
    return segs


def downsample(img, ss):
    H, W, _ = img.shape
    H2, W2 = H // ss, W // ss
    return img[:H2 * ss, :W2 * ss].reshape(H2, ss, W2, ss, 3).mean(axis=(1, 3))


def vista(ax, shape, azim, elev, ventana=None, px_mm=22, ss=2, titulo="",
          colores_fn=None, lw=0.55):
    from matplotlib.collections import LineCollection
    M = camara(azim, elev)
    V, T = malla(shape)
    if ventana is None:
        ventana = ventana_auto(V, M)
    colores = colores_fn(V, T) if colores_fn else None
    img, zbuf, geo = rasterizar(V, T, M, ventana, px_mm, ss, colores)
    segs = aristas_visibles(shape, M, zbuf, geo)
    ax.imshow(downsample(img, ss), extent=ventana, interpolation="lanczos")
    ax.add_collection(LineCollection(segs, colors="#2a1a10", linewidths=lw))
    ax.set_xlim(ventana[0], ventana[1])
    ax.set_ylim(ventana[2], ventana[3])
    ax.set_aspect("equal")
    ax.axis("off")
    if titulo:
        ax.set_title(titulo, fontsize=10, loc="left")
    return M


def corte_semiespacio(shape, ang_deg, lado=+1):
    """Quita el semiespacio a la izquierda (lado=+1) de la recta por el origen a ang_deg."""
    big = 200
    caja = cq.Solid.makeBox(big, big, big, pnt=cq.Vector(-big / 2, 0 if lado > 0 else -big, -big / 2))
    caja = caja.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), ang_deg)
    return shape.cut(caja)


def caras_en_plano(shape, ang_deg):
    """Caras planas del sólido cortado que yacen sobre el plano vertical a ang_deg."""
    nrm = np.array([-math.sin(math.radians(ang_deg)), math.cos(math.radians(ang_deg)), 0])
    out = []
    for f in shape.Faces():
        if f.geomType() != "PLANE":
            continue
        n = f.normalAt()
        c = f.Center()
        if abs(abs(n.x * nrm[0] + n.y * nrm[1]) - 1) < 1e-6 and abs(c.x * nrm[0] + c.y * nrm[1]) < 1e-6:
            out.append(f)
    return out


def cota(ax, p1, p2, texto, off=(0, 0), color="#14315c", fs=8, rot=0, txt_off=(0, 0)):
    a = (p1[0] + off[0], p1[1] + off[1])
    b = (p2[0] + off[0], p2[1] + off[1])
    ax.annotate("", a, b, arrowprops=dict(arrowstyle="<|-|>", color=color, lw=0.8,
                                          shrinkA=0, shrinkB=0, mutation_scale=7))
    if off != (0, 0):
        for p, q in ((p1, a), (p2, b)):
            ax.plot([p[0], q[0]], [p[1], q[1]], color=color, lw=0.4)
    m = ((a[0] + b[0]) / 2 + txt_off[0], (a[1] + b[1]) / 2 + txt_off[1])
    ax.text(m[0], m[1], texto, color=color, fontsize=fs, ha="center", va="center", rotation=rot,
            bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.9))


def corte_cuna(shape, a0, a1, R=60):
    """Quita la cuña entre los ángulos a0 y a1 (vista en corte de un cuarto/octavo)."""
    p0 = (R * math.cos(math.radians(a0)), R * math.sin(math.radians(a0)))
    p1 = (R * math.cos(math.radians(a1)), R * math.sin(math.radians(a1)))
    am = math.radians((a0 + a1) / 2)
    pm = (R * math.cos(am), R * math.sin(am))
    cuna = (cq.Workplane("XY").workplane(offset=-30).moveTo(0, 0).lineTo(*p0)
            .threePointArc(pm, p1).close().extrude(60)).val()
    return shape.cut(cuna)


def en_plano_radial(cen, ang_deg, tol=1e-4):
    """Máscara: centroides sobre el semiplano vertical a ang_deg (lado positivo)."""
    c, s = math.cos(math.radians(ang_deg)), math.sin(math.radians(ang_deg))
    return (np.abs(-s * cen[:, 0] + c * cen[:, 1]) < tol) & ((c * cen[:, 0] + s * cen[:, 1]) > 0)


def seccion_2d(ax, shape, ang_deg, color=COLOR_PIEZA):
    """Dibuja la sección del sólido por el plano vertical a ang_deg (u = x·cos + y·sin)."""
    Sc = corte_semiespacio(shape, ang_deg, +1)
    c, s = math.cos(math.radians(ang_deg)), math.sin(math.radians(ang_deg))
    caras = caras_en_plano(Sc, ang_deg)
    polys = []
    for f in caras:
        vs, ts = f.tessellate(0.01)
        UV = np.array([(v.x * c + v.y * s, v.z) for v in vs])
        polys += [UV[list(t)] for t in ts]
    ax.add_collection(PolyCollection(polys, facecolors=color, edgecolors="face", lw=0.6,
                                     antialiased=False))
    for f in caras:
        for e in f.Edges():
            pts = np.array([tuple(e.positionAt(t)) for t in np.linspace(0, 1, 30)])
            ax.plot(pts[:, 0] * c + pts[:, 1] * s, pts[:, 2], color="#2a1a10", lw=0.8)
    ax.set_aspect("equal")
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.25, lw=0.4)


# =============================================================================
# PIEZA 1
# =============================================================================
def hoja_pieza1(modo):
    import pieza1_fc_adapter as P
    stl, step = P.rutas(modo)
    S = cq.importers.importStep(str(step)).solids().vals()[0]
    d = P.derivados(modo)
    r = d["r_agujero"]
    ztop = P.altura_total

    def colorea_pads(V, T):
        zc = V[T][:, :, 2].mean(axis=1)
        c = np.tile(COLOR_PIEZA, (len(T), 1))
        c[zc > d["h_cuerpo"] + 1e-3] = np.array([0.98, 0.78, 0.30])   # pads (apoyo AIO)
        return c

    fig = plt.figure(figsize=(16.5, 11.5), dpi=110)
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.05], hspace=0.08, wspace=0.04,
                          left=0.02, right=0.98, top=0.92, bottom=0.03)
    fig.suptitle(f"PIEZA 1 — {step.stem}   ·   adaptador FC 20×20 → 25.5×25.5   ·   "
                 f"agujeros Ø{P.diam_agujero[modo]} ({modo})",
                 fontsize=13, x=0.02, ha="left", fontweight="bold")

    vista(fig.add_subplot(gs[0, 0]), S, -58, 32, titulo="Isométrica superior (pads = apoyo AIO)",
          colores_fn=colorea_pads)
    vista(fig.add_subplot(gs[0, 1]), S, -58, -38, titulo="Isométrica inferior (agujeros 20×20 + chaflán)")
    Sc = corte_semiespacio(S, 45, +1)

    def colorea_corte(V, T):
        c = colorea_pads(V, T)
        cen = V[T].mean(axis=1)
        en_plano = np.abs(-cen[:, 0] + cen[:, 1]) / math.sqrt(2) < 1e-4
        c[en_plano] = COLOR_CORTE
        return c

    vista(fig.add_subplot(gs[0, 2]), Sc, 135 - 28, 24, colores_fn=colorea_corte,
          titulo="Corte por la diagonal (rojo = cara de corte)")

    # ---------------- vista superior acotada
    ax = fig.add_subplot(gs[1, 0])
    lim = P.aio_lado / 2 + 2.6
    vista(ax, S, -90, 90, ventana=(-lim, lim, -lim, lim), px_mm=18,
          titulo="Vista superior (cotas en mm)", colores_fn=colorea_pads)
    a = P.aio_lado / 2
    ax.add_patch(Rectangle((-a, -a), 2 * a, 2 * a, fill=False, ls="--", lw=1.0, ec="#555"))
    ax.text(-a + 0.3, a - 0.9, "contorno AIO 33×33", fontsize=7.5, color="#555")
    for (x, y) in d["frame_holes"]:
        ax.add_patch(Circle((x, y), r, fill=False, ls=(0, (2, 1.5)), lw=0.9, ec="#1f5fbf"))
        ax.plot([x], [y], "+", color="#1f5fbf", ms=5, mew=0.8)
    for (x, y) in d["aio_holes"]:
        ax.plot([x], [y], "+", color="#2a1a10", ms=5, mew=0.8)
    xb, yb = d["a_aio"] + d["r_boss_aio"], d["a_aio"] + d["r_boss_aio"]
    cota(ax, (-d["a_frame"], -d["a_frame"]), (d["a_frame"], -d["a_frame"]),
         f"{P.patron_frame:.1f} (abajo, ciego)", off=(0, 3.4), color="#1f5fbf", txt_off=(0, 0.9))
    cota(ax, (-d["a_aio"], d["a_aio"]), (d["a_aio"], d["a_aio"]), f"{P.patron_aio:.1f} (arriba, ciego)",
         off=(0, 0), txt_off=(0, 1.35))
    cota(ax, (-xb, -a - 1.2), (xb, -a - 1.2), f"{2*xb:.2f} total")
    wv = P.eje_marco - P.ancho_marco / 2
    cota(ax, (-wv, 2.2), (wv, 2.2), f"ventana {2*wv:.1f}", color="#555", fs=7.5)
    ax.text(0, -1.6, f"pads Ø{2*d['r_pad']:.2f}  ·  marco {P.ancho_marco}×{P.alto_marco}\n"
                     f"azul punteado: agujeros 20×20\n(ocultos, ciegos desde abajo)",
            ha="center", va="center", fontsize=7.2, color="#333", linespacing=1.4)

    # ---------------- corte diagonal 2D acotado
    ax = fig.add_subplot(gs[1, 1:])
    caras = caras_en_plano(Sc, 45)
    polys = []
    for f in caras:
        vs, ts = f.tessellate(0.01)
        UV = np.array([((v.x + v.y) / math.sqrt(2), v.z) for v in vs])
        polys += [UV[list(t)] for t in ts]
    ax.add_collection(PolyCollection(polys, facecolors=COLOR_PIEZA, edgecolors="face", lw=0.6,
                                     antialiased=False))
    for f in caras:
        for e in f.Edges():
            pts = np.array([tuple(e.positionAt(t)) for t in np.linspace(0, 1, 30)])
            ax.plot((pts[:, 0] + pts[:, 1]) / math.sqrt(2), pts[:, 2], color="#2a1a10", lw=0.8)
    uf = d["a_frame"] * math.sqrt(2)
    ua = d["a_aio"] * math.sqrt(2)
    zpiso = d["z_piso_superior"]
    zt = P.prof_inferior
    # esquema: placa inferior del frame, gomita y PCB (no a escala exacta)
    tplaca, tgom, tpcb = 3.0, 1.0, 1.6
    ax.add_patch(Rectangle((-24, -tplaca), 48, tplaca, fc="#3a3a3a", alpha=0.25, ec="none"))
    ax.text(-23.5, -tplaca / 2, "placa inferior frame (esquema, ~3 mm)", fontsize=7.5, va="center",
            color="#333")
    for su in (1, -1):
        ax.add_patch(Rectangle((su * ua - 2.5, ztop), 5.0, tgom, fc="#f2d024", alpha=0.7, ec="none"))
    ax.add_patch(Rectangle((-23.3, ztop + tgom), 46.6, tpcb, fc="#1d6b3a", alpha=0.35, ec="none"))
    ax.text(0, ztop + tgom + tpcb / 2, "PCB AIO 33×33 en diagonal (esquema)", fontsize=7.5,
            ha="center", va="center", color="#0e3b20")
    ax.text(ua + 2.8, ztop + tgom / 2, "gomita", fontsize=7, va="center", color="#7a6400")
    # tornillos (esquema)
    for su in (1, -1):
        ax.add_patch(Rectangle((su * uf - 0.8, -tplaca - 1.2), 1.6, 1.2, fc="#888", ec="none", alpha=0.7))
        ax.add_patch(Rectangle((su * uf - 0.5, -tplaca), 1.0, tplaca + 2.5, fc="#888", ec="none", alpha=0.5))
        ax.add_patch(Rectangle((su * ua - 0.8, ztop + tgom + tpcb), 1.6, 1.2, fc="#888", ec="none", alpha=0.7))
        ax.add_patch(Rectangle((su * ua - 0.5, zpiso + 0.5), 1.0, ztop + tgom + tpcb - zpiso - 0.5,
                               fc="#888", ec="none", alpha=0.5))
    # cotas
    cota(ax, (uf + r + 0.3, 0), (uf + r + 0.3, zt), f"{P.prof_inferior:g}", rot=90, txt_off=(0.55, 0))
    cota(ax, (ua - r - 0.3, zpiso), (ua - r - 0.3, ztop), f"{P.prof_superior:g}", rot=90, txt_off=(-0.55, 0))
    ugap = (uf + r + ua - r) / 2
    cota(ax, (ugap, zt), (ugap, zpiso), "", color="#b0001e")
    ax.annotate(f"{zpiso-zt:g} sólido entre fondos", (ugap, (zt + zpiso) / 2), (uf - 6.5, 4.6),
                fontsize=7.5, color="#b0001e", ha="center",
                arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6),
                bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.9))
    cota(ax, (-ua - 4.1, 0), (-ua - 4.1, ztop), f"{P.altura_total:g}", rot=90, txt_off=(-0.6, 0))
    cota(ax, (-ua + 3.4, d["h_cuerpo"]), (-ua + 3.4, ztop), f"{P.alto_pad:g}", rot=90,
         txt_off=(0.5, 0), fs=7)
    cota(ax, (uf, -tplaca - 2.2), (ua, -tplaca - 2.2), f"{(P.patron_aio-P.patron_frame)/math.sqrt(2):.2f}",
         txt_off=(0, -0.6))
    ax.text(uf, -tplaca - 3.6, "20×20", ha="center", fontsize=7.5, color="#1f5fbf")
    ax.text(ua, -tplaca - 3.6, "25.5", ha="center", fontsize=7.5)
    ax.text(0, 2.0, "centro abierto\n(cables / aire)", ha="center", fontsize=8, color="#555")
    ax.set_xlim(-25, 25)
    ax.set_ylim(-tplaca - 4.6, ztop + tgom + tpcb + 2.4)
    ax.set_aspect("equal")
    ax.set_title("Sección por la diagonal x=y (sólido en naranja; frame, gomita, PCB y tornillos en esquema)",
                 fontsize=10, loc="left")
    ax.tick_params(labelsize=7)
    ax.set_xlabel("posición sobre la diagonal [mm]", fontsize=8)
    ax.set_ylabel("Z [mm]", fontsize=8)
    ax.grid(alpha=0.25, lw=0.4)

    DIR_RENDERS.mkdir(exist_ok=True)
    out = DIR_RENDERS / f"{step.stem}.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    print("render:", out)
    return out


def pieza1():
    import pieza1_fc_adapter as P
    return [hoja_pieza1(m) for m in P.MODOS]


# =============================================================================
# PIEZA 2
# =============================================================================
COLOR_REBAJE = np.array([0.45, 0.68, 0.92])
GRIS_TORN = "#7d7d7d"


def tornillo_plano(ax, u, z_cabeza, L, d_cab, d=2.0, alto_cab=None):
    """Tornillo de cabeza plana 90° visto en sección: cabeza abajo, sube L desde z_cabeza."""
    alto_cab = (d_cab - d) / 2 if alto_cab is None else alto_cab
    cab = [(u - d_cab / 2, z_cabeza), (u + d_cab / 2, z_cabeza),
           (u + d / 2, z_cabeza + alto_cab), (u - d / 2, z_cabeza + alto_cab)]
    ax.add_patch(matplotlib.patches.Polygon(cab, fc=GRIS_TORN, ec="none", alpha=0.85))
    ax.add_patch(Rectangle((u - d / 2, z_cabeza + alto_cab), d, L - alto_cab,
                           fc=GRIS_TORN, ec="none", alpha=0.55))


def tornillo_allen(ax, u, z_cabeza, L, d_cab=3.8, h_cab=2.0, d=2.0):
    """Tornillo allen que sube desde abajo: cabeza bajo z_cabeza, punta en z_cabeza + L."""
    ax.add_patch(Rectangle((u - d_cab / 2, z_cabeza - h_cab), d_cab, h_cab,
                           fc=GRIS_TORN, ec="none", alpha=0.85))
    ax.add_patch(Rectangle((u - d / 2, z_cabeza), d, L, fc=GRIS_TORN, ec="none", alpha=0.55))


def brazo_esquema(ax, u0, u1, grosor, huecos):
    """Brazo de carbono en sección, con huecos [(u, ancho)]."""
    cortes = sorted([(u - w / 2, u + w / 2) for u, w in huecos])
    x = u0
    for a, b in cortes + [(u1, u1)]:
        if a > x:
            ax.add_patch(Rectangle((x, -grosor), a - x, grosor, fc="#2b2b2b", alpha=0.30, ec="none"))
        x = max(x, b)


def motor_esquema(ax, P, z0):
    rb = P.diam_campana_motor / 2
    ax.add_patch(Rectangle((-rb + 1.2, z0), 2 * rb - 2.4, 1.2, fc="#6b8fb5", alpha=0.35, ec="none"))
    ax.add_patch(Rectangle((-rb, z0 + 0.6), 2 * rb, 3.2, fill=False, ec="#6b8fb5", lw=0.8, ls="--"))
    ax.text(0, z0 + 2.4, "motor XING2 1404 (esquema)", ha="center", va="center", fontsize=7.5,
            color="#34557a")


def hoja_pieza2(modo):
    import pieza2_motor_adapter as P
    stl, step = P.rutas(modo)
    S = cq.importers.importStep(str(step)).solids().vals()[0]
    d = P.derivados(modo)
    tor = P.tornilleria(modo)
    esp = P.espesor
    ro = d["od"] / 2
    zr = esp - P.ranura_prof

    def colorea(V, T):
        c = np.tile(COLOR_PIEZA, (len(T), 1))
        z = V[T][:, :, 2]
        reb = (np.abs(z - zr) < 1e-4).all(axis=1)
        c[reb] = COLOR_REBAJE
        return c

    fig = plt.figure(figsize=(16.5, 11.5), dpi=110)
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.1], hspace=0.10, wspace=0.06,
                          left=0.03, right=0.985, top=0.92, bottom=0.04)
    fig.suptitle(f"PIEZA 2 — {step.stem}   ·   motor {P.patron_motor:g}×{P.patron_motor:g} (rotado 45°) → "
                 f"brazo {P.patron_brazo:g}×{P.patron_brazo:g}, medidas en {P.medida_patron}   ·   "
                 f"Ø{d['od']:.1f} × {esp}   ·   brazo Ø{P.diam_agujero_brazo[modo]} ({modo})",
                 fontsize=12.5, x=0.02, ha="left", fontweight="bold")

    vista(fig.add_subplot(gs[0, 0]), S, 205, 34, colores_fn=colorea,
          titulo=("Isométrica superior (azul = rebaje del cable, lado del brazo)" if d["ranura"]
                  else "Isométrica superior (centro: alojamiento del clip)"))
    vista(fig.add_subplot(gs[0, 1]), S, -60, -42,
          titulo="Isométrica inferior (avellanados del motor + agujeros del brazo)")
    Sw = corte_cuna(S, 45, 180)

    def colorea_corte(V, T):
        c = colorea(V, T)
        cen = V[T].mean(axis=1)
        c[en_plano_radial(cen, 45) | en_plano_radial(cen, 180)] = COLOR_CORTE
        return c

    vista(fig.add_subplot(gs[0, 2]), Sw, 112.5, 28, colores_fn=colorea_corte,
          titulo="Corte en cuña 45°–180° (rojo): agujero del brazo, avellanado, centro")

    # ---------------- vista superior
    ax = fig.add_subplot(gs[1, 0])
    lim = ro + 4.2
    vista(ax, S, -90, 90, ventana=(-lim, lim, -lim, lim), px_mm=26, colores_fn=colorea,
          titulo="Vista superior (cotas en mm; el brazo va hacia −X)")
    mh, bh = d["motor_holes"], d["brazo_holes"]
    for (x, y) in bh:
        ax.add_patch(Circle((x, y), d["r_agujero"], fill=False, ls=(0, (2, 1.5)), lw=0.9, ec="#1f5fbf"))
    sq = bh + [bh[0]]
    ax.plot([p[0] for p in sq], [p[1] for p in sq], color="#1f5fbf", lw=0.6, ls=":")
    for (x, y) in mh:
        ax.add_patch(Circle((x, y), d["d_cs"] / 2, fill=False, ls=(0, (1.5, 1.5)), lw=0.7, ec="#555"))
    sq = mh + [mh[0]]
    ax.plot([p[0] for p in sq], [p[1] for p in sq], color="#2a1a10", lw=0.6, ls=":")
    ax.add_patch(Circle((0, 0), P.diam_campana_motor / 2, fill=False, ls=(0, (4, 2)), lw=0.8, ec="#34557a"))
    pad = P.diam_pad_motor_brazo
    rp = (pad / 2) if pad else (d["od"] - 1) / 2
    ax.add_patch(Circle((0, 0), rp, fill=False, ls="-.", lw=0.8, ec="#8a2be2"))
    ax.text(0, -rp - 0.55, f"pad del brazo {'Ø%.1f' % pad if pad else 'mínimo Ø%.1f (no medido)' % (2 * rp)}",
            ha="center", va="top", fontsize=7, color="#8a2be2")
    ax.text(*polar_np(P.diam_campana_motor / 2 + 0.3, 28), f"campana ~Ø{P.diam_campana_motor:g}",
            ha="center", va="center", fontsize=7, color="#34557a",
            bbox=dict(fc="white", ec="none", pad=0.3, alpha=0.85))
    cota(ax, bh[1], bh[0], f"brazo: {d['vec_brazo']:.2f} entre vecinos, {2*d['R_brazo']:g} en diagonal",
         off=(0, 1.9), color="#1f5fbf", fs=7.2, txt_off=(0, 0.75))
    ax.plot([bh[0][0], bh[2][0]], [bh[0][1], bh[2][1]], color="#1f5fbf", lw=0.5, ls=(0, (1, 2)))
    ax.plot([mh[0][0], mh[2][0]], [mh[0][1], mh[2][1]], color="#2a1a10", lw=0.5, ls=(0, (1, 2)))
    ax.text(mh[1][0] - 2.4, mh[1][1] - 2.6,
            f"motor: {2*d['R_motor']:g} en diagonal\n{d['vec_motor']:.2f} entre vecinos\n(rotado 45°)",
            fontsize=7, color="#2a1a10", ha="center", va="top",
            bbox=dict(fc="white", ec="none", pad=0.3, alpha=0.85))
    # motor <-> brazo más cercano
    pm = min(mh, key=lambda p: p[0])
    pb = min(bh, key=lambda b: math.hypot(b[0] - pm[0], b[1] - pm[1]))
    ax.plot([pm[0], pb[0]], [pm[1], pb[1]], color="#b0001e", lw=0.8)
    ax.text((pm[0] + pb[0]) / 2 + 0.35, (pm[1] + pb[1]) / 2 - 0.4,
            f"{math.hypot(pm[0]-pb[0], pm[1]-pb[1]):.2f}", fontsize=7.5, color="#b0001e",
            bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85))
    ax.annotate("", (-lim + 0.3, -ro - 2.6), (-ro + 2.0, -ro - 2.6),
                arrowprops=dict(arrowstyle="-|>", color="#333", lw=1.0))
    ax.text(-ro + 1.8, -ro - 2.6, "  brazo / centro del dron", fontsize=7.5, va="center", color="#333")
    for a in (135, 225):
        p0 = polar_np(P.diam_campana_motor / 2 - 0.6, a)
        p1 = polar_np(ro + 2.3, a)
        ax.annotate("", p1, p0, arrowprops=dict(arrowstyle="-|>", color="#c76a00", lw=0.9, ls="--"))
    ax.text(*polar_np(ro + 2.5, 135), "salida de cable\n(135° o 225°)", fontsize=7, color="#c76a00",
            ha="center", va="bottom")
    cota(ax, (-ro, ro + 1.2), (ro, ro + 1.2), f"Ø{d['od']:.1f}")

    # ---------------- sección por los agujeros del MOTOR (plano XZ)
    ax = fig.add_subplot(gs[1, 1])
    g = P.grosor_brazo
    brazo_esquema(ax, -ro - 2.5, ro - 0.5, g, [(0, P.diam_agujero_central_brazo)])
    ax.text(-ro - 2.2, -g / 2, f"brazo {g:g} mm\n(esquema)", fontsize=7, va="center", color="#222")
    seccion_2d(ax, S, 0)
    motor_esquema(ax, P, esp)
    Lm, dentro = tor["motor"]
    for u in (-d["R_motor"], d["R_motor"]):
        tornillo_plano(ax, u, d["hundimiento_cabeza"], Lm, P.diam_cabeza_plana)
    um = d["R_motor"]
    cota(ax, (um + 1.6, esp), (um + 1.6, d["hundimiento_cabeza"] + Lm), f"{dentro:.1f}", rot=90,
         txt_off=(0.55, 0), color="#b0001e", fs=7.5)
    ax.annotate(f"M2×{Lm} cabeza plana\n{dentro:.1f} mm dentro del motor", (um, 5.6), (um - 1.8, 8.0),
                fontsize=7.5, color="#b0001e", ha="center",
                bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85),
                arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6))
    ax.annotate(f"avellanado 90° Ø{d['d_cs']:g}\n+ rebaje {d['z_cs']:g}: cabeza hundida "
                f"{d['hundimiento_cabeza']:.2f}", (um - 1.9, 0.3), (um - 4.4, -2.6),
                fontsize=7.2, ha="center", color="#333",
                arrowprops=dict(arrowstyle="-", color="#333", lw=0.6))
    if d["ranura"]:
        ax.annotate(f"rebaje cable {P.ranura_prof:g}", (-ro + 0.8, zr), (-ro - 1.0, 6.3), fontsize=7.2,
                    color="#2c5e94", ha="center",
                    arrowprops=dict(arrowstyle="-", color="#2c5e94", lw=0.6))
    cota(ax, (-ro - 0.8, 0), (-ro - 0.8, esp), f"{esp:g}", rot=90, txt_off=(-0.55, 0), fs=7.5)
    ax.text(0, (esp + d["z_aloj"]) / 2, f"Ø{d['d_aloj']:g}", ha="center", va="center", fontsize=6.8,
            color="#333")
    ax.text(0, d["z_aloj"] / 2, f"Ø{d['d_pasante']:g}", ha="center", va="center", fontsize=6.2,
            color="#333")
    ax.annotate("alojamiento del clip", (-d["d_aloj"] / 2 + 0.3, esp - 0.3), (-ro + 1.0, esp + 1.6),
                fontsize=7, color="#333", ha="center",
                arrowprops=dict(arrowstyle="-", color="#333", lw=0.6))
    ax.set_xlim(-ro - 3.2, ro + 3.2)
    ax.set_ylim(-g - 1.5, esp + 6.2)
    ax.set_title("Sección por los agujeros del motor (eje X)", fontsize=10, loc="left")
    ax.set_xlabel("x [mm]", fontsize=8)

    # ---------------- sección por los agujeros del BRAZO (diagonal)
    ax = fig.add_subplot(gs[1, 2])
    ub = d["R_brazo"]
    brazo_esquema(ax, -ro - 2.5, ro - 0.5, g,
                  [(0, P.diam_agujero_central_brazo), (-ub, 2.2), (ub, 2.2)])
    seccion_2d(ax, S, 45)
    motor_esquema(ax, P, esp)
    Lb, rosca = tor["brazo"]
    for u in (-ub, ub):
        tornillo_allen(ax, u, -g, Lb)
    if d["pasante_brazo"]:
        cota(ax, (ub + d["r_agujero"] + 0.4, 0), (ub + d["r_agujero"] + 0.4, rosca),
             f"{rosca:g}", rot=90, txt_off=(0.55, 0), fs=7.5)
        ax.annotate(f"pasante Ø{P.diam_agujero_brazo[modo]:g}\npunta {esp - rosca:.1f} bajo la cara",
                    (ub, (rosca + esp) / 2), (ub - 4.2, 5.0),
                    fontsize=7.5, color="#b0001e", ha="center",
                    arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6),
                    bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85))
    else:
        cota(ax, (ub + d["r_agujero"] + 0.4, 0), (ub + d["r_agujero"] + 0.4, P.prof_agujero_brazo),
             f"{P.prof_agujero_brazo:g}", rot=90, txt_off=(0.55, 0), fs=7.5)
        ax.annotate(f"tapa {d['tapa']:.1f}", (ub, (P.prof_agujero_brazo + esp) / 2), (ub - 4.2, 5.0),
                    fontsize=7.5, color="#b0001e", ha="center",
                    arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6),
                    bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85))
    ax.annotate(f"M2×{Lb} allen\n{rosca:.1f} mm de rosca", (-ub, -g - 1.0), (-ub + 4.6, -g - 0.6),
                fontsize=7.5, color="#333", ha="center", va="center",
                arrowprops=dict(arrowstyle="-", color="#333", lw=0.6))
    ax.set_xlim(-ro - 3.2, ro + 3.2)
    ax.set_ylim(-g - 3.0, esp + 6.2)
    ax.set_title(f"Sección por los agujeros del brazo (diagonal 45°), "
                 f"{'pasantes' if d['pasante_brazo'] else 'ciegos'} Ø{P.diam_agujero_brazo[modo]}",
                 fontsize=10, loc="left")
    ax.set_xlabel("posición sobre la diagonal [mm]", fontsize=8)

    DIR_RENDERS.mkdir(exist_ok=True)
    out = DIR_RENDERS / f"{step.stem}.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    print("render:", out)
    return out


def polar_np(r, ang_deg):
    return (r * math.cos(math.radians(ang_deg)), r * math.sin(math.radians(ang_deg)))


def pieza2():
    import pieza2_motor_adapter as P
    return [hoja_pieza2(m) for m in P.MODOS]


# =============================================================================
# PIEZA 3
# =============================================================================
COLOR_TPU = np.array([0.22, 0.62, 0.64])
COLOR_CAM = np.array([0.58, 0.66, 0.82])


def tornillo_horizontal(ax, x_cara, sentido, L, z=0.0, d=2.0, d_cab=3.8, h_cab=2.0):
    """Allen horizontal: la cabeza apoya en x_cara por fuera y la rosca entra L hacia 'sentido'."""
    xc = x_cara - h_cab if sentido > 0 else x_cara
    ax.add_patch(Rectangle((xc, z - d_cab / 2), h_cab, d_cab, fc=GRIS_TORN, ec="none", alpha=0.85))
    xs = x_cara if sentido > 0 else x_cara - L
    ax.add_patch(Rectangle((xs, z - d / 2), L, d, fc=GRIS_TORN, ec="none", alpha=0.55))


def rot_yz(pts, ang_deg):
    a = math.radians(ang_deg)
    return [(y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)) for (y, z) in pts]


def hoja_pieza3():
    import pieza3_camera_mount as P
    from matplotlib.patches import Polygon, Arc
    stl, step = P.rutas()
    S = cq.importers.importStep(str(step)).solids().vals()[0]
    d = P.derivados()
    t = P.tornilleria()
    h, yf = P.altura_agujero_camara, P.dist_agujero_frente
    zc_cam = P.alto_camara / 2 - h            # centro del cuerpo (lente) respecto al tornillo
    r_lente = 3.2

    cam = cq.Solid.makeBox(P.ancho_camara, P.largo_camara, P.alto_camara,
                           pnt=cq.Vector(-P.ancho_camara / 2, yf - P.largo_camara, -h))
    lente = cq.Solid.makeCylinder(r_lente, 3.0, cq.Vector(0, yf, zc_cam), cq.Vector(0, 1, 0))
    conjunto = cq.Compound.makeCompound([S, cam, lente])

    def col_tpu(V, T):
        return np.tile(COLOR_TPU, (len(T), 1))

    def col_conj(V, T):
        c = col_tpu(V, T)
        cen = V[T].mean(axis=1)
        c[(np.abs(cen[:, 0]) < P.ancho_camara / 2 + 0.05) & (cen[:, 2] > -h + 1e-4)] = COLOR_CAM
        return c

    fig = plt.figure(figsize=(16.5, 11.5), dpi=110)
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.05], hspace=0.12, wspace=0.08,
                          left=0.03, right=0.985, top=0.92, bottom=0.05)
    fig.suptitle(f"PIEZA 3 — {step.stem}   ·   Caddx Ant Nano 14 mm → bahía de {P.ancho_bahia:g} mm   ·   "
                 f"TPU 95A   ·   placas {d['espesor_placa']:.1f} + puente {P.espesor_puente:g}   ·   "
                 f"tornillo coaxial (pivote de inclinación)",
                 fontsize=12.5, x=0.02, ha="left", fontweight="bold")

    vista(fig.add_subplot(gs[0, 0]), conjunto, 32, 22, colores_fn=col_conj,
          titulo="Conjunto: soporte TPU (verde) + Ant Nano (esquema azul)")
    vista(fig.add_subplot(gs[0, 1]), S, -38, 30, colores_fn=col_tpu,
          titulo="Soporte solo, como se imprime (puente sobre la cama)")

    # ---------------- vista lateral con inclinación
    ax = fig.add_subplot(gs[0, 2])
    W = 12.6
    vista(ax, S, 0, 0, ventana=(-W, W, -W + 0.6, W - 0.6), px_mm=24, colores_fn=col_tpu,
          titulo="Vista lateral (adelante = derecha): inclinación 0–40°")
    s = d["semi_envolvente"]
    ax.add_patch(Rectangle((-s, -s), 2 * s, 2 * s, fill=False, ls="-.", lw=0.8, ec="#8a8a8a"))
    ax.text(-s + 0.3, s - 0.3, "envolvente de una cámara de 19 mm", fontsize=6.8, color="#666", va="top")
    cuerpo = [(yf - P.largo_camara, -h), (yf, -h), (yf, P.alto_camara - h), (yf - P.largo_camara, P.alto_camara - h)]
    lens = [(yf, zc_cam - r_lente), (yf + 3, zc_cam - r_lente), (yf + 3, zc_cam + r_lente), (yf, zc_cam + r_lente)]
    for ang, ls, col, lw in ((0, "--", "#34557a", 1.0), (P.inclinacion_max, ":", "#7a3fb0", 1.1)):
        ax.add_patch(Polygon(rot_yz(cuerpo, ang), closed=True, fill=False, ls=ls, ec=col, lw=lw))
        ax.add_patch(Polygon(rot_yz(lens, ang), closed=True, fill=False, ls=ls, ec=col, lw=lw))
    ax.text(yf + 3.3, zc_cam, "lente", fontsize=7, color="#34557a", va="center")
    p40 = rot_yz([(11.3, 0)], P.inclinacion_max)[0]
    ax.text(p40[0] - 0.4, p40[1] + 0.2, f"{P.inclinacion_max:g}°", fontsize=8.5, color="#7a3fb0",
            fontweight="bold")
    ax.text(yf - P.largo_camara + 0.4, -h + 0.5, "cámara a 0°", fontsize=6.8, color="#34557a")
    ax.add_patch(Arc((0, 0), 2 * 10.8, 2 * 10.8, theta1=2, theta2=P.inclinacion_max - 2, color="#7a3fb0", lw=0.9))
    pa = rot_yz([(10.8, 0)], P.inclinacion_max)[0]
    pb = rot_yz([(10.8, 0)], P.inclinacion_max - 4)[0]
    ax.annotate("", pa, pb, arrowprops=dict(arrowstyle="-|>", color="#7a3fb0", lw=0.9))
    ax.plot([0], [0], marker="+", ms=11, mew=1.3, color="#b0001e")
    ax.annotate("eje del tornillo\n(pivote)", (0.15, -0.15), (-6.5, -4.6), fontsize=7, color="#b0001e",
                ha="center", arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6),
                bbox=dict(fc="white", ec="none", pad=0.3, alpha=0.85))
    cota(ax, (-P.radio_placa - 0.9, 0), (-P.radio_placa - 0.9, -h), f"{h:g}", rot=90,
         txt_off=(-0.7, -1.2), fs=8)
    ax.annotate(f"ranura Ø{P.diam_agujero:g} × {d['largo_ranura']:.1f}\n(±{P.tolerancia_altura:g} de ajuste)",
                (-0.4, P.tolerancia_altura + d["r"] - 0.2), (-4.6, 5.2), fontsize=7, ha="center", color="#333",
                arrowprops=dict(arrowstyle="-", color="#333", lw=0.6),
                bbox=dict(fc="white", ec="none", pad=0.3, alpha=0.85))

    # ---------------- sección por el eje del tornillo
    ax = fig.add_subplot(gs[1, 0:2])
    g, xo, xi = P.grosor_mejilla, d["x_out"], d["x_in"]
    for sg in (-1, 1):
        x0 = xo if sg > 0 else -xo - g
        ax.add_patch(Rectangle((x0, -10.8), g, 10.8 - 1.1, fc="#2b2b2b", alpha=0.28, ec="none"))
        ax.add_patch(Rectangle((x0, 1.1), g, 7.4, fc="#2b2b2b", alpha=0.28, ec="none"))
    ax.text(xo + g + 0.4, 6.6, f"mejilla del frame\n{g:g} mm (sin medir)", fontsize=7.2, color="#222")
    ax.add_patch(Rectangle((-P.ancho_camara / 2, -h), P.ancho_camara, P.alto_camara, fc=COLOR_CAM,
                           alpha=0.30, ec="#34557a", lw=0.8, ls="--"))
    ax.text(0, P.alto_camara - h - 1.4, "Caddx Ant Nano · cuerpo 14 × 14 (esquema)", ha="center",
            fontsize=7.5, color="#34557a")
    for sg in (-1, 1):
        xr = sg * P.ancho_camara / 2 - (P.rosca_max_camara if sg > 0 else 0)
        ax.add_patch(Rectangle((xr, -1.0), P.rosca_max_camara, 2.0, fill=False, ls=":", ec="#34557a", lw=0.8))
    seccion_2d(ax, S, 0, color=COLOR_TPU)
    ax.axhline(0, color="#b0001e", lw=0.5, ls="-.")
    if t:
        L, rosca = t
        tornillo_horizontal(ax, xo + g, -1, L)
        tornillo_horizontal(ax, -xo - g, +1, L)
        x7 = P.ancho_camara / 2
        cota(ax, (x7 - rosca, -2.3), (x7, -2.3), f"{rosca:.1f}", color="#b0001e", fs=7.2, txt_off=(0, -0.6))
        ax.annotate(f"M2×{L} allen (×2)\n{rosca:.1f} mm de rosca en la cámara", (xo + g + 1.0, 1.9),
                    (xo + g + 4.2, 3.0), fontsize=7.5, color="#b0001e", ha="left",
                    arrowprops=dict(arrowstyle="-", color="#b0001e", lw=0.6))
        ax.text(x7 - P.rosca_max_camara / 2, 1.5, f"rosca máx.\n{P.rosca_max_camara:g}", fontsize=6.5,
                ha="center", color="#34557a")
    cota(ax, (-xo, d["z_inf"] - 1.0), (xo, d["z_inf"] - 1.0),
         f"{d['ancho_ext']:.1f} = bahía del frame", fs=7.8)
    cota(ax, (-xi, d["z_puente_sup"] + 1.0), (xi, d["z_puente_sup"] + 1.0),
         f"hueco {d['hueco']:.1f} (cámara 14 + {P.holgura_camara:g})", fs=7.5)
    ax.annotate(f"placa {d['espesor_placa']:.1f}", (-(xi + xo) / 2, d["z_sup"] - 0.3), (-xo - 4.5, 5.4),
                fontsize=7.5, ha="center", arrowprops=dict(arrowstyle="-", color="#333", lw=0.6))
    ax.annotate(f"puente {P.espesor_puente:g}\n(cara de cama)", (3.5, d["z_inf"] + 0.6), (6.0, -9.9),
                fontsize=7.2, ha="center", va="top", arrowprops=dict(arrowstyle="-", color="#333", lw=0.6))
    ax.set_xlim(-xo - g - 7, xo + g + 11)
    ax.set_ylim(d["z_inf"] - 3.2, 9.2)
    ax.set_title("Sección por el eje del tornillo: mejilla del frame → placa TPU → cámara",
                 fontsize=10, loc="left")
    ax.set_xlabel("x [mm]", fontsize=8)

    # ---------------- texto
    ax = fig.add_subplot(gs[1, 2])
    ax.axis("off")
    filas = []
    for gg in (1.5, 2.0, 2.5, 3.0, 3.5):
        tt = P.tornilleria(gg)
        marca = "  ← supuesto" if abs(gg - P.grosor_mejilla) < 1e-9 else ""
        filas.append(f"   {gg:>3.1f} mm      M2×{tt[0]:<2d}       {tt[1]:.1f}{marca}" if tt else f"   {gg:.1f}   —")
    pend = [k for k, v in P.medido.items() if not v]
    txt = ("TORNILLOS: 2 × M2 allen, uno por lado\n"
           "desde fuera de la mejilla hasta la cámara\n"
           f"largo = mejilla + {d['espesor_placa']:.1f} (placa) + {P.rosca_min_camara:g}–{P.rosca_max_camara:g} (rosca)\n\n"
           "   mejilla    tornillo   rosca en cámara\n" + "\n".join(filas) + "\n\n"
           "POR MEDIR (hoy son supuestos):\n"
           f" · grosor de la mejilla: {P.grosor_mejilla:g} mm\n"
           f" · fondo cámara → centro agujero: {h:g} mm\n"
           f"   (la ranura absorbe ±{P.tolerancia_altura:g})\n"
           f" · agujero → cara frontal: {yf:g} mm (≥ {P.radio_placa:g})\n"
           f" · tornillo de la cámara: M{P.diam_tornillo_camara:g}\n\n"
           "INCLINAR: afloja los 2 tornillos, gira la\n"
           "cámara, aprieta hasta que no se mueva sola.\n\n"
           f"Imprimir: TPU 95A, puente sobre la cama,\nsin soportes." )
    if not pend:
        txt = txt.replace("POR MEDIR (hoy son supuestos):", "MEDIDAS CONFIRMADAS:")
    ax.text(0.02, 0.98, txt, family="monospace", fontsize=8.6, va="top", ha="left", transform=ax.transAxes)

    DIR_RENDERS.mkdir(exist_ok=True)
    out = DIR_RENDERS / f"{step.stem}.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    print("render:", out)
    return out


def pieza3():
    return [hoja_pieza3()]


PIEZAS = {1: pieza1, 2: pieza2, 3: pieza3}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pieza", type=int, nargs="*", choices=sorted(PIEZAS), default=None)
    a = ap.parse_args()
    for p in (a.pieza if a.pieza else sorted(PIEZAS)):
        PIEZAS[p]()
