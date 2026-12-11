let PRODUCTS    = [];
let cart        = JSON.parse(localStorage.getItem('fedafar_cart') || '[]');
let activeCategory = 'all';
let currentUser = null;  // { nombre, tipo_precio }

function _validarCarritoUsuario(userId) {
    const duenio = localStorage.getItem('fedafar_cart_owner');
    if (duenio && duenio !== String(userId)) {
        cart = [];
        localStorage.removeItem('fedafar_cart');
    }
    localStorage.setItem('fedafar_cart_owner', String(userId));
}

const BASE_URL = (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? 'http://127.0.0.1:5001'
    : '';

lucide.createIcons();

// ── Carga de librerias a demanda ───────────────────────────────────────────────
// chart.js (69 KB) y signature_pad se usaban en UN solo lugar cada uno (el
// grafico de camara de frio y la firma de documentos) pero se bajaban en el
// <head> en cada apertura de la app, bloqueando el renderizado. Ahora se piden
// recien cuando se abre esa pantalla.
const _scriptsCargados = {};
function cargarScript(url) {
    if (_scriptsCargados[url]) return _scriptsCargados[url];
    _scriptsCargados[url] = new Promise((resolve, reject) => {
        const el = document.createElement('script');
        el.src = url;
        el.onload = () => resolve();
        el.onerror = () => { delete _scriptsCargados[url]; reject(new Error('No se pudo cargar ' + url)); };
        document.head.appendChild(el);
    });
    return _scriptsCargados[url];
}
const CHARTJS_URL       = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js';
const SIGNATUREPAD_URL  = 'https://cdn.jsdelivr.net/npm/signature_pad@4.1.5/dist/signature_pad.umd.min.js';

// ── DOM ────────────────────────────────────────────────────────────────────────
const loginScreen     = document.getElementById('login-screen');
const appDiv          = document.getElementById('app');
const loginUsernameEl = document.getElementById('login-username');
const loginPasswordEl = document.getElementById('login-password');
const loginBtn        = document.getElementById('login-btn');
const loginError      = document.getElementById('login-error');
const logoutBtn       = document.getElementById('logout-btn');

const productGrid      = document.getElementById('product-grid');
const searchInput      = document.getElementById('product-search');
const cartBtn          = document.getElementById('cart-btn');
const closeCartBtn     = document.getElementById('close-cart');
const backToShopBtn    = document.getElementById('back-to-shop');
const cartModal        = document.getElementById('cart-modal');
const cartCount        = document.getElementById('cart-count');
const cartItemsContainer = document.getElementById('cart-items');
const totalPriceEl     = document.getElementById('total-price');
const sendOrderBtn     = document.getElementById('send-order');
const categoryPills    = document.querySelectorAll('.pill');

const cuentaBtn        = document.getElementById('cuenta-btn');
const cuentaModal      = document.getElementById('cuenta-modal');
const closeCuentaBtn   = document.getElementById('close-cuenta');
const cuentaBody       = document.getElementById('cuenta-body');
const cuentaSaldoTotal = document.getElementById('cuenta-saldo-total');

const todasCuentasBtn   = document.getElementById('todas-cuentas-btn');
const todasCuentasModal = document.getElementById('todas-cuentas-modal');
const closeTodasCuentas = document.getElementById('close-todas-cuentas');
const todasCuentasBody  = document.getElementById('todas-cuentas-body');
const adminPanelBtn     = document.getElementById('admin-panel-btn');

// Documentos
const docsBtn           = document.getElementById('docs-btn');
const docsModal         = document.getElementById('docs-modal');
const closeDocsBtn      = document.getElementById('close-docs');
const backFromDocs      = document.getElementById('back-from-docs');
const docsModalTitle    = document.getElementById('docs-modal-title');
const docsBody          = document.getElementById('docs-body');
const docsUploadSection = document.getElementById('docs-upload-section');
const docsEmpleadoSel   = document.getElementById('docs-empleado-sel');
const docsTipoSel       = document.getElementById('docs-tipo-sel');
const docsPeriodoInput  = document.getElementById('docs-periodo-input');
const docsFileInput     = document.getElementById('docs-file-input');
const docsFileName      = document.getElementById('docs-file-name');
const docsUploadBtn     = document.getElementById('docs-upload-btn');
const docsUploadMsg     = document.getElementById('docs-upload-msg');
// Faltantes
const faltantesBtn          = document.getElementById('faltantes-btn');
const faltantesModal        = document.getElementById('faltantes-modal');
const closeFaltantesBtn     = document.getElementById('close-faltantes');
const backFromFaltantesBtn  = document.getElementById('back-from-faltantes');
const faltantesBody         = document.getElementById('faltantes-body');
const faltantesFormSection  = document.getElementById('faltantes-form-section');
const faltanteProductoInput = document.getElementById('faltante-producto-input');
const faltanteNotaInput     = document.getElementById('faltante-nota-input');
const faltanteSubmitBtn     = document.getElementById('faltante-submit-btn');
const faltanteSubmitMsg     = document.getElementById('faltante-submit-msg');
const faltantesCount        = document.getElementById('faltantes-count');

const modoBtn = document.getElementById('modo-btn');

// Balance de Stock
const balanceBtn          = document.getElementById('balance-btn');
const balanceModal        = document.getElementById('balance-modal');
const closeBalanceBtn     = document.getElementById('close-balance');
const backFromBalanceBtn  = document.getElementById('back-from-balance');
const balanceProductoInput = document.getElementById('balance-producto-input');
const balanceStockSistema = document.getElementById('balance-stock-sistema');
const balanceStockReal    = document.getElementById('balance-stock-real');
const balanceDiferencia   = document.getElementById('balance-diferencia');
const balanceSubmitBtn    = document.getElementById('balance-submit-btn');
const balanceSubmitMsg    = document.getElementById('balance-submit-msg');
const balanceBody         = document.getElementById('balance-body');

// Firma
const firmaModal        = document.getElementById('firma-modal');
const closeFirmaBtn     = document.getElementById('close-firma');
const firmaDocNombre    = document.getElementById('firma-doc-nombre');
const firmaLimpiarBtn   = document.getElementById('firma-limpiar-btn');
const firmaConfirmarBtn = document.getElementById('firma-confirmar-btn');
const firmaMsgEl        = document.getElementById('firma-msg');

// ── Auth ───────────────────────────────────────────────────────────────────────

async function checkSession() {
    try {
        const res = await fetch(`${BASE_URL}/api/me`, { credentials: 'include' });
        if (res.ok) {
            const data = await res.json();
            if (data.authenticated) {
                currentUser = data;
                _validarCarritoUsuario(data.id);
                showApp();
                return;
            }
        }
    } catch (e) {}
    showLogin();
}

function showLogin() {
    loginScreen.classList.remove('hidden');
    appDiv.classList.add('hidden');
}

function showApp() {
    loginScreen.classList.add('hidden');
    appDiv.classList.remove('hidden');
    showPriceBadge();

    const tipo = currentUser?.tipo_precio;

    // Carrito: visible para cliente, jefe, admin — oculto para empleado/farmaceutico/jefe_deposito
    if (tipo === 'empleado' || tipo === 'farmaceutico' || tipo === 'jefe_deposito') {
        cartBtn.classList.add('hidden');
    } else {
        cartBtn.classList.remove('hidden');
    }

    // Mi Cuenta (propia): cliente y admin
    if (tipo === 'cliente' || tipo === 'contado' || tipo === 'cta-cte' || tipo === 'admin') {
        cuentaBtn.classList.remove('hidden');
    } else {
        cuentaBtn.classList.add('hidden');
    }

    // Todas las Cuentas: jefe y admin
    if (tipo === 'jefe' || tipo === 'admin') {
        todasCuentasBtn.classList.remove('hidden');
    } else {
        todasCuentasBtn.classList.add('hidden');
    }

    // Panel Admin: solo admin
    if (tipo === 'admin') {
        adminPanelBtn.classList.remove('hidden');
        adminPanelBtn.onclick = async () => {
            await fetch(`${BASE_URL}/api/admin/auto-auth`, { method: 'POST', credentials: 'include' });
            window.open('/admin', '_blank');
        };
    } else {
        adminPanelBtn.classList.add('hidden');
    }

    // Documentos y préstamos: empleado, jefe, admin, farmaceutico, jefe_deposito
    if (tipo === 'empleado' || tipo === 'jefe' || tipo === 'admin' || tipo === 'farmaceutico' || tipo === 'jefe_deposito') {
        docsBtn.classList.remove('hidden');
        prestamosBtn.classList.remove('hidden');
        actualizarBadgePrestamos();
    } else {
        docsBtn.classList.add('hidden');
        prestamosBtn.classList.add('hidden');
    }

    // Balance de Stock: empleado, jefe_deposito, jefe, admin
    if (tipo === 'empleado' || tipo === 'jefe_deposito' || tipo === 'jefe' || tipo === 'admin') {
        balanceBtn.classList.remove('hidden');
    } else {
        balanceBtn.classList.add('hidden');
    }

    // Intercambios de mercadería: jefe_deposito, farmaceutico, jefe, admin
    if (tipo === 'jefe_deposito' || tipo === 'farmaceutico' || tipo === 'jefe' || tipo === 'admin') {
        intercambiosBtn.classList.remove('hidden');
        actualizarBadgeIntercambios();
    } else {
        intercambiosBtn.classList.add('hidden');
    }

    // Carga por voz (piloto): solo perfil jefe (y admin para pruebas)
    const vozBtn = document.getElementById('intercambio-voz-btn');
    if (vozBtn) vozBtn.classList.toggle('hidden', !(tipo === 'jefe' || tipo === 'admin'));

    // Faltantes: jefe_deposito, farmaceutico, jefe, admin
    if (tipo === 'jefe_deposito' || tipo === 'farmaceutico' || tipo === 'jefe' || tipo === 'admin') {
        faltantesBtn.classList.remove('hidden');
        actualizarBadgeFaltantes();
    } else {
        faltantesBtn.classList.add('hidden');
    }

    // Cámara de frío: roles internos
    const camaraBtn = document.getElementById('camara-btn');
    if (camaraBtn) {
        const interno = ['empleado', 'jefe', 'jefe_deposito', 'farmaceutico', 'admin'].includes(tipo);
        camaraBtn.classList.toggle('hidden', !interno);
        if (interno) actualizarBadgeCamara();
    }

    // WhatsApp: respuestas sugeridas por el Compañero, solo la cuenta admin (Facu)
    const waSugBtn = document.getElementById('wa-sug-btn');
    if (waSugBtn) {
        waSugBtn.classList.toggle('hidden', tipo !== 'admin');
        if (tipo === 'admin') { actualizarBadgeWaSug(); if (!window._waSugTimer) window._waSugTimer = setInterval(() => { if (!document.hidden) actualizarBadgeWaSug(); }, 30000); }   // solo con la pestaña a la vista: ver egress 11/12/2026
    }

    // Venta Inf: todo el personal interno
    const ventainfBtn = document.getElementById('ventainf-btn');
    if (ventainfBtn) {
        const interno = ['empleado', 'jefe', 'jefe_deposito', 'farmaceutico', 'admin'].includes(tipo);
        ventainfBtn.classList.toggle('hidden', !interno);
    }

    fetchProducts();
    lucide.createIcons();
}

loginBtn.addEventListener('click', doLogin);
loginPasswordEl.addEventListener('keydown', e => { if (e.key === 'Enter') doLogin(); });
loginUsernameEl.addEventListener('keydown', e => { if (e.key === 'Enter') loginPasswordEl.focus(); });

// ── WhatsApp: respuestas por aprobar (Compañero) ────────────────────────────
// Mismas sugerencias que la pestaña "Por aprobar" de /companero. Solo cuenta admin.
const waSugModal = document.getElementById('wa-sug-modal');
const _waSugEdit = {};
document.getElementById('wa-sug-btn')?.addEventListener('click', () => { waSugModal.classList.remove('hidden'); loadWaSug(); });
document.getElementById('close-wa-sug')?.addEventListener('click', () => waSugModal.classList.add('hidden'));

const _waEsc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function _waHace(iso) {
    const min = Math.max(0, Math.floor((Date.now() - new Date(iso)) / 60000));
    return min < 60 ? min + ' min' : min < 1440 ? Math.floor(min / 60) + ' h' : Math.floor(min / 1440) + ' d';
}
const _WA_EST = {
    enviada: ['✓ Enviada', '#1a6b3c', '#e6f4ea'], aprobada: ['Esperando a WhatsApp Web', '#8a5300', '#fff4e0'],
    enviando: ['Enviando…', '#8a5300', '#fff4e0'], error: ['Error al enviar', '#b42318', '#fdecea'],
    vencida: ['Venció sin enviarse', '#b42318', '#fdecea'], descartada: ['Descartada', '#4b5563', '#f1f2f4'],
    respondida: ['La contestó el equipo', '#4b5563', '#f1f2f4'],
};

async function actualizarBadgeWaSug() {
    try {
        const r = await fetch(`${BASE_URL}/api/companero/sugerencias`, { credentials: 'include' });
        if (!r.ok) return;
        const d = await r.json();
        const b = document.getElementById('wa-sug-count');
        const n = (d.pendientes || []).length;
        if (b) { b.textContent = n; b.classList.toggle('hidden', !n); }
        if (!waSugModal.classList.contains('hidden') && !document.activeElement?.matches('textarea[data-wasug]')) renderWaSug(d);
    } catch (e) {}
}

async function loadWaSug() {
    const body = document.getElementById('wa-sug-body');
    try {
        const r = await fetch(`${BASE_URL}/api/companero/sugerencias`, { credentials: 'include' });
        const d = await r.json();
        if (!r.ok) { body.innerHTML = `<p style="text-align:center;color:#dc2626;">${_waEsc(d.error || 'Error')}</p>`; return; }
        renderWaSug(d);
    } catch (e) { body.innerHTML = '<p style="text-align:center;color:#dc2626;">Sin conexión</p>'; }
}

function renderWaSug(d) {
    const body = document.getElementById('wa-sug-body');
    const b = document.getElementById('wa-sug-count');
    if (b) { b.textContent = d.pendientes.length; b.classList.toggle('hidden', !d.pendientes.length); }
    const tarjetas = d.pendientes.map((x) => `
        <div style="border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-bottom:10px;background:#fff;">
            <div style="display:flex;justify-content:space-between;gap:8px;"><b>${_waEsc(x.chat_nombre || x.chat_id)}</b><span style="font-size:.72rem;color:var(--text-muted);">hace ${_waHace(x.creado_en)}</span></div>
            <div style="background:#f1f2f4;border-radius:8px;padding:6px 9px;margin:7px 0;font-size:.85rem;white-space:pre-wrap;">${_waEsc(x.texto_cliente || '')}</div>
            <textarea data-wasug="${x.id}" style="width:100%;box-sizing:border-box;min-height:84px;border:1px solid #b7d7c2;background:#f3faf5;border-radius:8px;padding:8px;font:inherit;font-size:.9rem;resize:vertical;">${_waEsc(_waSugEdit[x.id] ?? x.sugerencia ?? '')}</textarea>
            ${x.nota && !/^ok\.?$/i.test(x.nota.trim()) ? `<div style="font-size:.75rem;color:#8a5300;background:#fff4e0;border-radius:6px;padding:5px 8px;margin-top:6px;">💬 ${_waEsc(x.nota)}</div>` : ''}
            <div style="display:flex;gap:8px;margin-top:8px;">
                <button class="primary-btn" data-wa-ok="${x.id}" style="flex:1;background:#1a6b3c;">OK ENVIAR</button>
                <button class="secondary-btn" data-wa-no="${x.id}">Descartar</button>
            </div>
        </div>`).join('');
    const rec = (d.recientes || []).filter((x) => _WA_EST[x.estado]).slice(0, 15).map((x) => {
        const e = _WA_EST[x.estado];
        return `<div style="padding:7px 0;border-bottom:1px solid var(--border);font-size:.82rem;">
            <b>${_waEsc(x.chat_nombre || '')}</b> <span style="font-size:.7rem;padding:1px 7px;border-radius:6px;color:${e[1]};background:${e[2]};">${e[0]}</span>
            <div style="color:var(--text-muted);">${_waEsc(x.estado === 'error' ? x.error : (x.texto_final || x.sugerencia || ''))}</div>
            ${(x.estado === 'error' || x.estado === 'vencida') ? `<button class="secondary-btn" data-wa-re="${x.id}" style="font-size:.75rem;padding:4px 10px;margin-top:4px;">Reintentar</button>` : ''}</div>`;
    }).join('');
    body.innerHTML = (tarjetas || '<p style="text-align:center;color:var(--text-muted);padding:12px;">No hay respuestas esperando tu OK 👌</p>')
        + (rec ? `<h4 style="margin:14px 0 4px;">Últimas 24 h</h4>${rec}` : '');
    body.querySelectorAll('textarea[data-wasug]').forEach((t) => t.oninput = () => { _waSugEdit[t.dataset.wasug] = t.value; });
    body.querySelectorAll('[data-wa-ok]').forEach((btn) => btn.onclick = async () => {
        const id = btn.dataset.waOk;
        const texto = body.querySelector(`textarea[data-wasug="${id}"]`).value.trim();
        btn.disabled = true; btn.textContent = 'Enviando…';
        const aprobar = (forzar) => fetch(`${BASE_URL}/api/companero/sugerencias/${id}/aprobar`, {
            method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ texto, forzar }) });
        let r = await aprobar(false), j = await r.json().catch(() => ({}));
        if (r.status === 409 && j.respondida && confirm('Alguien del equipo ya le contestó a este chat. ¿Enviar igual?')) {
            r = await aprobar(true); j = await r.json().catch(() => ({}));
        }
        if (!r.ok) { if (j.error && !j.respondida) alert(j.error); btn.disabled = false; btn.textContent = 'OK ENVIAR'; return; }
        delete _waSugEdit[id];
        loadWaSug();
    });
    body.querySelectorAll('[data-wa-re]').forEach((btn) => btn.onclick = async () => {
        btn.disabled = true;
        await fetch(`${BASE_URL}/api/companero/sugerencias/${btn.dataset.waRe}/reintentar`, { method: 'POST', credentials: 'include' }).catch(() => {});
        loadWaSug();
    });
    body.querySelectorAll('[data-wa-no]').forEach((btn) => btn.onclick = async () => {
        const motivo = prompt('¿Por qué la descartás? Si es algo que el Compañero tiene que aprender, escribilo. Si no, dejalo vacío.');
        if (motivo === null) return;
        btn.disabled = true;
        await fetch(`${BASE_URL}/api/companero/sugerencias/${btn.dataset.waNo}/descartar`, {
            method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ motivo }) }).catch(() => {});
        delete _waSugEdit[btn.dataset.waNo];
        loadWaSug();
    });
}

// ── Cámara de frío ──────────────────────────────────────────────────────────
const camaraModal = document.getElementById('camara-modal');
const _camaraBtn  = document.getElementById('camara-btn');
if (_camaraBtn) _camaraBtn.addEventListener('click', () => { camaraModal.classList.remove('hidden'); loadCamara(); _camaraInitFechas(); _camaraInitFechaGraf(); });
const _closeCam = document.getElementById('close-camara');
if (_closeCam) _closeCam.addEventListener('click', () => camaraModal.classList.add('hidden'));
const _backCam = document.getElementById('back-from-camara');
if (_backCam) _backCam.addEventListener('click', () => camaraModal.classList.add('hidden'));
const _refreshCam = document.getElementById('camara-refresh');
if (_refreshCam) _refreshCam.addEventListener('click', loadCamara);

// ── VENTA INF (ventas informales + consumo personal) ────────────────────────
let _viProductos = [], _viCart = [], _viModo = 'venta';
const ventainfModal = document.getElementById('ventainf-modal');
const _viBtn = document.getElementById('ventainf-btn');
if (_viBtn) _viBtn.addEventListener('click', abrirVentaInf);
['close-ventainf', 'back-from-ventainf'].forEach(id => { const b = document.getElementById(id); if (b) b.addEventListener('click', () => ventainfModal.classList.add('hidden')); });

