import os
import re
import json
from datetime import datetime, timezone, timedelta
import pandas as pd
from flask import Flask, jsonify, render_template, send_from_directory, request, session
from flask_cors import CORS
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', os.urandom(24))
CORS(app, supports_credentials=True, origins=[
    "https://fedafar-tools.onrender.com",
    "http://localhost:5001",
    "http://127.0.0.1:5001",
])

limiter = Limiter(get_remote_address, app=app, default_limits=[])

BASE_DIR        = os.path.dirname(os.path.abspath(__file__))
FEDAFAR_APP_DIR = os.path.join(BASE_DIR, 'fedafar-app')
PRICE_LIST_PATH   = os.path.join(BASE_DIR, 'price_list.xlsx')
PRINCIPIOS_PATH   = os.path.join(BASE_DIR, 'principios_activos.json')

def get_principios():
    try:
        with open(PRINCIPIOS_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}
STOCK_URL       = 'http://192.168.0.35/fedafar/ALM_ArticulosPorDepositoExport-.xlsx'

SUPABASE_URL   = os.getenv('SUPABASE_URL')
SUPABASE_KEY   = os.getenv('SUPABASE_KEY')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '')

# ── Supabase ───────────────────────────────────────────────────────────────────

# Cliente Supabase UNICO y con timeout.
#
# Antes cada endpoint llamaba create_client() de nuevo: medido, 0,206s solo de
# construir el cliente, pagados en cada una de las ~70 llamadas del backend,
# antes incluso de hablar con Supabase.
#
# Y mas importante: el timeout por defecto de postgrest son 120 SEGUNDOS. Una
# consulta lenta dejaba el request colgado 2 minutos; como gunicorn mata al
# worker a los 30s, se caia esa llamada y tambien las de los demas usuarios que
# estaban en la fila. Ese es el mecanismo detras de "la app se cuelga". Con 10s
# falla rapido y de forma visible en lugar de arrastrar al worker.
_sb_cliente = None
_sb_lock = None

def get_sb():
    global _sb_cliente, _sb_lock
    if _sb_cliente is not None:
        return _sb_cliente
    import threading
    if _sb_lock is None:
        _sb_lock = threading.Lock()
    with _sb_lock:
        if _sb_cliente is None:
            from supabase import create_client
            # El cliente sincronico usa SyncClientOptions (no el ClientOptions
            # base) y necesita su propio storage; se parte de los valores por
            # defecto y solo se cambian los timeouts.
            from supabase.lib.client_options import SyncClientOptions
            from supabase_auth import SyncMemoryStorage
            _sb_cliente = create_client(SUPABASE_URL, SUPABASE_KEY, options=SyncClientOptions(
                storage=SyncMemoryStorage(),
                postgrest_client_timeout=10,
                storage_client_timeout=20,
            ))
    return _sb_cliente

# ── Flask-Login ────────────────────────────────────────────────────────────────

login_manager = LoginManager()
login_manager.init_app(app)

@login_manager.unauthorized_handler
def unauthorized():
    return jsonify({'error': 'No autenticado', 'authenticated': False}), 401

class ClientUser(UserMixin):
    def __init__(self, data):
        self.id              = str(data['id'])
        self.username        = data['username']
        self.nombre          = data['nombre']
        self.tipo_precio     = data['tipo_precio']
        self.genexus_client_id = data.get('genexus_client_id')

def _base_caida(e):
    """¿Esta excepcion es la base de datos caida, y no un usuario inexistente?

    Importa para el login: antes CUALQUIER excepcion de Supabase se devolvia
    como 'Usuario o contraseña incorrectos'. El 11/12/2026 Supabase corto el
    proyecto por exceder la cuota de egress (HTTP 402) y durante horas las
    farmacias vieron que su clave no andaba, llamaron, y el diagnostico se
    demoro porque el mensaje mentia sobre el motivo.

    'No hay fila' (PGRST116, que tira .single() cuando no encuentra nada) SI
    es credencial invalida. Todo lo demas -404 de proyecto, 402 de cuota, 5xx,
    timeout, DNS- es la base, y hay que decirlo asi.
    """
    codigo = getattr(e, 'code', None)
    if str(codigo) == 'PGRST116':          # cero filas: usuario que no existe
        return False
    if str(codigo) in ('402', '403', '429', '500', '502', '503', '504'):
        return True
    texto = f"{type(e).__name__} {e}".lower()
    pistas = ('egress', 'quota', 'restricted', 'timeout', 'timed out',
              'connection', 'unavailable', 'temporarily', 'getaddrinfo',
              'max retries', 'bad gateway', 'service for this project')
    return any(p in texto for p in pistas)


ERROR_BASE_CAIDA = ('El sistema no está disponible en este momento. '
                    'No es tu contraseña: probá de nuevo en unos minutos.')


@login_manager.user_loader
def load_user(user_id):
    try:
        sb  = get_sb()
        res = sb.table('clientes').select('*').eq('id', user_id).single().execute()
        if res.data:
            return ClientUser(res.data)
    except Exception:
        pass
    return None

# ── Auth endpoints ─────────────────────────────────────────────────────────────

@app.route('/api/login', methods=['POST'])
@limiter.limit("10 per minute")
def api_login():
    data     = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'error': 'Usuario y contraseña requeridos'}), 400

    try:
        sb       = get_sb()
        res      = sb.table('clientes') \
                     .select('*') \
                     .eq('username', username) \
                     .eq('activo', True) \
                     .single() \
                     .execute()
        user_data = res.data
    except Exception as e:
        if _base_caida(e):
            # 503 y no 401: que el cliente sepa que no es su clave, y que
            # quede en el log como caida y no como intento fallido.
            print(f"[ERROR login] base caida: {type(e).__name__}: {str(e)[:300]}")
            return jsonify({'error': ERROR_BASE_CAIDA}), 503
        return jsonify({'error': 'Usuario o contraseña incorrectos'}), 401

    if not user_data:
        return jsonify({'error': 'Usuario o contraseña incorrectos'}), 401

    if not check_password_hash(user_data['password_hash'], password):
        return jsonify({'error': 'Usuario o contraseña incorrectos'}), 401

    user = ClientUser(user_data)
    from datetime import datetime, timedelta, timezone
    login_user(user, remember=True, duration=timedelta(days=30))
    try:
        sb.table('clientes').update({'ultimo_acceso': datetime.now(timezone.utc).isoformat()}).eq('id', user_data['id']).execute()
    except Exception:
        pass
    return jsonify({
        'ok':          True,
        'id':          user.id,
        'nombre':      user.nombre,
        'tipo_precio': user.tipo_precio,
    })

@app.route('/api/logout', methods=['POST'])
def api_logout():
    logout_user()
    return jsonify({'ok': True})

@app.route('/api/me', methods=['GET'])
def api_me():
    if not current_user.is_authenticated:
        return jsonify({'authenticated': False}), 401
    return jsonify({
        'authenticated':      True,
        'id':                 current_user.id,
        'nombre':             current_user.nombre,
        'tipo_precio':        current_user.tipo_precio,
        'genexus_client_id':  current_user.genexus_client_id,
    })

@app.route('/api/cta-cte', methods=['GET'])
def api_cta_cte():
    if not current_user.is_authenticated:
        return jsonify({'error': 'No autenticado'}), 401
    if not current_user.genexus_client_id:
        return jsonify([])
    try:
        sb  = get_sb()
        res = sb.table('cuenta_corriente') \
                .select('fecha_comprobante,comprobante,fecha_vencimiento,importe,saldo,'
                        'actualizado_en,genexus_factura_id') \
                .eq('genexus_client_id', current_user.genexus_client_id) \
                .gt('saldo', 0) \
                .order('fecha_comprobante', desc=False) \
                .execute()
        filas = res.data or []

        # ¿De cuáles tenemos el detalle de productos cargado? Sólo esas muestran
        # el botón de PDF. Una consulta sola para todas, no una por fila.
        ids = [f['genexus_factura_id'] for f in filas if f.get('genexus_factura_id')]
        renglones = {}
        if ids:
            try:
                # Paginado: Supabase corta en 1000 filas y un cliente grande
                # (27 facturas de 30 renglones) ya roza ese techo. Si se cortara,
                # el detalle no cuadraría y el botón desaparecería sin motivo.
                off = 0
                while True:
                    det = sb.table('comprobante_items') \
                            .select('genexus_factura_id,linea') \
                            .in_('genexus_factura_id', ids) \
                            .range(off, off + 999).execute()
                    lote = det.data or []
                    for d in lote:
                        renglones.setdefault(d['genexus_factura_id'], []).append(d)
                    if len(lote) < 1000:
                        break
                    off += 1000
            except Exception as e:
                print(f"[WARN cta-cte detalle] {e}")   # sin detalle, sin botón

        for f in filas:
            # El id interno de Genexus no sale al frontend: el PDF se pide por
            # comprobante y el backend resuelve el cliente desde la sesión.
            fid = f.pop('genexus_factura_id', None)
            f['tiene_detalle'] = _detalle_cuadra(renglones.get(fid), f.get('importe'))

        return jsonify(filas)
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/todas-cuentas', methods=['GET'])
def api_todas_cuentas():
    if not current_user.is_authenticated:
        return jsonify({'error': 'No autenticado'}), 401
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb = get_sb()
        # Obtener todos los clientes activos con código Genexus
        clientes_res = sb.table('clientes') \
            .select('id,nombre,genexus_client_id,tipo_precio') \
            .eq('activo', True) \
            .not_.is_('genexus_client_id', 'null') \
            .order('nombre') \
            .execute()
        clientes = clientes_res.data or []

        # Para cada cliente, calcular saldo total pendiente
        ctas_res = sb.table('cuenta_corriente') \
            .select('genexus_client_id,saldo') \
            .gt('saldo', 0) \
            .execute()
        ctas = ctas_res.data or []

        # Agrupar saldos por cliente
        from collections import defaultdict
        saldos = defaultdict(float)
        conteos = defaultdict(int)
        for row in ctas:
            gx_id = row['genexus_client_id']
            saldos[gx_id]  += float(row['saldo'] or 0)
            conteos[gx_id] += 1

        resultado = []
        for c in clientes:
            gx_id = c['genexus_client_id']
            resultado.append({
                'nombre':                  c['nombre'],
                'genexus_client_id':       gx_id,
                'tipo_precio':             c['tipo_precio'],
                'saldo_total':             round(saldos.get(gx_id, 0), 2),
                'comprobantes_pendientes': conteos.get(gx_id, 0),
            })

        # Ordenar por mayor saldo primero
        resultado.sort(key=lambda x: x['saldo_total'], reverse=True)
        return jsonify(resultado)
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/cliente/<int:gx_id>/comprobantes', methods=['GET'])
def api_cliente_comprobantes(gx_id):
    """Comprobantes pendientes de una farmacia puntual (solo jefe/admin)."""
    if not current_user.is_authenticated:
        return jsonify({'error': 'No autenticado'}), 401
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        cli = sb.table('clientes').select('nombre') \
                .eq('genexus_client_id', gx_id).limit(1).execute()
        nombre = cli.data[0]['nombre'] if cli.data else f'Cliente {gx_id}'

        res = sb.table('cuenta_corriente') \
                .select('fecha_comprobante,comprobante,fecha_vencimiento,importe,saldo,genexus_factura_id,iva_total,total_factura') \
                .eq('genexus_client_id', gx_id) \
                .gt('saldo', 0) \
                .order('fecha_comprobante', desc=False) \
                .execute()
        comps = res.data or []

        # Marcar cuáles tienen ítems sincronizados
        if comps:
            fac_ids = [c['genexus_factura_id'] for c in comps if c.get('genexus_factura_id')]
            if fac_ids:
                items_res = sb.table('comprobante_items') \
                              .select('genexus_factura_id') \
                              .in_('genexus_factura_id', fac_ids) \
                              .execute()
                con_items = {str(r['genexus_factura_id']) for r in (items_res.data or [])}
                for c in comps:
                    c['tiene_items'] = str(c.get('genexus_factura_id', '')) in con_items

        return jsonify({'nombre': nombre, 'comprobantes': comps})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Generación de comprobante PDF ─────────────────────────────────────────────

def _fmt_money(v):
    try:
        v = float(v)
    except (ValueError, TypeError):
        v = 0.0
    s = f"{v:,.2f}"
    return s.replace(',', 'X').replace('.', ',').replace('X', '.')  # → 1.234,56

def _latin1(s):
    """fpdf2 con fuentes core usa latin-1; reemplazamos caracteres no soportados."""
    return str(s if s is not None else '').encode('latin-1', 'replace').decode('latin-1')

def _detalle_cuadra(items, importe, tol=1.0):
    """¿La suma del detalle coincide con el importe de la factura?

    Si no coincide, el detalle está incompleto o mal mapeado. Antes que
    mostrarle a la farmacia un detalle que no cierra con lo que debe, no se
    muestra nada: el PDF sale con el encabezado solo y el botón no aparece.
    """
    if not items:
        return False
    try:
        suma = sum(float(it.get('linea') or 0) for it in items)
        return abs(suma - float(importe or 0)) <= tol
    except (TypeError, ValueError):
        return False


def _build_comprobante_pdf(cliente_nombre, gx_id, comp, items=None):
    """
    Genera PDF del comprobante.
    Si items (list) está presente, incluye la tabla de renglones con totales.
    """
    from fpdf import FPDF
    from datetime import datetime

    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    AZUL  = (0, 74, 153)
    GRIS  = (90, 90, 90)
    NEGRO = (30, 30, 30)

    # ── Logo + encabezado ──────────────────────────────────────────────────────
    logo_path = os.path.join(BASE_DIR, 'static', 'logo fedafar antiguo.jpeg')
    try:
        if os.path.exists(logo_path):
            pdf.image(logo_path, x=15, y=12, h=22)
    except Exception:
        pass

    pdf.set_xy(42, 14)
    pdf.set_text_color(*AZUL)
    pdf.set_font('Helvetica', 'B', 22)
    pdf.cell(0, 9, 'FEDAFAR', ln=True)
    pdf.set_x(42)
    pdf.set_text_color(*GRIS)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 6, _latin1('Droguería Integral'), ln=True)
    pdf.ln(12)

    # ── Título ─────────────────────────────────────────────────────────────────
    pdf.set_text_color(*AZUL)
    pdf.set_font('Helvetica', 'B', 13)
    pdf.cell(0, 7, 'COMPROBANTE DE CUENTA CORRIENTE', ln=True, align='C')
    pdf.ln(2)

    # ── Aviso informativo ──────────────────────────────────────────────────────
    pdf.set_fill_color(255, 247, 224)
    pdf.set_draw_color(230, 180, 60)
    pdf.set_text_color(140, 90, 0)
    pdf.set_font('Helvetica', 'I', 8)
    pdf.multi_cell(0, 4.5,
        _latin1('Documento informativo generado por la app FEDAFAR. '
                'NO valido como factura fiscal. La factura oficial es la emitida por el sistema de gestion.'),
        border=1, fill=True, align='C')
    pdf.ln(5)

    # ── Datos del comprobante (encabezado) ─────────────────────────────────────
    pdf.set_draw_color(210, 210, 210)
    pdf.set_text_color(*NEGRO)

    # Bloque izquierdo: cliente / bloque derecho: número y fechas
    y_bloque = pdf.get_y()
    ancho    = (pdf.w - 30) / 2   # mitad del ancho útil

    # Columna izquierda — cliente
    pdf.set_xy(15, y_bloque)
    pdf.set_font('Helvetica', 'B', 9)
    pdf.set_text_color(*AZUL)
    pdf.cell(ancho, 6, 'CLIENTE', ln=False)
    pdf.set_font('Helvetica', 'B', 9)
    pdf.set_text_color(*AZUL)
    pdf.cell(ancho, 6, 'COMPROBANTE', ln=True)

    pdf.set_x(15)
    pdf.set_font('Helvetica', 'B', 11)
    pdf.set_text_color(*NEGRO)
    pdf.cell(ancho, 6, _latin1(cliente_nombre[:40]), ln=False)
    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(ancho, 6, _latin1(comp.get('comprobante', '')), ln=True)

    pdf.set_x(15)
    pdf.set_font('Helvetica', '', 9)
    pdf.set_text_color(*GRIS)
    pdf.cell(ancho, 5, _latin1(f'Codigo {gx_id}'), ln=False)
    pdf.cell(ancho, 5,
             _latin1(f"Emision: {(comp.get('fecha_comprobante') or '')[:10]}   "
                     f"Vence: {(comp.get('fecha_vencimiento') or '')[:10]}"),
             ln=True)
    pdf.ln(4)

    # ── Tabla de renglones (si hay ítems sincronizados) ────────────────────────
    if items:
        # Encabezados de columna
        # Anchos (mm): Articulo=80, Lab=30, Cant=15, P.Unit=22, IVA=13, Total=25
        cols = [
            ('Articulo',    80, 'L'),
            ('Laboratorio', 30, 'L'),
            ('Cant.',       15, 'C'),
            ('P. Unit.',    22, 'R'),
            ('IVA',         13, 'C'),
            ('Total',       25, 'R'),
        ]
        H = 7   # altura de fila

        pdf.set_fill_color(*AZUL)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font('Helvetica', 'B', 8)
        pdf.set_draw_color(255, 255, 255)
        for label, w, _ in cols:
            pdf.cell(w, H, _latin1(label), border=1, fill=True, align='C')
        pdf.ln()

        pdf.set_draw_color(210, 210, 210)
        pdf.set_text_color(*NEGRO)
        pdf.set_font('Helvetica', '', 8)

        for i, it in enumerate(items):
            pdf.set_fill_color(245, 248, 252) if i % 2 == 0 else pdf.set_fill_color(255, 255, 255)

            # Artículo puede ser largo → truncar con elipsis si es necesario
            art = _latin1(str(it.get('articulo', ''))[:46])
            lab = _latin1(str(it.get('laboratorio', ''))[:14])
            cant = f"{float(it.get('cantidad', 0)):g}"
            punit = '$ ' + _fmt_money(it.get('precio', 0))
            iva_label = _latin1(str(it.get('iva_label', '')).replace('I.V.A. ', '').replace('IVA ', ''))
            linea = '$ ' + _fmt_money(it.get('linea', 0))

            datos = [
                (art,       80, 'L'),
                (lab,       30, 'L'),
                (cant,      15, 'C'),
                (punit,     22, 'R'),
                (iva_label, 13, 'C'),
                (linea,     25, 'R'),
            ]
            for val, w, align in datos:
                pdf.cell(w, H, val, border=1, fill=True, align=align)
            pdf.ln()

        # ── Totales ──────────────────────────────────────────────────────────
        pdf.ln(2)
        pdf.set_draw_color(0, 74, 153)

        def fila_total(etiqueta, valor, bold=False, highlight=False):
            pdf.set_x(15 + 80 + 30 + 15)   # alineado a la derecha
            ancho_et = 35
            ancho_val = 25
            pdf.set_fill_color(*(AZUL if highlight else (240, 244, 250)))
            pdf.set_text_color(*(255, 255, 255) if highlight else NEGRO)
            pdf.set_font('Helvetica', 'B' if bold else '', 9)
            pdf.cell(ancho_et,  7, _latin1(etiqueta), border=1, fill=True, align='R')
            pdf.set_font('Helvetica', 'B' if bold else '', 9)
            pdf.cell(ancho_val, 7, _latin1('$ ' + _fmt_money(valor)), border=1, fill=True, align='R')
            pdf.ln()

        # Calcular totales desde los ítems si los de Genexus no están
        total_tot  = sum(float(it.get('linea')    or 0) for it in items)
        total_iva  = sum(float(it.get('impuesto') or 0) for it in items)

        # Usar los del comprobante si están (vienen de la solapa General de Genexus)
        if comp.get('iva_total'):     total_iva = float(comp['iva_total'])
        if comp.get('total_factura'): total_tot = float(comp['total_factura'])

        # El neto por diferencia, así Neto + IVA = TOTAL cierra siempre. Sumar
        # los subtotales por separado daba Neto = TOTAL con IVA en cero.
        total_neto = total_tot - total_iva

        fila_total('Neto sin IVA', total_neto)
        fila_total('IVA',          total_iva)
        fila_total('TOTAL',        total_tot,  bold=True, highlight=True)

    else:
        # Sin ítems: mostrar solo los datos del encabezado
        filas_hdrs = [
            ('Importe',         comp.get('importe', 0)),
            ('Saldo pendiente', comp.get('saldo',   0)),
        ]
        pdf.set_draw_color(210, 210, 210)
        for i, (et, val) in enumerate(filas_hdrs):
            es_saldo = et == 'Saldo pendiente'
            pdf.set_fill_color(245, 248, 252) if i % 2 == 0 else pdf.set_fill_color(255, 255, 255)
            pdf.set_font('Helvetica', 'B', 11)
            pdf.set_text_color(60, 60, 60)
            pdf.cell(60, 9, _latin1(et), border=1, fill=True)
            pdf.set_font('Helvetica', 'B' if es_saldo else '', 11)
            pdf.set_text_color(*(AZUL if es_saldo else NEGRO))
            pdf.cell(0, 9, _latin1('$ ' + _fmt_money(val)), border=1, fill=True, ln=True)

        pdf.ln(4)
        pdf.set_text_color(*GRIS)
        pdf.set_font('Helvetica', 'I', 8)
        pdf.cell(0, 5, _latin1('Los items detallados estaran disponibles tras el proximo sync nocturno.'), ln=True, align='C')

    # ── Pie ───────────────────────────────────────────────────────────────────
    pdf.ln(8)
    pdf.set_text_color(160, 160, 160)
    pdf.set_font('Helvetica', '', 7)
    emitido = datetime.now().strftime('%d/%m/%Y %H:%M')
    pdf.cell(0, 4,
             _latin1(f'Emitido el {emitido} - FEDAFAR Drogueria Integral, Salta, Argentina.'),
             ln=True, align='C')

    return bytes(pdf.output())

