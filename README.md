# Adaptadores impresos — dron FPV 4" analógico (Roma 4in 175 T3)

| Pieza | Estado |
|---|---|
| **2 — Adaptador de motor 9×9 → 12×12 (×4)** | **Versión 6, verificada**: patrones en diagonal (v1 no coincidía); avellanado Ø4.2 con rebaje de 0.5 (las cabezas quedaban salidas); agujeros del brazo **pasantes de Ø1.9** (el de Ø1.75 salía muy chico); todas las paredes ≥ 1.2. Motor: M2×5 plano; brazo: M2×6 allen. Autorroscante, espesor 4.0. Imprime 1 de prueba. Falta medir el pad del brazo |
| **3 — Soporte de cámara Ant Nano 14 → 19 mm (TPU)** | **Lista y verificada**. Tornillo de la cámara M2 confirmado; 3 medidas supuestas (ver avisos) |
| 1 — Adaptador FC 20×20 → 25.5×25.5 | Archivada: no se usará. Sus archivos siguen aquí |

## Archivos

```
pieza2_motor_adapter.py  modelo paramétrico de la Pieza 2 (parámetros al inicio)
pieza3_camera_mount.py   modelo paramétrico de la Pieza 3 (parámetros al inicio)
verificar.py             mide el STEP exportado y emite un reporte (código 1 si algo falla)
render.py                genera las hojas PNG a partir del STEP
generar.sh               modelo -> verificación -> renders (por defecto, Piezas 2 y 3)
stl/  step/  renders/    salidas (STL para imprimir, STEP para Fusion 360, PNG)
reportes/verificacion_pieza{2,3}.txt   últimos reportes
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # solo la primera vez
./generar.sh            # Piezas 2 y 3
./generar.sh 3          # solo la Pieza 3
```

Si cambias un parámetro, `generar.sh` vuelve a exportar, verifica sobre el STEP nuevo y se
detiene antes de renderizar si algo falla. **No imprimas si el reporte dice "HAY FALLAS".**

---

## PIEZA 2 — Adaptador de motor 9×9 → 12×12

> **Versión 2 (2026-11-18): patrones en diagonal.** La primera impresión no coincidió: con
> las medidas entre agujeros vecinos, ni el motor ni el brazo calzaban. En FPV, "9×9" y
> "12×12" se miden entre agujeros **opuestos**: los 4 agujeros del motor están en un círculo
> de **Ø9** (6.36 mm entre vecinos) y los del brazo en uno de **Ø12** (8.49 mm entre vecinos,
> el "D12mm" del instructivo). **Tira los adaptadores de la versión 1.**

**Versión autorroscante.** Imprime `stl/motor_adapter_9_to_12_selftap.stl`:
**4 + 1 o 2 de repuesto**. Para editar en Fusion: `step/motor_adapter_9_to_12_selftap.step`.
El pad del brazo debe medir ≥ Ø15.3.

La versión con insertos ya no se genera: con los patrones en diagonal, un inserto de Ø3.2
quedaría a 0.65 mm del avellanado del motor. El script la rechaza si la activas.

Origen en el eje del motor. Z = 0 es la cara que apoya en el brazo, que va hacia −X.
`medida_patron = "diagonal"` define cómo se leen `patron_motor` y `patron_brazo`.

- **Disco** de **Ø16.3 × 4.0 mm**: radio del brazo 6.0 + radio del agujero 0.95 + 1.2 de
  pared. Queda dentro de la campana del motor (~Ø19.9).
- **Motor (Ø9 en diagonal, rotado 45°):** agujeros en (±4.5, 0) y (0, ±4.5), pasantes de Ø2.2,
  con avellanado de 90° en la cara inferior.
  - Desde la cara inferior: un **rebaje cilíndrico de Ø4.2 × 0.5 mm** y encima el cono de
    90° (Ø4.2 → Ø2.2, 1.0 de alto). Ø4.2 es el máximo que deja 1.2 mm al agujero del brazo.
  - Una cabeza de Ø3.8 queda **0.70 mm hundida** y una de Ø4.0, 0.60 mm: **nunca sobresalen**
    de la cara que apoya en el brazo.
  - Historial: v2 tenía un cono de Ø4.0 y las cabezas quedaban salidas; v3 lo agrandó a Ø4.35;
    v4 agrega el rebaje de 0.5 (`prof_rebaje_avellanado`); v5 usaba Ø4.35 con 1.075 mm de pared
    al agujero del brazo; v6 vuelve a 1.2 con Ø4.2.
  - Una cabeza de más de Ø4.2 sigue quedando salida aunque el rebaje sea más hondo.