async function abrirVentaInf() {
    ventainfModal.classList.remove('hidden');
    _viCart = []; _viRenderCart(); _viMsg('');
    document.getElementById('vi-search').value = ''; document.getElementById('vi-search-results').innerHTML = '';
    const _viClienteEl = document.getElementById('vi-cliente'); if (_viClienteEl) _viClienteEl.value = '';
    // Se refresca cada vez que se abre, no una sola vez por carga de pagina.
    // Antes era `if (!_viProductos.length)`: si entraba una compra nueva a
    // Genexus despues de abrir la app, el producto no aparecia hasta recargar.
    // Si falla el fetch se conserva la lista anterior, asi sigue andando sin red.
    try {
        const r = await fetch(`${BASE_URL}/api/venta-inf/productos`, { credentials: 'include' });
        if (r.ok) {
            const lista = await r.json();
            if (Array.isArray(lista) && lista.length) _viProductos = lista;
        }
    } catch (e) { console.warn('venta-inf productos:', e); }
    _viCargarPendientes();
}

// Alerta de productos que quedaron pendientes de impactar en stock (no alcanzó
// el stock en los lotes al egresar en Genexus).
async function _viCargarPendientes() {
    const cont = document.getElementById('vi-pendientes');
    if (!cont) return;
    try {
        const r = await fetch(`${BASE_URL}/api/venta-inf/pendientes`, { credentials: 'include' });
        const d = await r.json();
        if (!r.ok || !d.pendientes || !d.pendientes.length) { cont.classList.add('hidden'); return; }
        let h = `<div style="font-weight:700;color:#b91c1c;margin-bottom:6px;">⚠ Pendiente de impactar en stock (${d.total})</div>`;
        d.pendientes.forEach(p => {
            h += `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;padding:4px 0;border-bottom:1px solid #fecaca;">
                <span>${p.articulo_nombre} · <b>${Number(p.cantidad)}</b> un. <span style="color:#9ca3af;">(${p.fecha})</span></span>
                <button onclick="_viResolverPendiente('${p.id}')" style="border:1px solid #b91c1c;background:#fff;color:#b91c1c;border-radius:5px;font-size:.7rem;padding:3px 7px;cursor:pointer;">Resuelto</button>
            </div>`;
        });
        cont.innerHTML = h;
        cont.classList.remove('hidden');
    } catch (e) { cont.classList.add('hidden'); }
}
async function _viResolverPendiente(id) {
    if (!confirm('¿Marcar este pendiente como resuelto? (ya lo egresaste a mano o repusiste stock)')) return;
    try {
        const r = await fetch(`${BASE_URL}/api/venta-inf/pendientes/${id}/resolver`, { method: 'POST', credentials: 'include' });
        if (r.ok) _viCargarPendientes();
    } catch (e) {}
}
window._viResolverPendiente = _viResolverPendiente;
// En modo venta el precio se redondea hacia arriba al proximo multiplo de 50
// (sin centavos). En consumo se deja el costo tal cual. Igual que el backend.
// Menos de $100 (agujas, jeringas...) redondea al proximo peso entero, para no
// duplicar/triplicar el precio; de $100 en adelante, al proximo multiplo de 50.
// Igual que el backend (_redondear_venta_inf).
function _viRedondear(n) { n = Number(n) || 0; if (n <= 0) return 0; return n < 100 ? Math.ceil(n) : Math.ceil(n / 50) * 50; }
function _viPrecioBase(p) { return _viModo === 'consumo' ? (p.costo || 0) : _viRedondear(p.contado || 0); }
// Precio efectivo: el editado a mano si existe, si no el base segun el modo.
function _viPrecio(i) { return (i.precioManual != null && i.precioManual !== '') ? Number(i.precioManual) : _viPrecioBase(i); }
function _viSetModo(m) {
    _viModo = m;
    document.getElementById('vi-modo-venta').className   = (m === 'venta'   ? 'primary-btn' : 'secondary-btn');
    document.getElementById('vi-modo-consumo').className = (m === 'consumo' ? 'primary-btn' : 'secondary-btn');
    ['vi-modo-venta', 'vi-modo-consumo'].forEach(id => { const b = document.getElementById(id); b.style.flex = '1'; b.style.fontSize = '.85rem'; });
    document.getElementById('vi-modo-info').textContent = m === 'venta'
        ? 'Venta a cliente — precio de venta (contado). Podés editar cada precio.'
        : 'Consumo personal — precio de costo. Podés editar cada precio.';
    // Al cambiar de modo, se descartan los precios editados a mano (vuelven al base).
    _viCart.forEach(i => { i.precioManual = null; });
    _viRenderCart();
}
const _viMv = document.getElementById('vi-modo-venta');   if (_viMv) _viMv.addEventListener('click', () => _viSetModo('venta'));
const _viMc = document.getElementById('vi-modo-consumo'); if (_viMc) _viMc.addEventListener('click', () => _viSetModo('consumo'));

// Normaliza para comparar ignorando mayúsculas/acentos/ñ (evita que "nino" no
// encuentre "NIÑOS", o "jabon" no encuentre "JABÓN").
function _viNorm(s) { return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }

let _viResultados = [];   // último set de resultados de búsqueda (para el click delegado)

const _viSearchEl = document.getElementById('vi-search');
if (_viSearchEl) _viSearchEl.addEventListener('input', () => {
    const q = _viNorm(_viSearchEl.value.trim());
    const out = document.getElementById('vi-search-results');
    if (q.length < 2) { out.innerHTML = ''; _viResultados = []; return; }
    _viResultados = _viProductos.filter(p => _viNorm(p.name).includes(q));
    out.innerHTML = _viResultados.map((p, idx) => `<div class="vi-result-item" data-idx="${idx}">
        ${p.name} <span class="vi-result-meta">· $${(_viPrecio(p)).toLocaleString('es-AR')}${p.stock != null ? ` · stock ${p.stock}` : ''}</span></div>`).join('')
        || '<p style="font-size:.78rem;color:#9ca3af;padding:6px;">Sin resultados</p>';
});
// Delegación de eventos: nunca se rompe aunque el nombre tenga comillas u otros
// caracteres especiales (a diferencia de armar el nombre dentro de un onclick).
const _viResultsEl = document.getElementById('vi-search-results');
if (_viResultsEl) _viResultsEl.addEventListener('click', (ev) => {
    const row = ev.target.closest('.vi-result-item'); if (!row) return;
    const p = _viResultados[Number(row.dataset.idx)]; if (!p) return;
    _viAddProducto(p);
});

function _viAddProducto(p) {
    const ex = _viCart.find(i => i.name === p.name);
    if (ex) ex.cantidad += 1; else _viCart.push({ ...p, cantidad: 1 });
    document.getElementById('vi-search').value = ''; document.getElementById('vi-search-results').innerHTML = ''; _viResultados = [];
    _viRenderCart();
}
function _viDelIdx(idx) { _viCart.splice(idx, 1); _viRenderCart(); }
function _viQtyIdx(idx, v) { const it = _viCart[idx]; if (it) it.cantidad = Math.max(0, parseFloat(v) || 0); _viRenderCart(); }
function _viIncIdx(idx, d) { const it = _viCart[idx]; if (it) { it.cantidad = Math.max(0, (parseFloat(it.cantidad) || 0) + d); _viRenderCart(); } }
function _viSetPrecioIdx(idx, v) { const it = _viCart[idx]; if (it) { it.precioManual = (v === '' ? null : Math.max(0, parseFloat(v) || 0)); _viRenderCart(); } }

function _viRenderCart() {
    const el = document.getElementById('vi-cart'); if (!el) return;
    let total = 0;
    el.innerHTML = _viCart.map((i, idx) => {
        const pu = _viPrecio(i), sub = pu * i.cantidad; total += sub;
        const edit = i.precioManual != null && i.precioManual !== '';
        return `<div class="vi-cart-row" data-idx="${idx}" style="display:flex;gap:6px;align-items:center;padding:6px 0;border-bottom:1px solid var(--border);font-size:.8rem;flex-wrap:wrap;">
            <span style="flex:1 1 100%;">${i.name}</span>
            <div style="display:flex;gap:2px;align-items:center;">
                <span style="color:#9ca3af;font-size:.72rem;">$</span>
                <input type="number" min="0" step="0.01" value="${_viPrecio(i)}" class="vi-precio-input" title="Precio unitario (editable)"
                    style="width:70px;padding:3px;border:1px solid ${edit ? '#2563eb' : 'var(--border)'};border-radius:5px;font-size:.78rem;text-align:right;${edit ? 'color:#2563eb;font-weight:600;' : ''}">
                <span style="color:#9ca3af;font-size:.7rem;">c/u</span>
            </div>
            <button class="vi-inc-btn" data-d="-1" style="width:28px;height:28px;border:1px solid var(--border);border-radius:6px;background:#fff;font-size:1rem;font-weight:700;cursor:pointer;line-height:1;">−</button>
            <input type="number" min="0" value="${i.cantidad}" class="vi-cant-input" style="width:46px;padding:3px;border:1px solid var(--border);border-radius:5px;font-size:.8rem;text-align:center;">
            <button class="vi-inc-btn" data-d="1" style="width:28px;height:28px;border:1px solid var(--border);border-radius:6px;background:#fff;font-size:1rem;font-weight:700;cursor:pointer;line-height:1;">+</button>
            <span style="flex:1;text-align:right;font-weight:600;">$${sub.toLocaleString('es-AR')}</span>
            <button class="vi-del-btn" style="border:none;background:none;color:#dc2626;cursor:pointer;">✕</button>
        </div>`;
    }).join('') || '<p style="font-size:.8rem;color:#9ca3af;text-align:center;padding:10px;">Agregá productos con el buscador.</p>';
    document.getElementById('vi-total').textContent = '$ ' + total.toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
// Delegación de eventos del carrito (cantidad, precio, +/-, borrar) — robusto
// ante cualquier caracter en el nombre del producto.
const _viCartEl = document.getElementById('vi-cart');
if (_viCartEl) {
    _viCartEl.addEventListener('click', (ev) => {
        const row = ev.target.closest('.vi-cart-row'); if (!row) return;
        const idx = Number(row.dataset.idx);
        if (ev.target.closest('.vi-del-btn')) { _viDelIdx(idx); return; }
        const inc = ev.target.closest('.vi-inc-btn');
        if (inc) { _viIncIdx(idx, Number(inc.dataset.d)); return; }
    });
    _viCartEl.addEventListener('change', (ev) => {
        const row = ev.target.closest('.vi-cart-row'); if (!row) return;
        const idx = Number(row.dataset.idx);
        if (ev.target.classList.contains('vi-cant-input')) _viQtyIdx(idx, ev.target.value);
        else if (ev.target.classList.contains('vi-precio-input')) _viSetPrecioIdx(idx, ev.target.value);
    });
}
function _viMsg(t, tipo) { const e = document.getElementById('vi-msg'); if (!e) return; e.textContent = t || ''; e.className = 'docs-msg' + (tipo ? ' ' + tipo : '') + (t ? '' : ' hidden'); }

const _viGuardar = document.getElementById('vi-guardar');
if (_viGuardar) _viGuardar.addEventListener('click', async () => {
    const items = _viCart.filter(i => i.cantidad > 0).map(i => ({ name: i.name, cantidad: i.cantidad, precio_unit: _viPrecio(i) }));
    if (!items.length) { _viMsg('Agregá al menos un producto.', 'error'); return; }
    const clienteNombre = (document.getElementById('vi-cliente')?.value || '').trim();
    _viGuardar.disabled = true; _viGuardar.textContent = 'Guardando...';
    try {
        const r = await fetch(`${BASE_URL}/api/venta-inf`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tipo: _viModo, items, cliente_nombre: clienteNombre }) });
        const d = await r.json();
        if (r.ok && d.ok) {
            _viMsg('✅ Guardado. Descargando hoja…', 'success');
            await _camaraDescarga(`${BASE_URL}/api/venta-inf/${d.id}/hoja`, `venta_${d.id}.pdf`, 'No se pudo generar la hoja');
            _viCart = []; _viRenderCart();
            const _viClienteEl = document.getElementById('vi-cliente'); if (_viClienteEl) _viClienteEl.value = '';
            setTimeout(() => _viMsg(''), 2500);
        } else { _viMsg('Error: ' + (d.error || r.status), 'error'); }
    } catch (e) { _viMsg('Error de conexión.', 'error'); }
    _viGuardar.disabled = false; _viGuardar.textContent = 'Guardar y generar hoja';
});

