"""
sync_precios.py — Descarga la lista de precios desde Genexus y actualiza price_list.xlsx

Flujo:
    1. Login con Playwright
    2. Navegar a vta_listaspreciosview.aspx?1,DSP, (vista de articulos)
    3. Limpiar campos Buscar
    4. Interceptar la URL del XHR con JS antes de clickear Excel
    5. Descargar el .xlsx con requests usando las cookies y headers de sesion

Uso:
    python sync_precios.py

Requisitos en .env:
    FEDAFAR_USER, FEDAFAR_PASS
"""

import os
import re
import shutil
import time
import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Page, TimeoutError as PWTimeout

load_dotenv()

BASE_URL     = "http://192.168.0.35/fedafar"
FEDAFAR_USER = os.getenv("FEDAFAR_USER")
FEDAFAR_PASS = os.getenv("FEDAFAR_PASS")
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
OUTPUT_PATH  = os.path.join(BASE_DIR, "price_list.xlsx")


# ── Login ──────────────────────────────────────────────────────────────────────

def do_login(page: Page) -> bool:
    print("  Abriendo pagina de login...")
    try:
        page.goto(f"{BASE_URL}/wwpbaseobjects.seclogin.aspx", timeout=15000)
        page.wait_for_load_state("networkidle", timeout=15000)
    except PWTimeout:
        print("  ERROR: No se pudo conectar al servidor interno.")
        return False

    page.fill("#vSECUSERNAME",     FEDAFAR_USER)
    page.fill("#vSECUSERPASSWORD", FEDAFAR_PASS)
    page.click("#BTNENTER")

    try:
        page.wait_for_function(
            "() => !window.location.href.includes('seclogin')",
            timeout=10000
        )
        print("  Login exitoso.")
        return True
    except PWTimeout:
        print("  ERROR: Login fallido. Verificar credenciales en .env")
        return False


# ── Descarga ───────────────────────────────────────────────────────────────────

def download_price_list(page: Page) -> bool:
    """
    Navega a la vista de articulos, limpia los campos Buscar,
    intercepta la URL del XHR del boton Excel y descarga el archivo.
    """

    # ── 1. Navegar directo a la pestaña Articulos ─────────────────────────────
    VIEW_URL = f"{BASE_URL}/vta_listaspreciosview.aspx?1,DSP,#Articulos"
    print(f"  Navegando a {VIEW_URL} ...")
    try:
        page.goto(VIEW_URL, timeout=15000)
        page.wait_for_load_state("networkidle", timeout=15000)
        page.wait_for_timeout(3000)  # esperar que el WebComponent renderice
        print("  [OK] Pagina cargada.")
    except PWTimeout:
        print("  ERROR: No se pudo cargar la vista de articulos.")
        return False

    # ── 2. Esperar que el boton Excel este listo ──────────────────────────────
    try:
        page.locator("#W0033BTNEXPORT").wait_for(state="visible", timeout=15000)
        print("  [OK] Boton Excel visible.")
    except:
        print("  ERROR: El boton Excel no aparecio.")
        return False

    # ── 3. Limpiar campos Buscar ──────────────────────────────────────────────
    print("  Limpiando campos Buscar...")
    for field_id in [
        "W0033vLISTAPRECIOARTICULONOMBRECOMPUESTO",
        "W0033vLISTAPRECIOARTICULOLABORATORIONOMBRE",
    ]:
        try:
            inp = page.locator(f"#{field_id}")
            if inp.is_visible(timeout=2000):
                val = inp.input_value()
                if val:
                    inp.fill("")
                    print(f"  [OK] Campo limpiado (tenia: '{val[:30]}').")
                else:
                    print(f"  [OK] Campo ya estaba vacio.")
        except:
            pass

    page.wait_for_timeout(500)

    # ── 4. Capturar todos los requests para debug ────────────────────────────
    all_requests = []
    page.on("request", lambda req: all_requests.append(req.url))

    # ── 5. Intentar con expect_download (captura cualquier descarga) ──────────
    print("  Clickeando boton Excel (modo download)...")
    try:
        with page.expect_download(timeout=15000) as dl_info:
            page.locator("#W0033BTNEXPORT").click()
        download = dl_info.value
        path = download.path()
        shutil.copy(path, OUTPUT_PATH)
        kb = os.path.getsize(OUTPUT_PATH) / 1024
        print(f"  [OK] price_list.xlsx descargado ({kb:.1f} KB).")
        return True
    except Exception as e:
        print(f"  [AVISO] expect_download no funciono: {e}")

    # ── 6. Fallback: buscar URL en los requests capturados ────────────────────
    page.wait_for_timeout(3000)
    xlsx_urls = [u for u in all_requests if "WCExport" in u.upper() or "xlsx" in u.lower()]
    print(f"  Requests capturados con xlsx/WCExport: {xlsx_urls}")
    print(f"  Total requests capturados: {len(all_requests)}")
    if len(all_requests) > 0:
        print(f"  Ultimos 5 requests: {all_requests[-5:]}")

    if not xlsx_urls:
        print("  ERROR: No se capturo ninguna URL de descarga.")
        return False

    xlsx_url = xlsx_urls[0]
    if not xlsx_url.startswith("http"):
        xlsx_url = f"{BASE_URL}/{xlsx_url.lstrip('/')}"
    print(f"  [OK] URL capturada: {xlsx_url}")

    try:
        token = page.evaluate("window.gx.sec.secToken")
    except:
        token = ""

    response = page.context.request.get(
        xlsx_url,
        headers={
            "AJAX_SECURITY_TOKEN": token,
            "X-SPA-MP":           "wwpbaseobjects.workwithplusmasterpage",
            "X-SPA-REQUEST":      "1",
            "Referer":            VIEW_URL,
        }
    )
    with open(OUTPUT_PATH, "wb") as f:
        f.write(response.body())

    kb = len(response.body()) / 1024
    print(f"  [OK] price_list.xlsx actualizado ({kb:.1f} KB).")
    return True