@app.route('/api/factura-pdf', methods=['GET'])
def api_factura_pdf():
    """Descarga el comprobante PDF de una factura puntual.

    Autorización: jefe/admin puede pedir el comprobante de cualquier cliente
    pasándolo por ?cliente=. La farmacia sólo puede bajar los suyos: en ese caso
    el parámetro ?cliente= se IGNORA y se usa el id de la sesión, así que editar
    la URL a mano no sirve para ver la factura de otra farmacia. Además, al
    cliente se le limita a comprobantes con saldo pendiente.
    """
    if not current_user.is_authenticated:
        return jsonify({'error': 'No autenticado'}), 401

    es_interno = current_user.tipo_precio in ('jefe', 'admin')
    if es_interno:
        gx_id = request.args.get('cliente', '').strip()
    else:
        gx_id = str(current_user.genexus_client_id or '').strip()

    comprobante = request.args.get('comprobante', '').strip()
    if not gx_id or not comprobante:
        return jsonify({'error': 'Faltan parámetros cliente/comprobante'}), 400

    try:
        sb  = get_sb()
        cli = sb.table('clientes').select('nombre') \
                .eq('genexus_client_id', gx_id).limit(1).execute()
        nombre = cli.data[0]['nombre'] if cli.data else f'Cliente {gx_id}'

        q = sb.table('cuenta_corriente') \
              .select('fecha_comprobante,comprobante,fecha_vencimiento,importe,saldo,'
                      'genexus_factura_id,iva_total,total_factura') \
              .eq('genexus_client_id', gx_id) \
              .eq('comprobante', comprobante)
        if not es_interno:
            q = q.gt('saldo', 0)      # la farmacia sólo baja lo que debe
        res = q.limit(1).execute()
        if not res.data:
            return jsonify({'error': 'Comprobante no encontrado'}), 404

        comp_row = res.data[0]

        # Intentar traer ítems desde comprobante_items
        items = []
        fac_id = comp_row.get('genexus_factura_id')
        if fac_id:
            items_res = sb.table('comprobante_items') \
                          .select('*') \
                          .eq('genexus_factura_id', fac_id) \
                          .order('item_num') \
                          .execute()
            items = items_res.data or []

        if not _detalle_cuadra(items, comp_row.get('importe')):
            if items:
                print(f"[factura-pdf] detalle descartado, no cuadra: "
                      f"{comprobante} (cliente {gx_id})")
            items = []

        pdf_bytes = _build_comprobante_pdf(nombre, gx_id, comp_row, items=items)

        from flask import Response
        safe = re.sub(r'[^A-Za-z0-9_-]+', '-', comprobante).strip('-') or 'comprobante'
        return Response(pdf_bytes, mimetype='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="comprobante_{safe}.pdf"'
        })
    except Exception as e:
        print(f"[ERROR factura-pdf] {e}")
        return jsonify({'error': 'No se pudo generar el PDF'}), 500

# ── Admin Auth ────────────────────────────────────────────────────────────────

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('is_admin'):
            return jsonify({'error': 'No autorizado'}), 401
        return f(*args, **kwargs)
    return decorated

@app.route('/admin')
@app.route('/admin/')
def serve_admin():
    return render_template('admin.html')

@app.route('/api/admin/auto-auth', methods=['POST'])
def admin_auto_auth():
    """Autentica automáticamente al panel admin si el usuario logueado es de tipo admin."""
    if not current_user.is_authenticated or current_user.tipo_precio != 'admin':
        return jsonify({'error': 'No autorizado'}), 403
    session['is_admin'] = True
    return jsonify({'ok': True})

@app.route('/api/admin/login', methods=['POST'])
@limiter.limit("5 per minute")
def admin_login():
    data     = request.get_json() or {}
    password = data.get('password', '')
    if not ADMIN_PASSWORD or password != ADMIN_PASSWORD:
        return jsonify({'error': 'Contraseña incorrecta'}), 401
    session['is_admin'] = True
    return jsonify({'ok': True})

@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    session.pop('is_admin', None)
    return jsonify({'ok': True})

@app.route('/api/admin/me', methods=['GET'])
def admin_me():
    return jsonify({'authenticated': bool(session.get('is_admin'))})

# ── Admin CRUD de clientes ─────────────────────────────────────────────────────

@app.route('/api/admin/clientes', methods=['GET'])
@admin_required
def admin_get_clientes():
    try:
        sb  = get_sb()
        res = sb.table('clientes') \
                .select('id,username,nombre,tipo_precio,genexus_client_id,activo,created_at') \
                .order('nombre') \
                .execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/clientes', methods=['POST'])
@admin_required
def admin_create_cliente():
    data     = request.get_json() or {}
    nombre   = data.get('nombre', '').strip()
    username = data.get('username', '').strip()
    password = data.get('password', '').strip()
    tipo     = data.get('tipo_precio', 'contado')
    gx_id    = data.get('genexus_client_id')

    if not nombre or not username or not password:
        return jsonify({'error': 'Nombre, usuario y contraseña son obligatorios'}), 400
    if tipo not in ('contado', 'cta-cte', 'empleado', 'jefe', 'admin', 'jefe_deposito', 'farmaceutico'):
        return jsonify({'error': 'tipo_precio inválido'}), 400

    try:
        sb  = get_sb()
        res = sb.table('clientes').insert({
            'username':          username,
            'password_hash':     generate_password_hash(password),
            'nombre':            nombre,
            'tipo_precio':       tipo,
            'genexus_client_id': int(gx_id) if gx_id else None,
            'activo':            True,
        }).execute()
        return jsonify({'ok': True, 'cliente': res.data[0]}), 201
    except Exception as e:
        err = str(e)
        if 'unique' in err.lower():
            return jsonify({'error': f'El usuario "{username}" ya existe'}), 409
        return jsonify({'error': err}), 500