// ── Reporte diario de VENTA INF ──────────────────────────────
function _viFmt(n) { return '$ ' + Number(n || 0).toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
// Expandir/colapsar el detalle de una venta/consumo (solo jefe/admin).
function _viToggleDet(idx) {
    const el = document.getElementById('vi-det-' + idx); if (!el) return;
    const abrir = el.style.display === 'none';
    el.style.display = abrir ? 'block' : 'none';
    const c = document.getElementById('vi-car-' + idx); if (c) c.textContent = abrir ? '▾' : '▸';
}
window._viToggleDet = _viToggleDet;
async function _viCargarReporte() {
    const cont = document.getElementById('vi-reporte-resumen');
    const fecha = document.getElementById('vi-reporte-fecha').value;
    if (!cont) return;
    cont.innerHTML = '<span style="color:var(--text-muted);">Cargando…</span>';
    try {
        const r = await fetch(`${BASE_URL}/api/venta-inf/reporte?fmt=json&fecha=${fecha}`, { credentials: 'include' });
        const d = await r.json();
        if (!r.ok) { cont.innerHTML = '<span style="color:#c00;">' + (d.error || 'Error') + '</span>'; return; }
        let h = `<div style="display:flex;gap:8px;margin-bottom:6px;">
            <div style="flex:1;text-align:center;background:#fff;border-radius:6px;padding:6px;">🛒 Ventas: <b>${d.venta.cant}</b><br>${_viFmt(d.venta.total)}</div>
            <div style="flex:1;text-align:center;background:#fff;border-radius:6px;padding:6px;">👤 Consumo: <b>${d.consumo.cant}</b><br>${_viFmt(d.consumo.total)}</div>
        </div>
        <div style="text-align:right;font-weight:600;margin-bottom:6px;">Total día: ${_viFmt(d.total)}</div>`;
        if (d.items.length) {
            h += '<div style="max-height:200px;overflow-y:auto;">';
            d.items.forEach((it, idx) => {
                const ic = it.tipo === 'consumo' ? '👤' : '🛒';
                const verDet = d.puede_ver_detalle && it.detalle && it.detalle.length;
                h += `<div style="border-bottom:1px solid #eee;">
                    <div ${verDet ? `onclick="_viToggleDet(${idx})" style="cursor:pointer;"` : 'style=""'} class="vi-mov-row" >
                        <div style="display:flex;justify-content:space-between;padding:4px 0;font-size:.75rem;">
                            <span>${verDet ? `<span id="vi-car-${idx}">▸</span> ` : ''}${ic} ${it.hora} · ${it.empleado || ''}${it.cliente ? ` · <b>${it.cliente}</b>` : ''}</span>
                            <span style="font-weight:600;">${_viFmt(it.total)}</span>
                        </div>
                    </div>`;
                if (verDet) {
                    h += `<div id="vi-det-${idx}" style="display:none;padding:2px 0 6px 16px;background:#fafafa;">`;
                    it.detalle.forEach(p => {
                        h += `<div style="display:flex;justify-content:space-between;gap:6px;font-size:.7rem;color:#555;padding:2px 0;">
                            <span style="flex:1;">${p.name} <b>×${Number(p.cantidad)}</b> <span style="color:#9ca3af;">(${_viFmt(p.precio_unit)} c/u)</span></span>
                            <span style="white-space:nowrap;font-weight:600;">${_viFmt(p.subtotal)}</span></div>`;
                    });
                    h += '</div>';
                }
                h += '</div>';
            });
            h += '</div>';
        } else { h += '<span style="color:var(--text-muted);">Sin movimientos este día.</span>'; }
        // Totales por producto (lo que se descuenta de stock)
        if (d.agregado && d.agregado.length) {
            const fc = n => { n = Number(n) || 0; return n === Math.trunc(n) ? String(n) : n.toLocaleString('es-AR'); };
            h += `<div style="margin-top:10px;font-weight:700;">📦 Totales por producto (a descontar de stock)</div>
                <div style="max-height:160px;overflow-y:auto;margin-top:4px;">
                <div style="display:flex;font-size:.7rem;color:#6b7280;font-weight:600;border-bottom:1px solid #ddd;padding-bottom:3px;">
                    <span style="flex:1;">Producto</span><span style="width:42px;text-align:right;">Venta</span><span style="width:52px;text-align:right;">Consumo</span><span style="width:42px;text-align:right;">TOTAL</span></div>`;
            d.agregado.forEach(p => {
                h += `<div style="display:flex;font-size:.72rem;padding:3px 0;border-bottom:1px solid #f0f0f0;">
                    <span style="flex:1;">${p.name}</span>
                    <span style="width:42px;text-align:right;">${fc(p.venta)}</span>
                    <span style="width:52px;text-align:right;">${fc(p.consumo)}</span>
                    <span style="width:42px;text-align:right;font-weight:700;">${fc(p.total)}</span></div>`;
            });
            h += '</div>';
        }
        cont.innerHTML = h;
    } catch (e) { cont.innerHTML = '<span style="color:#c00;">Error de conexión.</span>'; }
}
const _viRepBtn = document.getElementById('vi-reporte-btn');
if (_viRepBtn) _viRepBtn.addEventListener('click', () => {
    const panel = document.getElementById('vi-reporte-panel');
    if (!panel) return;
    panel.classList.toggle('hidden');
    if (!panel.classList.contains('hidden')) {
        const f = document.getElementById('vi-reporte-fecha');
        if (!f.value) f.value = new Date().toLocaleDateString('en-CA');  // YYYY-MM-DD local
        _viCargarReporte();
    }
});
const _viRepFecha = document.getElementById('vi-reporte-fecha');
if (_viRepFecha) _viRepFecha.addEventListener('change', _viCargarReporte);
const _viRepPdf = document.getElementById('vi-reporte-pdf');
if (_viRepPdf) _viRepPdf.addEventListener('click', () => {
    const fecha = document.getElementById('vi-reporte-fecha').value;
    _camaraDescarga(`${BASE_URL}/api/venta-inf/reporte?fecha=${fecha}`, `venta_inf_${fecha}.pdf`, 'No se pudo generar el reporte');
});

function _setCamaraBadge(hayProblema) {
    const b = document.getElementById('camara-badge');
    if (b) b.classList.toggle('hidden', !hayProblema);
}

// Chequeo liviano al entrar: marca el ícono si hay equipos caídos o alertas
async function actualizarBadgeCamara() {
    try {
        const res = await fetch(`${BASE_URL}/api/camara-frio`, { credentials: 'include' });
        if (!res.ok) return;
        const data = await res.json();
        const caidos = (data.equipos || []).filter(e => !e.reportando).length;
        _setCamaraBadge(caidos > 0 || (data.alertas || 0) > 0);
    } catch (e) {}
}

async function loadCamara() {
    const body = document.getElementById('camara-body');
    body.innerHTML = '<p style="text-align:center;color:var(--text-muted);padding:16px;">Consultando sensores…</p>';
    try {
        const res  = await fetch(`${BASE_URL}/api/camara-frio`, { credentials: 'include' });
        const data = await res.json();
        if (!res.ok) {
            body.innerHTML = `<p style="text-align:center;color:#dc2626;padding:16px;">${data.error || 'Error al consultar'}<br><span style="font-size:.7rem;color:#9ca3af;">${data.detalle || ''}</span></p>`;
            return;
        }
        renderCamara(data);
    } catch (e) {
        body.innerHTML = '<p style="text-align:center;color:#dc2626;padding:16px;">No se pudo conectar con los sensores.</p>';
    }
}

function renderCamara(data) {
    const body = document.getElementById('camara-body');
    const upd  = document.getElementById('camara-updated');
    if (upd) upd.textContent = 'Actualizado: ' + new Date().toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' });

    const caidos = (data.equipos || []).filter(e => !e.reportando).length;
    _setCamaraBadge(caidos > 0 || (data.alertas || 0) > 0);

    const html = (data.equipos || []).map(e => {
        const off = !e.reportando;
        const sensores = (e.sensores || []).filter(s => !s.sin_uso).map(s => {
            let color = '#16a34a', bg = '#f0fdf4';
            if (!s.reporta)      { color = '#9ca3af'; bg = '#f3f4f6'; }
            else if (s.alerta)   { color = '#dc2626'; bg = '#fee2e2'; }
            const t = (s.temp != null) ? `${s.temp}°C` : '—';
            return `<div style="flex:1;min-width:88px;background:${bg};border-radius:8px;padding:8px 10px;text-align:center;">
                <div style="font-size:.68rem;color:#6b7280;line-height:1.2;min-height:2.2em;">${s.nombre}</div>
                <div style="font-size:1.2rem;font-weight:800;color:${color};">${t}</div>
            </div>`;
        }).join('');
        const tag = off
            ? '<span style="background:#fee2e2;color:#991b1b;font-size:.68rem;font-weight:700;padding:2px 8px;border-radius:10px;">⚠️ SIN DATOS</span>'
            : '<span style="background:#d1fae5;color:#065f46;font-size:.68rem;font-weight:700;padding:2px 8px;border-radius:10px;">● En línea</span>';
        return `<div style="border:1px solid ${off ? '#fca5a5' : '#e5e7eb'};border-radius:12px;padding:12px;margin-bottom:10px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;">
                <strong style="font-size:.9rem;">${e.nombre || 'Equipo'}</strong>${tag}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">${sensores || '<span style="font-size:.78rem;color:#9ca3af;">Sin sensores en uso</span>'}</div>
            ${off ? '<p style="font-size:.72rem;color:#991b1b;margin:8px 0 0;">No está reportando (¿apagado o sin WiFi?).</p>' : ''}
        </div>`;
    }).join('');
    body.innerHTML = html || '<p style="text-align:center;color:#9ca3af;">Sin equipos.</p>';
}

// ── Reporte de auditoría de cámara de frío ──────────────────────────────────
function _camaraFechaISO(d) { return d.toISOString().slice(0, 10); }

function _camaraInitFechas() {
    const dd = document.getElementById('camara-rep-desde');
    const hh = document.getElementById('camara-rep-hasta');
    if (dd && !dd.value) { const x = new Date(); x.setDate(x.getDate() - 7); dd.value = _camaraFechaISO(x); }
    if (hh && !hh.value) hh.value = _camaraFechaISO(new Date());
}

function _camaraRepFechas() {
    const desde = (document.getElementById('camara-rep-desde') || {}).value;
    const hasta = (document.getElementById('camara-rep-hasta') || {}).value;
    if (!desde || !hasta) { alert('Elegí las fechas Desde y Hasta.'); return null; }
    return { desde, hasta };
}

async function verReporteCamara() {
    const f = _camaraRepFechas(); if (!f) return;
    const out = document.getElementById('camara-rep-out');
    out.innerHTML = '<p style="font-size:.8rem;color:var(--text-muted);">Calculando…</p>';
    try {
        const res  = await fetch(`${BASE_URL}/api/camara-frio/reporte?desde=${f.desde}&hasta=${f.hasta}`, { credentials: 'include' });
        const data = await res.json();
        if (!res.ok) { out.innerHTML = `<p style="font-size:.8rem;color:#dc2626;">${data.error || 'Error'}</p>`; return; }
        const filas = data.filas || [];
        if (!filas.length) { out.innerHTML = '<p style="font-size:.8rem;color:#9ca3af;">Sin registros en ese período.</p>'; return; }
        out.innerHTML = filas.map(r => {
            const cam = (r.sensor_nombre || '').toLowerCase().includes('mara');
            const desvio = cam && (r.minimo < 2 || r.maximo > 8);
            const col = desvio ? '#dc2626' : (cam ? '#16a34a' : '#374151');
            return `<div style="display:flex;justify-content:space-between;gap:8px;padding:5px 8px;border-bottom:1px solid var(--border);font-size:.78rem;">
                <span>${r.dispositivo}<br><b style="color:${col};">${r.sensor_nombre}</b> ${cam ? (desvio ? '⚠️' : '✓') : ''}</span>
                <span style="text-align:right;white-space:nowrap;">mín <b>${r.minimo}</b> · máx <b>${r.maximo}</b> · prom ${r.promedio}<br><span style="color:#9ca3af;font-size:.7rem;">${r.lecturas} lecturas</span></span>
            </div>`;
        }).join('');
    } catch (e) { out.innerHTML = '<p style="font-size:.8rem;color:#dc2626;">Error de conexión.</p>'; }
}

async function _camaraDescarga(url, filename, errMsg) {
    try {
        const res = await fetch(url, { credentials: 'include' });
        if (!res.ok) { const d = await res.json().catch(() => ({})); alert('Error: ' + (d.error || res.status)); return; }
        const blob = await res.blob();
        const u = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = u; a.download = filename;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        URL.revokeObjectURL(u);
    } catch (e) { alert(errMsg); }
}

async function pdfReporteCamara() {
    const f = _camaraRepFechas(); if (!f) return;
    await _camaraDescarga(`${BASE_URL}/api/camara-frio/reporte/pdf?desde=${f.desde}&hasta=${f.hasta}`,
        `reporte_cadena_frio_${f.desde}_a_${f.hasta}.pdf`, 'Error al generar el PDF');
}

async function excelReporteCamara() {
    const f = _camaraRepFechas(); if (!f) return;
    const btn = document.getElementById('camara-rep-excel');
    if (btn) { btn.disabled = true; btn.textContent = 'Generando…'; }
    await _camaraDescarga(`${BASE_URL}/api/camara-frio/export-excel?desde=${f.desde}&hasta=${f.hasta}`,
        `cadena_frio_${f.desde}_a_${f.hasta}.xlsx`, 'Error al generar el Excel');
    if (btn) { btn.disabled = false; btn.textContent = '⬇️ Excel (ANMAT)'; }
}

(function _wireCamaraReporte() {
    const ver = document.getElementById('camara-rep-ver');
    const pdf = document.getElementById('camara-rep-pdf');
    const xls = document.getElementById('camara-rep-excel');
    if (ver) ver.addEventListener('click', verReporteCamara);
    if (pdf) pdf.addEventListener('click', pdfReporteCamara);
    if (xls) xls.addEventListener('click', excelReporteCamara);
})();

// ── Gráfico del día ─────────────────────────────────────────────────────────
let _camaraChart = null;
const _cf_pal = ['#2563eb', '#16a34a', '#dc2626', '#d97706', '#7c3aed', '#0891b2', '#db2777', '#65a30d'];
const _cf_bandaPlugin = {
    id: 'bandaCamara',
    beforeDatasetsDraw(chart) {
        const { ctx, chartArea, scales } = chart; const y = scales.y;
        if (!y || !chartArea) return;
        const y8 = y.getPixelForValue(8), y2 = y.getPixelForValue(2);
        ctx.save();
        ctx.fillStyle = 'rgba(22,163,74,0.10)';
        ctx.fillRect(chartArea.left, y8, chartArea.right - chartArea.left, y2 - y8);
        ctx.restore();
    }
};
function _hhmmToMin(s) { const p = (s || '0:0').split(':'); return (+p[0]) * 60 + (+p[1]); }
function _minToHHMM(v) { const h = Math.floor(v / 60), m = Math.round(v % 60); return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}`; }

function _camaraInitFechaGraf() {
    const g = document.getElementById('camara-graf-fecha');
    if (g && !g.value) g.value = _camaraFechaISO(new Date());
}

async function verGraficoCamara() {
    const fecha = (document.getElementById('camara-graf-fecha') || {}).value;
    if (!fecha) { alert('Elegí un día.'); return; }
    const msg = document.getElementById('camara-graf-msg');
    msg.textContent = 'Cargando…';
    try {
        await cargarScript(CHARTJS_URL);   // se baja recien aca, no en cada apertura de la app
        const res  = await fetch(`${BASE_URL}/api/camara-frio/grafico?fecha=${fecha}`, { credentials: 'include' });
        const data = await res.json();
        if (!res.ok) { msg.textContent = data.error || 'Error'; return; }
        const series = data.series || {};
        const labels = Object.keys(series);
        if (_camaraChart) { _camaraChart.destroy(); _camaraChart = null; }
        if (!labels.length) { msg.textContent = 'Sin datos para ese día.'; return; }
        const datasets = labels.map((lab, i) => {
            const esCam = lab.toLowerCase().includes('mara');
            return {
                label: lab,
                data: series[lab].map(p => ({ x: _hhmmToMin(p.x), y: p.y })),
                borderColor: _cf_pal[i % _cf_pal.length],
                backgroundColor: _cf_pal[i % _cf_pal.length],
                borderWidth: esCam ? 2.5 : 1.1,
                pointRadius: 0, tension: 0.25,
            };
        });
        _camaraChart = new Chart(document.getElementById('camara-graf-canvas'), {
            type: 'line',
            data: { datasets },
            options: {
                responsive: true, maintainAspectRatio: false, animation: false,
                interaction: { mode: 'nearest', intersect: false },
                plugins: {
                    legend: { labels: { boxWidth: 12, font: { size: 9 } } },
                    title: { display: true, text: 'Temperaturas ' + fecha, font: { size: 11 } },
                },
                scales: {
                    x: { type: 'linear', min: 0, max: 1440, ticks: { stepSize: 180, callback: v => _minToHHMM(v), font: { size: 9 } } },
                    y: { title: { display: true, text: '°C' }, ticks: { font: { size: 9 } } },
                },
            },
            plugins: [_cf_bandaPlugin],
        });
        msg.textContent = 'Banda verde = rango de cámara (2–8°C).';
    } catch (e) { msg.textContent = 'Error de conexión.'; }
}

function imgGraficoCamara() {
    if (!_camaraChart) { alert('Primero generá el gráfico con "Ver gráfico".'); return; }
    const fecha = (document.getElementById('camara-graf-fecha') || {}).value;
    const a = document.createElement('a');
    a.href = _camaraChart.toBase64Image('image/png', 1);
    a.download = `grafico_cadena_frio_${fecha}.png`;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
}

(function _wireCamaraGrafico() {
    const ver = document.getElementById('camara-graf-ver');
    const img = document.getElementById('camara-graf-img');
    if (ver) ver.addEventListener('click', verGraficoCamara);
    if (img) img.addEventListener('click', imgGraficoCamara);
})();

async function doLogin() {
    const username = loginUsernameEl.value.trim();
    const password = loginPasswordEl.value;
    if (!username || !password) {
        showLoginError('Ingresá usuario y contraseña.');
        return;
    }

    loginBtn.disabled  = true;
    loginBtn.innerText = 'Ingresando...';

    try {
        const res  = await fetch(`${BASE_URL}/api/login`, {
            method:      'POST',
            credentials: 'include',
            headers:     { 'Content-Type': 'application/json' },
            body:        JSON.stringify({ username, password }),
        });
        const data = await res.json();

        if (res.ok && data.ok) {
            currentUser = data;
            _validarCarritoUsuario(data.id);
            loginError.classList.add('hidden');
            showApp();
        } else {
            showLoginError(data.error || 'Error al iniciar sesión.');
        }
    } catch (e) {
        showLoginError('No se pudo conectar con el servidor.');
    } finally {
        loginBtn.disabled  = false;
        loginBtn.innerText = 'Ingresar';
    }
}

function showLoginError(msg) {
    loginError.innerText = msg;
    loginError.classList.remove('hidden');
}

logoutBtn.addEventListener('click', async () => {
    await fetch(`${BASE_URL}/api/logout`, { method: 'POST', credentials: 'include' });
    currentUser = null;
    cart = [];
    localStorage.removeItem('fedafar_cart');
    localStorage.removeItem('fedafar_cart_owner');
    showLogin();
});

// ── Badge de precio ────────────────────────────────────────────────────────────

function showPriceBadge() {
    const existing = document.getElementById('price-badge');
    if (existing) existing.remove();

    const tipo  = currentUser?.tipo_precio || 'contado';
    const badge = document.createElement('span');
    badge.id = 'price-badge';
    const labels = { 'cta-cte': 'Cta. Cte.', 'empleado': 'Empleado', 'contado': 'Contado', 'jefe': 'Jefe', 'admin': 'Admin', 'jefe_deposito': 'Jefe Depósito', 'farmaceutico': 'Farmacéutico' };
    const colors = { 'cta-cte': '#7c3aed', 'empleado': '#e07b00', 'contado': '#28a745', 'jefe': '#db2777', 'admin': '#dc2626', 'jefe_deposito': '#0369a1', 'farmaceutico': '#065f46' };
    badge.innerText = labels[tipo] || tipo;
    badge.style.cssText = `
        background: ${colors[tipo] || '#28a745'};
        color: white; font-size: 0.7rem; font-weight: 600;
        padding: 3px 10px; border-radius: 20px; letter-spacing: 0.5px;
        display: inline-block; margin-left: 6px;
    `;
    document.querySelector('.brand-text').appendChild(badge);
}

// ── Productos ──────────────────────────────────────────────────────────────────

function renderProducts(filter = '', category = 'all') {
    // El termino se normaliza UNA vez. Antes se hacia filter.toLowerCase() tres
    // veces por producto (casi 1000 veces por tecla) y los campos del producto
    // se re-bajaban a minuscula en cada busqueda.
    const q = filter.trim().toLowerCase();
    const filtered = PRODUCTS.filter(p => {
        if (q) {
            if (p._busq === undefined) {
                p._busq = (p.name + ' ' + p.lab + ' ' + (p.principio || '')).toLowerCase();
            }
            if (!p._busq.includes(q)) return false;
        }
        return category === 'all' || p.category === category;
    });

    if (filtered.length === 0) {
        const termino = filter.trim();
        productGrid.innerHTML = termino
            ? `<div style="text-align:center;padding:40px 16px;">
                <p style="color:var(--text-muted);font-size:1rem;margin-bottom:8px;">No encontramos resultados para <strong>"${termino}"</strong>.</p>
                <p style="color:var(--text-muted);font-size:.88rem;">Es posible que el producto no tenga stock disponible en este momento.<br>Podés consultarnos directamente para verificarlo.</p>
               </div>`
            : '<p style="text-align:center;color:var(--text-muted);padding:40px 0;">Sin productos en esta categoría.</p>';
        return;
    }

    const partes = [];
    filtered.forEach(product => {
        const principioHtml = product.principio ? `<p class="prod-principio">${product.principio}</p>` : '';
        const promoHtml     = product.promo ? `<p class="prod-promo">${product.promo}</p>` : '';
        const tipo       = currentUser?.tipo_precio;
        const verDual    = tipo === 'empleado' || tipo === 'jefe' || tipo === 'admin' || tipo === 'farmaceutico' || tipo === 'jefe_deposito';
        const conCarrito = tipo !== 'empleado' && tipo !== 'farmaceutico' && tipo !== 'jefe_deposito';

        if (verDual && product.price_contado !== undefined) {
            const pc  = product.price_contado === 0 ? 'Sin cargo' : `$ ${product.price_contado.toLocaleString('es-AR')}`;
            const pcc = product.price_ctacte  === 0 ? 'Sin cargo' : `$ ${product.price_ctacte.toLocaleString('es-AR')}`;
            const cartHtml = conCarrito ? `
                <div class="prod-actions">
                    <input type="number" id="qty-${product.id}" class="qty-input" value="1" min="1">
                    <button class="add-btn" data-id="${product.id}">Añadir</button>
                </div>` : '';
            partes.push(`<div class="product-card">
                <div class="prod-info prod-info--empleado">
                    <span class="prod-lab">${product.lab}</span>
                    <h3>${product.name}</h3>
                    ${principioHtml}
                    <div class="prod-precios-empleado">
                        <div class="prod-precio-item">
                            <span class="prod-precio-label">Contado</span>
                            <span class="prod-precio-valor">${pc}</span>
                        </div>
                        <div class="prod-precio-item prod-precio-item--ctacte">
                            <span class="prod-precio-label">Cta. Cte.</span>
                            <span class="prod-precio-valor">${pcc}</span>
                        </div>
                        ${(tipo === 'jefe' || tipo === 'admin') && product.stock !== undefined ? `
                        <div class="prod-precio-item prod-precio-item--stock">
                            <span class="prod-precio-label">Stock</span>
                            <span class="prod-precio-valor">${product.stock}</span>
                        </div>` : ''}
                    </div>
                    ${promoHtml}
                </div>
                ${cartHtml}
            </div>`);
        } else {
            const precioTexto = product.price === 0 ? 'Sin cargo' : `$ ${product.price.toLocaleString('es-AR')}`;
            partes.push(`<div class="product-card">
                <div class="prod-info">
                    <span class="prod-lab">${product.lab}</span>
                    <h3>${product.name}</h3>
                    ${principioHtml}
                    <p class="prod-price ${product.price === 0 ? 'prod-price--gratis' : ''}">${precioTexto}</p>
                    ${promoHtml}
                </div>
                <div class="prod-actions">
                    <input type="number" id="qty-${product.id}" class="qty-input" value="1" min="1">
                    <button class="add-btn" data-id="${product.id}">Añadir</button>
                </div>
            </div>`);
        }
    });

    partes.push('<p style="width:100%;text-align:center;color:var(--text-muted);font-size:.82rem;padding:18px 16px 8px;">¿No encontrás lo que buscás? Es posible que no tenga stock disponible. Consultanos.</p>');

    // Una sola escritura al DOM en lugar de un appendChild por producto.
    // Tampoco se llama a lucide.createIcons(): las tarjetas no tienen iconos,
    // y esa llamada recorria TODO el documento en cada tecla del buscador.
    productGrid.innerHTML = partes.join('');
}

// Los botones "Añadir" se manejan con un solo listener delegado en la grilla.
// Antes se creaban ~330 listeners nuevos en cada render (cada tecla del buscador).
if (productGrid && !productGrid.dataset.delegado) {
    productGrid.dataset.delegado = '1';
    productGrid.addEventListener('click', (e) => {
        const btn = e.target.closest('.add-btn');
        if (!btn || !productGrid.contains(btn)) return;
        const id       = parseInt(btn.dataset.id);
        const qtyInput = document.getElementById(`qty-${id}`);
        const qty      = Math.max(1, parseInt(qtyInput?.value) || 1);
        if (qtyInput) qtyInput.value = qty;
        addToCart(id, qty);
    });
}

async function fetchProducts() {
    productGrid.innerHTML = '<p style="text-align:center;width:100%;padding:40px 0;">Cargando catálogo...</p>';
    try {
        const res = await fetch(`${BASE_URL}/api/productos`, { credentials: 'include' });
        if (res.status === 401) { showLogin(); return; }
        if (!res.ok) throw new Error('Error del servidor');
        PRODUCTS = await res.json();
        cart = cart.filter(item => PRODUCTS.find(p => p.id === item.id));
        cart = cart.map(item => {
            const fresh = PRODUCTS.find(p => p.id === item.id);
            return { ...fresh, qty: item.qty };
        });
        updateCart();
        renderProducts();
    } catch (error) {
        productGrid.innerHTML = '<p style="text-align:center;color:red;width:100%;padding:40px 0;">Error al conectar con el servidor.</p>';
    }
}

// ── Carrito ────────────────────────────────────────────────────────────────────

function addToCart(productId, qtyToAdd) {
    const product  = PRODUCTS.find(p => p.id === productId);
    const existing = cart.find(item => item.id === productId);
    if (existing) {
        existing.qty += qtyToAdd;
    } else {
        cart.push({ ...product, qty: qtyToAdd });
    }
    const btn = document.querySelector(`.add-btn[data-id="${productId}"]`);
    if (btn) {
        btn.innerText = '¡Agregado!';
        setTimeout(() => btn.innerText = 'Añadir', 1500);
    }
    updateCart();
}

function updateCart() {
    const totalQty = cart.reduce((sum, item) => sum + item.qty, 0);
    cartCount.innerText = totalQty;
    cartItemsContainer.innerHTML = '';
    // El boton de vaciar solo tiene sentido si hay algo cargado.
    const btnVaciar = document.getElementById('vaciar-carrito');
    if (btnVaciar) btnVaciar.classList.toggle('hidden', cart.length === 0);
    let totalValue = 0;

    cart.forEach(item => {
        const subtotal = item.price * item.qty;
        totalValue += subtotal;
        const itemEl = document.createElement('div');
        itemEl.className = 'cart-item';
        itemEl.innerHTML = `
            <div class="cart-item-info">
                <h4>${item.name}</h4>
                <div class="cart-item-controls">
                    <button class="qty-btn minus-btn" data-id="${item.id}">-</button>
                    <span class="item-qty">${item.qty}</span>
                    <button class="qty-btn plus-btn" data-id="${item.id}">+</button>
                    <button class="remove-btn" data-id="${item.id}"><i data-lucide="trash-2"></i></button>
                </div>
            </div>
            <div class="cart-item-price">
                <small>$ ${item.price.toLocaleString('es-AR')} c/u</small>
                <span>$ ${subtotal.toLocaleString('es-AR')}</span>
            </div>
        `;
        cartItemsContainer.appendChild(itemEl);
    });

    totalPriceEl.innerText = `$ ${totalValue.toLocaleString('es-AR')}`;
    localStorage.setItem('fedafar_cart', JSON.stringify(cart));
    lucide.createIcons();

    document.querySelectorAll('.minus-btn').forEach(btn =>
        btn.addEventListener('click', () => updateItemQty(parseInt(btn.dataset.id), -1)));
    document.querySelectorAll('.plus-btn').forEach(btn =>
        btn.addEventListener('click', () => updateItemQty(parseInt(btn.dataset.id), 1)));
    document.querySelectorAll('.remove-btn').forEach(btn =>
        btn.addEventListener('click', () => removeItem(parseInt(btn.dataset.id))));
}

function updateItemQty(productId, change) {
    const existing = cart.find(item => item.id === productId);
    if (existing) {
        existing.qty += change;
        if (existing.qty <= 0) removeItem(productId);
        else updateCart();
    }
}

function removeItem(productId) {
    cart = cart.filter(item => item.id !== productId);
    updateCart();
}

// Vaciar todo el carrito de una. El carrito queda guardado en el navegador,
// asi que al volver a entrar reaparece el pedido anterior; esto deja arrancar
// de cero sin borrar producto por producto.
const btnVaciarCarrito = document.getElementById('vaciar-carrito');
if (btnVaciarCarrito) btnVaciarCarrito.addEventListener('click', () => {
    const totalQty = cart.reduce((sum, item) => sum + item.qty, 0);
    if (!cart.length) return;
    if (!confirm(`¿Vaciar el carrito? Se van a quitar ${cart.length} producto(s) (${totalQty} unidades).`)) return;
    cart = [];
    updateCart();
});

// ── Mi Cuenta ──────────────────────────────────────────────────────────────────

cuentaBtn.addEventListener('click', () => {
    cuentaModal.classList.remove('hidden');
    loadCuentaCorriente();
});
closeCuentaBtn.addEventListener('click', () => cuentaModal.classList.add('hidden'));

const backFromCuentaBtn = document.getElementById('back-from-cuenta');
if (backFromCuentaBtn) backFromCuentaBtn.addEventListener('click', () => cuentaModal.classList.add('hidden'));

// ── Todas las Cuentas (Jefe / Admin) ──────────────────────────────────────────

if (todasCuentasBtn) todasCuentasBtn.addEventListener('click', () => {
    todasCuentasModal.classList.remove('hidden');
    loadTodasCuentas();
});
if (closeTodasCuentas) closeTodasCuentas.addEventListener('click', () => todasCuentasModal.classList.add('hidden'));
const backFromTodasCuentas = document.getElementById('back-from-todas-cuentas');
if (backFromTodasCuentas) backFromTodasCuentas.addEventListener('click', () => todasCuentasModal.classList.add('hidden'));

async function loadTodasCuentas() {
    todasCuentasBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Cargando...</p>';

    try {
        const res  = await fetch(`${BASE_URL}/api/todas-cuentas`, { credentials: 'include' });
        const data = await res.json();

        if (!Array.isArray(data) || data.length === 0) {
            todasCuentasBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Sin datos.</p>';
            return;
        }

        let html = `
            <table class="cuenta-table">
                <thead>
                    <tr>
                        <th>Farmacia</th>
                        <th>Fact. pendientes</th>
                        <th>Saldo total</th>
                    </tr>
                </thead>
                <tbody>
        `;
        data.forEach(row => {
            const saldo = parseFloat(row.saldo_total) || 0;
            const saldoClass = saldo > 0 ? 'saldo-pendiente' : 'saldo-ok';
            const tieneComp = (row.comprobantes_pendientes || 0) > 0;
            const onclick = tieneComp
                ? `onclick="verComprobantesCliente(${row.genexus_client_id}, '${(row.nombre||'').replace(/'/g,"\\'")}')"`
                : '';
            html += `
                <tr class="${tieneComp ? 'cuenta-row-click' : ''}" ${onclick}>
                    <td><strong>${row.nombre}</strong>${tieneComp ? ' <span style="color:var(--text-muted);font-size:0.75rem;">›</span>' : ''}</td>
                    <td style="text-align:center">${row.comprobantes_pendientes}</td>
                    <td class="${saldoClass}">$ ${saldo.toLocaleString('es-AR', {minimumFractionDigits:2})}</td>
                </tr>
            `;
        });
        html += '</tbody></table>';
        html += '<p style="text-align:center;font-size:0.75rem;color:var(--text-muted);margin-top:10px;">Tocá una farmacia para ver sus comprobantes y descargar el PDF.</p>';
        todasCuentasBody.innerHTML = html;

    } catch (e) {
        todasCuentasBody.innerHTML = '<p style="text-align:center;color:red;padding:20px;">Error al cargar.</p>';
    }
}