- **Brazo (Ø12 en diagonal):** agujeros a 45°, 135°, 225° y 315° (±4.243, ±4.243),
  **pasantes de Ø1.9**: el M2 sube desde abajo del brazo y rosca en el plástico. En la v4
  eran ciegos de Ø1.75 y salían muy chicos; la v5 los tenía de Ø2.0 con la pared en 1.075.
- Entre los agujeros del motor y los del brazo quedan **4.25 mm** de centro a centro. Sin rotar
  el motor serían 1.5 mm (choque).
- Entre el avellanado y el agujero del brazo quedan **1.2 mm**. La otra combinación con 1.2 es
  agujero de Ø2.0 con avellanado de Ø4.1 (`diam_agujero_brazo["autorroscante"] = 2.0`).
- **Centro.** Ya no cabe un agujero de Ø5.5: los tornillos del motor están a 4.5 mm del centro.
  - **Alojamiento de Ø4.4 × 2.0 mm** abierto hacia el motor, para el eje y su clip.
  - Debajo, un **pasante de Ø2.0** para la punta del eje (Ø1.5).
  - Las dos medidas son las máximas que dejan 1.2 mm de pared a los tornillos y avellanados.
- **Sin rebaje para el cable:** el disco es más chico que la campana, así que el cable baja
  por fuera. El rebaje solo se genera si el disco sale de la campana.

### Avisos del reporte

| Aviso | Valor | Qué significa / opción |
|---|---|---|
| Pad del brazo sin medir | requiere pad ≥ **Ø15.3** | Pon tu medida en `diam_pad_motor_brazo`. Si el disco pasa del pad + 1 mm, el script se niega a generar y te avisa |
| Pared en la primera capa | **0.8 mm** en los primeros 0.4 mm (chaflán) | Es lo que da tu fórmula de diámetro mínimo. `compensar_chaflan = True` mantiene 1.2 mm también ahí (Ø17.1) |

### Medidas verificadas sobre el STEP final (`reportes/verificacion_pieza2.txt`)

| Medida | Medido | Requisito |
|---|---|---|
| Ø exterior × espesor | 16.300 × 4.000 | ≥ 16.300 |
| Patrón motor (vecinos / diagonal) | 6.364 / 9.000 | Ø9 en diagonal |
| Rotación del patrón del motor | agujeros a 0°, 90°, 180°, 270° | 45° respecto al brazo |
| Agujeros del motor | Ø2.200 pasantes | Ø2.2 |
| Rebaje bajo el avellanado (Ø / alto) | 4.200 / 0.500 | — |
| Cono del avellanado (ángulo / Ø base / alto) | 90.00° / 4.200 / 1.000 | — |
| Cabeza Ø3.8 / Ø4.0 respecto a la cara inferior | 0.700 / 0.600 hundida | no sobresale |
| Patrón brazo (vecinos / diagonal) | 8.485 / 12.000 | Ø12 en diagonal |
| Agujeros del brazo | Ø1.900 pasantes (0 → 4.0) | M2 autorroscante |
| Centro motor ↔ centro brazo (mín.) | 4.250 | — |
| Agujero del motor ↔ brazo / avellanado ↔ brazo | 2.200 / 1.200 | ≥ 1.2 |
| Pared mínima (fuera del chaflán) | 1.200 | ≥ 1.2 |
| Pared en 1ª capa (chaflán) | 0.800 | aviso |
| Centro: alojamiento / pasante | Ø4.400 × 2.000 / Ø2.000 | eje y clip |
| Apoyo del motor continuo hasta el borde (r = 8.10) | 1448/1448 puntos | plano |
| Tornillo del motor M2×5 dentro del motor (cabeza Ø3.8 / Ø4.0) | 1.70 / 1.60 | ≤ 2.5 |
| Tornillo del brazo M2×6 (brazo de 3 mm), rosca en el adaptador | 3.00 | 2.0–3.5 (punta ≥ 0.5 bajo la cara) |
| STL hermético, volumen vs STEP | sí, 0.04 % | — |
| Volumen / masa (PETG, c/u) | 0.650 cm³ / 0.83 g | — |