# ── Lectura de la grilla (trae Contado y Cta Cte) ──────────────────────────────
#
# El boton Excel de Genexus exporta SOLO Precio Costo. Con eso la app tenia que
# inventar el precio multiplicando el costo por una constante, y eso estaba mal
# en 476 de 529 productos: los markups reales no son uniformes (x1.24 en 459
# productos, x1.26 en 53, x1.18 en 13, x1.367 en el algodon). La grilla de la
# pantalla si muestra las tres columnas, asi que se leen de ahi.
#
# Si esto falla por cualquier motivo se cae al export de siempre: es preferible
# una lista con solo el costo a quedarse sin lista.

JS_FILAS = """() => {
    const t = document.getElementById('W0033GridContainerTbl');
    if (!t) return [];
    return [...t.querySelectorAll('tr')]
        .map(tr => [...tr.querySelectorAll('td')].map(c => (c.textContent||'').trim()))
        .filter(r => r.length >= 13);
}"""


def _num(txt):
    """'3.533,11' -> 3533.11 (formato argentino)."""
    try:
        return float(str(txt).replace('.', '').replace(',', '.'))
    except (TypeError, ValueError):
        return None


def _total_paginas(page):
    """Cuantas paginas dice tener la grilla ("Pagina N de M"), o None."""
    try:
        m = re.search(r"P[\u00e1a]gina\s+(\d+)\s+de\s+(\d+)",
                      page.evaluate("() => document.body.innerText"))
        return int(m.group(2)) if m else None
    except Exception:
        return None


def _pagina_actual(page):
    try:
        m = re.search(r"P[\u00e1a]gina\s+(\d+)\s+de\s+(\d+)",
                      page.evaluate("() => document.body.innerText"))
        return int(m.group(1)) if m else None
    except Exception:
        return None


def _click_sig(page, segundos=25):
    """Pasa de pagina esperando a que CAMBIE el indicador, no un tiempo fijo.

    El codigo anterior hacia `sig.click()` + `wait_for_timeout(2600)`. Los links
    del paginador son postbacks de GeneXus: si el server tarda mas de esos 2,6 s,
    se lee el DOM viejo, las filas salen repetidas, `nuevas == 0` y el bucle
    cortaba **creyendo que habia terminado**. Eso paso el 29/12/2026: leyo 34 de
    38 paginas y desaparecieron 51 productos de la T a la Z (TELA, TRAMADOL,
    VALUCA, VIRILON, ZOLTENK...), 30 de ellos con stock.
    """
    antes = _pagina_actual(page)
    try:
        page.get_by_text("Sig", exact=True).first.click()
    except Exception:
        return False
    t0 = time.time()
    while time.time() - t0 < segundos:
        if _pagina_actual(page) != antes:
            return True
        page.wait_for_timeout(400)
    return False