async function verComprobantesCliente(gxId, nombre) {
    todasCuentasBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Cargando...</p>';
    try {
        const res  = await fetch(`${BASE_URL}/api/cliente/${gxId}/comprobantes`, { credentials: 'include' });
        const data = await res.json();
        const comps = data.comprobantes || [];

        let html = `<button class="secondary-btn" onclick="loadTodasCuentas()" style="margin-bottom:14px;">← Volver al listado</button>`;
        html += `<h3 style="color:var(--primary);margin:0 0 12px;">${data.nombre || nombre}</h3>`;

        if (comps.length === 0) {
            html += '<p style="text-align:center;padding:20px;color:var(--text-muted);">Sin comprobantes pendientes 🎉</p>';
        } else {
            html += `
                <table class="cuenta-table">
                    <thead>
                        <tr><th>Comprobante</th><th>Vence</th><th>Saldo</th><th style="text-align:center">PDF</th></tr>
                    </thead>
                    <tbody>`;
            comps.forEach(c => {
                const saldo = parseFloat(c.saldo) || 0;
                const comp  = (c.comprobante || '').replace(/'/g,"\\'");
                html += `
                    <tr>
                        <td>${c.comprobante || ''}</td>
                        <td>${(c.fecha_vencimiento || '').substring(0,10)}</td>
                        <td class="saldo-pendiente">$ ${saldo.toLocaleString('es-AR', {minimumFractionDigits:2})}</td>
                        <td style="text-align:center">
                            <button class="factura-pdf-btn" title="Descargar comprobante PDF"
                                    onclick="descargarFacturaPDF(${gxId}, '${comp}', this)">📄</button>
                        </td>
                    </tr>`;
            });
            html += '</tbody></table>';
        }
        todasCuentasBody.innerHTML = html;
    } catch (e) {
        todasCuentasBody.innerHTML = '<p style="text-align:center;color:red;padding:20px;">Error al cargar comprobantes.</p>';
    }
}

async function descargarFacturaPDF(gxId, comprobante, btn) {
    const original = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '⏳'; }
    try {
        // Sin gxId (la farmacia mirando su propia cuenta) no se manda ?cliente=:
        // el backend lo resuelve desde la sesión.
        const q = gxId ? `cliente=${gxId}&` : '';
        const url = `${BASE_URL}/api/factura-pdf?${q}comprobante=${encodeURIComponent(comprobante)}`;
        const res = await fetch(url, { credentials: 'include' });
        if (!res.ok) { alert('No se pudo generar el PDF.'); return; }
        const blob = await res.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = `comprobante_${comprobante.replace(/[^A-Za-z0-9_-]+/g, '-')}.pdf`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(objUrl), 1500);
    } catch (e) {
        alert('Error al descargar el PDF.');
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = original; }
    }
}

async function loadCuentaCorriente() {
    cuentaBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Cargando...</p>';
    cuentaSaldoTotal.innerText = '$ 0,00';

    try {
        const res  = await fetch(`${BASE_URL}/api/cta-cte`, { credentials: 'include' });
        const data = await res.json();

        if (!Array.isArray(data) || data.length === 0) {
            cuentaBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Sin comprobantes pendientes 🎉</p>';
            return;
        }

        let totalSaldo = 0;
        let html = `
            <p style="font-size:0.8rem;color:var(--text-muted);margin-bottom:12px;">
                📋 Solo se muestran comprobantes con saldo pendiente.
                Tocá 📄 para descargar el detalle de productos.
            </p>
            <table class="cuenta-table">
                <thead>
                    <tr>
                        <th>Comprobante</th>
                        <th>Vencimiento</th>
                        <th>Saldo</th>
                    </tr>
                </thead>
                <tbody>
        `;
        data.forEach(row => {
            const saldo = parseFloat(row.saldo) || 0;
            totalSaldo += saldo;
            const vence = row.fecha_vencimiento ? row.fecha_vencimiento.substring(0, 10) : '-';
            const saldoClass = saldo > 0 ? 'saldo-pendiente' : 'saldo-ok';
            // El botón va DENTRO de la celda del comprobante, no en una cuarta
            // columna: en el celular la tabla ya entra justa con tres.
            const comp = (row.comprobante || '').replace(/'/g, "\\'");
            const btnPdf = row.tiene_detalle
                ? `<button class="factura-pdf-btn" title="Descargar detalle en PDF"
                           onclick="descargarFacturaPDF(null, '${comp}', this)">📄</button>`
                : '';
            html += `
                <tr>
                    <td><span class="comp-celda">${row.comprobante || '-'}${btnPdf}</span></td>
                    <td>${vence}</td>
                    <td class="${saldoClass}">$ ${saldo.toLocaleString('es-AR', {minimumFractionDigits:2})}</td>
                </tr>
            `;
        });
        html += '</tbody></table>';

        cuentaBody.innerHTML = html;
        cuentaSaldoTotal.innerText = `$ ${totalSaldo.toLocaleString('es-AR', {minimumFractionDigits:2})}`;
        cuentaSaldoTotal.style.color = totalSaldo > 0 ? '#dc3545' : '#28a745';

    } catch (e) {
        cuentaBody.innerHTML = '<p style="text-align:center;color:red;padding:20px;">Error al cargar la cuenta.</p>';
    }
}

// ── Eventos ────────────────────────────────────────────────────────────────────

// Debounce: re-renderizar la grilla entera en cada tecla hacia lento el tipeo.
let _busqTimer = null;
searchInput.addEventListener('input', (e) => {
    const val = e.target.value;
    clearTimeout(_busqTimer);
    _busqTimer = setTimeout(() => renderProducts(val, activeCategory), 120);
});

categoryPills.forEach(pill => {
    pill.addEventListener('click', () => {
        categoryPills.forEach(p => p.classList.remove('active'));
        pill.classList.add('active');
        activeCategory = pill.dataset.cat;
        renderProducts(searchInput.value, activeCategory);
    });
});

cartBtn.addEventListener('click',    () => cartModal.classList.remove('hidden'));
closeCartBtn.addEventListener('click', () => cartModal.classList.add('hidden'));
if (backToShopBtn) backToShopBtn.addEventListener('click', () => cartModal.classList.add('hidden'));

sendOrderBtn.addEventListener('click', () => {
    if (cart.length === 0) return alert('El carrito está vacío');
    const tipo  = currentUser?.tipo_precio || 'contado';
    const label = tipo === 'cta-cte' ? 'Cuenta Corriente' : 'Contado';
    let msg = `📦 *NUEVO PEDIDO - FEDAFAR*\n💳 Precio: ${label}\n`;
    if (currentUser?.nombre) msg += `🏪 Farmacia: ${currentUser.nombre}\n`;
    if (currentUser?.genexus_client_id) msg += `🆔 ID Cliente: ${currentUser.genexus_client_id}\n`;
    msg += '\n';
    cart.forEach(item => { msg += `• ${item.name} (${item.lab}) x${item.qty}\n`; });
    msg += `\n*TOTAL ESTIMADO:* ${totalPriceEl.innerText}`;
    msg += `\n\n_Por favor confirmar stock y precios vigentes._`;

    const waUrl  = `https://wa.me/5493876835525?text=${encodeURIComponent(msg)}`;
    const popup  = window.open(waUrl);

    if (!popup) {
        // Popup bloqueado — mostrar link de respaldo en el carrito
        const existing = document.getElementById('wa-fallback');
        if (existing) existing.remove();
        const fallback = document.createElement('a');
        fallback.id        = 'wa-fallback';
        fallback.href      = waUrl;
        fallback.target    = '_blank';
        fallback.rel       = 'noopener';
        fallback.innerText = '📲 Tocá acá para enviar el pedido por WhatsApp';
        fallback.style.cssText = 'display:block;margin-top:12px;padding:12px;background:#25d366;color:#fff;border-radius:10px;text-align:center;font-weight:700;font-size:.95rem;text-decoration:none;';
        sendOrderBtn.insertAdjacentElement('afterend', fallback);
    }

    fetch(`${BASE_URL}/api/pedidos`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
            tipo_precio: tipo,
            items: cart.map(i => ({ name: i.name, lab: i.lab, qty: i.qty })),
            total_estimado: cart.reduce((sum, i) => sum + i.price * i.qty, 0),
        })
    }).catch(() => {});
});

// ── Préstamos ──────────────────────────────────────────────────────────────────

const prestamosBtn      = document.getElementById('prestamos-btn');
const prestamosModal    = document.getElementById('prestamos-modal');
const closePrestamosBtn = document.getElementById('close-prestamos');
const backFromPrestamos = document.getElementById('back-from-prestamos');
const prestamosBody     = document.getElementById('prestamos-body');
const toggleSolicitudBtn = document.getElementById('toggle-solicitud-btn');
const solicitudForm     = document.getElementById('solicitud-form');
const pEmpleadoSel      = document.getElementById('p-empleado-sel');
const pMontoInput       = document.getElementById('p-monto-input');
const pCuotasInput      = document.getElementById('p-cuotas-input');
const pCuotaInput       = document.getElementById('p-cuota-input');
const pMotivoInput      = document.getElementById('p-motivo-input');
const pSolicitarBtn     = document.getElementById('p-solicitar-btn');
const pSolicitarMsg     = document.getElementById('p-solicitar-msg');
const aprobarModal      = document.getElementById('aprobar-modal');
const closeAprobarBtn   = document.getElementById('close-aprobar');
const aprobarNombre     = document.getElementById('aprobar-empleado-nombre');
const apMontoInput      = document.getElementById('ap-monto-input');
const apCuotasInput     = document.getElementById('ap-cuotas-input');
const apCuotaInput      = document.getElementById('ap-cuota-input');
const apNotaInput       = document.getElementById('ap-nota-input');
const apSubmitBtn       = document.getElementById('ap-submit-btn');
const apMsg             = document.getElementById('ap-msg');
const pagoModal         = document.getElementById('pago-modal');
const closePagoBtn      = document.getElementById('close-pago');
const pagoSaldoInfo     = document.getElementById('pago-saldo-info');
const pagoMontoInput    = document.getElementById('pago-monto-input');
const pagoNotaInput     = document.getElementById('pago-nota-input');
const pagoSubmitBtn     = document.getElementById('pago-submit-btn');
const pagoMsg           = document.getElementById('pago-msg');

let currentPrestamoId = null;
let pagoDirecto       = false;   // true cuando jefe registra pago confirmado directo
const prestamosCountBadge = document.getElementById('prestamos-count');

async function actualizarBadgePrestamos() {
    try {
        const res  = await fetch(`${BASE_URL}/api/prestamos/pendientes-count`, { credentials: 'include' });
        const data = await res.json();
        const n    = data.count || 0;
        if (n > 0) {
            prestamosCountBadge.textContent = n;
            prestamosCountBadge.classList.remove('hidden');
        } else {
            prestamosCountBadge.classList.add('hidden');
        }
    } catch (e) {
        prestamosCountBadge.classList.add('hidden');
    }
}

async function cargarEmpleadosPrestamos() {
    try {
        const res  = await fetch(`${BASE_URL}/api/docs/empleados-lista`, { credentials: 'include' });
        const list = await res.json();
        pEmpleadoSel.innerHTML = '<option value="">Seleccioná un empleado...</option>';
        list.forEach(emp => {
            const opt = document.createElement('option');
            opt.value       = emp.id;
            opt.textContent = emp.nombre;
            pEmpleadoSel.appendChild(opt);
        });
    } catch (e) {
        pEmpleadoSel.innerHTML = '<option value="">Error al cargar empleados</option>';
    }
}

prestamosBtn.addEventListener('click', openPrestamosModal);
closePrestamosBtn.addEventListener('click', () => { prestamosModal.classList.add('hidden'); actualizarBadgePrestamos(); });
backFromPrestamos.addEventListener('click',  () => { prestamosModal.classList.add('hidden'); actualizarBadgePrestamos(); });

toggleSolicitudBtn.addEventListener('click', () => {
    const abierto = !solicitudForm.classList.contains('hidden');
    solicitudForm.classList.toggle('hidden', abierto);
    toggleSolicitudBtn.textContent = abierto ? '+ Nuevo Préstamo' : '— Cancelar';
});

async function openPrestamosModal() {
    prestamosModal.classList.remove('hidden');
    solicitudForm.classList.add('hidden');
    pSolicitarMsg.classList.add('hidden');

    const esGest = currentUser?.tipo_precio === 'jefe' || currentUser?.tipo_precio === 'admin';
    if (esGest) {
        toggleSolicitudBtn.classList.remove('hidden');
        toggleSolicitudBtn.textContent = '+ Nuevo Préstamo';
        await cargarEmpleadosPrestamos();
    } else {
        toggleSolicitudBtn.classList.add('hidden');
    }

    await loadPrestamos();
}

async function loadPrestamos() {
    prestamosBody.innerHTML = '<p style="text-align:center;padding:20px;color:var(--text-muted);">Cargando...</p>';
    try {
        const res  = await fetch(`${BASE_URL}/api/prestamos`, { credentials: 'include' });
        const data = await res.json();

        if (!Array.isArray(data) || data.length === 0) {
            prestamosBody.innerHTML = '<p style="text-align:center;padding:30px;color:var(--text-muted);">Sin préstamos registrados.</p>';
            return;
        }

        // Cargar pagos para cada préstamo activo/saldado
        const pagosMap = {};
        await Promise.all(
            data
              .filter(p => p.estado === 'aprobado' || p.estado === 'saldado')
              .map(async p => {
                  const r = await fetch(`${BASE_URL}/api/prestamos/${p.id}/pagos`, { credentials: 'include' });
                  pagosMap[p.id] = await r.json();
              })
        );

        prestamosBody.innerHTML = data.map(p => renderPrestamoCarta(p, pagosMap[p.id] || [])).join('');
        lucide.createIcons();
    } catch (e) {
        prestamosBody.innerHTML = '<p style="text-align:center;color:red;padding:20px;">Error al cargar préstamos.</p>';
    }
}