Además: un solo sólido válido; el STEP reimportado se puede transformar y cortar sin
errores (prueba de que Fusion lo abrirá bien); nada sobresale de la cara superior.

### Tornillería — Pieza 2 (por motor; ×4)

**Motor → adaptador:** 4 × **M2×5 de cabeza plana 90°**, desde abajo. Entran **1.7 mm** en el
motor con cabeza DIN 965 (Phillips, Ø3.8) o 1.6 mm con DIN 7991 (allen, Ø4.0). En un tornillo
avellanado, el largo incluye la cabeza.

> **Ya no uses M2×6 en el motor:** con la cabeza 0.5 mm más hundida entrarían 2.6–2.7 mm,
> más que el máximo de 2.5. Si solo tienes M2×6, pon `prof_rebaje_avellanado = 0.2`: así
> entran 2.3–2.4 mm.

Si una cabeza aún queda salida, ajusta *X-Y hole compensation* a +0.1 mm en Bambu Studio y
reimprime. Si sigue igual, mide el Ø de la cabeza y pásamelo: Ø4.2 es lo más grande que cabe
con 1.2 mm de pared, y una cabeza más ancha no baja aunque el rebaje sea más hondo.

> ⚠️ Si el tornillo entra en el motor más de lo que mide su rosca, puede tocar el bobinado y
> dañarlo. **Antes de apretar**, mide la profundidad de rosca del motor: atornilla a mano un
> M2 en el motor solo (sin adaptador) hasta que haga tope y mide cuánto entró. Debe ser
> **≥ 1.7 mm**. Si es menos, avísame.

**Brazo → adaptador:** 4 × **M2×6 allen** (DIN 912), que suben desde abajo del brazo. Brazo de
3 mm (según el instructivo del frame) + **3.0 mm de rosca**; la punta queda 1.0 mm bajo la cara
donde apoya el motor.
- **M2×5** también sirve (2.0 mm de rosca).
- **No uses M2×7 ni más largos:** la punta llegaría a la cara de arriba y levantaría el motor.

**Rosca en el plástico (autorroscante):** el M2 allen corta su propia rosca en el agujero de
Ø1.9 la primera vez. Si entra muy duro, sube *X-Y hole compensation* a +0.05; si gira en falso
y no agarra, baja `diam_agujero_brazo` a 1.8.
- Mételo recto y despacio, y aprieta solo hasta que asiente.
- Evita armar y desarmar muchas veces. Si una rosca se barre, imprime otro adaptador.
- No pongas fijador de roscas (Loctite) en estos tornillos: puede agrietar el plástico.

**Orden de armado:** (1) motor al adaptador con los M2 planos desde abajo; (2) adaptador al
brazo con los allen que suben desde abajo del brazo. Orienta el motor para que el cable
salga hacia el brazo, entre dos tornillos del motor (135° o 225°).

### Impresión — Pieza 2

- **Orientación:** cara inferior (chaflán y avellanados) sobre la cama; cara de apoyo del
  motor hacia arriba.
- **Soportes: no.** Los avellanados son conos de 45° (se imprimen sin soporte), los agujeros
  del brazo son pasantes y el alojamiento central abre hacia arriba.
- PETG funciona. Como los motores se calientan, **ABS/ASA o PA-CF** aguantan mejor la
  temperatura. 6 paredes o 100 % de relleno, capa de 0.12–0.16 mm.
- Bambu X1C: con el chaflán, *Elephant foot compensation* en 0. Si los agujeros salen chicos,
  ajusta *X-Y hole compensation* a +0.05–0.10 mm. La cara de arriba asienta el motor: si sale
  rugosa, activa *ironing* solo en la superficie superior.