@app.route('/api/admin/clientes/<cliente_id>', methods=['PUT'])
@admin_required
def admin_update_cliente(cliente_id):
    data = request.get_json() or {}
    update = {}

    if 'nombre'            in data: update['nombre']            = data['nombre'].strip()
    if 'username'          in data: update['username']          = data['username'].strip()
    if 'tipo_precio'       in data: update['tipo_precio']       = data['tipo_precio']
    if 'genexus_client_id' in data: update['genexus_client_id'] = int(data['genexus_client_id']) if data['genexus_client_id'] else None
    if 'activo'            in data: update['activo']            = bool(data['activo'])
    if data.get('password'):
        update['password_hash'] = generate_password_hash(data['password'])

    if not update:
        return jsonify({'error': 'Sin datos para actualizar'}), 400

    try:
        sb  = get_sb()
        res = sb.table('clientes').update(update).eq('id', cliente_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Stock ──────────────────────────────────────────────────────────────────────

STOCK_JSON_PATH = os.path.join(BASE_DIR, 'stock_data.json')

# En Render (o cualquier host fuera de la LAN) la IP 192.168.0.35 es inalcanzable
# y el intento se come el timeout completo en CADA build del catalogo. Lo salteamos
# si estamos en Render, y si falla una vez no lo reintentamos por un rato.
EN_RENDER = bool(os.getenv('RENDER') or os.getenv('RENDER_SERVICE_ID'))
_lan_caida_hasta = 0.0          # timestamp: no reintentar la LAN antes de este momento
_LAN_BACKOFF     = 600          # 10 minutos

def get_stock_data():
    import time as _t
    global _lan_caida_hasta
    stock_dict = {}

    # 1. Intentar desde la red interna (tiempo real, solo en red local)
    if EN_RENDER or _t.time() < _lan_caida_hasta:
        pass
    else:
      try:
        import requests
        from io import BytesIO
        r = requests.get(STOCK_URL, timeout=(1.5, 4))
        r.raise_for_status()
        df = pd.read_excel(BytesIO(r.content), skiprows=5, header=None,
            names=['Articulo','Descripcion','Tranzable','Existencia','Lote','FechaVenc','Serie','Cantidad'])
        df['Existencia'] = pd.to_numeric(df['Existencia'], errors='coerce').fillna(0)
        grouped = df.groupby('Descripcion')['Existencia'].sum()
        for nombre, stock in grouped.items():
            stock_dict[str(nombre).strip().upper()] = float(stock)
        print(f"Stock cargado: {len(stock_dict)} productos desde red interna.")
        return stock_dict
      except Exception:
        stock_dict = {}
        _lan_caida_hasta = _t.time() + _LAN_BACKOFF

    # 2. stock_data.json del repo (instantaneo, y es EXACTAMENTE el mismo dato
    #    que Supabase: sync_stock.py escribe los dos en la misma corrida, y el
    #    push del json redeploya Render). Antes esto era el ultimo recurso y
    #    primero se consultaba Supabase, una llamada de red SIN timeout que
    #    podia colgar el armado del catalogo indefinidamente.
    try:
        with open(STOCK_JSON_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if data:
            stock_dict = {k: float(v) for k, v in data.items()}
            print(f"Stock cargado: {len(stock_dict)} productos desde stock_data.json.")
            return stock_dict
    except Exception as e:
        print(f"stock_data.json no disponible: {e}")

    # 3. Supabase, solo si no hubo json. Con timeout: si no contesta en 8s se
    #    sigue sin stock antes que dejar la app colgada.
    def _stock_supabase(salida):
        try:
            sb = get_sb()
            res = sb.table('stock_productos').select('nombre,existencia').execute()
            salida['data'] = res.data or []
        except Exception as e:
            salida['error'] = e

    try:
        import threading
        salida = {}
        th = threading.Thread(target=_stock_supabase, args=(salida,), daemon=True)
        th.start()
        th.join(8)
        if th.is_alive():
            print("Stock desde Supabase: sin respuesta en 8s, se continua sin stock.")
        elif salida.get('error'):
            print(f"Stock desde Supabase no disponible: {salida['error']}")
        else:
            for row in salida.get('data', []):
                stock_dict[row['nombre']] = float(row['existencia'])
            print(f"Stock cargado: {len(stock_dict)} productos desde Supabase.")
    except Exception as e:
        print(f"Stock no disponible: {e}")

    return stock_dict

_clean_cache: dict = {}

def clean_name_for_matching(name):
    cached = _clean_cache.get(name)
    if cached is not None:
        return cached
    out = name.upper()
    out = re.sub(r'\s+', ' ', out)
    out = out.replace("COMPR", "COMP")
    out = out.replace(" X ", "X")
    out = out.replace(" MG", "MG")
    out = out.strip()
    if len(_clean_cache) < 20000:
        _clean_cache[name] = out
    return out

def construir_indice_stock(stock_dict):
    """Indexa el stock UNA sola vez por build del catalogo.

    Antes fuzzy_stock_match recorria el dict de stock entero por cada producto
    de la lista de precios y re-normalizaba cada nombre en cada comparacion:
    533 productos x 488 nombres de stock = ~390.000 normalizaciones con regex
    por cada armado del catalogo. Era el 80% del tiempo de parse_price_list.
    Con el indice, el match exacto es O(1) y el por tokens solo recorre los
    nombres que comparten la primera palabra."""
    exacto    = {}
    por_token = {}
    for stock_name, stock_val in stock_dict.items():
        limpio = clean_name_for_matching(stock_name)
        exacto.setdefault(limpio, stock_val)
        tokens = limpio.split()
        # Se indexa por CADA token del nombre de stock, no solo por el primero:
        # el filtro original era "la 1ra palabra del precio aparece en cualquier
        # posicion del nombre de stock". Indexar solo por la 1ra palabra del
        # stock dejaria afuera matches legitimos con las palabras invertidas.
        for t in set(tokens):
            por_token.setdefault(t, []).append((tokens, stock_val))
    return {'exacto': exacto, 'por_token': por_token}

def fuzzy_stock_match(price_name, stock_dict, indice=None):
    if indice is None:
        indice = construir_indice_stock(stock_dict)
    price_name_clean = clean_name_for_matching(price_name)
    # Comparar normalizado contra normalizado: clean_name_for_matching pega el
    # " X " ("RESAQUIT X 4" -> "RESAQUITX4"), asi que comparar contra la clave
    # cruda del stock nunca coincidia y el producto quedaba afuera.
    val = indice['exacto'].get(price_name_clean)
    if val is not None:
        return val
    parts = price_name_clean.split()
    if not parts:
        return None
    for stock_parts, stock_val in indice['por_token'].get(parts[0], ()):
        # TODOS los tokens del nombre deben estar en el del stock. La tolerancia
        # anterior (permitir que difiera 1 token) confundía productos distintos que
        # solo cambian la marca, la dosis o la presentación, y les prestaba stock:
        # CEFTRIAXONA DRAWER tomaba el de MORGAN; ATORVASTAN 10mg el de 20mg;
        # LOSARTAN ...X10 el de ...X1. Se verificó que ningún producto legítimo
        # dependía de esa tolerancia (0 casos), solo generaba falsos positivos.
        if all(part in stock_parts for part in parts) and len(parts) > 1:
            return stock_val
    return None

def _leer_lista_precios(ruta):
    """Lee price_list.xlsx buscando la fila del encabezado, sin contarla a ciegas.

    El `skiprows=2, header=0` anterior quedaba corrido una fila: el encabezado
    real del export de Genexus esta en la fila 4, asi que pandas tomaba una
    fila vacia como encabezado y TODAS las columnas salian 'unnamed:_N'. Por
    eso `tiene_contado` / `tiene_ctacte` no podian dar verdadero nunca y la
    app siempre inventaba el precio multiplicando el costo, aunque el archivo
    trajera los precios reales.

    Busca la fila que contiene 'Precio Costo' y la usa como encabezado, asi
    sirve tanto para el archivo que arma sync_precios.py como para el export
    crudo de Genexus, y no se rompe si Genexus cambia el relleno de arriba.
    """
    crudo = pd.read_excel(ruta, header=None)
    fila_cab = None
    for i in range(min(12, len(crudo))):
        celdas = [str(c).strip().lower() for c in crudo.iloc[i].tolist()]
        if any('precio costo' in c or c == 'precio_costo' for c in celdas):
            fila_cab = i
            break
    if fila_cab is None:
        # Sin encabezado reconocible: ultimo recurso, el layout viejo.
        print("[WARN lista precios] no encontre el encabezado, uso skiprows=3")
        fila_cab = 3
    df = pd.read_excel(ruta, skiprows=fila_cab, header=0)
    df.columns = [str(c).strip().lower().replace(' ', '_') for c in df.columns]
    return df


_price_cache: dict = {}   # { tipo: (timestamp, [products]) }
# 1 hora (antes 15 minutos). Los datos de origen (price_list.xlsx y
# stock_data.json) se actualizan una vez por dia con sync_diario.bat, que
# pushea y redeploya — lo que limpia el cache igual —, asi que una hora no
# muestra nada viejo y evita rearmar el catalogo por gusto.
_CACHE_TTL = 3600

def invalidar_cache_productos():
    _price_cache.clear()

def parse_price_list(tipo='contado', incluir_costo=False):
    import time
    now = time.time()
    ckey = (tipo, incluir_costo)
    if ckey in _price_cache:
        ts, cached = _price_cache[ckey]
        if now - ts < _CACHE_TTL:
            return cached

    products   = []
    stock_dict = get_stock_data()
    indice_stock = construir_indice_stock(stock_dict) if stock_dict else None
    principios = get_principios()
    es_empleado = tipo in ('empleado', 'jefe', 'admin', 'farmaceutico', 'jefe_deposito')

    try:
        df = _leer_lista_precios(PRICE_LIST_PATH)

        # Contado: regla de la casa, costo x 1.195. Genexus factura la mayoria
        # a x1.19, asi que la app muestra ~0.42% de mas. Es intencional
        # (decision de Facundo, dic-2026); la columna 'contado' del Excel se
        # guarda igual, para poder auditar la diferencia cuando haga falta.
        MARKUP_C  = 1.195
        # Cta Cte: solo se usa si el Excel NO trae la columna real. No hay un
        # markup unico (x1.24 en 459 productos, x1.26 en 53, x1.367 en el
        # algodon), asi que calcularlo daba mal en 475 de 529.
        MARKUP_CC = 1.26

        # Columna de costo base (siempre existe)
        col_costo = 'precio_costo' if 'precio_costo' in df.columns else df.columns[3]
        df[col_costo] = pd.to_numeric(df[col_costo], errors='coerce').fillna(0)

        # Columnas explícitas de precio (opcionales en el Excel)
        tiene_contado = 'contado' in df.columns
        tiene_ctacte  = 'cta_cte'  in df.columns
        if tiene_contado:
            df['contado'] = pd.to_numeric(df['contado'], errors='coerce').fillna(0)
        if tiene_ctacte:
            df['cta_cte'] = pd.to_numeric(df['cta_cte'], errors='coerce').fillna(0)

        # Filtrar productos sin costo
        df = df[df[col_costo] > 0].reset_index(drop=True)

    except Exception as e:
        print(f"Error leyendo lista de precios: {e}")
        return []

    for id_counter, (_, row) in enumerate(df.iterrows(), start=1):
        costo = float(row[col_costo])

        # Contado se calcula siempre con la regla de la casa (ver MARKUP_C).
        price_contado = round(costo * MARKUP_C, 2)
        # Cta Cte sale del precio REAL de Genexus cuando el Excel lo trae.
        price_ctacte  = round(float(row['cta_cte']), 2) if tiene_ctacte and row['cta_cte'] > 0 \
                        else round(costo * MARKUP_CC, 2)

        # price_val = precio principal de referencia (para IVA y clientes normales)
        price_val = price_ctacte if tipo == 'cta-cte' else price_contado

        # Quitar el código al final del nombre: "NOMBRE - 000000001" → "NOMBRE"
        col_art = 'artículo' if 'artículo' in df.columns else 'articulo'
        col_lab = 'laboratorio'
        articulo = str(row.get(col_art, row.iloc[1])).strip()
        # Quitar el codigo del final del nombre. Ojo: hay codigos con letras
        # (DGE00515, DAG00520...), no solo numericos; si no se sacan, el nombre
        # no matchea con el del reporte de stock y el producto no aparece.
        name     = re.sub(r'\s*-\s*\d+\s*$', '', articulo).strip()
        if name == articulo.strip():
            cod_art = str(row.iloc[0]).strip()   # 1ra columna = codigo del articulo
            if cod_art and cod_art.lower() != 'nan':
                name = re.sub(r'\s*-\s*' + re.escape(cod_art) + r'\s*$', '',
                              articulo, flags=re.I).strip()
        lab      = str(row.get(col_lab, 'GENERICO')).strip() if pd.notna(row.get(col_lab, None)) else 'GENERICO'

        # Categoría
        category = "Otros"
        n = name.upper()
        if any(x in n for x in ["AMOX", "CEFA", "CLARITRO", "AZITRO"]):
            category = "Antibióticos"
        elif any(x in n for x in ["PARACETAMOL", "IBU", "DICLO", "NAPRO"]):
            category = "Analgésicos"
        elif any(x in n for x in ["DEXA", "MEPRED", "BETAME"]):
            category = "Corticoides"
        elif any(x in n for x in ["VALSAR", "ENALAPRIL", "ATORVA"]):
            category = "Cardiovascular"
        elif any(x in n for x in [
            "JERINGA", "AGUJA", "APOSI", "BAJALENGUA", "BARBIJO",
            "CATETER", "GASA", "GUANTE", "CUBRECAMILLA", "RECOLECT",
            "SONDA", "MICROPORE", "TELA ADHESIVA", "TERMOMETRO",
            "TUBO ENDOT", "TIRAS REAC", "ALCOHOL AL 70",
            "ALGODON", "VENDA", "HISOPO", "GUATA", "LANCETA"
        ]):
            category = "Descartables"

        # IVA 21% para descartables
        if category == "Descartables":
            price_val     = round(price_val     * 1.21, 2)
            price_contado = round(price_contado * 1.21, 2)
            price_ctacte  = round(price_ctacte  * 1.21, 2)

        # Filtrar por stock (solo si hay datos disponibles)
        stock_val = None
        if len(stock_dict) > 0:
            stock_val = fuzzy_stock_match(name, stock_dict, indice_stock)
            if stock_val is None or stock_val <= 0:
                continue

        # Promos ACCU-CHEK
        promo   = None
        n_upper = name.upper()
        if "ACCU-CHEK GUIDE KIT" in n_upper:
            promo     = "🎁 Gratis con la compra de 4 cajas de Tiras Reactivas x50"
            price_val = 0
        elif "ACCU-CHEK GUIDE TIRAS" in n_upper and "50" in n_upper:
            promo = "🎁 Comprando 4 cajas, el equipo medidor va de regalo"

        principio = principios.get(name, '')
        if principio in ('insumo', 'desconocido'):
            principio = ''

        producto = {
            "id": id_counter, "name": name, "lab": lab,
            "price": price_val, "category": category, "promo": promo,
            "principio": principio
        }
        if es_empleado:
            producto["price_contado"] = price_contado
            producto["price_ctacte"]  = price_ctacte
        if incluir_costo:
            producto["costo"] = round(costo, 2)
        if tipo in ('jefe', 'admin') and stock_val is not None:
            producto["stock"] = int(stock_val)

        products.append(producto)

    _price_cache[ckey] = (now, products)
    return products

# ── Préstamos internos ────────────────────────────────────────────────────────

@app.route('/api/prestamos', methods=['GET'])
@login_required
def api_prestamos_list():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        rol = current_user.tipo_precio
        if rol in ('jefe', 'admin'):
            # Traer préstamos y enriquecer con nombre del empleado manualmente
            res = sb.table('prestamos') \
                    .select('*') \
                    .order('created_at', desc=True) \
                    .execute()
            prestamos = res.data or []

            # Obtener nombres de empleados en una sola consulta
            if prestamos:
                emp_ids = list({p['empleado_id'] for p in prestamos})
                emp_res = sb.table('clientes') \
                             .select('id,nombre') \
                             .in_('id', emp_ids) \
                             .execute()
                nombres = {str(e['id']): e['nombre'] for e in (emp_res.data or [])}
                for p in prestamos:
                    p['clientes'] = {'nombre': nombres.get(str(p['empleado_id']), '?')}
        else:
            res = sb.table('prestamos') \
                    .select('*') \
                    .eq('empleado_id', current_user.id) \
                    .order('created_at', desc=True) \
                    .execute()
            prestamos = res.data or []
        return jsonify(prestamos)
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/pendientes-count', methods=['GET'])
@login_required
def api_prestamos_pendientes_count():
    """Cantidad de items que requieren acción del jefe/admin."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'count': 0})
    try:
        sb = get_sb()
        solicitudes = sb.table('prestamos') \
                        .select('id', count='exact') \
                        .eq('estado', 'pendiente') \
                        .execute()
        pagos_pend  = sb.table('prestamo_pagos') \
                        .select('id', count='exact') \
                        .eq('estado', 'informado') \
                        .execute()
        total = (solicitudes.count or 0) + (pagos_pend.count or 0)
        return jsonify({'count': total})
    except Exception as e:
        return jsonify({'count': 0})

@app.route('/api/prestamos', methods=['POST'])
@login_required
def api_prestamos_solicitar():
    """Solo jefe/admin pueden crear préstamos directamente (aprobados)."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'La creación de préstamos está deshabilitada para empleados. Consultá con tu jefe.'}), 403
    try:
        from datetime import datetime, timezone
        data           = request.get_json() or {}
        empleado_id    = data.get('empleado_id')
        monto          = float(data.get('monto', 0))
        cuotas         = int(data.get('cuotas', 1))
        monto_cuota    = float(data.get('monto_cuota') or 0)
        condiciones    = (data.get('condiciones_nota') or '').strip()

        if not empleado_id:
            return jsonify({'error': 'Seleccioná un empleado'}), 400
        if monto <= 0:
            return jsonify({'error': 'El monto debe ser mayor a 0'}), 400
        if cuotas < 1:
            return jsonify({'error': 'Las cuotas deben ser al menos 1'}), 400

        sb       = get_sb()
        existing = sb.table('prestamos') \
                     .select('id') \
                     .eq('empleado_id', empleado_id) \
                     .in_('estado', ['pendiente', 'aprobado']) \
                     .execute()
        if existing.data:
            return jsonify({'error': 'Este empleado ya tiene un préstamo activo'}), 400

        now = datetime.now(timezone.utc).isoformat()
        res = sb.table('prestamos').insert({
            'empleado_id':      empleado_id,
            'monto_solicitado': monto,
            'monto_aprobado':   monto,
            'cuotas_total':     cuotas,
            'monto_cuota':      monto_cuota if monto_cuota > 0 else None,
            'condiciones_nota': condiciones or None,
            'saldo_pendiente':  monto,
            'estado':           'aprobado',
            'aprobado_por':     current_user.id,
            'fecha_aprobacion': now,
        }).execute()
        return jsonify({'ok': True, 'prestamo': res.data[0]}), 201
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/<prestamo_id>/aprobar', methods=['POST'])
@login_required
def api_prestamos_aprobar(prestamo_id):
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data           = request.get_json() or {}
        monto_aprobado = float(data.get('monto_aprobado', 0))
        cuotas         = int(data.get('cuotas', 1))
        monto_cuota    = float(data.get('monto_cuota', 0))
        condiciones    = data.get('condiciones_nota', '').strip()
        if monto_aprobado <= 0:
            return jsonify({'error': 'Monto aprobado inválido'}), 400

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        sb  = get_sb()
        sb.table('prestamos').update({
            'estado':           'aprobado',
            'monto_aprobado':   monto_aprobado,
            'cuotas_total':     cuotas,
            'monto_cuota':      monto_cuota if monto_cuota > 0 else round(monto_aprobado / cuotas, 2),
            'condiciones_nota': condiciones or None,
            'saldo_pendiente':  monto_aprobado,
            'aprobado_por':     current_user.id,
            'fecha_aprobacion': now,
        }).eq('id', prestamo_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/<prestamo_id>/rechazar', methods=['POST'])
@login_required
def api_prestamos_rechazar(prestamo_id):
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data = request.get_json() or {}
        nota = data.get('nota', '').strip()
        sb   = get_sb()
        sb.table('prestamos').update({
            'estado':       'rechazado',
            'nota_rechazo': nota or None,
        }).eq('id', prestamo_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/<prestamo_id>/pago-directo', methods=['POST'])
@login_required
def api_prestamos_pago_directo(prestamo_id):
    """Jefe/admin registra un pago confirmado directamente (sin paso de informar)."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        from datetime import datetime, timezone
        data  = request.get_json() or {}
        monto = float(data.get('monto', 0))
        nota  = (data.get('nota') or '').strip()

        if monto <= 0:
            return jsonify({'error': 'El monto debe ser mayor a 0'}), 400

        sb = get_sb()
        pr = sb.table('prestamos').select('*').eq('id', prestamo_id).single().execute()
        if not pr.data or pr.data['estado'] != 'aprobado':
            return jsonify({'error': 'Préstamo no válido o no activo'}), 400

        now = datetime.now(timezone.utc).isoformat()

        # Insertar pago ya confirmado
        sb.table('prestamo_pagos').insert({
            'prestamo_id':     prestamo_id,
            'monto':           monto,
            'estado':          'confirmado',
            'nota_jefe':       nota or None,
            'informado_por':   current_user.id,
            'confirmado_por':  current_user.id,
            'fecha_informado': now,
            'fecha_confirmado': now,
        }).execute()

        # Actualizar saldo y estado del préstamo
        nuevo_saldo  = max(0, float(pr.data.get('saldo_pendiente') or 0) - monto)
        nuevo_estado = 'saldado' if nuevo_saldo == 0 else 'aprobado'
        sb.table('prestamos').update({
            'saldo_pendiente': nuevo_saldo,
            'estado':          nuevo_estado,
        }).eq('id', prestamo_id).execute()

        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/<prestamo_id>/pagos', methods=['GET'])
@login_required
def api_prestamos_get_pagos(prestamo_id):
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        pr  = sb.table('prestamos').select('empleado_id').eq('id', prestamo_id).single().execute()
        if not pr.data:
            return jsonify({'error': 'Préstamo no encontrado'}), 404
        if current_user.tipo_precio == 'empleado' and str(pr.data['empleado_id']) != str(current_user.id):
            return jsonify({'error': 'No autorizado'}), 403
        res = sb.table('prestamo_pagos') \
                .select('*') \
                .eq('prestamo_id', prestamo_id) \
                .order('created_at', desc=False) \
                .execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/<prestamo_id>/pagos', methods=['POST'])
@login_required
def api_prestamos_informar_pago(prestamo_id):
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data  = request.get_json() or {}
        monto = float(data.get('monto', 0))
        nota  = data.get('nota', '').strip()
        if monto <= 0:
            return jsonify({'error': 'El monto debe ser mayor a 0'}), 400

        sb   = get_sb()
        pr   = sb.table('prestamos').select('empleado_id,estado,saldo_pendiente').eq('id', prestamo_id).single().execute()
        if not pr.data:
            return jsonify({'error': 'Préstamo no encontrado'}), 404
        if current_user.tipo_precio == 'empleado' and str(pr.data['empleado_id']) != str(current_user.id):
            return jsonify({'error': 'No autorizado'}), 403
        if pr.data['estado'] != 'aprobado':
            return jsonify({'error': 'El préstamo no está activo'}), 400

        # Verificar que no haya ya un pago informado sin confirmar
        pend = sb.table('prestamo_pagos') \
                 .select('id') \
                 .eq('prestamo_id', prestamo_id) \
                 .eq('estado', 'informado') \
                 .execute()
        if pend.data:
            return jsonify({'error': 'Ya hay un pago pendiente de confirmación'}), 400

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        res = sb.table('prestamo_pagos').insert({
            'prestamo_id':    prestamo_id,
            'monto':          monto,
            'estado':         'informado',
            'nota_empleado':  nota or None,
            'informado_por':  current_user.id,
            'fecha_informado': now,
        }).execute()
        return jsonify({'ok': True, 'pago': res.data[0]}), 201
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/pagos/<pago_id>/confirmar', methods=['POST'])
@login_required
def api_prestamos_confirmar_pago(pago_id):
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data   = request.get_json() or {}
        nota   = data.get('nota', '').strip()
        sb     = get_sb()
        pago_r = sb.table('prestamo_pagos').select('*').eq('id', pago_id).single().execute()
        pago   = pago_r.data
        if not pago:
            return jsonify({'error': 'Pago no encontrado'}), 404
        if pago['estado'] != 'informado':
            return jsonify({'error': 'El pago ya fue procesado'}), 400

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        sb.table('prestamo_pagos').update({
            'estado':           'confirmado',
            'nota_jefe':        nota or None,
            'confirmado_por':   current_user.id,
            'fecha_confirmado': now,
        }).eq('id', pago_id).execute()

        # Descontar del saldo
        pr_r         = sb.table('prestamos').select('saldo_pendiente').eq('id', pago['prestamo_id']).single().execute()
        saldo_actual = float(pr_r.data['saldo_pendiente'] or 0)
        nuevo_saldo  = round(max(0, saldo_actual - float(pago['monto'])), 2)
        nuevo_estado = 'saldado' if nuevo_saldo == 0 else 'aprobado'
        sb.table('prestamos').update({
            'saldo_pendiente': nuevo_saldo,
            'estado':          nuevo_estado,
        }).eq('id', pago['prestamo_id']).execute()

        return jsonify({'ok': True, 'nuevo_saldo': nuevo_saldo, 'estado_prestamo': nuevo_estado})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/prestamos/pagos/<pago_id>/rechazar', methods=['POST'])
@login_required
def api_prestamos_rechazar_pago(pago_id):
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data   = request.get_json() or {}
        nota   = data.get('nota', '').strip()
        sb     = get_sb()
        pago_r = sb.table('prestamo_pagos').select('estado').eq('id', pago_id).single().execute()
        if not pago_r.data or pago_r.data['estado'] != 'informado':
            return jsonify({'error': 'Pago no encontrado o ya procesado'}), 400
        sb.table('prestamo_pagos').update({
            'estado':    'rechazado',
            'nota_jefe': nota or None,
        }).eq('id', pago_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Documentos de empleados ────────────────────────────────────────────────────

DOCS_TIPOS = {
    'recibo_sueldo':   'Recibo de Sueldo',
    'credencial_art':  'Credencial ART',
    'seguro_vehiculo': 'Seguro Vehículo',
    'carnet_conducir': 'Carnet de Conducir',
}
DOCS_RECIBOS        = {'recibo_sueldo'}
DOCS_DOCUMENTACION  = {'credencial_art', 'seguro_vehiculo', 'carnet_conducir'}

def _es_empleado_interno():
    """True si el usuario logueado tiene rol interno (empleado/jefe/admin/farmaceutico/jefe_deposito)."""
    return current_user.is_authenticated and \
           current_user.tipo_precio in ('empleado', 'jefe', 'admin', 'farmaceutico', 'jefe_deposito')

@app.route('/api/docs', methods=['GET'])
@login_required
def api_get_docs():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb        = get_sb()
        rol       = current_user.tipo_precio
        categoria = request.args.get('categoria')  # 'recibos' | 'documentacion'

        # Determinar qué tipos mostrar según categoría solicitada
        if categoria == 'recibos':
            tipos_filtro = list(DOCS_RECIBOS)
        elif categoria == 'documentacion':
            tipos_filtro = list(DOCS_DOCUMENTACION)
        else:
            tipos_filtro = list(DOCS_TIPOS.keys())

        if rol in ('jefe', 'admin'):
            emp_id = request.args.get('empleado_id')
            q = sb.table('documentos_empleados') \
                  .select('id,tipo,nombre_archivo,periodo,estado,firma_timestamp,firma_nombre,created_at,empleado_id') \
                  .in_('tipo', tipos_filtro) \
                  .order('created_at', desc=True)
            if emp_id:
                q = q.eq('empleado_id', emp_id)
            docs = q.execute().data or []
            # Adjuntar el nombre del empleado (para el panel de control del jefe)
            nombres = {c['id']: c['nombre'] for c in
                       (sb.table('clientes').select('id,nombre').execute().data or [])}
            for d in docs:
                d['empleado_nombre'] = nombres.get(d['empleado_id'], '(sin nombre)')
            return jsonify(docs)
        else:
            q = sb.table('documentos_empleados') \
                  .select('id,tipo,nombre_archivo,periodo,estado,firma_timestamp,firma_nombre,created_at,empleado_id') \
                  .eq('empleado_id', current_user.id) \
                  .in_('tipo', tipos_filtro) \
                  .order('created_at', desc=True)
            return jsonify(q.execute().data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/docs/empleados-lista', methods=['GET'])
@login_required
def api_docs_empleados_lista():
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        res = sb.table('clientes') \
                .select('id,nombre,tipo_precio') \
                .in_('tipo_precio', ['empleado', 'jefe', 'admin', 'farmaceutico', 'jefe_deposito']) \
                .eq('activo', True) \
                .order('nombre') \
                .execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/docs/subir', methods=['POST'])
@login_required
def api_docs_subir():
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        empleado_id = request.form.get('empleado_id', '').strip()
        tipo        = request.form.get('tipo', 'recibo_sueldo')
        periodo     = request.form.get('periodo', '').strip()
        archivo     = request.files.get('archivo')

        if not empleado_id or not archivo:
            return jsonify({'error': 'empleado_id y archivo son requeridos'}), 400
        if tipo not in DOCS_TIPOS:
            return jsonify({'error': 'Tipo de documento inválido'}), 400

        nombre = secure_filename(archivo.filename)
        if not nombre.lower().endswith('.pdf'):
            return jsonify({'error': 'Solo se permiten archivos PDF'}), 400

        file_bytes   = archivo.read()
        safe_periodo = periodo.replace(' ', '_') if periodo else ''
        storage_path = f"{empleado_id}/{tipo}/{safe_periodo}_{nombre}" if safe_periodo \
                       else f"{empleado_id}/{tipo}/{nombre}"

        sb = get_sb()
        # Subir a Supabase Storage
        try:
            sb.storage.from_('documentos').upload(
                path=storage_path,
                file=file_bytes,
                file_options={'content-type': 'application/pdf', 'upsert': 'true'}
            )
        except Exception as se:
            err = str(se)
            if 'already exists' in err.lower() or '409' in err:
                sb.storage.from_('documentos').update(
                    path=storage_path,
                    file=file_bytes,
                    file_options={'content-type': 'application/pdf'}
                )
            else:
                raise

        # Guardar metadatos en DB
        res = sb.table('documentos_empleados').insert({
            'empleado_id':    empleado_id,
            'tipo':           tipo,
            'nombre_archivo': nombre,
            'periodo':        periodo or None,
            'storage_path':   storage_path,
            'estado':         'pendiente',
            'subido_por':     current_user.id,
        }).execute()
        return jsonify({'ok': True, 'doc': res.data[0]}), 201
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

def _cuentas_internas_por_username(sb):
    """{username: cuenta} de los empleados internos activos."""
    emp = sb.table('clientes').select('id,nombre,username,tipo_precio') \
            .in_('tipo_precio', ['empleado', 'jefe', 'admin', 'farmaceutico', 'jefe_deposito']) \
            .eq('activo', True).execute().data or []
    return {e['username']: e for e in emp}

def _plan_reparto_recibos(sb, pdf_bytes):
    """Analiza el PDF y resuelve cada hoja a su cuenta (por CUIL). Devuelve la
    lista enriquecida con empleado_id/empleado_nombre y si ya existe ese período."""
    from recibos_split import analizar
    plan = analizar(pdf_bytes)
    cuentas = _cuentas_internas_por_username(sb)
    for r in plan:
        acc = cuentas.get(r.get('username')) if r.get('username') else None
        r['empleado_id']     = acc['id'] if acc else None
        r['empleado_nombre'] = acc['nombre'] if acc else None
        r['ya_existe']       = False
        if acc and r.get('periodo'):
            ex = sb.table('documentos_empleados').select('id') \
                   .eq('empleado_id', acc['id']).eq('tipo', 'recibo_sueldo') \
                   .eq('periodo', r['periodo']).execute().data or []
            r['ya_existe'] = bool(ex)
    return plan

@app.route('/api/docs/recibos/preview', methods=['POST'])
@login_required
def api_docs_recibos_preview():
    """Jefe sube el PDF con todos los recibos. Devuelve el PLAN de reparto para
    revisar. NO publica nada: solo muestra a quién iría cada recibo."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    archivo = request.files.get('archivo')
    if not archivo:
        return jsonify({'error': 'Falta el archivo'}), 400
    nombre = secure_filename(archivo.filename or '')
    if not nombre.lower().endswith('.pdf'):
        return jsonify({'error': 'Solo se permiten archivos PDF'}), 400
    try:
        sb   = get_sb()
        plan = _plan_reparto_recibos(sb, archivo.read())
        asignados = [r for r in plan if r.get('empleado_id') and not r.get('ya_existe')]
        return jsonify({
            'ok': True,
            'plan': plan,
            'resumen': {
                'total':        len(plan),
                'asignados':    len(asignados),
                'sin_cuenta':   len([r for r in plan if not r.get('username')]),
                'ya_existian':  len([r for r in plan if r.get('ya_existe')]),
            },
        })
    except Exception as e:
        print(f"[ERROR recibos preview] {e}")
        return jsonify({'error': 'No se pudo analizar el PDF'}), 500

@app.route('/api/docs/recibos/confirmar', methods=['POST'])
@login_required
def api_docs_recibos_confirmar():
    """Publica el reparto: parte el PDF y sube el recibo de cada empleado con
    cuenta a su cuenta (estado 'pendiente', listo para firmar). Omite los que no
    tienen cuenta y los que ya tenían ese período cargado."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    archivo = request.files.get('archivo')
    if not archivo:
        return jsonify({'error': 'Falta el archivo'}), 400
    nombre = secure_filename(archivo.filename or '')
    if not nombre.lower().endswith('.pdf'):
        return jsonify({'error': 'Solo se permiten archivos PDF'}), 400
    try:
        from recibos_split import partir_pagina
        pdf_bytes = archivo.read()
        sb   = get_sb()
        plan = _plan_reparto_recibos(sb, pdf_bytes)
        publicados, omitidos, ya_existian = 0, 0, 0
        for r in plan:
            if not r.get('empleado_id'):
                omitidos += 1
                continue
            if r.get('ya_existe'):
                ya_existian += 1
                continue
            emp_id  = r['empleado_id']
            periodo = r.get('periodo') or ''
            safe_p  = periodo.replace('/', '-')
            hoja    = partir_pagina(pdf_bytes, r['page_index'])
            fname   = f'recibo_{safe_p}.pdf'
            spath   = f'{emp_id}/recibo_sueldo/{fname}'
            try:
                sb.storage.from_('documentos').upload(
                    path=spath, file=hoja,
                    file_options={'content-type': 'application/pdf', 'upsert': 'true'})
            except Exception as se:
                if 'already exists' in str(se).lower() or '409' in str(se):
                    sb.storage.from_('documentos').update(
                        path=spath, file=hoja,
                        file_options={'content-type': 'application/pdf'})
                else:
                    raise
            sb.table('documentos_empleados').insert({
                'empleado_id':    emp_id,
                'tipo':           'recibo_sueldo',
                'nombre_archivo': fname,
                'periodo':        periodo or None,
                'storage_path':   spath,
                'estado':         'pendiente',
                'subido_por':     current_user.id,
            }).execute()
            publicados += 1
        return jsonify({'ok': True, 'publicados': publicados,
                        'sin_cuenta': omitidos, 'ya_existian': ya_existian})
    except Exception as e:
        print(f"[ERROR recibos confirmar] {e}")
        return jsonify({'error': 'No se pudo publicar el reparto'}), 500

@app.route('/api/docs/recibos/export', methods=['GET'])
@login_required
def api_docs_recibos_export():
    """Genera un PDF consolidado con todos los recibos de un período y la firma
    de cada empleado estampada. Solo jefe/admin, y solo si TODOS firmaron."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    periodo = (request.args.get('periodo') or '').strip()
    if not periodo:
        return jsonify({'error': 'Falta el período'}), 400
    try:
        sb   = get_sb()
        docs = sb.table('documentos_empleados').select('*') \
                 .eq('tipo', 'recibo_sueldo').eq('periodo', periodo).execute().data or []
        if not docs:
            return jsonify({'error': 'No hay recibos de ese período'}), 404
        pendientes = [d for d in docs if d.get('estado') != 'firmado']
        if pendientes:
            return jsonify({'error': f'Faltan {len(pendientes)} firmas. El export se habilita cuando firmaron todos.'}), 409

        # Nombre por empleado para ordenar y rotular
        nombres = {c['id']: c['nombre'] for c in
                   (sb.table('clientes').select('id,nombre').execute().data or [])}
        docs.sort(key=lambda d: nombres.get(d['empleado_id'], ''))

        from recibos_export import estampar, combinar
        hojas = []
        for d in docs:
            recibo = sb.storage.from_('documentos').download(d['storage_path'])
            fecha  = (d.get('firma_timestamp') or '')[:16].replace('T', ' ')
            nombre = d.get('firma_nombre') or nombres.get(d['empleado_id'], '')
            hojas.append(estampar(recibo, d.get('firma_data', ''), nombre, fecha, d.get('firma_ip', '')))

        pdf_bytes = combinar(hojas)
        from flask import Response
        fname = f"recibos_firmados_{periodo.replace('/', '-')}.pdf"
        return Response(pdf_bytes, mimetype='application/pdf',
                        headers={'Content-Disposition': f'attachment; filename="{fname}"'})
    except Exception as e:
        print(f"[ERROR recibos export] {e}")
        return jsonify({'error': 'No se pudo generar el PDF'}), 500

@app.route('/api/docs/firmar/<doc_id>', methods=['POST'])
@login_required
def api_docs_firmar(doc_id):
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        data       = request.get_json() or {}
        firma_data = data.get('firma_data', '')
        if not firma_data:
            return jsonify({'error': 'firma_data requerido'}), 400

        sb      = get_sb()
        doc_res = sb.table('documentos_empleados').select('*').eq('id', doc_id).single().execute()
        doc     = doc_res.data
        if not doc:
            return jsonify({'error': 'Documento no encontrado'}), 404
        if str(doc['empleado_id']) != str(current_user.id):
            return jsonify({'error': 'No autorizado para firmar este documento'}), 403
        if doc['estado'] == 'firmado':
            return jsonify({'error': 'El documento ya fue firmado anteriormente'}), 400

        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '')
        if ',' in ip:
            ip = ip.split(',')[0].strip()

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()

        sb.table('documentos_empleados').update({
            'estado':          'firmado',
            'firma_data':      firma_data,
            'firma_timestamp': now,
            'firma_ip':        ip,
            'firma_nombre':    current_user.nombre,
        }).eq('id', doc_id).execute()

        return jsonify({'ok': True, 'timestamp': now})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/docs/descargar/<doc_id>', methods=['GET'])
@login_required
def api_docs_descargar(doc_id):
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb      = get_sb()
        doc_res = sb.table('documentos_empleados').select('*').eq('id', doc_id).single().execute()
        doc     = doc_res.data
        if not doc:
            return jsonify({'error': 'Documento no encontrado'}), 404
        if current_user.tipo_precio == 'empleado' and str(doc['empleado_id']) != str(current_user.id):
            return jsonify({'error': 'No autorizado'}), 403

        signed = sb.storage.from_('documentos').create_signed_url(doc['storage_path'], 3600)
        # supabase-py v2 devuelve objeto con .signed_url
        if hasattr(signed, 'signed_url'):
            url = signed.signed_url
        elif isinstance(signed, dict):
            url = signed.get('signedURL') or signed.get('signed_url') or signed.get('signedUrl')
        else:
            url = None

        if not url:
            return jsonify({'error': 'No se pudo generar URL de descarga'}), 500
        return jsonify({'url': url})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Faltantes ─────────────────────────────────────────────────────────────────

ROLES_VER_FALTANTES       = ('jefe_deposito', 'farmaceutico', 'jefe', 'admin')
ROLES_GESTIONAR_FALTANTES = ('farmaceutico', 'jefe', 'admin')

@app.route('/api/faltantes', methods=['GET'])
@login_required
def api_faltantes_list():
    if current_user.tipo_precio not in ROLES_VER_FALTANTES:
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        # Solo tickets activos (no confirmados por jefe_deposito)
        res = sb.table('faltantes').select('*').is_('confirmado_en', 'null').order('creado_en', desc=True).execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/faltantes', methods=['POST'])
@login_required
def api_faltantes_create():
    if current_user.tipo_precio != 'jefe_deposito':
        return jsonify({'error': 'Solo el Jefe de Depósito puede cargar faltantes'}), 403
    data     = request.get_json() or {}
    producto = data.get('producto', '').strip()
    nota     = data.get('nota', '').strip()
    if not producto:
        return jsonify({'error': 'El producto es obligatorio'}), 400
    try:
        sb  = get_sb()
        res = sb.table('faltantes').insert({
            'producto':          producto,
            'nota':              nota or None,
            'estado':            'faltante',
            'creado_por_nombre': current_user.nombre,
        }).execute()
        return jsonify(res.data[0] if res.data else {}), 201
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/faltantes/<int:faltante_id>', methods=['PATCH'])
@login_required
def api_faltantes_update(faltante_id):
    if current_user.tipo_precio not in ROLES_GESTIONAR_FALTANTES:
        return jsonify({'error': 'No autorizado para gestionar faltantes'}), 403
    data   = request.get_json() or {}
    estado = data.get('estado', '').strip()
    if estado not in ('faltante', 'en_gestion', 'resuelto'):
        return jsonify({'error': 'Estado inválido'}), 400
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    update = {
        'estado':                 estado,
        'actualizado_por_nombre': current_user.nombre,
        'actualizado_en':         now,
    }
    if estado == 'en_gestion':
        update['gestion_por_nombre'] = current_user.nombre
        update['gestion_en']         = now
        nota_g = (data.get('nota_gestion') or '').strip()
        if nota_g:
            update['nota_gestion'] = nota_g
    if estado == 'resuelto':
        dias = data.get('dias_entrega')
        if dias is not None:
            try:
                update['dias_entrega'] = int(dias)
            except (ValueError, TypeError):
                pass
    try:
        sb  = get_sb()
        res = sb.table('faltantes').update(update).eq('id', faltante_id).execute()
        return jsonify(res.data[0] if res.data else {})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/faltantes/<int:faltante_id>/confirmar', methods=['PATCH'])
@login_required
def api_faltantes_confirmar(faltante_id):
    if current_user.tipo_precio != 'jefe_deposito':
        return jsonify({'error': 'Solo el Jefe de Depósito puede confirmar la recepción'}), 403
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    try:
        sb  = get_sb()
        res = sb.table('faltantes').update({'confirmado_en': now}).eq('id', faltante_id).execute()
        return jsonify(res.data[0] if res.data else {})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/faltantes', methods=['GET'])
@admin_required
def api_admin_faltantes_list():
    try:
        sb  = get_sb()
        res = sb.table('faltantes').select('*').order('creado_en', desc=True).execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/faltantes/<int:faltante_id>', methods=['DELETE'])
@login_required
def api_faltantes_delete(faltante_id):
    if current_user.tipo_precio not in ('jefe_deposito', 'admin'):
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb = get_sb()
        sb.table('faltantes').delete().eq('id', faltante_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Cámara de frío (ESPDesign) ─────────────────────────────────────────────────

@app.route('/api/camara-frio', methods=['GET'])
@login_required
def api_camara_frio():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        from espdesign import estado_actual
        return jsonify(estado_actual())
    except Exception as e:
        import traceback; traceback.print_exc()
        # Detalle visible para diagnosticar (endpoint solo interno)
        return jsonify({'error': 'No se pudo consultar la cámara de frío',
                        'detalle': f'{type(e).__name__}: {str(e)[:180]}'}), 502

def _reporte_camara_filas(desde, hasta):
    """Llama a la función SQL reporte_camara y devuelve las filas del resumen."""
    sb = get_sb()
    res = sb.rpc('reporte_camara', {
        'p_desde': f'{desde} 00:00:00',
        'p_hasta': f'{hasta} 23:59:59',
    }).execute()
    # Ocultar sensores sin uso (ej: "temp3 SIN USO")
    return [f for f in (res.data or []) if 'SIN USO' not in (f.get('sensor_nombre') or '').upper()]

@app.route('/api/camara-frio/reporte', methods=['GET'])
@login_required
def api_camara_reporte():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    desde = (request.args.get('desde') or '').strip()
    hasta = (request.args.get('hasta') or '').strip()
    if not desde or not hasta:
        return jsonify({'error': 'Faltan las fechas desde/hasta'}), 400
    try:
        return jsonify({'desde': desde, 'hasta': hasta,
                        'filas': _reporte_camara_filas(desde, hasta)})
    except Exception as e:
        print(f"[ERROR camara reporte] {e}")
        return jsonify({'error': 'No se pudo generar el resumen',
                        'detalle': str(e)[:180]}), 500

@app.route('/api/camara-frio/reporte/pdf', methods=['GET'])
@login_required
def api_camara_reporte_pdf():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    desde = (request.args.get('desde') or '').strip()
    hasta = (request.args.get('hasta') or '').strip()
    if not desde or not hasta:
        return jsonify({'error': 'Faltan las fechas desde/hasta'}), 400
    try:
        from camara_reporte import generar_pdf
        from flask import Response
        pdf = generar_pdf(desde, hasta, _reporte_camara_filas(desde, hasta))
        fname = f'reporte_cadena_frio_{desde}_a_{hasta}.pdf'
        return Response(pdf, mimetype='application/pdf',
                        headers={'Content-Disposition': f'attachment; filename="{fname}"'})
    except Exception as e:
        print(f"[ERROR camara reporte pdf] {e}")
        return jsonify({'error': 'No se pudo generar el PDF'}), 500

def _camara_rows_rango(desde, hasta):
    """Trae TODAS las lecturas crudas del rango (paginado), más nuevas primero."""
    sb = get_sb()
    rows, page, PAGE = [], 0, 5000
    while True:
        res = sb.table('camara_lecturas').select('fecha,dispositivo,sensor_nombre,valor') \
                .gte('fecha', f'{desde} 00:00:00').lte('fecha', f'{hasta} 23:59:59') \
                .order('fecha', desc=True).range(page * PAGE, page * PAGE + PAGE - 1).execute()
        data = res.data or []
        rows.extend(data)
        if len(data) < PAGE or page >= 400:
            break
        page += 1
    return rows

@app.route('/api/camara-frio/grafico', methods=['GET'])
@login_required
def api_camara_grafico():
    """Serie de temperaturas de un día, por sensor (misma info que el gráfico de
    ESP): {series: {'Equipo / Sensor': [{x:'HH:MM', y:temp}, ...]}}."""
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    fecha = (request.args.get('fecha') or '').strip()
    if not fecha:
        return jsonify({'error': 'Falta la fecha'}), 400
    try:
        sb = get_sb()
        filas, page, PAGE = [], 0, 5000
        while True:
            res = sb.table('camara_lecturas').select('fecha,dispositivo,sensor_nombre,valor') \
                    .gte('fecha', f'{fecha} 00:00:00').lte('fecha', f'{fecha} 23:59:59') \
                    .order('fecha', desc=False).range(page * PAGE, page * PAGE + PAGE - 1).execute()
            data = res.data or []
            filas.extend(data)
            if len(data) < PAGE or page >= 50:
                break
            page += 1
        series = {}
        for r in filas:
            if r.get('valor') is None:
                continue
            label = f"{r.get('dispositivo','')} / {r.get('sensor_nombre','')}"
            hora = str(r.get('fecha') or '')[11:16]  # HH:MM
            series.setdefault(label, []).append({'x': hora, 'y': r['valor']})
        return jsonify({'fecha': fecha, 'series': series})
    except Exception as e:
        print(f"[ERROR camara grafico] {e}")
        return jsonify({'error': 'No se pudo generar el gráfico'}), 500

@app.route('/api/camara-frio/export-excel', methods=['GET'])
@login_required
def api_camara_export_excel():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    desde = (request.args.get('desde') or '').strip()
    hasta = (request.args.get('hasta') or '').strip()
    if not desde or not hasta:
        return jsonify({'error': 'Faltan las fechas desde/hasta'}), 400
    try:
        from camara_reporte import generar_excel
        from flask import Response
        xlsx = generar_excel(_camara_rows_rango(desde, hasta))
        fname = f'cadena_frio_{desde}_a_{hasta}.xlsx'
        return Response(xlsx,
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="{fname}"'})
    except Exception as e:
        print(f"[ERROR camara excel] {e}")
        return jsonify({'error': 'No se pudo generar el Excel'}), 500

# ── Balance de Stock ───────────────────────────────────────────────────────────

BALANCE_ROLES = ('empleado', 'jefe', 'jefe_deposito', 'admin')

@app.route('/api/balance-stock/buscar', methods=['GET'])
@login_required
def balance_stock_buscar():
    if current_user.tipo_precio not in BALANCE_ROLES:
        return jsonify({'error': 'No autorizado'}), 403
    q = request.args.get('q', '').strip().upper()
    if len(q) < 2:
        return jsonify([])
    stock_dict = get_stock_data()
    results = [{'name': k, 'stock': int(v)} for k, v in stock_dict.items() if q in k][:12]
    return jsonify(results)

@app.route('/api/balance-stock', methods=['POST'])
@login_required
def api_balance_stock_crear():
    if current_user.tipo_precio not in BALANCE_ROLES:
        return jsonify({'error': 'No autorizado'}), 403
    data       = request.get_json() or {}
    producto   = (data.get('producto') or '').strip()
    stock_real = data.get('stock_real')
    if not producto or stock_real is None:
        return jsonify({'error': 'Datos incompletos'}), 400
    try:
        s_sistema = float(data.get('stock_sistema') or 0)
        s_real    = float(stock_real)
        from datetime import datetime, timezone
        sb = get_sb()
        sb.table('balance_stock').insert({
            'producto':           producto,
            'stock_sistema':      s_sistema,
            'stock_real':         s_real,
            'diferencia':         s_real - s_sistema,
            'reportado_por':      current_user.nombre,
            'reportado_por_tipo': current_user.tipo_precio,
            'estado':             'pendiente',
            'creado_en':          datetime.now(timezone.utc).isoformat(),
        }).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR balance-stock POST] {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/balance-stock', methods=['GET'])
@login_required
def api_balance_stock_list():
    if current_user.tipo_precio not in BALANCE_ROLES:
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        res = sb.table('balance_stock').select('*').eq('estado', 'pendiente').order('creado_en', desc=True).execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/balance-stock', methods=['GET'])
@admin_required
def api_admin_balance_stock_list():
    try:
        sb  = get_sb()
        res = sb.table('balance_stock').select('*').order('creado_en', desc=True).execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/balance-stock/<int:ticket_id>/cerrar', methods=['PATCH'])
@admin_required
def api_admin_balance_stock_cerrar(ticket_id):
    from datetime import datetime, timezone
    data = request.get_json() or {}
    nota = (data.get('nota') or '').strip()
    now  = datetime.now(timezone.utc).isoformat()
    try:
        sb = get_sb()

        # Obtener datos del balance antes de cerrar
        ticket = sb.table('balance_stock').select('producto,stock_real').eq('id', ticket_id).single().execute()

        update = {'estado': 'cerrado', 'cerrado_en': now}
        if nota:
            update['nota_cierre'] = nota
        sb.table('balance_stock').update(update).eq('id', ticket_id).execute()

        # Aplicar el stock real a stock_productos
        if ticket.data:
            producto   = ticket.data['producto']
            stock_real = float(ticket.data['stock_real'] or 0)
            if stock_real > 0:
                sb.table('stock_productos').upsert({
                    'nombre':        producto,
                    'existencia':    stock_real,
                    'actualizado_en': now,
                }).execute()
            else:
                sb.table('stock_productos').delete().eq('nombre', producto).execute()

        invalidar_cache_productos()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/productos/invalidar-cache', methods=['POST'])
@admin_required
def api_admin_invalidar_cache():
    invalidar_cache_productos()
    return jsonify({'ok': True})

# ── Pedidos ────────────────────────────────────────────────────────────────────

@app.route('/api/pedidos', methods=['POST'])
@login_required
def api_crear_pedido():
    try:
        data = request.get_json()
        sb = get_sb()
        from datetime import datetime, timezone
        sb.table('pedidos').insert({
            'cliente_nombre':    current_user.nombre,
            'genexus_client_id': str(current_user.genexus_client_id) if current_user.genexus_client_id else None,
            'tipo_precio':       data.get('tipo_precio'),
            'items':             data.get('items'),
            'total_estimado':    data.get('total_estimado'),
            'creado_en':         datetime.now(timezone.utc).isoformat(),
        }).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/clientes/actividad', methods=['GET'])
@admin_required
def api_admin_clientes_actividad():
    try:
        sb = get_sb()
        res = sb.table('clientes').select('id,nombre,username,tipo_precio,activo,ultimo_acceso').execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/admin/pedidos', methods=['GET'])
@admin_required
def api_admin_pedidos():
    try:
        sb = get_sb()
        res = sb.table('pedidos').select('*').order('creado_en', desc=True).limit(500).execute()
        return jsonify(res.data or [])
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Compañero WhatsApp (ingesta de la extensión de Chrome) ─────────────────────
#
# La extensión (whatsapp_companero/extension) lee WhatsApp Web en la PC de Facu,
# en modo solo lectura, y manda los mensajes acá en lotes. Autenticación por
# token fijo (COMPANERO_TOKEN): la extensión no tiene sesión de la app.
# Deduplica por id de mensaje, así que reenviar el mismo lote no duplica nada.

COMPANERO_TOKEN = os.getenv('COMPANERO_TOKEN', '')
_WA_CAMPOS = ('id', 'chat_id', 'chat_nombre', 'telefono', 'from_me', 'tipo',
              'texto', 'mimetype', 'duracion', 'cita_id')

def _wa_fila(m):
    if not isinstance(m, dict) or not m.get('id') or not m.get('chat_id') or not m.get('t'):
        return None
    fila = {k: m.get(k) for k in _WA_CAMPOS}
    fila['from_me'] = bool(fila['from_me'])
    fila['tipo'] = str(fila['tipo'] or 'desconocido')[:30]
    fila['texto'] = (fila['texto'] or '')[:10000]
    try:
        fila['t'] = datetime.fromtimestamp(int(m['t']), tz=timezone.utc).isoformat()
        fila['duracion'] = int(fila['duracion']) if fila['duracion'] is not None else None
    except (TypeError, ValueError):
        return None
    return fila

def _companero_clasificar():
    """Lanza el clasificador en un hilo (no bloquea la respuesta; si ya corre, no hace nada)."""
    def correr():
        try:
            from whatsapp_companero.clasificador import clasificar_pendientes
            clasificar_pendientes(get_sb())
        except Exception as e:
            print(f"[ERROR] companero clasificar: {e}")
        _companero_sugerir()   # definida más abajo (sección sugerencias)
    import threading
    threading.Thread(target=correr, daemon=True).start()

@app.route('/api/wa/ingest', methods=['POST'])
@limiter.limit("120 per minute")
def api_wa_ingest():
    import hmac
    auth = request.headers.get('Authorization', '')
    token = auth[7:] if auth.startswith('Bearer ') else ''
    if not COMPANERO_TOKEN or not hmac.compare_digest(token, COMPANERO_TOKEN):
        return jsonify({'error': 'No autorizado'}), 401
    data = request.get_json(silent=True) or {}
    mensajes = data.get('mensajes')
    if not isinstance(mensajes, list) or len(mensajes) > 2000:
        return jsonify({'error': 'Formato inválido'}), 400
    filas = [f for f in (_wa_fila(m) for m in mensajes) if f]
    if not filas:
        return jsonify({'ok': True, 'recibidos': 0})
    try:
        sb = get_sb()
        for i in range(0, len(filas), 500):
            sb.table('wa_mensajes').upsert(filas[i:i + 500], on_conflict='id', ignore_duplicates=True).execute()
        contactos = {}
        for f in filas:
            c = contactos.setdefault(f['chat_id'], {'chat_id': f['chat_id']})
            if f['chat_nombre']:
                c['nombre'] = f['chat_nombre']
            if f['telefono']:
                c['telefono'] = f['telefono']
        ahora = datetime.now(timezone.utc).isoformat()
        # Solo actualiza nombre/teléfono; no pisa genexus_client_id ni notas.
        # Se agrupa por juego de columnas: en un upsert por lote, una columna que
        # falta en una fila se escribe como NULL y borraría el dato existente.
        grupos = {}
        for c in contactos.values():
            grupos.setdefault(tuple(sorted(c)), []).append(dict(c, actualizado_en=ahora))
        for filas_c in grupos.values():
            sb.table('wa_contactos').upsert(filas_c, on_conflict='chat_id').execute()
        _companero_clasificar()
        invalidar_resumen_wa()   # entraron mensajes: el resumen cacheado quedo viejo
        return jsonify({'ok': True, 'recibidos': len(filas)})
    except Exception as e:
        print(f"[ERROR] wa_ingest: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Compañero: panel (lectura) ────────────────────────────────────────────────
# Solo para admin (misma sesión que /admin). Todo se calcula en Python a partir
# de los mensajes de los últimos días: el volumen es chico (~150/día).

_AR = timezone(timedelta(hours=-3))
_WA_COLS = 'id,chat_id,chat_nombre,telefono,from_me,t,tipo,texto,categoria,prioridad,espera_respuesta,resumen'

def _wa_desde(dias):
    return (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()

def _wa_traer(desde_iso, limite=5000):
    sb = get_sb()
    filas, off = [], 0
    while True:
        res = (sb.table('wa_mensajes').select(_WA_COLS).gte('t', desde_iso)
               .order('t', desc=True).range(off, off + 999).execute())
        lote = res.data or []
        filas += lote
        if len(lote) < 1000 or len(filas) >= limite:
            return filas
        off += 1000

def _wa_preview(m):
    if m.get('resumen'):
        return m['resumen']
    if m.get('texto'):
        return m['texto'][:200]
    return {'ptt': '🎤 Audio', 'image': '📷 Imagen', 'document': '📄 Documento', 'video': '🎬 Video',
            'sticker': 'Sticker', 'call_log': '📞 Llamada', 'location': '📍 Ubicación',
            'vcard': '👤 Contacto'}.get(m.get('tipo'), '[' + str(m.get('tipo')) + ']')

def _wa_chats(msgs):
    """Agrupa mensajes (orden desc) por chat y calcula el estado de cada uno."""
    chats = {}
    for m in msgs:
        c = chats.get(m['chat_id'])
        if c is None:
            c = chats[m['chat_id']] = {
                'chat_id': m['chat_id'], 'nombre': m['chat_nombre'] or m['telefono'] or m['chat_id'],
                'telefono': m['telefono'], 'ultimo': m['t'], 'ultimo_preview': _wa_preview(m),
                'ultimo_from_me': m['from_me'], 'mensajes': 0, 'entrantes': 0,
                'ultimo_entrante': None, 'ultimo_entrante_msg': None, 'ultimo_saliente': None,
                'categorias': {}, 'prioridad': None,
            }
        c['mensajes'] += 1
        if m['from_me']:
            c['ultimo_saliente'] = c['ultimo_saliente'] or m['t']
        else:
            c['entrantes'] += 1
            if c['ultimo_entrante'] is None:
                c['ultimo_entrante'] = m['t']
                c['ultimo_entrante_msg'] = m
        if m.get('categoria'):
            c['categorias'][m['categoria']] = c['categorias'].get(m['categoria'], 0) + 1
        if m.get('prioridad') is not None:
            c['prioridad'] = max(c['prioridad'] or 0, m['prioridad'])
    ahora = datetime.now(timezone.utc)
    for c in chats.values():
        ue, us = c['ultimo_entrante'], c['ultimo_saliente']
        pendiente = bool(ue and (not us or ue > us))
        um = c.pop('ultimo_entrante_msg')
        # si el clasificador dijo que el último mensaje no espera respuesta ("gracias", "ok"), no cuenta
        if pendiente and um and um.get('espera_respuesta') is False:
            pendiente = False
        c['sin_responder'] = pendiente
        c['espera_min'] = int((ahora - datetime.fromisoformat(ue)).total_seconds() // 60) if pendiente else None
        c['espera_preview'] = _wa_preview(um) if pendiente and um else None
    return list(chats.values())

@app.route('/companero')
@app.route('/companero/')
def serve_companero():
    return render_template('companero.html')

@app.route('/companero/manifest.webmanifest')
def companero_manifest():
    return send_from_directory(os.path.join(BASE_DIR, 'static', 'companero'), 'manifest.webmanifest',
                               mimetype='application/manifest+json')

@app.route('/companero/sw.js')
def companero_sw():
    resp = send_from_directory(os.path.join(BASE_DIR, 'static', 'companero'), 'sw.js',
                               mimetype='application/javascript')
    resp.headers['Service-Worker-Allowed'] = '/companero/'
    resp.headers['Cache-Control'] = 'no-cache'
    return resp

# El resumen baja los mensajes de 7 dias ENTEROS de Supabase (unos 215 KB) para
# contarlos en Python, y el panel lo pide cada 60 s. Con una sola pestaña abierta
# eso son 302 MB/dia = 8.9 GB/mes: fue lo que agoto la cuota de egress el
# 11/12/2026 y dejo a las farmacias sin poder entrar (la base entera pesa 6.4 MB).
#
# Los mensajes solo cambian cuando entra un lote por /api/wa/ingest, asi que el
# resultado se cachea y se invalida ahi. N pestañas abiertas pasan a costar lo
# mismo que una, y entre lote y lote no se consulta nada. El TTL es la red de
# seguridad por si algo escribe sin pasar por el ingest.
_wa_resumen_cache = {'t': 0.0, 'datos': None}
_WA_RESUMEN_TTL = 60      # sin novedades, se recalcula como mucho cada minuto
_WA_RESUMEN_PISO = 30     # con novedades, igual no mas de una consulta cada 30 s

def invalidar_resumen_wa():
    """Entraron mensajes: el resumen quedo viejo, pero con un piso.

    Sin el piso, un lote de la extension cada pocos segundos hacia que cada
    poll del panel volviera a bajar los 7 dias enteros, y el cache no servia
    de nada. Con el piso, el peor caso queda acotado a 2 consultas por minuto
    pase lo que pase, y el panel igual refresca cada 60 s, asi que nadie ve
    datos mas viejos que antes.
    """
    import time as _t
    if _t.time() - _wa_resumen_cache['t'] >= _WA_RESUMEN_PISO:
        _wa_resumen_cache['datos'] = None


@app.route('/api/companero/resumen', methods=['GET'])
@admin_required
def api_companero_resumen():
    try:
        import time as _t
        if (_wa_resumen_cache['datos'] is not None
                and _t.time() - _wa_resumen_cache['t'] < _WA_RESUMEN_TTL):
            return jsonify(_wa_resumen_cache['datos'])
        msgs = _wa_traer(_wa_desde(7))
        inicio_hoy = datetime.now(_AR).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        hoy = [m for m in msgs if datetime.fromisoformat(m['t']) >= inicio_hoy]
        chats7 = _wa_chats(msgs)
        salida = {c['chat_id']: c['ultimo_saliente'] for c in chats7}
        sin_resp = sorted([c for c in chats7 if c['sin_responder']], key=lambda c: c['ultimo_entrante'])
        chats_hoy = sorted(_wa_chats(hoy), key=lambda c: c['ultimo'], reverse=True)
        cats = {}
        for m in hoy:
            if m.get('categoria'):
                cats[m['categoria']] = cats.get(m['categoria'], 0) + 1
        importantes = sorted([m for m in hoy if (m.get('prioridad') or 0) >= 2 and not m['from_me']],
                             key=lambda m: (-(m['prioridad'] or 0), m['t']))[:30]
        ultimo = msgs[0]['t'] if msgs else None
        sin_clasificar = sum(1 for m in msgs if not m.get('categoria'))
        if sin_clasificar:
            _companero_clasificar()
        salida_json = {
            'sin_clasificar': sin_clasificar,
            'hoy': {'mensajes': len(hoy), 'entrantes': sum(1 for m in hoy if not m['from_me']),
                    'salientes': sum(1 for m in hoy if m['from_me']), 'chats': len(chats_hoy)},
            'sin_responder': sin_resp,
            'chats_hoy': chats_hoy,
            'categorias_hoy': cats,
            'importantes': [dict(m, preview=_wa_preview(m),
                                 respondido=bool(salida.get(m['chat_id']) and salida[m['chat_id']] > m['t']))
                            for m in importantes],
            'clasificador_activo': any(m.get('categoria') for m in msgs),
            'ultimo_mensaje': ultimo,
        }
        _wa_resumen_cache.update({'t': _t.time(), 'datos': salida_json})
        return jsonify(salida_json)
    except Exception as e:
        print(f"[ERROR] companero_resumen: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/companero/chat', methods=['GET'])
@admin_required
def api_companero_chat():
    chat_id = request.args.get('id', '')
    if not chat_id:
        return jsonify({'error': 'Falta id'}), 400
    try:
        res = (get_sb().table('wa_mensajes').select(_WA_COLS).eq('chat_id', chat_id)
               .order('t', desc=True).limit(200).execute())
        msgs = list(reversed(res.data or []))
        for m in msgs:
            m['preview'] = _wa_preview(m)
        return jsonify({'mensajes': msgs})
    except Exception as e:
        print(f"[ERROR] companero_chat: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/companero/categoria', methods=['GET'])
@admin_required
def api_companero_categoria():
    cat = request.args.get('c', '')
    try:
        res = (get_sb().table('wa_mensajes').select(_WA_COLS).eq('categoria', cat)
               .gte('t', _wa_desde(7)).order('t', desc=True).limit(300).execute())
        return jsonify({'mensajes': [dict(m, preview=_wa_preview(m)) for m in (res.data or [])]})
    except Exception as e:
        print(f"[ERROR] companero_categoria: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/companero/buscar', methods=['GET'])
@admin_required
def api_companero_buscar():
    q = (request.args.get('q') or '').strip()
    if len(q) < 2:
        return jsonify({'mensajes': []})
    patron = '%' + re.sub(r'[%_,()*]', ' ', q)[:80] + '%'
    try:
        res = (get_sb().table('wa_mensajes').select(_WA_COLS)
               .or_(f'texto.ilike.{patron},chat_nombre.ilike.{patron},telefono.ilike.{patron}')
               .order('t', desc=True).limit(150).execute())
        return jsonify({'mensajes': [dict(m, preview=_wa_preview(m)) for m in (res.data or [])]})
    except Exception as e:
        print(f"[ERROR] companero_buscar: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

# ── Compañero: charla ─────────────────────────────────────────────────────────
# Facundo le escribe al Compañero desde el panel. El loop con Claude vive en
# whatsapp_companero/charla.py; acá están las herramientas que leen la base y
# el catálogo (el mismo parse_price_list de la tienda). Redacta borradores de
# respuesta pero nunca envía nada por WhatsApp.

def _wa_hora(t):
    return datetime.fromisoformat(t).astimezone(_AR).strftime('%d/%m %H:%M')

def _wa_patron(q):
    return '%' + re.sub(r'[%_,()*]', ' ', q or '').strip()[:80] + '%'

def _wa_msg_charla(m, con_chat=False):
    d = {'hora': _wa_hora(m['t']), 'quien': 'FEDAFAR' if m['from_me'] else 'CLIENTE',
         'tipo': m['tipo'], 'texto': (m.get('texto') or '')[:1500] or None}
    if m.get('resumen') and not m['from_me']:
        d['resumen'] = m['resumen']
    if m.get('categoria') and not m['from_me']:
        d['categoria'] = m['categoria']
    if con_chat:
        d['chat'] = m['chat_nombre'] or m['telefono']
        d['chat_id'] = m['chat_id']
    return d

def _charla_resumen_chats(dias=1, solo_sin_responder=False):
    dias = max(1, min(int(dias or 1), 30))
    chats = _wa_chats(_wa_traer(_wa_desde(dias)))
    if solo_sin_responder:
        chats = [c for c in chats if c['sin_responder']]
    pend = sorted([c for c in chats if c['sin_responder']], key=lambda c: -(c['espera_min'] or 0))
    resto = sorted([c for c in chats if not c['sin_responder']], key=lambda c: c['ultimo'], reverse=True)
    out = []
    for c in (pend + resto)[:60]:
        out.append({'chat_id': c['chat_id'], 'nombre': c['nombre'], 'telefono': c['telefono'],
                    'sin_responder': c['sin_responder'], 'espera_min': c['espera_min'],
                    'espera': c['espera_preview'], 'ultimo': _wa_hora(c['ultimo']),
                    'ultimo_de': 'FEDAFAR' if c['ultimo_from_me'] else 'CLIENTE',
                    'ultimo_mensaje': c['ultimo_preview'], 'categorias': c['categorias'],
                    'mensajes': c['mensajes']})
    return {'dias': dias, 'total_chats': len(chats), 'sin_responder': len(pend), 'chats': out}

def _charla_leer_chat(chat_id=None, nombre=None, cantidad=40):
    sb = get_sb()
    cantidad = max(5, min(int(cantidad or 40), 150))
    if not chat_id:
        if not nombre:
            return {'error': 'Pasá chat_id o nombre'}
        p = _wa_patron(nombre)
        res = (sb.table('wa_mensajes').select('chat_id,chat_nombre,telefono,t')
               .or_(f'chat_nombre.ilike.{p},telefono.ilike.{p}')
               .gte('t', _wa_desde(60)).order('t', desc=True).limit(300).execute().data or [])
        cands = {}
        for m in res:
            cands.setdefault(m['chat_id'], {'chat_id': m['chat_id'], 'nombre': m['chat_nombre'],
                                            'telefono': m['telefono'], 'ultimo': _wa_hora(m['t'])})
        if not cands:
            return {'error': f'No encontré ningún chat que coincida con "{nombre}"'}
        if len(cands) > 1:
            return {'varios': list(cands.values())[:15], 'nota': 'Hay varios; elegí uno y pedilo por chat_id.'}
        chat_id = next(iter(cands))
    res = (sb.table('wa_mensajes').select(_WA_COLS).eq('chat_id', chat_id)
           .order('t', desc=True).limit(cantidad).execute().data or [])
    if not res:
        return {'error': f'Sin mensajes para el chat {chat_id}'}
    res.reverse()
    u = res[-1]
    return {'chat_id': chat_id, 'nombre': u['chat_nombre'], 'telefono': u['telefono'],
            'mensajes': [_wa_msg_charla(m) for m in res]}

def _charla_buscar_mensajes(texto, dias=30):
    if len((texto or '').strip()) < 2:
        return {'error': 'Texto muy corto'}
    p = _wa_patron(texto)
    dias = max(1, min(int(dias or 30), 365))
    res = (get_sb().table('wa_mensajes').select(_WA_COLS)
           .or_(f'texto.ilike.{p},chat_nombre.ilike.{p},telefono.ilike.{p},resumen.ilike.{p}')
           .gte('t', _wa_desde(dias)).order('t', desc=True).limit(60).execute().data or [])
    return {'encontrados': len(res), 'mensajes': [_wa_msg_charla(m, con_chat=True) for m in res]}

def _sin_tildes(s):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', str(s or '').upper()) if unicodedata.category(c) != 'Mn')

def _charla_buscar_producto(texto):
    palabras = [w for w in re.split(r'\s+', _sin_tildes(texto)) if w]
    if not palabras:
        return {'error': 'Texto vacío'}
    prods = parse_price_list('admin')
    hits = [p for p in prods
            if all(w in _sin_tildes(p['name'] + ' ' + (p.get('principio') or '')) for w in palabras)]
    hay_stock = any('stock' in p for p in prods)
    out = [{'nombre': p['name'], 'laboratorio': p['lab'], 'principio': p.get('principio') or None,
            'precio_contado': p.get('price_contado'), 'precio_cta_cte': p.get('price_ctacte'),
            'stock': p.get('stock'), 'promo': p.get('promo')} for p in hits[:20]]
    return {'encontrados': len(hits), 'productos': out,
            'nota_stock': None if hay_stock else 'Sin dato de stock ahora (el servidor no llega al Genexus); el catálogo muestra todo lo que tiene precio.'}

def _charla_redactar(chat_id, texto):
    texto = (texto or '').strip()
    if not texto:
        return {'error': 'Borrador vacío'}
    res = (get_sb().table('wa_mensajes').select('chat_nombre,telefono').eq('chat_id', chat_id)
           .order('t', desc=True).limit(1).execute().data or [])
    if not res:
        return {'error': f'No existe el chat {chat_id}'}
    return {'chat_id': chat_id, 'nombre': res[0]['chat_nombre'] or res[0]['telefono'] or chat_id,
            'telefono': res[0]['telefono'], 'texto': texto[:4000]}

# ── Aprendizaje: reglas de Facundo, sus correcciones y respuestas reales ──────

def _aprend_reglas(chat_id=None):
    filas = (get_sb().table('wa_aprendizajes').select('id,regla,chat_id,chat_nombre,origen,creado_en')
             .eq('activo', True).order('creado_en').limit(200).execute().data or [])
    return [f for f in filas if not f['chat_id'] or f['chat_id'] == chat_id]

def _aprend_correcciones(limite=8):
    filas = (get_sb().table('wa_sugerencias').select('chat_nombre,texto_cliente,sugerencia,texto_final,aprobado_en')
             .in_('estado', ['enviada', 'aprobada', 'enviando']).not_.is_('sugerencia', 'null')
             .order('aprobado_en', desc=True).limit(60).execute().data or [])
    return [f for f in filas if f['texto_final'] and f['texto_final'].strip() != (f['sugerencia'] or '').strip()][:limite]

_ej_cache = {'ts': 0, 'pares': []}

def _aprend_pares():
    """(mensaje del cliente → respuesta real de FEDAFAR) de los últimos 30 días. Cache 10 min."""
    import time as _t
    if _t.time() - _ej_cache['ts'] < 600:
        return _ej_cache['pares']
    msgs = sorted(_wa_traer(_wa_desde(30)), key=lambda m: m['t'])
    por_chat = {}
    for m in msgs:
        por_chat.setdefault(m['chat_id'], []).append(m)
    pares = []
    for ms in por_chat.values():
        for i, m in enumerate(ms):
            if m['from_me'] or not m.get('categoria') or m['categoria'] in _SUG_NO:
                continue
            sig = ms[i + 1] if i + 1 < len(ms) else None
            if (sig and sig['from_me'] and sig['tipo'] == 'chat' and (sig.get('texto') or '').strip()
                    and datetime.fromisoformat(sig['t']) - datetime.fromisoformat(m['t']) < timedelta(hours=6)):
                pares.append({'chat_id': m['chat_id'], 'cliente': m['chat_nombre'] or m['telefono'],
                              'categoria': m['categoria'], 'mensaje': _wa_preview(m),
                              'respuesta': sig['texto'][:600], 't': m['t']})
    _ej_cache.update(ts=_t.time(), pares=pares)
    return pares

def _contexto_aprendido(chat_id=None, categoria=None, ejemplos=True):
    """Nunca rompe la sugerencia ni la charla: si algo falla, sigue sin ese contexto."""
    try:
        return _contexto_aprendido_(chat_id, categoria, ejemplos)
    except Exception as e:
        print(f"[ERROR] contexto aprendido: {type(e).__name__}: {e}")
        return ''

def _contexto_aprendido_(chat_id=None, categoria=None, ejemplos=True):
    partes = []
    reglas = _aprend_reglas(chat_id)
    gen = [r['regla'] for r in reglas if not r['chat_id']]
    esp = [r['regla'] for r in reglas if r['chat_id']]
    if gen:
        partes.append('Reglas que te enseñó Facundo (respetalas siempre):\n' + '\n'.join('- ' + r for r in gen))
    if esp:
        partes.append('Reglas para este cliente:\n' + '\n'.join('- ' + r for r in esp))
    if ejemplos:
        corr = _aprend_correcciones()
        if corr:
            partes.append('Correcciones recientes de Facundo a tus sugerencias (aprendé de lo que cambió):\n' + '\n'.join(
                f"- {c['chat_nombre']}: sugeriste «{c['sugerencia'][:300]}» → él lo mandó así: «{c['texto_final'][:300]}»" for c in corr))
        pares = [p for p in _aprend_pares() if p['chat_id'] != chat_id]
        misma = [p for p in pares if p['categoria'] == categoria]
        elegidos, vistos = [], set()
        for p in sorted(misma, key=lambda p: p['t'], reverse=True) + sorted(pares, key=lambda p: p['t'], reverse=True):
            if p['chat_id'] in vistos:
                continue
            vistos.add(p['chat_id']); elegidos.append(p)
            if len(elegidos) >= 6:
                break
        if elegidos:
            partes.append('Así respondió el equipo de FEDAFAR en otros chats (copiá el tono y la forma, no el contenido):\n' + '\n'.join(
                f"- [{p['categoria']}] {p['cliente']}: «{p['mensaje'][:200]}» → FEDAFAR: «{p['respuesta'][:300]}»" for p in elegidos))
    return ('\n\n' + '\n\n'.join(partes)) if partes else ''

def _charla_recordar(regla, chat_id=None):
    regla = (regla or '').strip()
    if len(regla) < 4:
        return {'error': 'Regla vacía'}
    nombre = None
    if chat_id:
        u = (get_sb().table('wa_mensajes').select('chat_nombre,telefono').eq('chat_id', chat_id)
             .limit(1).execute().data or [None])[0]
        if not u:
            return {'error': f'No existe el chat {chat_id}'}
        nombre = u['chat_nombre'] or u['telefono']
    r = get_sb().table('wa_aprendizajes').insert({'regla': regla[:1000], 'chat_id': chat_id or None,
                                                  'chat_nombre': nombre, 'origen': 'facundo'}).execute()
    return {'ok': True, 'id': r.data[0]['id'], 'para': nombre or 'todos los chats'}

def _charla_ver_reglas():
    return {'reglas': [{'id': r['id'], 'regla': r['regla'], 'cliente': r['chat_nombre'] or 'todos'}
                       for r in (get_sb().table('wa_aprendizajes').select('*').eq('activo', True)
                                 .order('creado_en').limit(200).execute().data or [])]}

def _charla_olvidar(id):
    get_sb().table('wa_aprendizajes').update({'activo': False}).eq('id', int(id)).execute()
    return {'ok': True}

_CHARLA_HERRAMIENTAS = {
    'recordar_regla': _charla_recordar,
    'ver_reglas': _charla_ver_reglas,
    'olvidar_regla': _charla_olvidar,
    'resumen_chats': _charla_resumen_chats,
    'leer_chat': _charla_leer_chat,
    'buscar_mensajes': _charla_buscar_mensajes,
    'buscar_producto': _charla_buscar_producto,
    'redactar_respuesta': _charla_redactar,
}

@app.route('/api/companero/charla', methods=['POST'])
@limiter.limit("30 per minute")
@admin_required
def api_companero_charla():
    data = request.get_json(silent=True) or {}
    hist = data.get('historial')
    if not isinstance(hist, list) or not hist:
        return jsonify({'error': 'Falta historial'}), 400
    limpio = []
    for m in hist[-30:]:
        if not isinstance(m, dict) or m.get('role') not in ('user', 'assistant'):
            continue
        c = str(m.get('content') or '').strip()[:8000]
        if not c:
            continue
        if limpio and limpio[-1]['role'] == m['role']:   # la API pide turnos alternados
            limpio[-1]['content'] += '\n\n' + c
        else:
            limpio.append({'role': m['role'], 'content': c})
    while limpio and limpio[0]['role'] != 'user':
        limpio.pop(0)
    if not limpio or limpio[-1]['role'] != 'user':
        return jsonify({'error': 'El último mensaje tiene que ser tuyo'}), 400
    foco = data.get('foco') if isinstance(data.get('foco'), str) else None
    try:
        from whatsapp_companero.charla import charlar, _sistema
        return jsonify(charlar(limpio, _CHARLA_HERRAMIENTAS, foco=foco,
                               system=_sistema() + _contexto_aprendido(foco, ejemplos=False)))
    except Exception as e:
        print(f"[ERROR] companero_charla: {type(e).__name__}: {e}")
        return jsonify({'error': 'No pude responder, probá de nuevo'}), 500

# ── Compañero: sugerencias de respuesta con aprobación ───────────────────────
# Cuando entra un mensaje que espera respuesta, el Compañero redacta una
# sugerencia (wa_sugerencias). NADA se envía sin que Facundo la apruebe en el
# panel. La extensión toma las aprobadas (/api/wa/salida) y las manda desde
# WhatsApp Web; si no las toma en APROBADA_VENCE_MIN, vencen y no salen.

import threading as _threading
_sug_lock = _threading.Lock()

def companero_required(f):
    """Panel admin (sesión is_admin) o la cuenta de Facu en la app (tipo admin)."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('is_admin') or (current_user.is_authenticated and current_user.tipo_precio == 'admin'):
            return f(*args, **kwargs)
        return jsonify({'error': 'No autorizado'}), 401
    return decorated
SUG_MAX_POR_CORRIDA = 8
APROBADA_VENCE_MIN = 10
_SUG_NO = ('ruido', 'personal')

def _companero_sugerir():
    if not _sug_lock.acquire(blocking=False):
        return
    try:
        from whatsapp_companero.charla import sugerir
        sb = get_sb()
        msgs = _wa_traer(_wa_desde(2))          # orden desc: el primero de cada chat es el último
        ultimos = {}
        for m in msgs:
            ultimos.setdefault(m['chat_id'], m)
        cand = [m for m in ultimos.values()
                if not m['from_me'] and m.get('categoria') and m.get('espera_respuesta') is True
                and m['categoria'] not in _SUG_NO]
        if not cand:
            return
        ya = {r['mensaje_id'] for r in (sb.table('wa_sugerencias').select('mensaje_id')
              .in_('mensaje_id', [m['id'] for m in cand]).execute().data or [])}
        nuevos = sorted([m for m in cand if m['id'] not in ya], key=lambda m: m['t'], reverse=True)
        for m in nuevos[:SUG_MAX_POR_CORRIDA]:
            # una sola pendiente por chat: la anterior quedó vieja
            (sb.table('wa_sugerencias').update({'estado': 'reemplazada'})
             .eq('chat_id', m['chat_id']).eq('estado', 'pendiente').execute())
            fila = {'chat_id': m['chat_id'], 'mensaje_id': m['id'],
                    'chat_nombre': m['chat_nombre'] or m['telefono'], 'telefono': m['telefono'],
                    'texto_cliente': _wa_preview(m)}
            try:
                chat = _charla_leer_chat(m['chat_id'], cantidad=30)
                r = sugerir(chat, _CHARLA_HERRAMIENTAS, extra=_contexto_aprendido(m['chat_id'], m.get('categoria')))
                b = (r.get('borradores') or [None])[-1]
                fila.update({'sugerencia': b['texto'] if b else None, 'nota': (r.get('texto') or '')[:600] or None,
                             'estado': 'pendiente' if b else 'sin_sugerencia'})
            except Exception as e:
                print(f"[ERROR] companero sugerir {m['chat_id']}: {type(e).__name__}: {e}")
                continue    # se reintenta en la próxima corrida
            sb.table('wa_sugerencias').upsert(fila, on_conflict='mensaje_id', ignore_duplicates=True).execute()
        print(f"[companero] sugerencias: {min(len(nuevos), SUG_MAX_POR_CORRIDA)} generadas")
    except Exception as e:
        print(f"[ERROR] companero sugerir: {type(e).__name__}: {e}")
    finally:
        _sug_lock.release()

def _sug_marcar_respondidas(sb, pendientes):
    """Si el equipo contestó el chat después de crear la sugerencia, ya no hace falta."""
    if not pendientes:
        return pendientes
    chats = list({s['chat_id'] for s in pendientes})
    sal = (sb.table('wa_mensajes').select('chat_id,t').in_('chat_id', chats).eq('from_me', True)
           .gte('t', _wa_desde(3)).order('t', desc=True).limit(500).execute().data or [])
    ult = {}
    for m in sal:
        ult.setdefault(m['chat_id'], m['t'])
    vivas = []
    for s in pendientes:
        u = ult.get(s['chat_id'])
        if u and datetime.fromisoformat(u) > datetime.fromisoformat(s['creado_en']):
            sb.table('wa_sugerencias').update({'estado': 'respondida'}).eq('id', s['id']).eq('estado', 'pendiente').execute()
        else:
            vivas.append(s)
    return vivas

@app.route('/api/companero/sugerencias', methods=['GET'])
@companero_required
def api_companero_sugerencias():
    try:
        sb = get_sb()
        pend = (sb.table('wa_sugerencias').select('*').eq('estado', 'pendiente')
                .order('creado_en', desc=True).limit(50).execute().data or [])
        pend = _sug_marcar_respondidas(sb, pend)
        rec = (sb.table('wa_sugerencias').select('*').neq('estado', 'pendiente')
               .gte('creado_en', _wa_desde(1)).order('creado_en', desc=True).limit(40).execute().data or [])
        return jsonify({'pendientes': pend, 'recientes': rec})
    except Exception as e:
        print(f"[ERROR] companero_sugerencias: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

def _sug_texto_valido(texto):
    texto = (texto or '').strip()
    if not texto:
        return None, 'El mensaje está vacío'
    if re.search(r'\[[^\]]+\]', texto):
        return None, 'Completá lo que está entre corchetes antes de enviar'
    return texto[:4000], None

@app.route('/api/companero/sugerencias/<int:sid>/aprobar', methods=['POST'])
@companero_required
def api_companero_sug_aprobar(sid):
    data = request.get_json(silent=True) or {}
    texto, err = _sug_texto_valido(data.get('texto'))
    if err:
        return jsonify({'error': err}), 400
    sb = get_sb()
    s = (sb.table('wa_sugerencias').select('*').eq('id', sid).limit(1).execute().data or [None])[0]
    if not s or s['estado'] != 'pendiente':
        return jsonify({'error': 'Esta sugerencia ya no está pendiente'}), 409
    if not data.get('forzar') and not _sug_marcar_respondidas(sb, [s]):
        return jsonify({'error': 'Alguien del equipo ya le contestó a este chat', 'respondida': True}), 409
    res = (sb.table('wa_sugerencias').update({'estado': 'aprobada', 'texto_final': texto,
           'aprobado_en': datetime.now(timezone.utc).isoformat()}).eq('id', sid).eq('estado', 'pendiente').execute())
    if not res.data:
        return jsonify({'error': 'Esta sugerencia ya no está pendiente'}), 409
    return jsonify({'ok': True})

@app.route('/api/companero/sugerencias/<int:sid>/descartar', methods=['POST'])
@companero_required
def api_companero_sug_descartar(sid):
    sb = get_sb()
    res = sb.table('wa_sugerencias').update({'estado': 'descartada'}).eq('id', sid).eq('estado', 'pendiente').execute()
    motivo = str((request.get_json(silent=True) or {}).get('motivo') or '').strip()
    if motivo and res.data:   # lo que Facundo explica al descartar queda como regla
        s = res.data[0]
        sb.table('wa_aprendizajes').insert({'regla': motivo[:1000], 'chat_nombre': s.get('chat_nombre'),
                                            'origen': 'descarte'}).execute()
    return jsonify({'ok': True})

@app.route('/api/companero/sugerencias/<int:sid>/reintentar', methods=['POST'])
@companero_required
def api_companero_sug_reintentar(sid):
    """Un envío que falló o venció vuelve a 'por aprobar' (hay que volver a darle OK)."""
    res = (get_sb().table('wa_sugerencias').update({'estado': 'pendiente', 'error': None, 'aprobado_en': None})
           .eq('id', sid).in_('estado', ['error', 'vencida']).execute())
    if not res.data:
        return jsonify({'error': 'Solo se puede reintentar un envío con error o vencido'}), 409
    return jsonify({'ok': True})

@app.route('/api/companero/aprendizajes', methods=['GET'])
@admin_required
def api_companero_aprendizajes():
    try:
        reglas = (get_sb().table('wa_aprendizajes').select('*').eq('activo', True)
                  .order('creado_en', desc=True).limit(200).execute().data or [])
        return jsonify({'reglas': reglas, 'correcciones': _aprend_correcciones(20)})
    except Exception as e:
        print(f"[ERROR] companero_aprendizajes: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/companero/aprendizajes', methods=['POST'])
@admin_required
def api_companero_aprendizajes_nueva():
    regla = str((request.get_json(silent=True) or {}).get('regla') or '').strip()
    if len(regla) < 4:
        return jsonify({'error': 'Escribí la regla'}), 400
    get_sb().table('wa_aprendizajes').insert({'regla': regla[:1000], 'origen': 'facundo'}).execute()
    return jsonify({'ok': True})

@app.route('/api/companero/aprendizajes/<int:aid>/olvidar', methods=['POST'])
@admin_required
def api_companero_aprendizajes_olvidar(aid):
    get_sb().table('wa_aprendizajes').update({'activo': False}).eq('id', aid).execute()
    return jsonify({'ok': True})

@app.route('/api/companero/enviar', methods=['POST'])
@admin_required
def api_companero_enviar():
    """Enviar un borrador de la Charla: queda aprobado directamente (lo aprobó Facundo al tocar Enviar)."""
    import uuid
    data = request.get_json(silent=True) or {}
    texto, err = _sug_texto_valido(data.get('texto'))
    if err:
        return jsonify({'error': err}), 400
    chat_id = str(data.get('chat_id') or '')
    sb = get_sb()
    u = (sb.table('wa_mensajes').select('chat_nombre,telefono').eq('chat_id', chat_id)
         .order('t', desc=True).limit(1).execute().data or [None])[0]
    if not u:
        return jsonify({'error': 'Chat desconocido'}), 400
    ahora = datetime.now(timezone.utc).isoformat()
    sb.table('wa_sugerencias').insert({'chat_id': chat_id, 'mensaje_id': 'charla-' + uuid.uuid4().hex,
        'chat_nombre': u['chat_nombre'] or u['telefono'], 'telefono': u['telefono'],
        'sugerencia': texto, 'texto_final': texto, 'nota': 'Desde la Charla',
        'estado': 'aprobada', 'aprobado_en': ahora}).execute()
    return jsonify({'ok': True})

# Lado extensión (token, igual que la ingesta)

def _wa_token_ok():
    import hmac
    auth = request.headers.get('Authorization', '')
    token = auth[7:] if auth.startswith('Bearer ') else ''
    return bool(COMPANERO_TOKEN) and hmac.compare_digest(token, COMPANERO_TOKEN)

@app.route('/api/wa/salida', methods=['GET'])
@limiter.limit("60 per minute")
def api_wa_salida():
    if not _wa_token_ok():
        return jsonify({'error': 'No autorizado'}), 401
    try:
        sb = get_sb()
        limite = (datetime.now(timezone.utc) - timedelta(minutes=APROBADA_VENCE_MIN)).isoformat()
        sb.table('wa_sugerencias').update({'estado': 'vencida'}).eq('estado', 'aprobada').lt('aprobado_en', limite).execute()
        aprob = (sb.table('wa_sugerencias').select('id,chat_id,texto_final').eq('estado', 'aprobada')
                 .order('aprobado_en').limit(5).execute().data or [])
        salida = []
        for s in aprob:   # tomarla de forma atómica: solo si sigue 'aprobada'
            tom = (sb.table('wa_sugerencias').update({'estado': 'enviando'})
                   .eq('id', s['id']).eq('estado', 'aprobada').execute().data)
            if tom:
                salida.append({'id': s['id'], 'chat_id': s['chat_id'], 'texto': s['texto_final']})
        return jsonify({'enviar': salida})
    except Exception as e:
        print(f"[ERROR] wa_salida: {e}")
        return jsonify({'error': 'Error interno del servidor'}), 500

@app.route('/api/wa/salida/<int:sid>', methods=['POST'])
@limiter.limit("60 per minute")
def api_wa_salida_resultado(sid):
    if not _wa_token_ok():
        return jsonify({'error': 'No autorizado'}), 401
    data = request.get_json(silent=True) or {}
    upd = ({'estado': 'enviada', 'enviado_en': datetime.now(timezone.utc).isoformat(),
            'wa_msg_id': str(data.get('wa_msg_id') or '')[:200] or None}
           if data.get('ok') else {'estado': 'error', 'error': str(data.get('error') or 'desconocido')[:500]})
    get_sb().table('wa_sugerencias').update(upd).eq('id', sid).eq('estado', 'enviando').execute()
    return jsonify({'ok': True})

# ── Rutas estáticas ────────────────────────────────────────────────────────────

@app.route('/', methods=['GET'])
def serve_app():
    return render_template('index.html')

@app.route('/tienda/')
def serve_tienda():
    return send_from_directory(FEDAFAR_APP_DIR, 'index.html')

@app.route('/tienda/<path:path>')
def serve_tienda_static(path):
    return send_from_directory(FEDAFAR_APP_DIR, path)

@app.route('/api/productos', methods=['GET'])
@login_required
def get_productos():
    tipo = current_user.tipo_precio
    prods = parse_price_list(tipo)
    return jsonify(prods)

# ── VENTA INF (ventas informales + consumo personal) ───────────────────────────

import math

def _redondear_venta_inf(precio):
    """Redondea hacia arriba (solo modo venta). Productos baratos (< $100, ej.
    agujas/jeringas) redondean al proximo peso entero para no duplicar/triplicar
    el precio; de $100 en adelante, al proximo multiplo de 50 como siempre.
    15.91 -> 16, 55.26 -> 56, 589 -> 600, 230 -> 250, 601 -> 650."""
    p = float(precio or 0)
    if p <= 0:
        return 0.0
    if p < 100:
        return float(math.ceil(p))
    return float(math.ceil(p / 50.0) * 50)

def _productos_venta_inf():
    """{name: {name, lab, contado, costo, stock}} de los productos con stock."""
    prods = parse_price_list('jefe', incluir_costo=True)
    return {p['name']: {
        'name':    p['name'],
        'lab':     p.get('lab', ''),
        'contado': p.get('price_contado', p.get('price')),
        'costo':   p.get('costo'),
        'stock':   p.get('stock'),
    } for p in prods}

@app.route('/api/venta-inf/productos', methods=['GET'])
@login_required
def api_venta_inf_productos():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    return jsonify(list(_productos_venta_inf().values()))

@app.route('/api/venta-inf', methods=['POST'])
@login_required
def api_venta_inf_crear():
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    data = request.get_json() or {}
    tipo = data.get('tipo')  # 'venta' | 'consumo'
    if tipo not in ('venta', 'consumo'):
        return jsonify({'error': 'Tipo inválido'}), 400
    pedidos = data.get('items') or []
    if not pedidos:
        return jsonify({'error': 'Sin productos'}), 400
    # Nombre del cliente: opcional, solo para identificar la venta. Vacío = no
    # se guarda nada (se ve igual que antes).
    cliente_nombre = (data.get('cliente_nombre') or '').strip()[:80] or None

    cat = _productos_venta_inf()
    items, total = [], 0.0
    for it in pedidos:
        nombre = (it.get('name') or '').strip()
        try:
            cant = float(it.get('cantidad') or 0)
        except (ValueError, TypeError):
            cant = 0
        if not nombre or cant <= 0 or nombre not in cat:
            continue
        # Precio: si el usuario lo edito a mano (precio_unit valido) se respeta;
        # si no, se calcula del catalogo. Consumo = costo; Venta = contado
        # redondeado hacia arriba al proximo multiplo de 50 (sin centavos).
        precio_manual = it.get('precio_unit')
        try:
            precio_manual = float(precio_manual)
        except (ValueError, TypeError):
            precio_manual = None
        if precio_manual is not None and precio_manual > 0:
            precio = precio_manual
        elif tipo == 'consumo':
            precio = float(cat[nombre]['costo'] or 0)
        else:
            precio = _redondear_venta_inf(float(cat[nombre]['contado'] or 0))
        sub = round(precio * cant, 2)
        total += sub
        items.append({'name': nombre, 'lab': cat[nombre]['lab'],
                      'cantidad': cant, 'precio_unit': precio, 'subtotal': sub})
    if not items:
        return jsonify({'error': 'Ningún producto válido'}), 400

    try:
        sb = get_sb()
        res = sb.table('ventas_inf').insert({
            'tipo':            tipo,
            'empleado_id':     current_user.id,
            'empleado_nombre': current_user.nombre,
            'cliente_nombre':  cliente_nombre,
            'items':           items,
            'total':           round(total, 2),
            'creado_en':       datetime.now(timezone.utc).isoformat(),
        }).execute()
        return jsonify({'ok': True, 'id': res.data[0]['id'], 'total': round(total, 2)}), 201
    except Exception as e:
        print(f"[ERROR venta-inf] {e}")
        return jsonify({'error': 'No se pudo guardar'}), 500

@app.route('/api/venta-inf/<id>/hoja', methods=['GET'])
@login_required
def api_venta_inf_hoja(id):
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb  = get_sb()
        v   = sb.table('ventas_inf').select('*').eq('id', id).single().execute().data
        if not v:
            return jsonify({'error': 'No encontrada'}), 404
        from venta_inf_reporte import generar_hoja
        from flask import Response
        pdf = generar_hoja(v)
        return Response(pdf, mimetype='application/pdf',
                        headers={'Content-Disposition': f'attachment; filename="venta_{id}.pdf"'})
    except Exception as e:
        print(f"[ERROR venta-inf hoja] {e}")
        return jsonify({'error': 'No se pudo generar la hoja'}), 500

@app.route('/api/venta-inf/reporte', methods=['GET'])
@login_required
def api_venta_inf_reporte():
    """Reporte diario de VENTA INF. ?fecha=YYYY-MM-DD (default hoy, hora AR).
    ?fmt=json para el resumen en pantalla; sin fmt devuelve el PDF."""
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    from datetime import timedelta
    ar = timezone(timedelta(hours=-3))  # Argentina, sin horario de verano
    fecha_str = (request.args.get('fecha') or '').strip()
    try:
        dia = datetime.strptime(fecha_str, '%Y-%m-%d').date() if fecha_str \
            else datetime.now(ar).date()
    except ValueError:
        return jsonify({'error': 'Fecha inválida'}), 400
    # Rango del día en hora AR, convertido a UTC para la consulta
    desde = datetime.combine(dia, datetime.min.time(), tzinfo=ar).astimezone(timezone.utc)
    hasta = desde + timedelta(days=1)
    try:
        sb = get_sb()
        ventas = sb.table('ventas_inf').select('*') \
            .gte('creado_en', desde.isoformat()) \
            .lt('creado_en', hasta.isoformat()) \
            .order('creado_en').execute().data or []
    except Exception as e:
        print(f"[ERROR venta-inf reporte] {e}")
        return jsonify({'error': 'No se pudo consultar'}), 500

    # Pasar creado_en a hora AR para que las horas mostradas sean locales
    for v in ventas:
        try:
            dt = datetime.fromisoformat(str(v['creado_en']).replace('Z', '+00:00'))
            v['creado_en'] = dt.astimezone(ar).isoformat()
        except Exception:
            pass

    if request.args.get('fmt') == 'json':
        from venta_inf_reporte import agregar_items
        va, ca, ta = agregar_items(ventas, ('venta',)), agregar_items(ventas, ('consumo',)), agregar_items(ventas)
        agregado = [{
            'name': nombre,
            'venta': round(va.get(nombre, {}).get('cantidad', 0), 2),
            'consumo': round(ca.get(nombre, {}).get('cantidad', 0), 2),
            'total': round(ta[nombre]['cantidad'], 2),
        } for nombre in sorted(ta)]

        def _sum(t):
            g = [v for v in ventas if v.get('tipo') == t]
            return {'cant': len(g), 'total': round(sum(float(v.get('total') or 0) for v in g), 2)}
        # El detalle (qué productos tiene cada venta/consumo) solo lo ven jefe/admin.
        es_jefe = current_user.tipo_precio in ('jefe', 'admin')
        return jsonify({
            'fecha': dia.isoformat(),
            'venta': _sum('venta'),
            'consumo': _sum('consumo'),
            'total': round(sum(float(v.get('total') or 0) for v in ventas), 2),
            'puede_ver_detalle': es_jefe,
            'items': [{'id': v['id'], 'tipo': v['tipo'], 'hora': str(v.get('creado_en') or '')[11:16],
                       'empleado': v.get('empleado_nombre', ''), 'cliente': v.get('cliente_nombre') or '',
                       'total': v.get('total'),
                       'detalle': (v.get('items') or []) if es_jefe else None} for v in ventas],
            'agregado': agregado,
        })

    from venta_inf_reporte import generar_reporte_dia
    from flask import Response
    pdf = generar_reporte_dia(dia.isoformat(), ventas)
    return Response(pdf, mimetype='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="venta_inf_{dia.isoformat()}.pdf"'})

@app.route('/api/venta-inf/pendientes', methods=['GET'])
@login_required
def api_venta_inf_pendientes():
    """Productos que quedaron pendientes de impactar en stock (no había stock
    suficiente en los lotes al egresar). Se alertan en la sección VENTA INF."""
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb = get_sb()
        filas = sb.table('stock_pendiente').select('*') \
            .eq('resuelto', False).order('fecha', desc=True).execute().data or []
        return jsonify({'pendientes': filas, 'total': len(filas)})
    except Exception as e:
        print(f"[ERROR venta-inf pendientes] {e}")
        return jsonify({'error': 'No se pudo consultar'}), 500

@app.route('/api/venta-inf/pendientes/<id>/resolver', methods=['POST'])
@login_required
def api_venta_inf_pendiente_resolver(id):
    """Marca un pendiente como resuelto (ya se egresó a mano o se repuso stock)."""
    if not _es_empleado_interno():
        return jsonify({'error': 'No autorizado'}), 403
    try:
        sb = get_sb()
        sb.table('stock_pendiente').update({
            'resuelto':     True,
            'resuelto_en':  datetime.now(timezone.utc).isoformat(),
            'resuelto_por': current_user.nombre,
        }).eq('id', id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        print(f"[ERROR resolver pendiente] {e}")
        return jsonify({'error': 'No se pudo actualizar'}), 500

# ── Licitaciones ──────────────────────────────────────────────────────────────

@app.route('/api/admin/licitaciones', methods=['GET'])
@admin_required
def api_admin_licitaciones_list():
    try:
        sb  = get_sb()
        res  = sb.table('licitaciones').select('*').order('fecha_scraping', desc=True).limit(300).execute()
        lics = res.data or []
        # Marcar cuáles ya están en el pipeline (CRM) para no duplicarlas en la bandeja
        crm    = sb.table('licitaciones_crm').select('licitacion_id').execute().data or []
        en_crm = {str(c['licitacion_id']) for c in crm}
        for l in lics:
            l['en_crm'] = str(l.get('id')) in en_crm
        return jsonify(lics)
    except Exception as e:
        print(f"[ERROR] {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/marcar-vistas', methods=['PATCH'])
@admin_required
def api_admin_licitaciones_marcar_vistas():
    try:
        sb = get_sb()
        sb.table('licitaciones').update({'notificado': True}).eq('notificado', False).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/sync', methods=['POST'])
@admin_required
def api_admin_licitaciones_sync():
    try:
        import sys
        for mod in ('licitaciones_scraper', 'ips_scraper'):
            if mod in sys.modules:
                del sys.modules[mod]
        from licitaciones_scraper import run_scraper as run_saltacompra
        from ips_scraper import run_scraper as run_ips
        total = run_saltacompra() + run_ips()
        return jsonify({'ok': True, 'guardadas': total})
    except Exception as e:
        print(f"[ERROR sync licitaciones] {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/limpiar-descartadas', methods=['POST'])
@admin_required
def api_admin_licitaciones_limpiar_descartadas():
    """Borra definitivamente las licitaciones descartadas (NO_APLICA) más viejas
    que `dias` (default 30). No toca las del pipeline (CRM). El umbral evita
    borrar algo que siga abierto en la fuente (se re-importaría a la bandeja)."""
    data = request.get_json() or {}
    try:
        dias = int(data.get('dias', 15))
    except (ValueError, TypeError):
        dias = 15
    if dias < 1:
        dias = 15
    try:
        from limpiar_descartadas import limpiar
        borradas = limpiar(get_sb(), dias)
        return jsonify({'ok': True, 'borradas': borradas})
    except Exception as e:
        print(f"[ERROR limpiar descartadas] {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/<id>/clasificar', methods=['PATCH'])
@admin_required
def api_admin_licitaciones_clasificar(id):
    data = request.get_json() or {}
    clasificacion = data.get('clasificacion')
    if clasificacion not in ('APLICA', 'REVISAR', 'NO_APLICA'):
        return jsonify({'error': 'Clasificación inválida'}), 400
    try:
        sb = get_sb()
        sb.table('licitaciones').update({'clasificacion': clasificacion}).eq('id', id).execute()
        # Si se descarta, sacarla también del pipeline (no dejar card fantasma)
        if clasificacion == 'NO_APLICA':
            sb.table('licitaciones_crm').delete().eq('licitacion_id', str(id)).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/<id>/reanalizar', methods=['POST'])
@admin_required
def api_admin_licitaciones_reanalizar(id):
    try:
        import sys, json as _json
        for mod in ('licitaciones_scraper',):
            if mod in sys.modules:
                del sys.modules[mod]
        from licitaciones_scraper import clasificar as _clasificar
        sb  = get_sb()
        row = sb.table('licitaciones').select('*').eq('id', id).single().execute()
        if not row.data:
            return jsonify({'error': 'No encontrada'}), 404
        fila = {
            'objeto':         row.data.get('objeto', ''),
            'organismo':      row.data.get('organismo', ''),
            'estado':         row.data.get('estado', ''),
            'fecha_apertura': row.data.get('fecha_apertura', ''),
        }
        analisis = _clasificar(fila)
        sb.table('licitaciones').update({
            'clasificacion':        analisis.get('clasificacion', 'REVISAR'),
            'analisis':             f"{analisis.get('rubro','')} — {analisis.get('analisis','')}",
            'productos_detectados': _json.dumps(analisis.get('productos', []), ensure_ascii=False),
        }).eq('id', id).execute()
        return jsonify({'ok': True, 'analisis': analisis})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/licitaciones/importar', methods=['POST'])
@admin_required
def api_admin_licitaciones_importar():
    """Parsea archivos adjuntos de email (PDF/DOCX/XLSX) con Claude y devuelve datos extraídos."""
    try:
        import base64, io, re as _re, json as _json
        import anthropic as _anthropic

        files = request.files.getlist('archivos')
        if not files or all(f.filename == '' for f in files):
            return jsonify({'error': 'No se recibieron archivos'}), 400

        ANTHROPIC_KEY = os.environ.get('ANTHROPIC_API_KEY', '')
        if not ANTHROPIC_KEY:
            return jsonify({'error': 'ANTHROPIC_API_KEY no configurada'}), 500

        client = _anthropic.Anthropic(api_key=ANTHROPIC_KEY)
        partes_texto = []
        pdfs_content = []

        for f in files:
            nombre = f.filename or ''
            ext    = nombre.lower().rsplit('.', 1)[-1] if '.' in nombre else ''
            raw    = f.read()

            if ext == 'pdf':
                b64 = base64.standard_b64encode(raw).decode('utf-8')
                pdfs_content.append({
                    'type': 'document',
                    'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': b64},
                    'title': nombre,
                })
            elif ext == 'docx':
                try:
                    from docx import Document as _Document
                    doc  = _Document(io.BytesIO(raw))
                    texto = '\n'.join(p.text for p in doc.paragraphs if p.text.strip())
                    partes_texto.append(f'[{nombre}]\n{texto}')
                except Exception as ex:
                    partes_texto.append(f'[{nombre}] (error al leer: {ex})')
            elif ext in ('xlsx', 'xls'):
                try:
                    import openpyxl as _xl
                    wb    = _xl.load_workbook(io.BytesIO(raw), data_only=True)
                    lineas = []
                    for sheet in wb.worksheets:
                        for row in sheet.iter_rows(values_only=True):
                            fila_txt = ' | '.join(str(c) for c in row if c is not None)
                            if fila_txt.strip():
                                lineas.append(fila_txt)
                    partes_texto.append(f'[{nombre}]\n' + '\n'.join(lineas[:300]))
                except Exception as ex:
                    partes_texto.append(f'[{nombre}] (error al leer: {ex})')
            else:
                try:
                    partes_texto.append(f'[{nombre}]\n' + raw.decode('utf-8', errors='replace'))
                except Exception:
                    pass

        prompt = (
            'Sos experto en licitaciones públicas argentinas. '
            'FEDAFAR es una droguería mayorista de Salta que vende medicamentos, '
            'insumos médicos, descartables y reactivos a farmacias y hospitales.\n\n'
            'Analizá el contenido de los documentos adjuntos de una licitación/solicitud '
            'de cotización recibida por email y extraé la información estructurada.\n\n'
        )
        if partes_texto:
            prompt += 'CONTENIDO DE ARCHIVOS:\n' + '\n\n'.join(partes_texto)[:8000] + '\n\n'

        prompt += (
            'Respondé SOLO con este JSON (sin markdown):\n'
            '{\n'
            '  "numero_proceso": "número o código de la licitación, o vacío",\n'
            '  "objeto": "descripción del objeto de la contratación (máx 500 chars)",\n'
            '  "organismo": "nombre del organismo/entidad licitante (máx 200 chars)",\n'
            '  "fecha_apertura": "fecha de apertura o vencimiento como texto, o vacío",\n'
            '  "estado": "estado de la licitación o Por cotizar",\n'
            '  "clasificacion": "APLICA / REVISAR / NO_APLICA",\n'
            '  "rubro": "categoría breve (máx 40 chars)",\n'
            '  "analisis": "análisis de relevancia para FEDAFAR (máx 120 chars)",\n'
            '  "productos": ["medicamentos/insumos explícitamente mencionados"],\n'
            '  "items_detalle": [{"descripcion":"...","cantidad":"...","unidad":"..."}]\n'
            '}\n\n'
            'APLICA = medicamentos, insumos médicos, reactivos, descartables\n'
            'REVISAR = posiblemente relevante (equipamiento, servicios hospitalarios)\n'
            'NO_APLICA = sin relación con droguería\n'
            'items_detalle: extraé TODOS los renglones con cantidad y unidad (hasta 50). '
            'Array vacío si no hay detalle de ítems.'
        )

        content = pdfs_content + [{'type': 'text', 'text': prompt}]
        resp = client.messages.create(
            model='claude-haiku-4-5-20251001',
            max_tokens=2000,
            messages=[{'role': 'user', 'content': content}]
        )
        text = resp.content[0].text.strip()
        text = _re.sub(r'^```json?\s*', '', text)
        text = _re.sub(r'\s*```$', '', text)
        datos = _json.loads(text)
        return jsonify({'ok': True, 'datos': datos})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/licitaciones/guardar-importada', methods=['POST'])
@admin_required
def api_admin_licitaciones_guardar_importada():
    """Guarda en DB una licitación importada manualmente desde email."""
    try:
        import json as _json
        from datetime import datetime, timezone
        data = request.get_json() or {}
        sb   = get_sb()

        clasificacion = data.get('clasificacion', 'REVISAR')
        record = {
            'numero_proceso':       (data.get('numero_proceso') or '')[:100],
            'objeto':               (data.get('objeto') or '')[:500],
            'organismo':            (data.get('organismo') or '')[:200],
            'fecha_apertura':       (data.get('fecha_apertura') or '')[:50],
            'estado':               (data.get('estado') or 'Por cotizar')[:50],
            'clasificacion':        clasificacion,
            'analisis':             (f"{data.get('rubro','')} — {data.get('analisis','')}").strip(' —')[:200],
            'productos_detectados': _json.dumps(data.get('productos', []), ensure_ascii=False),
            'items_detalle':        _json.dumps(data.get('items_detalle', []), ensure_ascii=False),
            'url':                  'email',
            'fuente':               'email',
            'fecha_scraping':       datetime.now(timezone.utc).isoformat(),
            'notificado':           True,
        }
        res    = sb.table('licitaciones').insert(record).execute()
        lic_id = res.data[0]['id']

        if clasificacion == 'APLICA':
            existing = sb.table('licitaciones_crm').select('id').eq('licitacion_id', str(lic_id)).execute().data
            if not existing:
                sb.table('licitaciones_crm').insert({
                    'licitacion_id': str(lic_id),
                    'estado':        'identificada',
                    'notas':         ''
                }).execute()

        return jsonify({'ok': True, 'id': str(lic_id)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/licitaciones/<id>/analizar', methods=['POST'])
@admin_required
def api_admin_licitaciones_analizar(id):
    try:
        import json as _json
        from agente_analisis import analizar_licitacion, buscar_lecciones
        sb  = get_sb()
        row = sb.table('licitaciones').select('*').eq('id', id).single().execute().data
        if not row:
            return jsonify({'error': 'No encontrada'}), 404
        try:
            items = _json.loads(row.get('items_detalle') or '[]')
        except Exception:
            items = []
        if not items:
            return jsonify({'error': 'Esta licitación todavía no tiene items extraídos del pliego.'}), 400

        productos = parse_price_list('contado')
        lecciones = buscar_lecciones(sb, items, row.get('objeto', ''), excluir_lic_id=id)
        analisis  = analizar_licitacion(row.get('objeto', ''), row.get('organismo', ''),
                                        items, productos, lecciones=lecciones)
        return jsonify({'ok': True, 'analisis': analisis})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/productos-nombres', methods=['GET'])
@admin_required
def api_admin_productos_nombres():
    try:
        prods = parse_price_list('contado')
        return jsonify([p['name'] for p in prods])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── CRM Licitaciones ───────────────────────────────────────────────────────────

@app.route('/api/admin/ips-pliego')
@admin_required
def api_admin_ips_pliego():
    url = request.args.get('url', '')
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ''
    if not (host == 'ipssalta.gov.ar' or host.endswith('.ipssalta.gov.ar')):
        return '<html><body><p>URL inválida</p></body></html>', 400, {'Content-Type': 'text/html'}
    try:
        import sys
        if 'ips_scraper' in sys.modules:
            del sys.modules['ips_scraper']
        from ips_scraper import hacer_login
        s, _ = hacer_login()
        r = s.get(url, timeout=20)
        html = r.text
        base_tag = '<base href="https://www.ipssalta.gov.ar/Cotizaciones/Proveedor/">'
        # Suprimir alerts de IPS (ej. "solicitud no encontrada") y notificar al padre
        intercept = """<script>
window.alert = function(msg) {
    window.parent.postMessage({type:'ips-alert', msg: msg}, '*');
};
</script>"""
        inject = base_tag + intercept
        html = html.replace('<head>', f'<head>{inject}', 1) if '<head>' in html else inject + html
        return html, 200, {'Content-Type': 'text/html; charset=utf-8'}
    except Exception as e:
        print(f"[ERROR ips-pliego] {e}")
        return '<html><body style="font-family:sans-serif;padding:20px"><b>Error al cargar pliego IPS.</b> Reintentá en unos segundos.</body></html>', 500, {'Content-Type': 'text/html'}

@app.route('/api/admin/crm/sync-aplicas', methods=['POST'])
@admin_required
def api_admin_crm_sync_aplicas():
    try:
        sb      = get_sb()
        aplicas = sb.table('licitaciones').select('id').eq('clasificacion', 'APLICA').execute().data or []
        existing = sb.table('licitaciones_crm').select('licitacion_id').execute().data or []
        existing_ids = {e['licitacion_id'] for e in existing}
        added = 0
        for a in aplicas:
            lic_id = str(a['id'])
            if lic_id not in existing_ids:
                sb.table('licitaciones_crm').insert({
                    'licitacion_id': lic_id, 'estado': 'identificada', 'notas': ''
                }).execute()
                added += 1
        return jsonify({'ok': True, 'agregadas': added})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/crm', methods=['GET'])
@admin_required
def api_admin_crm_list():
    try:
        sb  = get_sb()
        crm = sb.table('licitaciones_crm').select('*').order('actualizado_en', desc=True).execute().data or []
        if not crm:
            return jsonify([])
        lic_ids = list({e['licitacion_id'] for e in crm})
        lics    = sb.table('licitaciones').select('id,objeto,organismo,fecha_apertura,url,productos_detectados,items_detalle,fuente,numero_proceso').in_('id', lic_ids).execute().data or []
        lic_map = {l['id']: l for l in lics}
        return jsonify([{**e, 'licitacion': lic_map.get(e['licitacion_id'], {})} for e in crm])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/crm', methods=['POST'])
@admin_required
def api_admin_crm_add():
    data   = request.get_json() or {}
    lic_id = data.get('licitacion_id')
    if not lic_id:
        return jsonify({'error': 'licitacion_id requerido'}), 400
    try:
        sb       = get_sb()
        existing = sb.table('licitaciones_crm').select('id').eq('licitacion_id', lic_id).execute().data
        if existing:
            return jsonify({'ok': True, 'id': existing[0]['id'], 'ya_existia': True})
        res = sb.table('licitaciones_crm').insert({'licitacion_id': lic_id, 'estado': 'identificada', 'notas': ''}).execute()
        return jsonify({'ok': True, 'id': res.data[0]['id']})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/crm/<crm_id>/estado', methods=['PATCH'])
@admin_required
def api_admin_crm_estado(crm_id):
    data   = request.get_json() or {}
    estado = data.get('estado')
    if estado not in ('identificada', 'cotizando', 'presentada', 'ganada', 'perdida'):
        return jsonify({'error': 'Estado inválido'}), 400
    try:
        sb = get_sb()
        sb.table('licitaciones_crm').update({'estado': estado}).eq('id', crm_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/crm/<crm_id>/notas', methods=['PATCH'])
@admin_required
def api_admin_crm_notas(crm_id):
    from datetime import datetime, timezone
    data = request.get_json() or {}
    try:
        sb = get_sb()
        sb.table('licitaciones_crm').update({'notas': data.get('notas', ''), 'actualizado_en': datetime.now(timezone.utc).isoformat()}).eq('id', crm_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/crm/<crm_id>', methods=['DELETE'])
@admin_required
def api_admin_crm_delete(crm_id):
    try:
        sb = get_sb()
        sb.table('licitaciones_crm').delete().eq('id', crm_id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── Intercambios de mercadería ─────────────────────────────────────────────────

def _jefe_o_admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get('is_admin'):
            return f(*args, **kwargs)
        if not current_user.is_authenticated:
            return jsonify({'error': 'No autenticado'}), 401
        if current_user.tipo_precio not in ('jefe', 'jefe_deposito', 'farmaceutico', 'admin'):
            return jsonify({'error': 'Sin permiso'}), 403
        return f(*args, **kwargs)
    return decorated

@app.route('/api/intercambios', methods=['GET'])
@_jefe_o_admin_required
def api_intercambios_list():
    try:
        from datetime import datetime, timezone
        sb   = get_sb()
        res  = sb.table('prestamos_externos').select('*').order('creado_en', desc=True).limit(200).execute()
        items = res.data or []
        # Cargar devoluciones de cada intercambio
        if items:
            ids  = [i['id'] for i in items]
            devs = sb.table('intercambios_devoluciones').select('*').in_('intercambio_id', ids).order('creado_en').execute()
            devs_map = {}
            for d in (devs.data or []):
                devs_map.setdefault(d['intercambio_id'], []).append(d)
            for item in items:
                item['devoluciones'] = devs_map.get(item['id'], [])
        return jsonify(items)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/intercambios/pendientes-count', methods=['GET'])
@_jefe_o_admin_required
def api_intercambios_count():
    try:
        sb  = get_sb()
        res = sb.table('prestamos_externos').select('id').neq('estado', 'completo').execute()
        return jsonify({'count': len(res.data or [])})
    except Exception as e:
        return jsonify({'count': 0})

@app.route('/api/intercambios', methods=['POST'])
@_jefe_o_admin_required
def api_intercambios_crear():
    data    = request.get_json() or {}
    tipo    = data.get('tipo', '').strip()
    entidad = data.get('entidad', '').strip()
    producto= data.get('producto', '').strip()
    cantidad= data.get('cantidad', '').strip()
    notas   = data.get('notas', '').strip()

    if not tipo or not entidad or not producto or not cantidad:
        return jsonify({'error': 'Faltan campos obligatorios'}), 400
    if tipo not in ('prestamos_a', 'nos_prestaron'):
        return jsonify({'error': 'Tipo inválido'}), 400
    try:
        cantidad_num = float(cantidad)
        if cantidad_num <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({'error': 'La cantidad debe ser un número mayor a 0'}), 400

    try:
        from datetime import datetime, timezone, date
        sb = get_sb()
        sb.table('prestamos_externos').insert({
            'tipo':       tipo,
            'entidad':    entidad,
            'producto':   producto,
            'cantidad':   cantidad_num,
            'notas':      notas or None,
            'creado_por': current_user.nombre if current_user.is_authenticated else 'Admin',
            'fecha':      date.today().isoformat(),
            'devuelto':   False,
            'estado':     'pendiente',
            'creado_en':  datetime.now(timezone.utc).isoformat(),
        }).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/intercambios/voz', methods=['POST'])
@login_required
def api_intercambios_voz():
    """Piloto (perfil jefe): recibe un audio, lo transcribe (Groq Whisper) e
    interpreta (Claude) para PRE-LLENAR el formulario de Intercambios. No guarda
    nada: devuelve lo interpretado para que el usuario revise y confirme."""
    if current_user.tipo_precio not in ('jefe', 'admin'):
        return jsonify({'error': 'Función en piloto (solo perfil jefe)'}), 403
    audio = request.files.get('audio')
    if not audio:
        return jsonify({'error': 'No llegó el audio'}), 400
    try:
        from voz_intercambios import transcribir, interpretar, buscar_candidatos
        audio_bytes = audio.read()
        if not audio_bytes:
            return jsonify({'error': 'Audio vacío'}), 400
        texto = transcribir(audio_bytes, audio.filename or 'audio.m4a')
        if not texto:
            return jsonify({'error': 'No se entendió el audio, probá de nuevo'}), 422
        campos = interpretar(texto)
        accion = campos.get('accion', 'crear')
        resp = {'ok': True, 'texto': texto, 'accion': accion, 'campos': campos}
        # Para devolver/corregir/borrar hay que ubicar el registro existente
        if accion in ('devolver', 'corregir', 'borrar'):
            resp['candidatos'] = buscar_candidatos(
                get_sb(), campos.get('entidad', ''), campos.get('producto', ''),
                solo_activos=(accion == 'devolver'))
        return jsonify(resp)
    except Exception as e:
        print(f"[ERROR intercambios voz] {e}")
        return jsonify({'error': 'No se pudo procesar el audio'}), 500

@app.route('/api/intercambios/<id>', methods=['PATCH'])
@_jefe_o_admin_required
def api_intercambios_editar(id):
    """Corrige campos de un intercambio (errores de carga)."""
    data = request.get_json() or {}
    update = {}
    if 'tipo' in data and data['tipo'] in ('prestamos_a', 'nos_prestaron'):
        update['tipo'] = data['tipo']
    for campo in ('entidad', 'producto', 'notas'):
        if campo in data:
            update[campo] = (data[campo] or '').strip() or None
    if 'cantidad' in data:
        try:
            update['cantidad'] = float(data['cantidad'])
        except (ValueError, TypeError):
            return jsonify({'error': 'Cantidad inválida'}), 400
    if not update:
        return jsonify({'error': 'Sin cambios'}), 400
    try:
        sb = get_sb()
        sb.table('prestamos_externos').update(update).eq('id', id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/intercambios/<id>/devolucion', methods=['POST'])
@_jefe_o_admin_required
def api_intercambios_devolucion(id):
    data     = request.get_json() or {}
    nota     = data.get('nota', '').strip()
    try:
        cantidad = float(data.get('cantidad', 0))
        if cantidad <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({'error': 'La cantidad debe ser un número mayor a 0'}), 400

    try:
        from datetime import datetime, timezone
        sb = get_sb()

        # Obtener intercambio y calcular pendiente
        item = sb.table('prestamos_externos').select('cantidad, estado').eq('id', id).single().execute()
        if not item.data:
            return jsonify({'error': 'Intercambio no encontrado'}), 404

        total = float(item.data['cantidad'] or 0)
        devs  = sb.table('intercambios_devoluciones').select('cantidad').eq('intercambio_id', id).execute()
        ya_devuelto = sum(float(d['cantidad'] or 0) for d in (devs.data or []))
        pendiente   = total - ya_devuelto

        if cantidad > pendiente + 0.001:
            return jsonify({'error': f'Solo quedan {pendiente:g} unidades pendientes'}), 400

        sb.table('intercambios_devoluciones').insert({
            'intercambio_id': id,
            'cantidad':       cantidad,
            'nota':           nota or None,
            'registrado_por': current_user.nombre if current_user.is_authenticated else 'Admin',
            'creado_en':      datetime.now(timezone.utc).isoformat(),
        }).execute()

        nuevo_devuelto = ya_devuelto + cantidad
        if nuevo_devuelto >= total - 0.001:
            nuevo_estado = 'completo'
            completo     = True
        else:
            nuevo_estado = 'parcial'
            completo     = False

        sb.table('prestamos_externos').update({
            'estado':   nuevo_estado,
            'devuelto': completo,
        }).eq('id', id).execute()

        return jsonify({'ok': True, 'estado': nuevo_estado, 'pendiente': total - nuevo_devuelto})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/intercambios/<id>', methods=['DELETE'])
@_jefe_o_admin_required
def api_intercambios_borrar(id):
    try:
        sb = get_sb()
        # Borrar primero las devoluciones asociadas (integridad)
        sb.table('intercambios_devoluciones').delete().eq('intercambio_id', id).execute()
        sb.table('prestamos_externos').delete().eq('id', id).execute()
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── Precalentado del catalogo ─────────────────────────────────────────────────
# Armar el catalogo lleva unos segundos (leer el Excel, traer el stock, matchear).
# Si el primer cliente que entra despues de un arranque en frio es el que paga
# ese costo, la app "tarda muchisimo en mostrar el catalogo". Lo armamos en
# segundo plano al arrancar, asi el cache ya esta listo cuando entra alguien.
_precalentado_info = {'estado': 'no arrancado', 'detalle': ''}

def _precalentar_catalogo():
    import time as _t
    _precalentado_info['estado'] = 'corriendo'
    t0 = _t.time()
    try:
        n = 0
        for tipo in ('contado', 'cta-cte'):
            n = len(parse_price_list(tipo))
        _precalentado_info['estado']  = 'listo'
        _precalentado_info['detalle'] = f'{n} productos en {_t.time()-t0:.1f}s'
        print(f"Catalogo precalentado en cache: {_precalentado_info['detalle']}")
    except Exception as e:
        _precalentado_info['estado']  = 'error'
        _precalentado_info['detalle'] = f'{type(e).__name__}: {e}'
        print(f"No se pudo precalentar el catalogo: {e}")

# El hilo NO se puede lanzar al importar el modulo: gunicorn importa la app y
# despues forkea el worker, y los hilos no sobreviven al fork — el worker
# heredaba el estado "corriendo" sin ningun hilo vivo detras (verificado en
# produccion: se quedo asi mas de 8 minutos con el cache vacio). Se lanza en el
# primer request que atiende el worker, que si corre post-fork.
_precalentado_lanzado = False

@app.before_request
def _lanzar_precalentado():
    global _precalentado_lanzado
    if _precalentado_lanzado:
        return
    _precalentado_lanzado = True
    import threading
    threading.Thread(target=_precalentar_catalogo, daemon=True).start()


def _info_concurrencia():
    """Dice si el --threads del start command realmente tomo efecto.

    Render usa el start command del panel, que puede no ser el del Procfile ni
    el de render.yaml: hay que verificarlo, no suponerlo."""
    import threading
    # Con el worker gthread (que gunicorn usa al pasar --threads>1) aparecen
    # hilos del pool; con el worker sync por defecto solo esta MainThread.
    nombres = sorted({t.name.rstrip('0123456789-_ ') for t in threading.enumerate()})
    return {'hilos_vivos': threading.active_count(), 'nombres_de_hilos': nombres[:8]}


def _recursos_contenedor():
    """Lee los limites reales de CPU/RAM del contenedor (cgroups).

    Sirve para saber en que plan de Render corre el servicio sin depender de
    render.yaml, que puede estar desactualizado si el plan se cambio desde el
    panel. Render free = 0.1 CPU / 512 MB; Starter = 0.5 CPU / 512 MB."""
    out = {}
    try:
        # cgroup v2
        with open('/sys/fs/cgroup/cpu.max') as f:
            cuota, periodo = f.read().split()
        out['cpu'] = 'sin limite' if cuota == 'max' else round(int(cuota) / int(periodo), 3)
    except Exception:
        try:
            # cgroup v1
            with open('/sys/fs/cgroup/cpu/cpu.cfs_quota_us') as f:
                cuota = int(f.read().strip())
            with open('/sys/fs/cgroup/cpu/cpu.cfs_period_us') as f:
                periodo = int(f.read().strip())
            out['cpu'] = 'sin limite' if cuota <= 0 else round(cuota / periodo, 3)
        except Exception as e:
            out['cpu'] = f'no se pudo leer ({type(e).__name__})'
    for ruta in ('/sys/fs/cgroup/memory.max',
                 '/sys/fs/cgroup/memory/memory.limit_in_bytes'):
        try:
            with open(ruta) as f:
                v = f.read().strip()
            out['ram_mb'] = 'sin limite' if v == 'max' else round(int(v) / 1048576)
            break
        except Exception:
            continue
    out.setdefault('ram_mb', 'no se pudo leer')
    try:
        out['cpus_visibles'] = os.cpu_count()
    except Exception:
        pass
    return out


def _frescura_datos():
    """De cuando son los datos que esta sirviendo la app.

    Los precios salen SOLO de price_list.xlsx, un archivo del repo: lo que ve
    la farmacia es el ultimo push que salio bien. Si la cadena nocturna se
    corta, los precios se congelan sin que nadie se entere.

    No se puede usar el mtime del archivo: en Render es la fecha del deploy,
    no de cuando se genero el dato. El sello lo escribe sync_diario.bat
    (sync_estado.json) y viaja en el mismo commit que los archivos.
    """
    from datetime import datetime
    ruta = os.path.join(BASE_DIR, 'sync_estado.json')
    try:
        with open(ruta, encoding='utf-8') as f:
            sello = json.load(f)
        mt = datetime.fromisoformat(sello['sincronizado_en'])
        dias = (datetime.now(_AR) - mt).days
        return {'sincronizado_en': mt.strftime('%Y-%m-%d %H:%M'), 'dias': dias,
                'alerta': dias >= 2,
                'detalle': 'precios y stock al dia' if dias < 2 else
                           f'OJO: los precios son de hace {dias} dias'}
    except (OSError, ValueError, KeyError) as e:
        return {'error': f'{type(e).__name__}: sin sello de sync'}


@app.route('/api/health', methods=['GET'])
def api_health():
    """Endpoint liviano para el keepalive (evita que Render duerma el servicio)."""
    return jsonify({
        'ok': True,
        'catalogo_en_cache': len(_price_cache),
        'pid': os.getpid(),
        'commit': (os.getenv('RENDER_GIT_COMMIT') or 'local')[:8],
        'recursos': _recursos_contenedor(),
        'concurrencia': _info_concurrencia(),
        'en_render': EN_RENDER,
        'precalentado': _precalentado_info,
        'frescura_datos': _frescura_datos(),
    })


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    print(f"Iniciando API FEDAFAR en puerto {port}...")
    app.run(host='0.0.0.0', port=port, debug=False)
