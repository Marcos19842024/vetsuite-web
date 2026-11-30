/* ============================================================
   VetSuite Web — Core JavaScript Compartido (VetUI)
   ============================================================ */
window.VetUI = (() => {
    const MESES_ES = [
        "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
        "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
    ];

    function fmtMonto(n) {
        const num = Number(n || 0);
        return "$" + num.toLocaleString("es-MX", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    function escapeHtml(txt) {
        const div = document.createElement("div");
        div.textContent = txt == null ? "" : String(txt);
        return div.innerHTML;
    }

    function toast(mensaje, tipo = "info", ms = 3200) {
        let cont = document.getElementById("vet-toast-container");
        if (!cont) {
            cont = document.createElement("div");
            cont.id = "vet-toast-container";
            cont.className = "vet-toast-container";
            document.body.appendChild(cont);
        }
        const el = document.createElement("div");
        el.className = `vet-toast ${tipo}`;
        el.textContent = mensaje;
        cont.appendChild(el);
        setTimeout(() => {
            el.style.opacity = "0";
            el.style.transition = "opacity 0.25s";
            setTimeout(() => el.remove(), 260);
        }, ms);
    }

    /**
     * Wrapper de fetch con manejo estándar de errores y bloqueo anti-doble clic.
     */
    async function api(url, opciones = {}, boton = null) {
        if (boton) {
            if (boton.dataset.ocupado === "1") return null;
            boton.dataset.ocupado = "1";
            boton.disabled = true;
        }
        try {
            const resp = await fetch(url, opciones);
            const ct = resp.headers.get("content-type") || "";
            const data = ct.includes("application/json") ? await resp.json() : await resp.text();
            if (!resp.ok) {
                const msg = (data && (data.error || data.detail)) || `Error HTTP ${resp.status}`;
                throw new Error(msg);
            }
            return data;
        } finally {
            if (boton) {
                delete boton.dataset.ocupado;
                boton.disabled = false;
            }
        }
    }

    function abrirModal(id) {
        const dlg = document.getElementById(id);
        if (!dlg) return;
        cerrarMenusMas();
        if (typeof dlg.showModal === "function") {
            if (!dlg.open) dlg.showModal();
        } else {
            dlg.setAttribute("open", "");
        }
    }

    function cerrarModal(id) {
        const dlg = document.getElementById(id);
        if (!dlg) return;
        if (typeof dlg.close === "function") {
            if (dlg.open) dlg.close();
        } else {
            dlg.removeAttribute("open");
        }
    }

    function cerrarMenusMas() {
        document.querySelectorAll("details.vet-menu-mas[open]").forEach((d) => {
            d.removeAttribute("open");
        });
    }

    /**
     * Buscador rápido client-side para tablas con debounce.
     */

    function vincularBuscadorTabla(inputId, tbodyId, onFiltrado = null) {
        const input = document.getElementById(inputId);
        const tbody = document.getElementById(tbodyId);
        if (!input || !tbody) return;

        let timer = null;
        const ejecutar = () => {
            const q = input.value.trim().toLowerCase();
            let visibles = 0;
            tbody.querySelectorAll("tr[data-busqueda]").forEach((tr) => {
                const texto = (tr.dataset.busqueda || tr.textContent || "").toLowerCase();
                const ok = !q || texto.includes(q);
                tr.style.display = ok ? "" : "none";
                if (ok) visibles++;
            });
            if (typeof onFiltrado === "function") onFiltrado(visibles);
        };

        input.addEventListener("input", () => {
            clearTimeout(timer);
            timer = setTimeout(ejecutar, 140);
        });
        ejecutar();
    }

    /**
     * Renderizador genérico para los árboles de reportes (/arbol).
     */
    async function renderizarArbol({ url, contenedorId, resumenId, renderHoja, formatoTotal }) {
        const cont = document.getElementById(contenedorId);
        const resEl = resumenId ? document.getElementById(resumenId) : null;
        if (!cont) return;

        cont.innerHTML = '<div class="text-muted small py-3 text-center">Cargando estructura...</div>';
        if (resEl) resEl.textContent = "";

        const fmtTot = formatoTotal || ((t) => `${t.n} reg. · Total: <strong>${fmtMonto(t.total)}</strong>`);

        try {
            const datos = await api(url);
            if (!datos || !datos.hijos || Object.keys(datos.hijos).length === 0) {
                cont.innerHTML = '<div class="text-muted small py-3 text-center">No hay registros almacenados.</div>';
                return;
            }
            if (resEl) resEl.innerHTML = `Acumulado: ${fmtTot(datos)}`;

            const crearNodo = (clave, nodo, ruta) => {
                const tieneHijos = nodo.hijos && Object.keys(nodo.hijos).length > 0;
                const etiqueta = ruta.length === 2 ? `${MESES_ES[parseInt(clave, 10) - 1] || clave} (${clave})` : clave;

                // Prioridad: si renderHoja devuelve un elemento navegable para esta ruta, usarlo directo
                if (renderHoja) {
                    const hojaCustom = renderHoja(ruta, nodo, fmtTot);
                    if (hojaCustom) return hojaCustom;
                }

                if (tieneHijos) {
                    const det = document.createElement("details");
                    det.className = "nodo-arbol";
                    det.open = ruta.length === 1;
                    const sum = document.createElement("summary");
                    sum.innerHTML = `<span>${escapeHtml(etiqueta)}</span><span class="text-muted small">${fmtTot(nodo)}</span>`;
                    det.appendChild(sum);

                    const body = document.createElement("div");
                    body.className = "nodo-hijos";
                    Object.keys(nodo.hijos).sort().forEach((k) => {
                        body.appendChild(crearNodo(k, nodo.hijos[k], [...ruta, k]));
                    });
                    det.appendChild(body);
                    return det;
                }

                const div = document.createElement("div");
                div.className = "nodo-hoja";
                div.innerHTML = `<span>${escapeHtml(etiqueta)}</span><span class="text-muted small">${fmtTot(nodo)}</span>`;
                return div;
            };

            cont.innerHTML = "";
            Object.keys(datos.hijos).sort().reverse().forEach((anio) => {
                cont.appendChild(crearNodo(anio, datos.hijos[anio], [anio]));
            });
        } catch (err) {
            cont.innerHTML = `<div class="alert alert-danger small">${escapeHtml(err.message)}</div>`;
        }
    }

    // Cerrar menús "... Más" al hacer clic fuera o presionar Escape
    document.addEventListener("click", (e) => {
        document.querySelectorAll("details.vet-menu-mas[open]").forEach((menu) => {
            if (!menu.contains(e.target)) menu.removeAttribute("open");
        });
    });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") cerrarMenusMas();
    });

    return {
        MESES_ES,
        fmtMonto,
        escapeHtml,
        toast,
        api,
        abrirModal,
        cerrarModal,
        cerrarMenusMas,
        vincularBuscadorTabla,
        renderizarArbol,
    };
})();