def leer_grilla(page: Page):
    """Pagina la grilla de articulos y devuelve las filas con los 3 precios."""
    try:
        page.locator("#W0033vLISTAPRECIOARTICULONOMBRECOMPUESTO").fill("")
        page.locator("#W0033vLISTAPRECIOARTICULONOMBRECOMPUESTO").press("Enter")
        page.wait_for_timeout(2500)
    except Exception as e:
        print(f"  [AVISO] no pude limpiar el buscador de la grilla: {e}")

    try:   # 50 por pagina en vez de 15, para dar menos vueltas
        page.get_by_text("50 filas", exact=True).first.click()
        page.wait_for_timeout(3000)
    except Exception:
        pass

    filas, vistos, pag = [], set(), 0
    total = _total_paginas(page)
    while pag < 80:
        pag += 1
        for r in page.evaluate(JS_FILAS):
            k = '|'.join(r)
            if k not in vistos:
                vistos.add(k)
                filas.append(r)
        if total and pag >= total:
            break
        try:
            sig = page.get_by_text("Sig", exact=True).first
            if not sig.is_visible():
                break
        except Exception:
            break
        if not _click_sig(page):
            # No se pudo avanzar. NO cortamos en silencio: devolver una lista
            # corta hace desaparecer productos de la app sin que nadie se entere.
            print(f"  [ERROR] me quede trabado en la pagina {pag}"
                  f"{' de ' + str(total) if total else ''}.")
            return None

    leidas, esperadas = pag, total
    print(f"  [OK] {len(filas)} filas leidas de la grilla ({leidas} paginas"
          f"{' de ' + str(esperadas) if esperadas else ''}).")
    if esperadas and leidas < esperadas:
        print(f"  [ERROR] falta la cola de la grilla: lei {leidas} de {esperadas} paginas.")
        return None
    return filas


def guardar_lista(filas) -> bool:
    """Arma price_list.xlsx con Codigo/Articulo/Laboratorio/Costo/Contado/CtaCte."""
    import pandas as pd
    if not filas:
        print("  [ERROR] la grilla vino incompleta: NO piso price_list.xlsx.")
        return False
    datos = []
    for r in filas:
        costo, contado, ctacte = _num(r[10]), _num(r[11]), _num(r[12])
        if not costo or costo <= 0:
            continue
        datos.append({'Código': r[5], 'Artículo': r[6], 'Laboratorio': r[8],
                      'Precio Costo': costo, 'Contado': contado, 'Cta Cte': ctacte})
    # Piso de seguridad relativo: comparar contra la lista que ya tenemos.
    # El piso fijo de 400 era inutil: el 29/12 se escribieron 484 productos
    # faltando 51 y no salto nada. La lista crece de a poco; una caida brusca
    # es siempre un scraping cortado, no productos dados de baja.
    anterior = 0
    try:
        anterior = len(pd.read_excel(OUTPUT_PATH))
    except Exception:
        pass
    piso = max(400, int(anterior * 0.95)) if anterior else 400
    if len(datos) < piso:
        print(f"  [ERROR] solo {len(datos)} productos con precio "
              f"(antes habia {anterior}, piso {piso}): NO piso price_list.xlsx.")
        return False
    con_cc = sum(1 for d in datos if d['Cta Cte'])
    pd.DataFrame(datos).to_excel(OUTPUT_PATH, index=False)
    print(f"  [OK] price_list.xlsx escrito: {len(datos)} productos, {con_cc} con Cta Cte.")
    return True


# ── Main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if not FEDAFAR_USER or not FEDAFAR_PASS:
        print("ERROR: FEDAFAR_USER o FEDAFAR_PASS no configurados en .env")
        exit(1)

    print("=== Sync Lista de Precios ===")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)  # downloads no funcionan en headless
        context = browser.new_context(accept_downloads=True)
        page    = context.new_page()

        if not do_login(page):
            browser.close()
            exit(1)

        # Camino principal: leer la grilla, que trae los 3 precios.
        success = False
        try:
            page.goto(f"{BASE_URL}/vta_listaspreciosview.aspx?1,DSP,#Articulos",
                      timeout=20000)
            page.wait_for_load_state("networkidle", timeout=20000)
            success = guardar_lista(leer_grilla(page))
        except Exception as e:
            print(f"  [AVISO] fallo la lectura de la grilla: {type(e).__name__}: {e}")

        if not success:
            print("  Volviendo al export de Excel (solo Precio Costo).")
            success = download_price_list(page)

        browser.close()

    if success:
        print("\n[OK] Lista de precios actualizada exitosamente.")
    else:
        print("\n[ERROR] No se pudo actualizar la lista de precios.")
        exit(1)