function renderPrestamoCarta(p, pagos) {
    const tipo   = currentUser?.tipo_precio;
    const esGest = tipo === 'jefe' || tipo === 'admin';
    const nombre = p.clientes?.nombre || '';

    const estadoBadge = {
        pendiente: '<span class="prestamo-badge badge-pendiente">⏳ Pendiente</span>',
        aprobado:  '<span class="prestamo-badge badge-aprobado">✅ Activo</span>',
        rechazado: '<span class="prestamo-badge badge-rechazado">❌ Rechazado</span>',
        saldado:   '<span class="prestamo-badge badge-saldado">🏁 Saldado</span>',
        cancelado: '<span class="prestamo-badge badge-rechazado">🚫 Cancelado</span>',
    }[p.estado] || p.estado;

    const fecha = p.created_at?.substring(0, 10);
    const monto = n => `$${parseFloat(n || 0).toLocaleString('es-AR', {minimumFractionDigits:0})}`;

    let cuerpo = '';

    if (p.estado === 'pendiente') {
        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Solicitado</span>
                <span class="prestamo-monto-valor">${monto(p.monto_solicitado)}</span>
            </div>
            ${p.motivo ? `<p class="prestamo-motivo">"${p.motivo}"</p>` : ''}
            ${esGest ? `
            <div class="prestamo-acciones">
                <button class="doc-btn doc-btn--firmar" onclick="abrirAprobarModal('${p.id}','${nombre.replace(/'/g,"\\'")}',${p.monto_solicitado})">
                    ✅ Aprobar
                </button>
                <button class="doc-btn prestamo-btn-rechazar" onclick="rechazarPrestamo('${p.id}')">
                    ❌ Rechazar
                </button>
            </div>` : '<p class="prestamo-motivo" style="color:var(--text-muted)">Aguardando revisión del jefe.</p>'}
        `;
    } else if (p.estado === 'aprobado' || p.estado === 'saldado') {
        const saldo     = parseFloat(p.saldo_pendiente || 0);
        const aprobado  = parseFloat(p.monto_aprobado || 0);
        const pagado    = aprobado - saldo;
        const pct       = aprobado > 0 ? Math.round((pagado / aprobado) * 100) : 0;
        const cuotas    = p.cuotas_total || 1;
        const mCuota    = p.monto_cuota  || 0;

        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Aprobado</span>
                <span class="prestamo-monto-valor">${monto(p.monto_aprobado)}</span>
            </div>
            ${saldo > 0 ? `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Saldo pendiente</span>
                <span class="prestamo-monto-valor" style="color:#dc2626">${monto(saldo)}</span>
            </div>` : ''}
            ${mCuota > 0 ? `<p class="prestamo-motivo">${cuotas} cuota${cuotas>1?'s':''} de ${monto(mCuota)}</p>` : ''}
            ${p.condiciones_nota ? `<p class="prestamo-motivo">${p.condiciones_nota}</p>` : ''}
            <div class="prestamo-barra-wrap">
                <div class="prestamo-barra" style="width:${pct}%"></div>
            </div>
            <p class="prestamo-motivo" style="text-align:right">${monto(pagado)} pagado de ${monto(aprobado)}</p>
            ${renderPagos(pagos, esGest, p.estado === 'aprobado' && saldo > 0)}
        `;
    } else if (p.estado === 'rechazado') {
        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Solicitado</span>
                <span class="prestamo-monto-valor">${monto(p.monto_solicitado)}</span>
            </div>
            ${p.nota_rechazo ? `<p class="prestamo-motivo">Motivo: "${p.nota_rechazo}"</p>` : ''}
        `;
    }

    return `
        <div class="prestamo-card">
            <div class="prestamo-card-header">
                ${esGest && nombre ? `<span class="prestamo-empleado">${nombre}</span>` : ''}
                ${estadoBadge}
                <span class="prestamo-fecha">${fecha}</span>
            </div>
            ${cuerpo}
        </div>`;
}

function renderPagos(pagos, esGest, puedeInformar) {
    if (!pagos || pagos.length === 0) {
        if (!puedeInformar || !esGest) return '';
        return '';   // prestamoId no disponible en este punto, se maneja desde renderPrestamoCarta
    }

    const monto = n => `$${parseFloat(n || 0).toLocaleString('es-AR', {minimumFractionDigits:0})}`;
    let html = '<div class="prestamo-pagos-lista">';
    let prestamoId = '';

    pagos.forEach(pago => {
        prestamoId = pago.prestamo_id;
        const fecha = pago.fecha_informado?.substring(0, 10);
        if (pago.estado === 'informado') {
            html += `
                <div class="pago-item pago-informado">
                    <div>
                        <span class="pago-icono">⏳</span>
                        <strong>${monto(pago.monto)}</strong>
                        <span class="pago-fecha">${fecha} · informado</span>
                        ${pago.nota_empleado ? `<span class="pago-nota">"${pago.nota_empleado}"</span>` : ''}
                    </div>
                    ${esGest ? `
                    <div class="pago-acciones">
                        <button class="pago-btn pago-btn-ok" onclick="confirmarPago('${pago.id}')">✅</button>
                        <button class="pago-btn pago-btn-no" onclick="rechazarPago('${pago.id}')">❌</button>
                    </div>` : ''}
                </div>`;
        } else if (pago.estado === 'confirmado') {
            const fConf = pago.fecha_confirmado?.substring(0, 10);
            html += `
                <div class="pago-item pago-confirmado">
                    <span class="pago-icono">✅</span>
                    <strong>${monto(pago.monto)}</strong>
                    <span class="pago-fecha">${fecha} · confirmado ${fConf}</span>
                </div>`;
        } else if (pago.estado === 'rechazado') {
            html += `
                <div class="pago-item pago-rechazado">
                    <span class="pago-icono">❌</span>
                    <strong>${monto(pago.monto)}</strong>
                    <span class="pago-fecha">${fecha} · rechazado</span>
                    ${pago.nota_jefe ? `<span class="pago-nota">"${pago.nota_jefe}"</span>` : ''}
                </div>`;
        }
    });
    html += '</div>';

    // Botón de pago — solo jefe/admin pueden registrar pagos directos
    const hayInformado = pagos.some(p => p.estado === 'informado');
    if (puedeInformar && !hayInformado && esGest) {
        html += `
            <div class="prestamo-acciones">
                <button class="doc-btn doc-btn--firmar" onclick="abrirPagoDirectoModal('${prestamoId}')">
                    💰 Registrar Pago
                </button>
            </div>`;
    }
    return html;
}

// Redefinir para pasar el prestamoId correctamente
function renderPrestamoCarta(p, pagos) {
    const tipo   = currentUser?.tipo_precio;
    const esGest = tipo === 'jefe' || tipo === 'admin';
    const nombre = p.clientes?.nombre || '';
    const estadoBadge = {
        pendiente: '<span class="prestamo-badge badge-pendiente">⏳ Pendiente</span>',
        aprobado:  '<span class="prestamo-badge badge-aprobado">✅ Activo</span>',
        rechazado: '<span class="prestamo-badge badge-rechazado">❌ Rechazado</span>',
        saldado:   '<span class="prestamo-badge badge-saldado">🏁 Saldado</span>',
        cancelado: '<span class="prestamo-badge badge-rechazado">🚫 Cancelado</span>',
    }[p.estado] || p.estado;
    const fecha = p.created_at?.substring(0, 10);
    const monto = n => `$${parseFloat(n || 0).toLocaleString('es-AR', {minimumFractionDigits:0})}`;

    let cuerpo = '';
    if (p.estado === 'pendiente') {
        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Solicitado</span>
                <span class="prestamo-monto-valor">${monto(p.monto_solicitado)}</span>
            </div>
            ${p.motivo ? `<p class="prestamo-motivo">"${p.motivo}"</p>` : ''}
            ${esGest ? `
            <div class="prestamo-acciones">
                <button class="doc-btn doc-btn--firmar" onclick="abrirAprobarModal('${p.id}','${nombre.replace(/'/g,"\\'")}',${p.monto_solicitado})">✅ Aprobar</button>
                <button class="doc-btn prestamo-btn-rechazar" onclick="rechazarPrestamo('${p.id}')">❌ Rechazar</button>
            </div>` : '<p class="prestamo-motivo" style="color:var(--text-muted);">Aguardando revisión.</p>'}`;

    } else if (p.estado === 'aprobado' || p.estado === 'saldado') {
        const saldo    = parseFloat(p.saldo_pendiente || 0);
        const aprobado = parseFloat(p.monto_aprobado || 0);
        const pagado   = aprobado - saldo;
        const pct      = aprobado > 0 ? Math.round((pagado / aprobado) * 100) : 0;
        const cuotas   = p.cuotas_total || 1;
        const mCuota   = p.monto_cuota  || 0;
        const hayInformado = pagos.some(pg => pg.estado === 'informado');
        const puedeInformar = p.estado === 'aprobado' && saldo > 0 && !hayInformado;

        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Aprobado</span>
                <span class="prestamo-monto-valor">${monto(aprobado)}</span>
            </div>
            ${saldo > 0 ? `<div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Saldo pendiente</span>
                <span class="prestamo-monto-valor" style="color:#dc2626">${monto(saldo)}</span>
            </div>` : ''}
            ${mCuota > 0 ? `<p class="prestamo-motivo">${cuotas} cuota${cuotas>1?'s':''} de ${monto(mCuota)}</p>` : ''}
            ${p.condiciones_nota ? `<p class="prestamo-motivo">${p.condiciones_nota}</p>` : ''}
            <div class="prestamo-barra-wrap">
                <div class="prestamo-barra" style="width:${pct}%"></div>
            </div>
            <p class="prestamo-motivo" style="text-align:right;margin-top:2px;">${monto(pagado)} pagado de ${monto(aprobado)}</p>
            ${renderPagosDe(p.id, pagos, esGest, puedeInformar)}
        `;
    } else if (p.estado === 'rechazado') {
        cuerpo = `
            <div class="prestamo-monto-row">
                <span class="prestamo-monto-label">Solicitado</span>
                <span class="prestamo-monto-valor">${monto(p.monto_solicitado)}</span>
            </div>
            ${p.nota_rechazo ? `<p class="prestamo-motivo">Motivo: "${p.nota_rechazo}"</p>` : ''}`;
    }

    return `
        <div class="prestamo-card">
            <div class="prestamo-card-header">
                ${esGest && nombre ? `<span class="prestamo-empleado">${nombre}</span>` : ''}
                ${estadoBadge}
                <span class="prestamo-fecha">${fecha}</span>
            </div>
            ${cuerpo}
        </div>`;
}

function renderPagosDe(prestamoId, pagos, esGest, puedeInformar) {
    const monto = n => `$${parseFloat(n || 0).toLocaleString('es-AR', {minimumFractionDigits:0})}`;
    let html = '';
    if (pagos && pagos.length > 0) {
        html += '<div class="prestamo-pagos-lista">';
        pagos.forEach(pago => {
            const fecha = pago.fecha_informado?.substring(0, 10);
            if (pago.estado === 'informado') {
                html += `
                    <div class="pago-item pago-informado">
                        <div class="pago-info">
                            <span>⏳ <strong>${monto(pago.monto)}</strong> · ${fecha}</span>
                            ${pago.nota_empleado ? `<span class="pago-nota">"${pago.nota_empleado}"</span>` : ''}
                        </div>
                        ${esGest ? `
                        <div class="pago-acciones">
                            <button class="pago-btn pago-btn-ok" onclick="confirmarPago('${pago.id}')">✅</button>
                            <button class="pago-btn pago-btn-no" onclick="rechazarPago('${pago.id}')">❌</button>
                        </div>` : ''}
                    </div>`;
            } else if (pago.estado === 'confirmado') {
                html += `
                    <div class="pago-item pago-confirmado">
                        ✅ <strong>${monto(pago.monto)}</strong>
                        <span class="pago-fecha"> · ${fecha}</span>
                    </div>`;
            } else {
                html += `
                    <div class="pago-item pago-rechazado">
                        ❌ <strong>${monto(pago.monto)}</strong> · rechazado
                        ${pago.nota_jefe ? `<span class="pago-nota"> "${pago.nota_jefe}"</span>` : ''}
                    </div>`;
            }
        });
        html += '</div>';
    }
    if (puedeInformar) {
        html += `<div class="prestamo-acciones">
            <button class="doc-btn doc-btn--firmar" onclick="abrirPagoModal('${prestamoId}')">
                💸 Informar Pago
            </button>
        </div>`;
    }
    return html;
}

// Crear préstamo (solo jefe/admin)
pSolicitarBtn.addEventListener('click', async () => {
    const empleadoId = pEmpleadoSel.value;
    const monto      = parseFloat(pMontoInput.value);
    const cuotas     = parseInt(pCuotasInput.value) || 1;
    const montoCuota = parseFloat(pCuotaInput.value) || 0;
    const nota       = pMotivoInput.value.trim();
    pSolicitarMsg.classList.add('hidden');

    if (!empleadoId)             { mostrarDocMsg(pSolicitarMsg, 'Seleccioná un empleado', 'error'); return; }
    if (!monto || monto <= 0)    { mostrarDocMsg(pSolicitarMsg, 'Ingresá un monto válido', 'error'); return; }
    if (cuotas < 1)              { mostrarDocMsg(pSolicitarMsg, 'Las cuotas deben ser al menos 1', 'error'); return; }

    pSolicitarBtn.disabled    = true;
    pSolicitarBtn.textContent = 'Guardando...';
    try {
        const res  = await fetch(`${BASE_URL}/api/prestamos`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                empleado_id:      empleadoId,
                monto,
                cuotas,
                monto_cuota:      montoCuota || null,
                condiciones_nota: nota || null,
            }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            mostrarDocMsg(pSolicitarMsg, '✅ Préstamo creado exitosamente', 'ok');
            pEmpleadoSel.value = '';
            pMontoInput.value  = '';
            pCuotasInput.value = '1';
            pCuotaInput.value  = '';
            pMotivoInput.value = '';
            solicitudForm.classList.add('hidden');
            toggleSolicitudBtn.textContent = '+ Nuevo Préstamo';
            await loadPrestamos();
        } else {
            mostrarDocMsg(pSolicitarMsg, data.error || 'Error desconocido', 'error');
        }
    } catch (e) {
        mostrarDocMsg(pSolicitarMsg, 'Error al conectar', 'error');
    } finally {
        pSolicitarBtn.disabled    = false;
        pSolicitarBtn.textContent = 'Crear Préstamo';
    }
});

// Aprobar préstamo
closeAprobarBtn.addEventListener('click', () => aprobarModal.classList.add('hidden'));

function abrirAprobarModal(prestamoId, nombreEmp, montoSolicitado) {
    currentPrestamoId = prestamoId;
    aprobarNombre.textContent = `${nombreEmp} · solicitó $${parseFloat(montoSolicitado).toLocaleString('es-AR')}`;
    apMontoInput.value  = montoSolicitado;
    apCuotasInput.value = 1;
    apCuotaInput.value  = '';
    apNotaInput.value   = '';
    apMsg.classList.add('hidden');
    aprobarModal.classList.remove('hidden');
}

apSubmitBtn.addEventListener('click', async () => {
    const montoAp = parseFloat(apMontoInput.value);
    const cuotas  = parseInt(apCuotasInput.value) || 1;
    const mCuota  = parseFloat(apCuotaInput.value) || 0;
    const nota    = apNotaInput.value.trim();
    apMsg.classList.add('hidden');

    if (!montoAp || montoAp <= 0) { mostrarDocMsg(apMsg, 'Ingresá un monto válido', 'error'); return; }

    apSubmitBtn.disabled    = true;
    apSubmitBtn.textContent = 'Aprobando...';
    try {
        const res  = await fetch(`${BASE_URL}/api/prestamos/${currentPrestamoId}/aprobar`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ monto_aprobado: montoAp, cuotas, monto_cuota: mCuota, condiciones_nota: nota }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            aprobarModal.classList.add('hidden');
            await loadPrestamos();
        } else {
            mostrarDocMsg(apMsg, data.error || 'Error', 'error');
        }
    } catch (e) {
        mostrarDocMsg(apMsg, 'Error al conectar', 'error');
    } finally {
        apSubmitBtn.disabled    = false;
        apSubmitBtn.textContent = 'Confirmar Aprobación';
    }
});

async function rechazarPrestamo(prestamoId) {
    const nota = prompt('Motivo del rechazo (opcional):') ?? null;
    if (nota === null) return; // canceló
    try {
        await fetch(`${BASE_URL}/api/prestamos/${prestamoId}/rechazar`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nota }),
        });
        await loadPrestamos();
    } catch (e) { alert('Error al rechazar'); }
}

// Registrar / Informar pago
closePagoBtn.addEventListener('click', () => { pagoModal.classList.add('hidden'); pagoDirecto = false; });

function abrirPagoDirectoModal(prestamoId) {
    pagoDirecto         = true;
    currentPrestamoId   = prestamoId;
    pagoSaldoInfo.textContent = 'Registrar pago — se confirma directamente';
    pagoMontoInput.value = '';
    pagoNotaInput.value  = '';
    pagoMsg.classList.add('hidden');
    pagoModal.classList.remove('hidden');
}

function abrirPagoModal(prestamoId) {
    pagoDirecto         = false;
    currentPrestamoId   = prestamoId;
    pagoSaldoInfo.textContent = '';
    pagoMontoInput.value = '';
    pagoNotaInput.value  = '';
    pagoMsg.classList.add('hidden');
    pagoModal.classList.remove('hidden');
}

pagoSubmitBtn.addEventListener('click', async () => {
    const monto = parseFloat(pagoMontoInput.value);
    const nota  = pagoNotaInput.value.trim();
    pagoMsg.classList.add('hidden');

    if (!monto || monto <= 0) { mostrarDocMsg(pagoMsg, 'Ingresá un monto válido', 'error'); return; }

    pagoSubmitBtn.disabled    = true;
    pagoSubmitBtn.textContent = 'Guardando...';

    const endpoint = pagoDirecto
        ? `${BASE_URL}/api/prestamos/${currentPrestamoId}/pago-directo`
        : `${BASE_URL}/api/prestamos/${currentPrestamoId}/pagos`;

    try {
        const res  = await fetch(endpoint, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ monto, nota }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            const msg = pagoDirecto ? '✅ Pago registrado y confirmado.' : '✅ Pago informado. El jefe lo confirmará pronto.';
            mostrarDocMsg(pagoMsg, msg, 'ok');
            setTimeout(async () => {
                pagoModal.classList.add('hidden');
                pagoDirecto = false;
                await loadPrestamos();
                actualizarBadgePrestamos();
            }, 1500);
        } else {
            mostrarDocMsg(pagoMsg, data.error || 'Error', 'error');
        }
    } catch (e) {
        mostrarDocMsg(pagoMsg, 'Error al conectar', 'error');
    } finally {
        pagoSubmitBtn.disabled    = false;
        pagoSubmitBtn.textContent = 'Confirmar Pago';
    }
});

async function confirmarPago(pagoId) {
    try {
        const res  = await fetch(`${BASE_URL}/api/prestamos/pagos/${pagoId}/confirmar`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nota: '' }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            await loadPrestamos();
            actualizarBadgePrestamos();
        } else {
            alert('Error: ' + (data.error || 'desconocido'));
        }
    } catch (e) { alert('Error al confirmar pago'); }
}

async function rechazarPago(pagoId) {
    const nota = prompt('Motivo del rechazo (opcional):') ?? null;
    if (nota === null) return;
    try {
        await fetch(`${BASE_URL}/api/prestamos/pagos/${pagoId}/rechazar`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nota }),
        });
        await loadPrestamos();
        actualizarBadgePrestamos();
    } catch (e) { alert('Error'); }
}

// ── Documentos de empleados ────────────────────────────────────────────────────

const TIPO_LABEL = {
    recibo_sueldo:   'Recibo de Sueldo',
    credencial_art:  'Credencial ART',
    seguro_vehiculo: 'Seguro Vehículo',
    carnet_conducir: 'Carnet de Conducir',
};

let activeDocsTab = 'recibos';

// Panel DOM refs (por tab)
const panelRecibos      = document.getElementById('docs-panel-recibos');
const panelDocumentacion = document.getElementById('docs-panel-documentacion');
const panelSubir        = document.getElementById('docs-panel-subir');
const tabSubirBtn       = document.getElementById('docs-tab-subir');

docsBtn.addEventListener('click', () => openDocsModal());
closeDocsBtn.addEventListener('click', () => docsModal.classList.add('hidden'));
backFromDocs.addEventListener('click',  () => docsModal.classList.add('hidden'));

// Cambio de pestaña
document.querySelectorAll('.docs-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        activeDocsTab = tab.dataset.tab;
        document.querySelectorAll('.docs-tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        panelRecibos.classList.add('hidden');
        panelDocumentacion.classList.add('hidden');
        panelSubir.classList.add('hidden');

        if (activeDocsTab === 'recibos') {
            panelRecibos.classList.remove('hidden');
            loadDocs('recibos');
        } else if (activeDocsTab === 'documentacion') {
            panelDocumentacion.classList.remove('hidden');
            loadDocs('documentacion');
        } else if (activeDocsTab === 'subir') {
            panelSubir.classList.remove('hidden');
        }
    });
});

async function openDocsModal() {
    docsModal.classList.remove('hidden');
    const tipo     = currentUser?.tipo_precio;
    const esGestor = tipo === 'jefe' || tipo === 'admin';

    // Mostrar pestaña "Subir" solo para gestores
    tabSubirBtn.classList.toggle('hidden', !esGestor);
    if (esGestor) await cargarEmpleadosSelector();

    // Arrancar siempre en la pestaña Recibos
    activeDocsTab = 'recibos';
    document.querySelectorAll('.docs-tab').forEach(t => t.classList.remove('active'));
    document.querySelector('.docs-tab[data-tab="recibos"]').classList.add('active');
    panelRecibos.classList.remove('hidden');
    panelDocumentacion.classList.add('hidden');
    panelSubir.classList.add('hidden');

    await loadDocs('recibos');
}

async function cargarEmpleadosSelector() {
    try {
        const res  = await fetch(`${BASE_URL}/api/docs/empleados-lista`, { credentials: 'include' });
        const list = await res.json();
        docsEmpleadoSel.innerHTML = '<option value="">Seleccioná un empleado...</option>';
        list.forEach(emp => {
            const opt = document.createElement('option');
            opt.value       = emp.id;
            opt.textContent = `${emp.nombre} (${emp.tipo_precio})`;
            docsEmpleadoSel.appendChild(opt);
        });
    } catch (e) {
        docsEmpleadoSel.innerHTML = '<option value="">Error al cargar empleados</option>';
    }
}

async function loadDocs(categoria) {
    const panel = categoria === 'recibos' ? panelRecibos : panelDocumentacion;
    panel.innerHTML = '<p style="text-align:center;padding:20px;color:var(--text-muted);">Cargando...</p>';

    try {
        const res  = await fetch(`${BASE_URL}/api/docs?categoria=${categoria}`, { credentials: 'include' });
        const data = await res.json();

        if (!Array.isArray(data) || data.length === 0) {
            const msg = categoria === 'recibos'
                ? 'Sin recibos de sueldo aún.'
                : 'Sin documentación cargada aún.';
            panel.innerHTML = `<p style="text-align:center;padding:30px;color:var(--text-muted);">${msg}</p>`;
            return;
        }

        panel.innerHTML = categoria === 'recibos'
            ? renderRecibos(data)
            : renderDocumentacion(data);
        lucide.createIcons();
    } catch (e) {
        panel.innerHTML = '<p style="text-align:center;color:red;padding:20px;">Error al cargar.</p>';
    }
}

function renderRecibos(docs) {
    const miId    = currentUser?.id;
    const esAdmin = ['jefe', 'admin'].includes(currentUser?.tipo_precio);
    // Agrupar por período
    const grupos = {};
    docs.forEach(doc => {
        const key = doc.periodo || 'Sin período';
        if (!grupos[key]) grupos[key] = [];
        grupos[key].push(doc);
    });

    let html = '';
    // Buscador (solo en vista de control): filtra por nombre de empleado o período
    if (esAdmin) {
        html += `<div style="position:sticky;top:0;background:#fff;z-index:2;padding:8px 12px 10px;">
            <input id="recibos-buscar" oninput="filtrarRecibos(this.value)" placeholder="🔍 Buscar empleado o período..."
                style="width:100%;padding:9px 11px;border:1px solid var(--border);border-radius:8px;font-size:.85rem;box-sizing:border-box;">
        </div>`;
    }
    Object.entries(grupos).forEach(([periodo, lista]) => {
        // En vista de control (jefe/admin): contador de firmados
        if (esAdmin) {
            const firmados = lista.filter(d => d.estado === 'firmado').length;
            const todos    = firmados === lista.length;
            const color    = todos ? '#16a34a' : '#d97706';
            const exportBtn = todos
                ? ` · <span onclick="exportarRecibos('${periodo}')" style="cursor:pointer;text-decoration:underline;color:#1d4ed8;">⬇️ Exportar PDF firmado</span>`
                : '';
            html += `<div class="doc-grupo-titulo">${periodo}
                <span style="float:right;font-weight:700;color:${color};">Firmados ${firmados}/${lista.length}${exportBtn}</span></div>`;
        } else {
            html += `<div class="doc-grupo-titulo">${periodo}</div>`;
        }
        // En control, ordenar: primero los pendientes de firma
        if (esAdmin) lista.sort((a, b) => (a.estado === 'firmado') - (b.estado === 'firmado'));
        lista.forEach(doc => {
            const esFirmado = doc.estado === 'firmado';
            const esMio     = String(doc.empleado_id) === String(miId);
            // Título: en control mostramos el NOMBRE del empleado; si no, el archivo
            const titulo = esAdmin ? (doc.empleado_nombre || doc.nombre_archivo) : doc.nombre_archivo;
            const busca = `${titulo} ${periodo} ${esFirmado ? 'firmado' : 'pendiente'}`.toLowerCase();
            html += `
                <div class="doc-card" data-search="${busca.replace(/"/g, '')}">
                    <div class="doc-info">
                        <strong class="doc-nombre">${titulo}</strong>
                        ${esFirmado
                            ? `<span class="doc-estado estado-firmado">✅ Firmado el ${doc.firma_timestamp?.substring(0,10)} — ${doc.firma_nombre}</span>`
                            : `<span class="doc-estado estado-pendiente">⏳ Pendiente de firma</span>`}
                    </div>
                    <div class="doc-acciones">
                        <button class="doc-btn" onclick="descargarDoc('${doc.id}','${doc.nombre_archivo}')" title="Descargar">
                            <i data-lucide="download"></i>
                        </button>
                        ${!esFirmado && esMio ? `
                        <button class="doc-btn doc-btn--firmar" onclick="openSignPad('${doc.id}','${doc.nombre_archivo.replace(/'/g,"\\'")}')">
                            ✍️ Firmar
                        </button>` : ''}
                    </div>
                </div>`;
        });
    });
    return html;
}

// Exporta el PDF consolidado del período (todos los recibos + firmas)
async function exportarRecibos(periodo) {
    try {
        const res = await fetch(`${BASE_URL}/api/docs/recibos/export?periodo=${encodeURIComponent(periodo)}`, { credentials: 'include' });
        if (!res.ok) {
            const d = await res.json().catch(() => ({}));
            alert('Error: ' + (d.error || `HTTP ${res.status}`));
            return;
        }
        const blob = await res.blob();
        const url  = URL.createObjectURL(blob);
        const a    = document.createElement('a');
        a.href = url;
        a.download = `recibos_firmados_${periodo.replace(/\//g, '-')}.pdf`;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        URL.revokeObjectURL(url);
    } catch (e) {
        alert('Error al exportar el PDF');
    }
}