### Antes de montar

1. **Imprime uno de prueba** y presenta el motor y el brazo: los 4 tornillos de cada lado
   deben entrar sin forzar.
2. Mide el pad del brazo: debe ser ≥ Ø15.3.
3. Mide la profundidad de rosca del motor: debe ser ≥ 1.7 mm.
4. El clip del eje, bajo el motor, debe caber en el alojamiento: Ø ≤ 4.4 y que no sobresalga
   más de 2.0 mm.

---

## PIEZA 3 — Soporte de cámara Ant Nano 14 → 19 mm (TPU 95A)

Imprime `stl/camera_mount_14_to_19.stl`: **1 + 1 de repuesto**. Para editar en Fusion:
`step/camera_mount_14_to_19.step`.

Origen en el eje del tornillo de la cámara. X es el eje del tornillo, Y apunta hacia adelante
(lente) y Z hacia arriba. La cara inferior del puente va sobre la cama.

**Cómo funciona.** Es una "U" de TPU:
- Dos placas de **2.4 mm**, una a cada lado de la cámara: 14 + 0.2 de holgura + 2 × 2.4 = **19.0**,
  el ancho de la bahía del instructivo ("FPV: 19MM").
- Un puente de **1.2 mm** bajo la cámara las une, para que no tengas que sostener dos piezas
  sueltas al montar.
- **Montaje coaxial.** El tornillo del frame atraviesa la mejilla del soporte de cámara del
  frame, luego la placa, y rosca en el agujero lateral de la cámara, igual que con una cámara de
  19 mm. Por eso **no importa dónde estén los agujeros del frame**: el tornillo alinea todo.
- **Inclinación 0–40°.** La cámara gira sobre su propio tornillo. El soporte gira con ella y
  nunca ocupa más espacio que una cámara de 19 mm; el reporte lo comprueba de 0 a 40° cada 10°.
  - No lleva ranura en arco porque el pivote ya lo da el frame.
  - Una ranura en arco en el soporte necesitaría un segundo agujero en la mejilla del frame.
- **Ranura vertical** de Ø2.3 × 3.9: deja **±0.8 mm** de ajuste por si el agujero de la cámara
  no está exactamente a 7 mm del fondo. Cuando lo midas, pon `tolerancia_altura = 0` para
  tener un agujero redondo.

> La Ant suele venir con un bracket metálico de 19 mm. Si lo tienes, también sirve. El de TPU
> amortigua la vibración (menos "jello" en la imagen) y aguanta mejor los golpes.

### Avisos del reporte (medidas supuestas)

| Parámetro | Supuesto | Cómo medirlo | Qué cambia |
|---|---|---|---|
| `grosor_mejilla` | 2.0 | Grosor de la pieza del frame donde entra el tornillo de la cámara | Solo el largo del tornillo |
| `altura_agujero_camara` | 7.0 (centrado) | Del fondo del cuerpo al centro del agujero lateral | Posición del puente (±0.8 cubiertos) |
| `dist_agujero_frente` | 5.0 | De la cara frontal del cuerpo, sin la lente, al centro del agujero | Debe ser ≥ 3.5 para que la placa no asome |

Ya confirmado: tornillos laterales de la cámara **M2** (`diam_tornillo_camara = 2.0`).

Al confirmar cada medida, ponla en el script y cambia `medido[...] = True`. Luego corre
`./generar.sh 3`.

### Medidas verificadas sobre el STEP final (`reportes/verificacion_pieza3.txt`)

