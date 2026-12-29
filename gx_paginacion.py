"""Paginación de grillas GeneXus, sin esperas fijas.

POR QUÉ EXISTE ESTE MÓDULO
--------------------------
Los links del paginador de GeneXus ("Ant" / "Sig") son postbacks: **no disparan
navegación**. Por eso `wait_for_load_state("networkidle")` vuelve al instante y
`wait_for_timeout(N)` es una apuesta a que el server conteste en menos de N.

Cuando el server tarda un poco más, se lee el DOM de la página anterior. Las
filas salen repetidas, el dedup las descarta, el bucle ve "0 filas nuevas" y
corta **creyendo que llegó al final**. No hay excepción, no hay error en el log:
los datos simplemente faltan.

Pasó tres veces:
  · 19-20/12/2026  `ajuste_stock.py`  — leía la página recordada de la grilla de
    movimientos y daba por fallados movimientos que nunca se intentaron.
  · 29/12/2026     `sync_precios.py`  — leyó 34 de 38 páginas: desaparecieron 51
    productos de la T a la Z (TELA, TRAMADOL, VALUCA, ZOLTENK...), 30 con stock.
    Nadie lo notó hasta que un vendedor no encontró una tela adhesiva.
  · `sync_items.py` tenía el mismo patrón (sin daño detectado: las sumas de
    renglones cerraban contra los totales de factura en los 285 comprobantes).

LA REGLA
--------
Nunca esperes un tiempo. Esperá a que **cambie algo observable**: el indicador
"Página N de M" si existe, o una huella del contenido de la grilla si no.

Y cuando se pueda, contá: `total_paginas()` dice cuántas hay que leer, así el
que llama puede negarse a guardar una lista incompleta en vez de pisar la buena.
"""

import re
import time

_RE_PAG = re.compile(r"P[áa]gina\s+(\d+)\s+de\s+(\d+)", re.I)


def _texto(page):
    try:
        return page.evaluate("() => document.body.innerText") or ""
    except Exception:
        return ""


def pagina_actual(page):
    """N de "Página N de M", o None si la grilla no muestra paginador."""
    m = _RE_PAG.search(_texto(page))
    return int(m.group(1)) if m else None


def total_paginas(page):
    """M de "Página N de M", o None si la grilla no muestra paginador."""
    m = _RE_PAG.search(_texto(page))
    return int(m.group(2)) if m else None


def huella_grilla(page):
    """Huella del contenido visible: sirve de testigo cuando no hay paginador.

    Toma las primeras filas de la tabla más grande. Si después de pasar de
    página esto no cambió, es que no pasamos de página.
    """
    try:
        return page.evaluate("""
          () => {
            const t = [...document.querySelectorAll('table')]
                .map(x => ({t:x, n:x.querySelectorAll('tr').length}))
                .sort((a,b)=>b.n-a.n)[0];
            if (!t) return '';
            return [...t.t.querySelectorAll('tr')].slice(0, 3)
                .map(tr => tr.textContent.trim()).join('|').slice(0, 400);
          }
        """) or ""
    except Exception:
        return ""


def _testigo(page):
    """Lo mejor que haya para detectar el cambio: paginador, si no contenido."""
    p = pagina_actual(page)
    return ("pag", p) if p is not None else ("huella", huella_grilla(page))


def ir_a_siguiente(page, texto="Sig", segundos=25):
    """Click en el link de paginación, esperando a que CAMBIE la página.

    Devuelve True si efectivamente se avanzó, False si el click no prosperó o
    si pasaron `segundos` sin que cambiara nada. Un False NO significa "era la
    última página": significa "no sé". El que llama tiene que tratarlo como
    error, no como fin de la lista.
    """
    antes = _testigo(page)
    try:
        page.get_by_text(texto, exact=True).first.click(timeout=8000)
    except Exception:
        return False
    t0 = time.time()
    while time.time() - t0 < segundos:
        if _testigo(page) != antes:
            return True
        time.sleep(0.4)
    return False


def ir_a_primera(page, texto="Ant", maximo=60):
    """Vuelve a la página 1.

    GeneXus **recuerda en qué página quedó la grilla** entre sesiones, incluso
    después de aplicar un filtro nuevo. Una función que lea "la primera fila"
    puede estar leyendo la página 7 sin enterarse.
    """
    for _ in range(maximo):
        p = pagina_actual(page)
        if p is None or p == 1:
            return True
        if not ir_a_siguiente(page, texto=texto):
            return False
    return False


def secuencia_completa(numeros):
    """¿Los correlativos son 1..N sin huecos? Devuelve (ok, detalle).

    Para grillas cuyos renglones vienen numerados (el Detalle de una factura,
    por ejemplo). Es un conteo real del contenido, mejor que contar páginas:
    detecta tanto un corte de paginación como una fila que se perdió en el medio.
    """
    ns = sorted({int(n) for n in numeros if str(n).strip().isdigit()})
    if not ns:
        return True, "sin numeracion"
    if ns[0] != 1:
        return False, f"empieza en {ns[0]}, no en 1"
    faltan = [i for i in range(1, ns[-1] + 1) if i not in set(ns)]
    if faltan:
        return False, f"faltan los renglones {faltan[:10]}"
    return True, f"1..{ns[-1]} completo"