// Filtra las tarjetas de recibos por nombre/período/estado (buscador del control)
function filtrarRecibos(q) {
    q = (q || '').toLowerCase().trim();
    const panel = document.getElementById('docs-panel-recibos');
    if (!panel) return;
    panel.querySelectorAll('.doc-card').forEach(c => {
        const t = c.getAttribute('data-search') || '';
        c.style.display = (!q || t.includes(q)) ? '' : 'none';
    });
    // Ocultar el título de un período si no le quedó ninguna tarjeta visible
    panel.querySelectorAll('.doc-grupo-titulo').forEach(h => {
        let n = h.nextElementSibling, visible = false;
        while (n && !n.classList.contains('doc-grupo-titulo')) {
            if (n.classList.contains('doc-card') && n.style.display !== 'none') { visible = true; break; }
            n = n.nextElementSibling;
        }
        h.style.display = (visible || !q) ? '' : 'none';
    });
}

function renderDocumentacion(docs) {
    const miId = currentUser?.id;
    // Agrupar por tipo de documento
    const grupos = {};
    docs.forEach(doc => {
        const key = TIPO_LABEL[doc.tipo] || doc.tipo;
        if (!grupos[key]) grupos[key] = [];
        grupos[key].push(doc);
    });

    let html = '';
    Object.entries(grupos).forEach(([tipoLabel, lista]) => {
        html += `<div class="doc-grupo-titulo">${tipoLabel}</div>`;
        lista.forEach(doc => {
            const fecha = doc.created_at ? doc.created_at.substring(0, 10) : '';
            html += `
                <div class="doc-card">
                    <div class="doc-info">
                        <strong class="doc-nombre">${doc.nombre_archivo}</strong>
                        <span class="doc-estado" style="color:var(--text-muted);">Subido el ${fecha}</span>
                    </div>
                    <div class="doc-acciones">
                        <button class="doc-btn" onclick="descargarDoc('${doc.id}','${doc.nombre_archivo}')" title="Descargar">
                            <i data-lucide="download"></i>
                        </button>
                    </div>
                </div>`;
        });
    });
    return html;
}

async function descargarDoc(docId, nombre) {
    try {
        const res  = await fetch(`${BASE_URL}/api/docs/descargar/${docId}`, { credentials: 'include' });
        const data = await res.json();
        if (data.url) {
            const a = document.createElement('a');
            a.href   = data.url;
            a.target = '_blank';
            a.rel    = 'noopener';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
        } else {
            alert('Error: ' + (data.error || 'No se pudo descargar'));
        }
    } catch (e) {
        alert('Error al descargar el documento');
    }
}

// Subida (admin / jefe)
docsFileInput.addEventListener('change', () => {
    docsFileName.textContent = docsFileInput.files[0]?.name || 'Ningún archivo seleccionado';
});

docsUploadBtn.addEventListener('click', async () => {
    const empleadoId = docsEmpleadoSel.value;
    const tipo       = docsTipoSel.value;
    const periodo    = docsPeriodoInput.value.trim();
    const file       = docsFileInput.files[0];

    docsUploadMsg.classList.add('hidden');
    if (!empleadoId) { mostrarDocMsg(docsUploadMsg, 'Seleccioná un empleado', 'error'); return; }
    if (!file)       { mostrarDocMsg(docsUploadMsg, 'Seleccioná un archivo PDF', 'error'); return; }

    docsUploadBtn.disabled    = true;
    docsUploadBtn.textContent = 'Subiendo...';

    const fd = new FormData();
    fd.append('empleado_id', empleadoId);
    fd.append('tipo',        tipo);
    fd.append('periodo',     periodo);
    fd.append('archivo',     file);

    try {
        const res  = await fetch(`${BASE_URL}/api/docs/subir`, { method: 'POST', credentials: 'include', body: fd });
        const data = await res.json();
        if (res.ok && data.ok) {
            mostrarDocMsg(docsUploadMsg, '✅ Documento subido exitosamente', 'ok');
            docsFileInput.value      = '';
            docsFileName.textContent = 'Ningún archivo seleccionado';
            docsPeriodoInput.value   = '';
        } else {
            mostrarDocMsg(docsUploadMsg, 'Error: ' + (data.error || 'desconocido'), 'error');
        }
    } catch (e) {
        mostrarDocMsg(docsUploadMsg, 'Error al conectar con el servidor', 'error');
    } finally {
        docsUploadBtn.disabled    = false;
        docsUploadBtn.textContent = 'Subir Documento';
    }
});

function mostrarDocMsg(el, texto, tipo) {
    el.textContent = texto;
    el.style.color = tipo === 'ok' ? '#28a745' : '#dc2626';
    el.classList.remove('hidden');
}

// ── Reparto de recibos por lote (un PDF con todos) ──────────────────────────
let _recibosFile = null;

const _recFileInput = document.getElementById('recibos-file-input');
const _recFileName  = document.getElementById('recibos-file-name');
const _recAnalizar  = document.getElementById('recibos-analizar-btn');
const _recPreview   = document.getElementById('recibos-preview');
const _recMsg       = document.getElementById('recibos-msg');

if (_recFileInput) _recFileInput.addEventListener('change', () => {
    _recibosFile = _recFileInput.files[0] || null;
    _recFileName.textContent = _recibosFile ? _recibosFile.name : 'Ningún archivo seleccionado';
    _recPreview.innerHTML = '';
    _recMsg.classList.add('hidden');
});

if (_recAnalizar) _recAnalizar.addEventListener('click', async () => {
    if (!_recibosFile) { mostrarDocMsg(_recMsg, 'Seleccioná el PDF de recibos', 'error'); return; }
    _recMsg.classList.add('hidden');
    _recAnalizar.disabled = true; _recAnalizar.textContent = 'Analizando...';
    try {
        const fd = new FormData(); fd.append('archivo', _recibosFile);
        const res = await fetch(`${BASE_URL}/api/docs/recibos/preview`, { method: 'POST', credentials: 'include', body: fd });
        const data = await res.json();
        if (res.ok && data.ok) _recRenderPreview(data);
        else mostrarDocMsg(_recMsg, 'Error: ' + (data.error || 'no se pudo analizar'), 'error');
    } catch (e) {
        mostrarDocMsg(_recMsg, 'Error al conectar con el servidor', 'error');
    } finally {
        _recAnalizar.disabled = false; _recAnalizar.textContent = 'Analizar reparto';
    }
});

function _recRenderPreview(data) {
    const r = data.resumen || {};
    const filas = (data.plan || []).map(p => {
        let estado, color;
        if (!p.username)       { estado = '⏸️ Sin cuenta (no se publica)'; color = '#9ca3af'; }
        else if (p.ya_existe)  { estado = '↩️ Ya cargado este período (se omite)'; color = '#d97706'; }
        else if (p.empleado_id){ estado = '✅ → ' + p.empleado_nombre; color = '#16a34a'; }
        else                   { estado = '⚠️ ' + (p.error || 'no identificado'); color = '#dc2626'; }
        const nom = p.nombre_recibo || '(sin nombre)';
        return `<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 8px;border-bottom:1px solid var(--border);font-size:.8rem;">
            <span>${nom}<br><span style="color:#9ca3af;font-size:.72rem;">CUIL ${p.cuil || '—'} · ${p.periodo || ''}</span></span>
            <span style="color:${color};font-weight:600;text-align:right;white-space:nowrap;">${estado}</span>
        </div>`;
    }).join('');

    const puedePublicar = (r.asignados || 0) > 0;
    _recPreview.innerHTML = `
        <div style="background:#f9fafb;border:1px solid var(--border);border-radius:10px;overflow:hidden;">
            ${filas}
        </div>
        <p style="font-size:.8rem;color:var(--text-muted);margin:8px 0;">
            <b>${r.asignados || 0}</b> se publicarán · ${r.sin_cuenta || 0} sin cuenta · ${r.ya_existian || 0} ya estaban
        </p>
        ${puedePublicar
            ? `<button id="recibos-confirmar-btn" class="primary-btn">✅ Confirmar y publicar (${r.asignados})</button>`
            : `<p style="font-size:.82rem;color:#dc2626;">No hay recibos nuevos para publicar.</p>`}
    `;
    const btn = document.getElementById('recibos-confirmar-btn');
    if (btn) btn.addEventListener('click', _recConfirmar);
}

async function _recConfirmar() {
    if (!_recibosFile) return;
    const btn = document.getElementById('recibos-confirmar-btn');
    if (!confirm('¿Publicar los recibos? Cada empleado con cuenta va a ver el suyo para firmarlo.')) return;
    if (btn) { btn.disabled = true; btn.textContent = 'Publicando...'; }
    try {
        const fd = new FormData(); fd.append('archivo', _recibosFile);
        const res = await fetch(`${BASE_URL}/api/docs/recibos/confirmar`, { method: 'POST', credentials: 'include', body: fd });
        const data = await res.json();
        if (res.ok && data.ok) {
            _recPreview.innerHTML = '';
            _recibosFile = null;
            _recFileInput.value = '';
            _recFileName.textContent = 'Ningún archivo seleccionado';
            mostrarDocMsg(_recMsg, `✅ Publicados: ${data.publicados}. Omitidos sin cuenta: ${data.sin_cuenta}. Ya estaban: ${data.ya_existian}.`, 'ok');
        } else {
            mostrarDocMsg(_recMsg, 'Error: ' + (data.error || 'no se pudo publicar'), 'error');
            if (btn) { btn.disabled = false; btn.textContent = '✅ Confirmar y publicar'; }
        }
    } catch (e) {
        mostrarDocMsg(_recMsg, 'Error al conectar con el servidor', 'error');
        if (btn) { btn.disabled = false; btn.textContent = '✅ Confirmar y publicar'; }
    }
}

// ── Firma Digital ──────────────────────────────────────────────────────────────

let signaturePad  = null;
let currentDocId  = null;

closeFirmaBtn.addEventListener('click', () => firmaModal.classList.add('hidden'));

firmaLimpiarBtn.addEventListener('click', () => {
    if (signaturePad) signaturePad.clear();
    firmaMsgEl.classList.add('hidden');
});

firmaConfirmarBtn.addEventListener('click', submitFirma);

async function openSignPad(docId, docNombre) {
    currentDocId = docId;
    firmaDocNombre.textContent = docNombre;
    firmaMsgEl.classList.add('hidden');
    firmaModal.classList.remove('hidden');

    // Inicializar o limpiar el canvas
    const canvas = document.getElementById('firma-canvas');
    // Ajustar tamaño real del canvas al display
    const rect   = canvas.getBoundingClientRect();
    canvas.width  = rect.width  || 320;
    canvas.height = rect.height || 200;

    if (signaturePad) {
        signaturePad.clear();
    } else {
        await cargarScript(SIGNATUREPAD_URL);   // se baja recien al abrir la firma
        signaturePad = new SignaturePad(canvas, {
            backgroundColor: 'rgb(255,255,255)',
            penColor:        'rgb(10,10,40)',
            minWidth: 1.5,
            maxWidth: 3,
        });
    }
}

async function submitFirma() {
    if (!signaturePad || signaturePad.isEmpty()) {
        mostrarDocMsg(firmaMsgEl, 'Por favor dibujá tu firma primero', 'error');
        return;
    }

    const firmaData = signaturePad.toDataURL('image/png');

    firmaConfirmarBtn.disabled   = true;
    firmaConfirmarBtn.textContent = 'Firmando...';
    firmaMsgEl.classList.add('hidden');

    try {
        const res  = await fetch(`${BASE_URL}/api/docs/firmar/${currentDocId}`, {
            method:      'POST',
            credentials: 'include',
            headers:     { 'Content-Type': 'application/json' },
            body:        JSON.stringify({ firma_data: firmaData }),
        });
        const data = await res.json();
        if (res.ok && data.ok) {
            mostrarDocMsg(firmaMsgEl, '✅ ¡Documento firmado exitosamente!', 'ok');
            setTimeout(async () => {
                firmaModal.classList.add('hidden');
                await loadDocs(activeDocsTab);   // recargar la pestaña actual (recibos/documentacion)
            }, 2000);
        } else {
            mostrarDocMsg(firmaMsgEl, 'Error: ' + (data.error || 'desconocido'), 'error');
        }
    } catch (e) {
        mostrarDocMsg(firmaMsgEl, 'Error al conectar con el servidor', 'error');
    } finally {
        firmaConfirmarBtn.disabled   = false;
        firmaConfirmarBtn.textContent = 'Confirmar Firma';
    }
}

// ── Faltantes ──────────────────────────────────────────────────────────────────

const ESTADO_LABEL = {
    faltante:   '🔴 Faltante',
    en_gestion: '🟡 En gestión',
    resuelto:   '🟢 Resuelto',
};
const ESTADO_CLASS = {
    faltante:   'faltante-estado--faltante',
    en_gestion: 'faltante-estado--gestion',
    resuelto:   'faltante-estado--resuelto',
};

// Días de tolerancia antes de mostrar alerta
const ALERTA_DIAS_FALTANTE  = 2;
const ALERTA_DIAS_GESTION   = 5;

function diasDesde(isoStr) {
    if (!isoStr) return null;
    const diff = Date.now() - new Date(isoStr).getTime();
    return Math.floor(diff / (1000 * 60 * 60 * 24));
}

function alertaFaltante(f) {
    if (f.estado === 'resuelto') return null;
    if (f.estado === 'faltante') {
        const d = diasDesde(f.creado_en);
        return d >= ALERTA_DIAS_FALTANTE ? `⚠️ Sin gestión hace ${d} día${d !== 1 ? 's' : ''}` : null;
    }
    if (f.estado === 'en_gestion') {
        const d = diasDesde(f.gestion_en || f.actualizado_en || f.creado_en);
        return d >= ALERTA_DIAS_GESTION ? `🚨 En gestión hace ${d} día${d !== 1 ? 's' : ''}` : null;
    }
    return null;
}