| Medida | Valor | Requisito |
|---|---|---|
| Ancho exterior | 19.000 | = bahía de 19 |
| Hueco para la cámara | 14.200 (0.100 por lado) | 14 + 0.2 |
| Espesor de cada placa | 2.400 / 2.400 | ≥ 1.2 |
| Ranuras (ancho × largo) | Ø2.300 × 3.900, atraviesan la placa | Ø2.3, ±0.8 |
| Ranuras coaxiales (izq. vs der.) / centro en el eje | 0.000 / (0, 0) | = 0 |
| Paso libre de un M2 en Z = 0 y ±0.8 | 0 mm³ de choque | = 0 |
| Pared mínima alrededor de las ranuras | 2.350 | ≥ 1.2 |
| Espesor del puente / chaflán de la cama | 1.200 / 0.300 | ≥ 1.2 / 0.3 |
| Eje del tornillo → asiento de la cámara | 7.000 | = altura del agujero (supuesta) |
| Choque con el cuerpo 14×14 de la cámara | 0 mm³ | = 0 |
| Placa detrás de la cara frontal | 1.5 mm de margen | no asoma |
| Envolvente con la ranura en su extremo | \|Y\| 3.5, \|Z\| 9.0 | ≤ 9.5 (cámara de 19 mm) |
| Voladizos de más de 45° | solo el techo de las ranuras | sin soportes |
| STL hermético, volumen vs STEP | sí, 0.01 % | — |
| Volumen / masa (TPU) | 0.474 cm³ / 0.57 g | — |

### Tornillería — Pieza 3

**2 × M2 allen**, uno por lado, que entran desde fuera de la mejilla del frame. El largo es
mejilla + 2.4 de placa + 1.5 a 2.5 de rosca dentro de la cámara:

| Mejilla del frame | Tornillo | Rosca en la cámara |
|---|---|---|
| 1.5 mm | M2×6 | 2.1 |
| 2.0 mm (supuesto) | **M2×6** | 1.6 |
| 2.5 mm | M2×7 | 2.1 |
| 3.0 mm | M2×7 | 1.6 |
| 3.5 mm | M2×8 | 2.1 |

- Los **M2×7 que trajeron los motores** te sirven si la mejilla mide 2.5–3.0 mm. Con los
  adaptadores, ya no se usan en los motores.
- Regla rápida: el tornillo que usarías con una cámara de 19 mm **+ 2.4 mm**.

> ⚠️ Un tornillo demasiado largo puede tocar la placa del sensor dentro de la cámara. Atornilla
> a mano un tornillo en la cámara sola hasta que haga tope y mide cuánto entró. La rosca que
> queda dentro (columna de la derecha) no debe pasar de eso.

### Impresión — Pieza 3

- **Orientación:** como sale del STL, con el puente sobre la cama y las placas hacia arriba.
- **Soportes: no.** El único voladizo es el techo de las ranuras, un puente de 2.3 mm.
- TPU 95A: 100 % de relleno (o 4+ paredes), capa de 0.2 mm, 20–30 mm/s, retracción baja,
  ventilador medio.
- Bambu X1C: *Elephant foot compensation* en 0 (ya tiene chaflán de 0.3). Si las ranuras salen
  cerradas, pasa una broca de 2 mm a mano.

### Montaje — Pieza 3

1. Mete la cámara en la "U": la lente hacia adelante, el cable atrás y el puente debajo.
2. Alinea las ranuras con los agujeros laterales de la cámara.
3. Mete el conjunto entre las mejillas del soporte de cámara del frame y pasa los 2 tornillos
   M2 desde fuera.
4. Aprieta poco, pon el ángulo que quieras y aprieta hasta que la cámara no se mueva sola.
   No aprietes de más: el TPU se aplasta.

---

## Lista de compras (Piezas 2 y 3)

| Pieza | Cantidad | Nota |
|---|---|---|
| M2×5 cabeza plana 90° (DIN 965 o DIN 7991) | 16 (+4) | Pieza 2: entra 1.6–1.7 mm en el motor. No M2×6 |
| M2×6 allen (DIN 912) | 16 (+4) | Pieza 2, brazo → adaptador: roscan en el plástico (M2×5 también sirve). No M2×7 |
| M2×6 allen (DIN 912) | 2 (+2) | Pieza 3, con mejilla de 1.5–2.0 mm. Con 2.5–3.0 usa los M2×7 de los motores |

---

## PIEZA 1 — Adaptador FC 20×20 → 25.5×25.5 (archivada)

No se usará. Se conservan `pieza1_fc_adapter.py`, sus STL/STEP/PNG y
`reportes/verificacion_pieza1.txt` (256 comprobaciones OK, 0 fallas). Para regenerarla:
`./generar.sh 1`.