faltantesBtn.addEventListener('click', () => {
    faltantesModal.classList.remove('hidden');
    loadFaltantes();
});
closeFaltantesBtn.addEventListener('click',    () => faltantesModal.classList.add('hidden'));
backFromFaltantesBtn.addEventListener('click', () => faltantesModal.classList.add('hidden'));

async function actualizarBadgeFaltantes() {
    try {
        const res  = await fetch(`${BASE_URL}/api/faltantes`, { credentials: 'include' });
        if (!res.ok) return;
        const data = await res.json();
        // Badge muestra pendientes + alertas
        const conAlerta  = data.filter(f => alertaFaltante(f)).length;
        const pendientes = data.filter(f => f.estado !== 'resuelto').length;
        const num = conAlerta > 0 ? conAlerta : pendientes;
        if (num > 0) {
            faltantesCount.textContent = num;
            faltantesCount.classList.remove('hidden');
            faltantesCount.style.background = conAlerta > 0 ? '#dc2626' : '';
        } else {
            faltantesCount.classList.add('hidden');
        }
    } catch (e) {}
}

function buildFaltanteCard(f, tipo) {
    const esGestor       = tipo === 'farmaceutico' || tipo === 'jefe' || tipo === 'admin';
    const esJefeDeposito = tipo === 'jefe_deposito';
    const puedeEliminar  = esJefeDeposito || tipo === 'admin';
    const alerta         = alertaFaltante(f);

    const fecha     = f.creado_en     ? new Date(f.creado_en).toLocaleDateString('es-AR',     { day:'2-digit', month:'2-digit', year:'numeric' }) : '';
    const actFecha  = f.actualizado_en ? new Date(f.actualizado_en).toLocaleDateString('es-AR', { day:'2-digit', month:'2-digit', year:'numeric' }) : '';
    const gestFecha = f.gestion_en    ? new Date(f.gestion_en).toLocaleDateString('es-AR',    { day:'2-digit', month:'2-digit', year:'numeric' }) : '';

    let botones = '';
    if (esGestor) {
        if (f.estado === 'faltante') {
            botones += `<button class="faltante-btn-accion btn-gestion trigger-gestion" data-id="${f.id}">📋 En gestión</button>`;
            botones += `<button class="faltante-btn-accion btn-resuelto" data-id="${f.id}" data-estado="resuelto">✅ Resuelto</button>`;
        } else if (f.estado === 'en_gestion') {
            botones += `<button class="faltante-btn-accion btn-gestion" data-id="${f.id}" data-estado="faltante">↩ Reabrir</button>`;
            botones += `<button class="faltante-btn-accion btn-resuelto" data-id="${f.id}" data-estado="resuelto">✅ Resuelto</button>`;
        } else if (f.estado === 'resuelto') {
            botones += `<button class="faltante-btn-accion btn-gestion" data-id="${f.id}" data-estado="faltante">↩ Reabrir</button>`;
        }
    }
    if (esJefeDeposito && f.estado === 'resuelto') {
        botones += `<button class="faltante-btn-accion btn-confirmar" data-id="${f.id}">📦 Confirmar recepción</button>`;
    }
    if (puedeEliminar) {
        botones += `<button class="faltante-btn-accion btn-eliminar" data-id="${f.id}">🗑</button>`;
    }

    return `
    <div class="faltante-card${alerta ? ' faltante-card--alerta' : ''}" id="faltante-card-${f.id}">
        <div class="faltante-card-top">
            <span class="faltante-estado ${ESTADO_CLASS[f.estado] || ''}">${ESTADO_LABEL[f.estado] || f.estado}</span>
            <span class="faltante-meta">Por ${f.creado_por_nombre || '—'} · ${fecha}</span>
        </div>
        ${alerta ? `<div class="faltante-alerta">${alerta}</div>` : ''}
        <p class="faltante-producto">${f.producto}</p>
        ${f.nota ? `<p class="faltante-nota">"${f.nota}"</p>` : ''}
        ${f.gestion_por_nombre ? `<p class="faltante-act-info">📋 Gestión: ${f.gestion_por_nombre}${gestFecha ? ' · ' + gestFecha : ''}${f.nota_gestion ? ` — "${f.nota_gestion}"` : ''}</p>` : ''}
        ${f.estado === 'resuelto' && f.dias_entrega ? `<p class="faltante-act-info">🚚 Entrega estimada: ${f.dias_entrega} día${f.dias_entrega !== 1 ? 's' : ''}</p>` : ''}
        ${f.estado === 'resuelto' && f.actualizado_por_nombre ? `<p class="faltante-act-info">✅ Resuelto por ${f.actualizado_por_nombre}${actFecha ? ' · ' + actFecha : ''}</p>` : ''}
        ${botones ? `<div class="faltante-acciones" id="acciones-${f.id}">${botones}</div>` : ''}
        <div class="faltante-gestion-form hidden" id="gestion-form-${f.id}">
            <textarea placeholder="Nota sobre la gestión (opcional)" class="docs-input faltante-nota-gestion-input" rows="2" style="margin-top:6px;width:100%;resize:vertical;"></textarea>
            <div style="display:flex;gap:8px;margin-top:6px;">
                <button class="faltante-btn-accion btn-gestion confirm-gestion" data-id="${f.id}">Confirmar</button>
                <button class="faltante-btn-accion btn-gestion cancel-gestion" data-id="${f.id}">Cancelar</button>
            </div>
        </div>
        <div class="faltante-resolucion-form hidden" id="resolve-form-${f.id}">
            <input type="number" min="1" max="365" placeholder="Días estimados de entrega" class="docs-input faltante-dias-input" style="margin-top:6px;">
            <div style="display:flex;gap:8px;margin-top:6px;">
                <button class="faltante-btn-accion btn-resuelto confirm-resolve" data-id="${f.id}">Confirmar</button>
                <button class="faltante-btn-accion btn-gestion cancel-resolve" data-id="${f.id}">Cancelar</button>
            </div>
        </div>
    </div>`;
}

async function loadFaltantes() {
    const tipo = currentUser?.tipo_precio;
    faltantesBody.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:24px 0;">Cargando...</p>';

    if (tipo === 'jefe_deposito') {
        faltantesFormSection.classList.remove('hidden');
    } else {
        faltantesFormSection.classList.add('hidden');
    }

    try {
        const res  = await fetch(`${BASE_URL}/api/faltantes`, { credentials: 'include' });
        const data = await res.json();
        if (!res.ok) { faltantesBody.innerHTML = `<p class="docs-msg error-msg">${data.error}</p>`; return; }

        if (!data.length) {
            faltantesBody.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:24px 0;">No hay productos faltantes registrados.</p>';
            actualizarBadgeFaltantes();
            return;
        }

        // Resumen para admin/jefe
        const esAdmin = tipo === 'admin' || tipo === 'jefe';
        if (esAdmin) {
            const total      = data.length;
            const pendientes = data.filter(f => f.estado === 'faltante').length;
            const enGestion  = data.filter(f => f.estado === 'en_gestion').length;
            const resueltos  = data.filter(f => f.estado === 'resuelto').length;
            const conAlerta  = data.filter(f => alertaFaltante(f)).length;
            faltantesBody.innerHTML = `
            <div class="faltante-resumen">
                <div class="faltante-resumen-stat"><span class="faltante-resumen-num">${pendientes}</span><span>Pendientes</span></div>
                <div class="faltante-resumen-stat"><span class="faltante-resumen-num" style="color:#92400e">${enGestion}</span><span>En gestión</span></div>
                <div class="faltante-resumen-stat"><span class="faltante-resumen-num" style="color:#065f46">${resueltos}</span><span>Resueltos</span></div>
                ${conAlerta > 0 ? `<div class="faltante-resumen-stat"><span class="faltante-resumen-num" style="color:#dc2626">${conAlerta}</span><span>⚠️ Alertas</span></div>` : ''}
            </div>`;
        } else {
            faltantesBody.innerHTML = '';
        }

        // Ordenar: alertas primero, luego faltante, en_gestion, resuelto
        const ordenEstado = { faltante: 0, en_gestion: 1, resuelto: 2 };
        const sorted = [...data].sort((a, b) => {
            const aAlert = alertaFaltante(a) ? -1 : 0;
            const bAlert = alertaFaltante(b) ? -1 : 0;
            if (aAlert !== bAlert) return aAlert - bAlert;
            return (ordenEstado[a.estado] ?? 9) - (ordenEstado[b.estado] ?? 9);
        });

        faltantesBody.innerHTML += sorted.map(f => buildFaltanteCard(f, tipo)).join('');

        // Eventos: cambio de estado directo
        faltantesBody.querySelectorAll('.faltante-btn-accion[data-estado]').forEach(btn => {
            btn.addEventListener('click', () => {
                const estado = btn.dataset.estado;
                if (estado === 'resuelto') {
                    document.getElementById(`resolve-form-${btn.dataset.id}`).classList.remove('hidden');
                    document.getElementById(`acciones-${btn.dataset.id}`).classList.add('hidden');
                } else {
                    cambiarEstadoFaltante(btn.dataset.id, estado);
                }
            });
        });

        // Abrir formulario "En gestión" con nota opcional
        faltantesBody.querySelectorAll('.trigger-gestion').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById(`gestion-form-${btn.dataset.id}`).classList.remove('hidden');
                document.getElementById(`acciones-${btn.dataset.id}`).classList.add('hidden');
            });
        });

        // Confirmar "En gestión" con nota
        faltantesBody.querySelectorAll('.confirm-gestion').forEach(btn => {
            btn.addEventListener('click', () => {
                const form = document.getElementById(`gestion-form-${btn.dataset.id}`);
                const nota = form.querySelector('.faltante-nota-gestion-input').value.trim() || null;
                cambiarEstadoFaltante(btn.dataset.id, 'en_gestion', null, nota);
            });
        });

        // Cancelar "En gestión"
        faltantesBody.querySelectorAll('.cancel-gestion').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById(`gestion-form-${btn.dataset.id}`).classList.add('hidden');
                document.getElementById(`acciones-${btn.dataset.id}`).classList.remove('hidden');
            });
        });

        // Confirmar resolución con días
        faltantesBody.querySelectorAll('.confirm-resolve').forEach(btn => {
            btn.addEventListener('click', () => {
                const form = document.getElementById(`resolve-form-${btn.dataset.id}`);
                const dias = parseInt(form.querySelector('.faltante-dias-input').value) || null;
                cambiarEstadoFaltante(btn.dataset.id, 'resuelto', dias);
            });
        });

        // Cancelar resolución
        faltantesBody.querySelectorAll('.cancel-resolve').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById(`resolve-form-${btn.dataset.id}`).classList.add('hidden');
                document.getElementById(`acciones-${btn.dataset.id}`).classList.remove('hidden');
            });
        });

        // Confirmar recepción — jefe_deposito cierra el ticket
        faltantesBody.querySelectorAll('.btn-confirmar').forEach(btn => {
            btn.addEventListener('click', () => confirmarFaltante(btn.dataset.id));
        });

        // Eliminar
        faltantesBody.querySelectorAll('.btn-eliminar').forEach(btn => {
            btn.addEventListener('click', () => eliminarFaltante(btn.dataset.id));
        });

        actualizarBadgeFaltantes();
    } catch (e) {
        faltantesBody.innerHTML = '<p class="docs-msg error-msg">Error al conectar con el servidor.</p>';
    }
}

async function cambiarEstadoFaltante(id, estado, diasEntrega = null, notaGestion = null) {
    try {
        const body = { estado };
        if (diasEntrega !== null) body.dias_entrega = diasEntrega;
        if (notaGestion !== null) body.nota_gestion = notaGestion;
        const res = await fetch(`${BASE_URL}/api/faltantes/${id}`, {
            method:      'PATCH',
            credentials: 'include',
            headers:     { 'Content-Type': 'application/json' },
            body:        JSON.stringify(body),
        });
        if (res.ok) loadFaltantes();
    } catch (e) {}
}

async function confirmarFaltante(id) {
    if (!confirm('¿Confirmás que el producto llegó al depósito? El ticket se cerrará.')) return;
    try {
        const res = await fetch(`${BASE_URL}/api/faltantes/${id}/confirmar`, {
            method: 'PATCH', credentials: 'include',
        });
        if (res.ok) {
            loadFaltantes();
        } else {
            const data = await res.json().catch(() => ({}));
            alert(data.error || 'Error al confirmar la recepción. Intentá de nuevo.');
        }
    } catch (e) {
        alert('Error de conexión. Intentá de nuevo.');
    }
}

async function eliminarFaltante(id) {
    if (!confirm('¿Eliminar este faltante?')) return;
    try {
        const res = await fetch(`${BASE_URL}/api/faltantes/${id}`, {
            method: 'DELETE', credentials: 'include',
        });
        if (res.ok) loadFaltantes();
    } catch (e) {}
}

faltanteSubmitBtn.addEventListener('click', async () => {
    const producto = faltanteProductoInput.value.trim();
    const nota     = faltanteNotaInput.value.trim();
    if (!producto) {
        mostrarDocMsg(faltanteSubmitMsg, 'Ingresá el nombre del producto.', 'error');
        return;
    }
    faltanteSubmitBtn.disabled    = true;
    faltanteSubmitBtn.textContent = 'Guardando...';
    faltanteSubmitMsg.classList.add('hidden');
    try {
        const res  = await fetch(`${BASE_URL}/api/faltantes`, {
            method:      'POST',
            credentials: 'include',
            headers:     { 'Content-Type': 'application/json' },
            body:        JSON.stringify({ producto, nota }),
        });
        const data = await res.json();
        if (res.ok) {
            mostrarDocMsg(faltanteSubmitMsg, '✅ Faltante reportado.', 'ok');
            faltanteProductoInput.value = '';
            faltanteNotaInput.value     = '';
            loadFaltantes();
        } else {
            mostrarDocMsg(faltanteSubmitMsg, data.error || 'Error al guardar.', 'error');
        }
    } catch (e) {
        mostrarDocMsg(faltanteSubmitMsg, 'Error al conectar con el servidor.', 'error');
    } finally {
        faltanteSubmitBtn.disabled    = false;
        faltanteSubmitBtn.textContent = 'Reportar faltante';
    }
});

// ── Balance de Stock ───────────────────────────────────────────────────────────

balanceBtn.addEventListener('click', () => {
    balanceModal.classList.remove('hidden');
    resetBalanceForm();
    loadBalanceTickets();
});
closeBalanceBtn.addEventListener('click',    () => balanceModal.classList.add('hidden'));
backFromBalanceBtn.addEventListener('click', () => balanceModal.classList.add('hidden'));

function resetBalanceForm() {
    balanceProductoInput.value        = '';
    balanceStockSistema.value         = '';
    balanceStockReal.value            = '';
    balanceDiferencia.textContent     = '—';
    balanceDiferencia.className       = 'balance-dif-display';
    balanceSubmitMsg.classList.add('hidden');
}

balanceStockReal.addEventListener('input', () => {
    const sistema = parseFloat(balanceStockSistema.value);
    const real    = parseFloat(balanceStockReal.value);
    if (isNaN(sistema) || isNaN(real)) {
        balanceDiferencia.textContent = '—';
        balanceDiferencia.className   = 'balance-dif-display';
        return;
    }
    const dif = real - sistema;
    balanceDiferencia.textContent = (dif >= 0 ? '+' : '') + dif;
    balanceDiferencia.className   = 'balance-dif-display ' + (dif < 0 ? 'negativo' : 'positivo');
});

balanceSubmitBtn.addEventListener('click', async () => {
    const producto    = balanceProductoInput.value.trim();
    const stockReal   = balanceStockReal.value.trim();
    const stockSistema = balanceStockSistema.value.trim();
    if (!producto || stockReal === '') {
        balanceSubmitMsg.textContent = 'Completá el producto y el stock real.';
        balanceSubmitMsg.className   = 'docs-msg error';
        balanceSubmitMsg.classList.remove('hidden');
        return;
    }
    balanceSubmitBtn.disabled = true;
    const res = await fetch(`${BASE_URL}/api/balance-stock`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ producto, stock_sistema: parseFloat(stockSistema) || 0, stock_real: parseFloat(stockReal) }),
    });
    balanceSubmitBtn.disabled = false;
    if (res.ok) {
        balanceSubmitMsg.textContent = 'Ticket creado correctamente.';
        balanceSubmitMsg.className   = 'docs-msg';
        balanceSubmitMsg.classList.remove('hidden');
        resetBalanceForm();
        loadBalanceTickets();
    } else {
        const err = await res.json().catch(() => ({}));
        balanceSubmitMsg.textContent = err.error || 'Error al crear el ticket.';
        balanceSubmitMsg.className   = 'docs-msg error';
        balanceSubmitMsg.classList.remove('hidden');
    }
});

async function loadBalanceTickets() {
    const res = await fetch(`${BASE_URL}/api/balance-stock`, { credentials: 'include' });
    if (!res.ok) { balanceBody.innerHTML = ''; return; }
    const tickets = await res.json();
    if (!tickets.length) {
        balanceBody.innerHTML = '<p style="text-align:center;color:#888;padding:16px 0;font-size:.85rem;">No hay tickets pendientes.</p>';
        return;
    }
    balanceBody.innerHTML = tickets.map(t => {
        const dif    = t.diferencia ?? (t.stock_real - t.stock_sistema);
        const difCls = dif < 0 ? 'neg' : 'pos';
        const difTxt = (dif >= 0 ? '+' : '') + dif;
        const fecha  = new Date(t.creado_en).toLocaleString('es-AR', {day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
        return `<div class="balance-ticket">
            <div class="balance-ticket-top">
                <span class="balance-ticket-producto">${t.producto}</span>
                <span class="balance-dif-badge ${difCls}">${difTxt}</span>
            </div>
            <div class="balance-ticket-meta">
                Sistema: <strong>${t.stock_sistema}</strong> &nbsp;·&nbsp;
                Real: <strong>${t.stock_real}</strong> &nbsp;·&nbsp;
                Por ${t.reportado_por} · ${fecha}
            </div>
        </div>`;
    }).join('');
}

// ── Modo escritorio ────────────────────────────────────────────────────────────

function setDesktopMode(on) {
    document.body.classList.toggle('desktop-mode', on);
    try { localStorage.setItem('fedafar_desktop_mode', on ? '1' : '0'); } catch (e) {}
    if (!modoBtn) return;
    // lucide.createIcons() reemplaza el <i data-lucide> por un <svg>, asi que
    // buscar un <i> daba null y esto explotaba. Se regenera el <i> de cero.
    modoBtn.innerHTML = `<i data-lucide="${on ? 'smartphone' : 'monitor'}"></i>`;
    modoBtn.title = on ? 'Modo App (móvil)' : 'Modo Escritorio';
    try { lucide.createIcons(); } catch (e) {}
}

function initDesktopMode() {
    let saved = null;
    try { saved = localStorage.getItem('fedafar_desktop_mode'); } catch (e) {}
    const on = saved !== null ? saved === '1' : window.innerWidth > 900;
    setDesktopMode(on);
}

if (modoBtn) modoBtn.addEventListener('click', () => {
    setDesktopMode(!document.body.classList.contains('desktop-mode'));
});

// ── Intercambios de mercadería ─────────────────────────────────────────────────

const intercambiosBtn        = document.getElementById('intercambios-btn');
const intercambiosModal      = document.getElementById('intercambios-modal');
const closeIntercambiosBtn   = document.getElementById('close-intercambios');
const backFromIntercambios   = document.getElementById('back-from-intercambios');
const intercambiosBody       = document.getElementById('intercambios-body');
const intercambiosFormSect   = document.getElementById('intercambios-form-section');
const intercambioNuevoBtn    = document.getElementById('intercambio-nuevo-btn');
const intercambioTipoSel     = document.getElementById('intercambio-tipo-sel');
const intercambioEntidadInp  = document.getElementById('intercambio-entidad-input');
const intercambioProductoInp = document.getElementById('intercambio-producto-input');
const intercambioCantidadInp = document.getElementById('intercambio-cantidad-input');
const intercambioNotasInp    = document.getElementById('intercambio-notas-input');
const intercambioSubmitBtn   = document.getElementById('intercambio-submit-btn');
const intercambioSubmitMsg   = document.getElementById('intercambio-submit-msg');
const intercambiosCount      = document.getElementById('intercambios-count');

async function actualizarBadgeIntercambios() {
    try {
        const res  = await fetch(`${BASE_URL}/api/intercambios/pendientes-count`, { credentials: 'include' });
        const data = await res.json();
        const n    = data.count || 0;
        if (n > 0) {
            intercambiosCount.textContent = n;
            intercambiosCount.classList.remove('hidden');
        } else {
            intercambiosCount.classList.add('hidden');
        }
    } catch (e) { intercambiosCount.classList.add('hidden'); }
}

intercambiosBtn.addEventListener('click', () => {
    intercambiosModal.classList.remove('hidden');
    intercambiosFormSect.classList.add('hidden');
    intercambioNuevoBtn.textContent = '+ Nuevo';
    loadIntercambios();
});
closeIntercambiosBtn.addEventListener('click', () => { intercambiosModal.classList.add('hidden'); actualizarBadgeIntercambios(); });
backFromIntercambios.addEventListener('click',  () => { intercambiosModal.classList.add('hidden'); actualizarBadgeIntercambios(); });

intercambioNuevoBtn.addEventListener('click', () => {
    const abierto = !intercambiosFormSect.classList.contains('hidden');
    intercambiosFormSect.classList.toggle('hidden', abierto);
    intercambioNuevoBtn.textContent = abierto ? '+ Nuevo' : '— Cancelar';
    if (!abierto) {
        intercambioEntidadInp.value  = '';
        intercambioProductoInp.value = '';
        intercambioCantidadInp.value = '';
        intercambioNotasInp.value    = '';
        intercambioSubmitMsg.classList.add('hidden');
    }
    _vozEditandoId = null;
    intercambioSubmitBtn.textContent = 'Registrar';
    _vozMsg('');
    if (typeof _vozLimpiarResultado === 'function') _vozLimpiarResultado();
});

// ── Carga por voz (piloto perfil jefe) ──────────────────────────────────────
let _vozRec = null, _vozChunks = [], _vozStream = null;

function _vozMsg(txt, tipo) {
    const el = document.getElementById('intercambio-voz-msg');
    if (!el) return;
    el.textContent = txt || '';
    el.className = 'docs-msg' + (tipo ? ' ' + tipo : '') + (txt ? '' : ' hidden');
}

async function _vozIniciar() {
    try {
        _vozStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
        _vozMsg('No pude acceder al micrófono. Revisá los permisos.', 'error');
        return;
    }
    _vozChunks = [];
    _vozRec = new MediaRecorder(_vozStream);
    _vozRec.ondataavailable = (ev) => { if (ev.data.size) _vozChunks.push(ev.data); };
    _vozRec.onstop = _vozProcesar;
    _vozRec.start();
    const btn = document.getElementById('intercambio-voz-btn');
    if (btn) btn.textContent = '⏹ Detener';
    _vozMsg('🔴 Grabando… contá el préstamo y tocá Detener.', '');
}

function _vozDetener() {
    const btn = document.getElementById('intercambio-voz-btn');
    if (btn) btn.textContent = '🎤 Dictar';
    if (_vozRec && _vozRec.state !== 'inactive') _vozRec.stop();
    if (_vozStream) { _vozStream.getTracks().forEach(t => t.stop()); _vozStream = null; }
}

async function _vozProcesar() {
    _vozMsg('⏳ Procesando el audio…', '');
    const tipoMime = (_vozChunks[0] && _vozChunks[0].type) || 'audio/mp4';
    const ext = tipoMime.includes('webm') ? 'webm' : (tipoMime.includes('ogg') ? 'ogg' : 'm4a');
    const blob = new Blob(_vozChunks, { type: tipoMime });
    if (!blob.size) { _vozMsg('No se grabó audio, probá de nuevo.', 'error'); return; }
    const fd = new FormData();
    fd.append('audio', blob, 'dictado.' + ext);
    try {
        const res = await fetch(`${BASE_URL}/api/intercambios/voz`, {
            method: 'POST', credentials: 'include', body: fd,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { _vozMsg('❌ ' + (data.error || `HTTP ${res.status}`), 'error'); return; }
        _vozManejarResultado(data);
    } catch (e) {
        _vozMsg('Error de conexión al procesar el audio.', 'error');
    }
}

// Guarda lo interpretado para las acciones sobre registros existentes
let _vozData = null;
let _vozEditandoId = null;   // si != null, el submit corrige ese registro (PATCH) en vez de crear

function _vozLimpiarResultado() {
    const cont = document.getElementById('voz-resultado');
    if (cont) cont.innerHTML = '';
}

function _vozManejarResultado(data) {
    _vozData = data;
    _vozLimpiarResultado();
    const dije = data.texto ? ' (Dije: "' + data.texto + '")' : '';
    const accion = data.accion || 'crear';

    if (accion === 'crear') {
        // Pre-llenar el formulario de alta, como siempre
        if (intercambiosFormSect.classList.contains('hidden')) {
            intercambiosFormSect.classList.remove('hidden');
            intercambioNuevoBtn.textContent = '— Cancelar';
        }
        const c = data.campos || {};
        if (c.tipo) intercambioTipoSel.value = c.tipo;
        intercambioEntidadInp.value  = c.entidad  || '';
        intercambioProductoInp.value = c.producto || '';
        intercambioCantidadInp.value = (c.cantidad != null ? c.cantidad : '');
        intercambioNotasInp.value    = c.notas || '';
        _vozMsg('✅ Revisá los datos y tocá Registrar.' + dije, 'success');
        return;
    }

    // devolver / corregir / borrar → mostrar candidatos para confirmar
    const cands = data.candidatos || [];
    const titulos = { devolver: '↩️ Registrar devolución', corregir: '✏️ Corregir carga', borrar: '🗑 Borrar registro' };
    if (!cands.length) {
        _vozMsg(`No encontré un préstamo que coincida con eso.${dije} Probá de nuevo diciendo la entidad y el producto.`, 'error');
        return;
    }
    _vozMsg(`${titulos[accion]} — elegí el registro correcto:${dije}`, '');
    const cont = document.getElementById('voz-resultado');
    cont.innerHTML = cands.map((r, i) => {
        const flecha = r.tipo === 'prestamos_a' ? '📤 Le prestamos a' : '📥 Nos prestaron';
        const pend = accion === 'devolver' ? ` · pendiente: <b>${r.pendiente}</b>` : '';
        return `
        <div style="background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:10px 12px;margin-bottom:8px;">
            <div style="font-size:.72rem;color:#6b7280;">${flecha}</div>
            <div style="font-weight:700;font-size:.9rem;">${r.entidad || '—'}</div>
            <div style="font-size:.82rem;color:#374151;">${r.producto || '—'} · cant: ${r.cantidad}${pend} · ${r.fecha || ''}</div>
            <button onclick="_vozAccion('${accion}','${r.id}',${i})"
                style="margin-top:8px;width:100%;border:none;border-radius:6px;padding:7px 0;font-size:.8rem;font-weight:700;cursor:pointer;
                background:${accion === 'borrar' ? '#fee2e2' : '#dbeafe'};color:${accion === 'borrar' ? '#991b1b' : '#1e40af'};">
                ${titulos[accion]}
            </button>
        </div>`;
    }).join('');
}

async function _vozAccion(accion, id, idx) {
    const c = (_vozData && _vozData.campos) || {};
    if (accion === 'borrar') {
        if (!confirm('¿Borrar definitivamente este registro?')) return;
        await _vozFetch('DELETE', `/api/intercambios/${id}`, null, 'Registro borrado 🗑');
        return;
    }
    if (accion === 'devolver') {
        let cant = c.cantidad;
        if (cant == null) {
            const inp = prompt('¿Cuántas unidades se devolvieron?');
            if (inp == null) return;
            cant = parseFloat(inp);
        }
        if (!(cant > 0)) { _vozMsg('Cantidad de devolución inválida.', 'error'); return; }
        await _vozFetch('POST', `/api/intercambios/${id}/devolucion`, { cantidad: cant, nota: 'Cargado por voz' }, 'Devolución registrada ✅');
        return;
    }
    if (accion === 'corregir') {
        // Cargar el registro en el formulario para editar y guardar los cambios
        const r = (_vozData.candidatos || [])[idx] || {};
        if (intercambiosFormSect.classList.contains('hidden')) {
            intercambiosFormSect.classList.remove('hidden');
            intercambioNuevoBtn.textContent = '— Cancelar';
        }
        intercambioTipoSel.value     = c.tipo || r.tipo || 'prestamos_a';
        intercambioEntidadInp.value  = c.entidad  || r.entidad  || '';
        intercambioProductoInp.value = c.producto || r.producto || '';
        intercambioCantidadInp.value = (c.cantidad != null ? c.cantidad : r.cantidad);
        intercambioNotasInp.value    = c.notas || r.notas || '';
        _vozEditandoId = id;
        intercambioSubmitBtn.textContent = 'Guardar corrección';
        _vozLimpiarResultado();
        _vozMsg('✏️ Ajustá lo que falte y tocá "Guardar corrección".', 'success');
    }
}

async function _vozFetch(method, url, body, okMsg) {
    try {
        const res = await fetch(`${BASE_URL}${url}`, {
            method, credentials: 'include',
            headers: body ? { 'Content-Type': 'application/json' } : {},
            body: body ? JSON.stringify(body) : undefined,
        });
        const d = await res.json().catch(() => ({}));
        if (res.ok) {
            _vozLimpiarResultado();
            _vozMsg(okMsg, 'success');
            loadIntercambios();
            actualizarBadgeIntercambios();
        } else {
            _vozMsg('❌ ' + (d.error || `HTTP ${res.status}`), 'error');
        }
    } catch (e) {
        _vozMsg('Error de conexión.', 'error');
    }
}

const _vozBtn = document.getElementById('intercambio-voz-btn');
if (_vozBtn) _vozBtn.addEventListener('click', () => {
    if (_vozRec && _vozRec.state === 'recording') _vozDetener();
    else _vozIniciar();
});

intercambioSubmitBtn.addEventListener('click', async () => {
    const tipo     = intercambioTipoSel.value;
    const entidad  = intercambioEntidadInp.value.trim();
    const producto = intercambioProductoInp.value.trim();
    const cantidad = intercambioCantidadInp.value.trim();
    const notas    = intercambioNotasInp.value.trim();

    if (!entidad || !producto || !cantidad) {
        intercambioSubmitMsg.textContent = 'Completá entidad, producto y cantidad.';
        intercambioSubmitMsg.className   = 'docs-msg error';
        intercambioSubmitMsg.classList.remove('hidden');
        return;
    }

    intercambioSubmitBtn.disabled = true;
    // Si venimos de "corregir por voz", es un PATCH sobre el registro existente
    const editando = _vozEditandoId;
    const url    = editando ? `${BASE_URL}/api/intercambios/${editando}` : `${BASE_URL}/api/intercambios`;
    const method = editando ? 'PATCH' : 'POST';
    const res = await fetch(url, {
        method, credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tipo, entidad, producto, cantidad, notas }),
    });

    if (res.ok) {
        intercambioSubmitMsg.textContent = editando ? '✅ Corregido' : '✅ Registrado';
        intercambioSubmitMsg.className   = 'docs-msg success';
        intercambioSubmitMsg.classList.remove('hidden');
        intercambioEntidadInp.value  = '';
        intercambioProductoInp.value = '';
        intercambioCantidadInp.value = '';
        intercambioNotasInp.value    = '';
        _vozEditandoId = null;
        intercambioSubmitBtn.textContent = 'Registrar';
        _vozMsg('');
        loadIntercambios();
        actualizarBadgeIntercambios();
        setTimeout(() => { intercambioSubmitMsg.classList.add('hidden'); }, 2500);
    } else {
        const errData = await res.json().catch(() => ({}));
        intercambioSubmitMsg.textContent = '❌ ' + (errData.error || `HTTP ${res.status}`);
        intercambioSubmitMsg.className   = 'docs-msg error';
        intercambioSubmitMsg.classList.remove('hidden');
    }
    intercambioSubmitBtn.disabled = false;
});

async function loadIntercambios() {
    intercambiosBody.innerHTML = '<p class="empty-msg">Cargando...</p>';
    const res = await fetch(`${BASE_URL}/api/intercambios`, { credentials: 'include' });
    if (!res.ok) { intercambiosBody.innerHTML = '<p class="empty-msg">Error al cargar.</p>'; return; }
    const data = await res.json();

    if (!data.length) {
        intercambiosBody.innerHTML = '<p class="empty-msg">Sin intercambios registrados.</p>';
        return;
    }

    const activos   = data.filter(i => i.estado !== 'completo');
    const completos = data.filter(i => i.estado === 'completo');

    let html = '';

    if (activos.length) {
        html += '<p style="font-size:.75rem;font-weight:700;color:#6b7280;text-transform:uppercase;letter-spacing:.05em;margin:4px 0 8px;">Activos</p>';
        html += activos.map(i => renderIntercambioCard(i)).join('');
    }

    if (completos.length) {
        html += `<p style="font-size:.75rem;font-weight:700;color:#9ca3af;text-transform:uppercase;letter-spacing:.05em;margin:16px 0 8px;">Completados (${completos.length})</p>`;
        html += completos.map(i => renderIntercambioCard(i, true)).join('');
    }

    intercambiosBody.innerHTML = html;
}

const ESTADO_CONFIG = {
    pendiente: { label: 'Pendiente', bg: '#fee2e2', color: '#991b1b' },
    parcial:   { label: 'Parcial',   bg: '#fef3c7', color: '#92400e' },
    completo:  { label: 'Completo',  bg: '#d1fae5', color: '#065f46' },
};

function renderIntercambioCard(item, archivado = false) {
    const esPrestamos = item.tipo === 'prestamos_a';
    const tipoLabel   = esPrestamos ? '📤 Le prestamos a' : '📥 Nos prestaron';
    const tipoBg      = esPrestamos ? '#eff6ff' : '#f0fdf4';
    const tipoColor   = esPrestamos ? '#1d4ed8' : '#15803d';
    const fecha       = item.fecha ? new Date(item.fecha + 'T00:00:00').toLocaleDateString('es-AR', { day:'2-digit', month:'2-digit', year:'2-digit' }) : '—';
    const estado      = item.estado || 'pendiente';
    const estadoCfg   = ESTADO_CONFIG[estado] || ESTADO_CONFIG.pendiente;
    const opacity     = archivado ? 'opacity:.65;' : '';

    const total      = parseFloat(item.cantidad) || 0;
    const yaDevuelto = (item.devoluciones || []).reduce((s, d) => s + (parseFloat(d.cantidad) || 0), 0);
    const pendiente  = Math.max(0, total - yaDevuelto);
    const pct        = total > 0 ? Math.min(100, Math.round(yaDevuelto / total * 100)) : 0;

    const barColor   = pct >= 100 ? '#059669' : pct > 0 ? '#f59e0b' : '#e5e7eb';

    const devolucionesHtml = (item.devoluciones || []).map(d => {
        const fDev = new Date(d.creado_en).toLocaleDateString('es-AR', { day:'2-digit', month:'2-digit', year:'2-digit' });
        return `<div style="background:#f9fafb;border-radius:8px;padding:6px 10px;margin-top:4px;font-size:.78rem;color:#374151;">
            ↩ <strong>${+parseFloat(d.cantidad)} unid.</strong> — ${fDev}${d.nota ? ` · ${d.nota}` : ''}${d.registrado_por ? ` <span style="color:#9ca3af;">(${d.registrado_por})</span>` : ''}
        </div>`;
    }).join('');

    const formDevolucion = !archivado ? `
        <div id="form-dev-${item.id}" style="display:none;margin-top:10px;border-top:1px solid #f3f4f6;padding-top:10px;">
            <p style="font-size:.8rem;color:#6b7280;margin:0 0 6px;">Pendiente: <strong style="color:#111;">${+pendiente} unidades</strong></p>
            <input type="number" id="dev-cant-${item.id}" class="docs-input" placeholder="Cantidad a devolver *" min="1" max="${+pendiente}" step="1" style="margin-bottom:6px;">
            <input type="text" id="dev-nota-${item.id}" class="docs-input" placeholder="Nota (opcional)" style="margin-bottom:10px;">
            <button onclick="registrarDevolucion('${item.id}')"
                style="width:100%;background:#059669;color:#fff;border:none;border-radius:8px;padding:10px;font-size:.85rem;font-weight:700;cursor:pointer;margin-bottom:6px;">
                Confirmar devolución
            </button>
            <button onclick="document.getElementById('form-dev-${item.id}').style.display='none';document.getElementById('btn-dev-${item.id}').style.display='block';"
                style="width:100%;background:#f3f4f6;color:#6b7280;border:none;border-radius:8px;padding:7px;font-size:.82rem;cursor:pointer;">
                Cancelar
            </button>
        </div>
        <button id="btn-dev-${item.id}" onclick="document.getElementById('form-dev-${item.id}').style.display='block';this.style.display='none';"
            style="width:100%;margin-top:10px;background:#eff6ff;color:#1d4ed8;border:2px solid #bfdbfe;border-radius:8px;padding:7px;font-size:.83rem;font-weight:700;cursor:pointer;">
            ↩ Registrar devolución
        </button>` : '';

    return `
    <div style="border:1px solid #e5e7eb;border-radius:12px;padding:14px;margin-bottom:10px;background:#fff;${opacity}">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
            <span style="background:${tipoBg};color:${tipoColor};font-size:.75rem;font-weight:700;padding:2px 8px;border-radius:8px;">${tipoLabel}</span>
            <span style="font-size:.8rem;font-weight:700;color:#111;">${item.entidad}</span>
            <span style="background:${estadoCfg.bg};color:${estadoCfg.color};font-size:.72rem;font-weight:700;padding:2px 7px;border-radius:8px;">${estadoCfg.label}</span>
            <span style="font-size:.75rem;color:#9ca3af;margin-left:auto;">${fecha}</span>
        </div>
        <p style="font-size:.9rem;font-weight:600;color:#111;margin:0 0 6px;">${item.producto}</p>
        <div style="display:flex;justify-content:space-between;font-size:.78rem;color:#6b7280;margin-bottom:4px;">
            <span>Total: <strong style="color:#111;">${+total}</strong></span>
            <span>Devuelto: <strong style="color:#111;">${+yaDevuelto}</strong></span>
            <span>Pendiente: <strong style="color:${pendiente > 0 ? '#b45309' : '#059669'};">${+pendiente}</strong></span>
        </div>
        <div style="background:#e5e7eb;border-radius:4px;height:6px;margin-bottom:8px;">
            <div style="background:${barColor};height:6px;border-radius:4px;width:${pct}%;transition:width .3s;"></div>
        </div>
        ${item.notas ? `<p style="font-size:.8rem;color:#374151;font-style:italic;margin:0 0 4px;">📝 ${item.notas}</p>` : ''}
        ${devolucionesHtml}
        ${formDevolucion}
    </div>`;
}

async function registrarDevolucion(id) {
    const cantEl = document.getElementById(`dev-cant-${id}`);
    const notaEl = document.getElementById(`dev-nota-${id}`);
    const cantidad = Number(cantEl?.value || 0);
    const nota     = notaEl?.value.trim() || '';

    if (!cantidad || cantidad <= 0) {
        alert('Ingresá una cantidad válida mayor a 0');
        return;
    }

    const res = await fetch(`${BASE_URL}/api/intercambios/${id}/devolucion`, {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cantidad, nota }),
    });

    if (res.ok) {
        loadIntercambios();
        actualizarBadgeIntercambios();
    } else {
        const err = await res.json().catch(() => ({}));
        alert('Error: ' + (err.error || 'desconocido'));
    }
}

// ── Init ───────────────────────────────────────────────────────────────────────
// initDesktopMode() va dentro de un try: si falla, checkSession() TIENE que
// correr igual. Cuando explotaba, la sesion guardada no se restauraba nunca y
// el usuario veia la pantalla de login en cada apertura, aunque ya estuviera
// logueado; el catalogo solo aparecia despues de volver a loguearse a mano.
try { initDesktopMode(); } catch (e) { console.warn('modo escritorio:', e); }
checkSession();
