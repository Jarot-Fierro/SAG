const form = document.getElementById('firma-form');
const field = name => form.elements.namedItem(name);
const appearanceFields = ['titulo', 'detalle', 'pagina', 'x', 'y', 'ancho', 'alto'];
const stage = document.getElementById('pdf-stage');
const canvas = document.getElementById('pdf-canvas');
const overlay = document.getElementById('firma-overlay');
const image = document.getElementById('firma-imagen');
const status = document.getElementById('preview-estado');
const pageSelect = document.getElementById('preview-pagina');
const submit = document.getElementById('firmar');
let pdfjs, pdf, page, viewport, renderTask, loadingTask;
let loading = false, stampReady = false, submitting = false;
let documentError = '', stampError = '', imageUrl;
let loadVersion = 0, renderVersion = 0, stampVersion = 0, stampTimer;
let stampController, drag;
let geometry = [];
const bounds = () => geometry[page.pageNumber - 1];

const values = () => Object.fromEntries(appearanceFields.map(name => [name, field(name).value]));
const number = name => Number(field(name).value);
const validFields = () => appearanceFields.every(name => field(name).checkValidity());

function placementError() {
    if (!page || !viewport || !validFields()) return 'Revise los campos de la firma visible.';
    const selected = field('pagina').value === 'LAST' ? pdf.numPages : number('pagina');
    if (selected !== page.pageNumber) return 'Actualice la página seleccionada para continuar.';
    const [left, bottom, right, top] = bounds();
    if (number('x') < left || number('y') < bottom || number('x') + number('ancho') > right || number('y') + number('alto') > top) {
        return 'El recuadro debe quedar dentro de la página. Ajuste su posición o dimensiones.';
    }
    return '';
}

function updateStatus() {
    const error = documentError || stampError || (pdf && !loading ? placementError() : '');
    const ready = Boolean(pdf && page && viewport && !loading && stampReady && !error);
    submit.disabled = submitting || !ready;
    status.classList.toggle('text-danger', Boolean(error));
    status.textContent = error || (loading ? 'Cargando página…' : !pdf ? 'Seleccione un PDF para visualizarlo.' :
        !stampReady ? 'Actualizando etiqueta…' : 'Arrastre la firma para ubicarla. Use las flechas para ajustes de 1 pt (Mayús: 10 pt).');
    overlay.hidden = !page || !viewport || !stampReady || loading || !validFields();
    return ready;
}

function positionOverlay() {
    if (page && viewport && validFields()) {
        const [left, , , top] = bounds();
        Object.assign(overlay.style, {
            left: `${(number('x') - left) * viewport.scale}px`,
            top: `${(top - number('y') - number('alto')) * viewport.scale}px`,
            width: `${number('ancho') * viewport.scale}px`, height: `${number('alto') * viewport.scale}px`,
        });
        Object.assign(image.style, {
            width: `${number('ancho') * viewport.scale}px`, height: `${number('alto') * viewport.scale}px`,
            transform: 'translate(-50%, -50%)',
        });
    }
    updateStatus();
}

async function updateStamp() {
    const version = ++stampVersion;
    stampController?.abort();
    stampReady = false;
    stampError = '';
    updateStatus();
    if (!validFields()) return;
    const controller = new AbortController();
    stampController = controller;
    let url;
    try {
        const response = await fetch(form.dataset.etiquetaUrl, {
            method: 'POST', credentials: 'same-origin', signal: controller.signal,
            headers: {'X-CSRFToken': field('csrfmiddlewaretoken').value},
            body: new URLSearchParams(values()),
        });
        if (!response.ok && (response.headers.get('Content-Type') || '').includes('application/json')) {
            const data = await response.json();
            if (version === stampVersion) stampError = data.error || '';
            throw new Error();
        }
        if (!response.ok || !(response.headers.get('Content-Type') || '').startsWith('image/png')) throw new Error();
        url = URL.createObjectURL(await response.blob());
        // Decodificar antes de reemplazar la imagen que está en pantalla.
        const loaded = new Image();
        loaded.src = url;
        await loaded.decode();
        if (version !== stampVersion) { URL.revokeObjectURL(url); return; }
        if (imageUrl) URL.revokeObjectURL(imageUrl);
        imageUrl = url;
        image.src = url;
        stampReady = true;
    } catch (error) {
        if (url) URL.revokeObjectURL(url);
        if (error.name === 'AbortError' || version !== stampVersion) return;
        stampError ||= 'No se pudo actualizar la etiqueta. Revise los campos o vuelva a iniciar sesión.';
    }
    if (version === stampVersion) positionOverlay();
}

async function renderPage() {
    const version = ++renderVersion;
    renderTask?.cancel();
    const previousTask = renderTask;
    loading = true;
    page = viewport = undefined;
    stage.hidden = true;
    updateStatus();
    if (!pdf) { loading = false; updateStatus(); return; }
    try {
        if (!field('pagina').checkValidity()) throw new Error('Indique LAST o un número de página válido.');
        const selected = field('pagina').value === 'LAST' ? pdf.numPages : number('pagina');
        if (selected < 1 || selected > pdf.numPages) throw new Error('La página seleccionada no existe en el PDF.');
        const currentPage = await pdf.getPage(selected);
        if (version !== renderVersion) return;
        if (currentPage.userUnit !== 1) throw new Error('Este PDF utiliza una escala especial. Expórtelo con escala estándar antes de firmar.');
        await previousTask?.promise.catch(() => {});
        if (version !== renderVersion) return;
        const base = currentPage.getViewport({scale: 1});
        const available = Math.max(240, document.getElementById('preview-scroll').clientWidth - 40);
        const scale = Math.min(1.6, available / base.width);
        const currentViewport = currentPage.getViewport({scale});
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.ceil(currentViewport.width * ratio);
        canvas.height = Math.ceil(currentViewport.height * ratio);
        canvas.style.width = `${currentViewport.width}px`;
        canvas.style.height = `${currentViewport.height}px`;
        stage.style.width = `${currentViewport.width}px`;
        stage.style.height = `${currentViewport.height}px`;
        renderTask = currentPage.render({canvasContext: canvas.getContext('2d'), viewport: currentViewport,
            transform: [ratio, 0, 0, ratio, 0, 0]});
        await renderTask.promise;
        if (version !== renderVersion) return;
        page = currentPage;
        viewport = currentViewport;
        pageSelect.value = String(selected);
        documentError = '';
        stage.hidden = false;
    } catch (error) {
        if (version !== renderVersion) return;
        documentError = error.message || 'No se pudo visualizar la página del PDF.';
    } finally {
        if (version === renderVersion) { loading = false; positionOverlay(); }
    }
}

async function loadFile() {
    const version = ++loadVersion;
    ++renderVersion;
    renderTask?.cancel();
    loadingTask?.destroy();
    pdf?.destroy();
    pdf = page = viewport = undefined;
    geometry = [];
    documentError = '';
    stage.hidden = true;
    pageSelect.disabled = true;
    pageSelect.replaceChildren();
    document.getElementById('preview-total').textContent = '';
    let file = field('documento')?.files[0];
    const fixedUrl = form.dataset.documentoUrl;
    loading = Boolean(file || fixedUrl);
    updateStatus();
    if (!file && !fixedUrl) return;
    try {
        if (fixedUrl) {
            const response = await fetch(fixedUrl, {credentials: 'same-origin'});
            if (!response.ok || !(response.headers.get('Content-Type') || '').startsWith('application/pdf')) {
                throw new Error('No se pudo cargar el documento autorizado. Revise sus permisos.');
            }
            file = await response.blob();
        }
        if (file.size > 3700000) throw new Error('Seleccione un PDF de hasta 3,7 MB.');
        const data = await file.arrayBuffer();
        if (version !== loadVersion) return;
        const body = new FormData();
        // En documentos existentes, la vista vuelve a obtener sus bytes del servidor.
        if (!fixedUrl) body.append('documento', file);
        const response = await fetch(form.dataset.geometriaUrl, {
            method: 'POST', credentials: 'same-origin',
            headers: {'X-CSRFToken': field('csrfmiddlewaretoken').value}, body,
        });
        const metadata = await response.json();
        if (version !== loadVersion) return;
        if (!response.ok) throw new Error(metadata.error || 'No se pudo comprobar el PDF.');
        geometry = metadata.paginas;
        const assets = new URL(form.dataset.pdfAssets, location.href).href;
        loadingTask = pdfjs.getDocument({data, isEvalSupported: false,
            cMapUrl: `${assets}cmaps/`, cMapPacked: true, standardFontDataUrl: `${assets}standard_fonts/`, wasmUrl: `${assets}wasm/`});
        loadingTask.onPassword = () => {
            if (version === loadVersion) {
                documentError = 'Use un PDF sin contraseña para la vista previa y la firma.';
                loading = false;
                updateStatus();
            }
            loadingTask.destroy();
        };
        const loaded = await loadingTask.promise;
        if (version !== loadVersion) { loaded.destroy(); return; }
        pdf = loaded;
        const options = document.createDocumentFragment();
        for (let i = 1; i <= pdf.numPages; i++) options.append(new Option(String(i), String(i)));
        pageSelect.append(options);
        pageSelect.disabled = false;
        document.getElementById('preview-total').textContent = `de ${pdf.numPages}`;
        await renderPage();
    } catch (error) {
        if (version !== loadVersion) return;
        loading = false;
        documentError ||= error.message || 'No se pudo abrir el PDF. Seleccione un documento válido y sin contraseña.';
        updateStatus();
    }
}

function moveTo(x, y) {
    if (!page) return;
    const [left, bottom, right, top] = bounds();
    if (number('ancho') > right - left || number('alto') > top - bottom) return;
    field('x').value = Math.max(Math.ceil(Math.max(0, left)), Math.min(Math.floor(Math.min(2000, right - number('ancho'))), Math.round(x)));
    field('y').value = Math.max(Math.ceil(Math.max(0, bottom)), Math.min(Math.floor(Math.min(2000, top - number('alto'))), Math.round(y)));
    positionOverlay();
}

overlay.addEventListener('pointerdown', event => {
    if (!viewport || !validFields() || event.button !== 0) return;
    event.preventDefault();
    overlay.focus();
    overlay.setPointerCapture(event.pointerId);
    drag = {pointer: event.pointerId, startX: event.clientX, startY: event.clientY, x: number('x'), y: number('y')};
    overlay.classList.add('arrastrando');
});
overlay.addEventListener('pointermove', event => {
    if (!drag || drag.pointer !== event.pointerId || !viewport) return;
    moveTo(drag.x + (event.clientX - drag.startX) / viewport.scale,
        drag.y - (event.clientY - drag.startY) / viewport.scale);
});
function stopDrag() { drag = undefined; overlay.classList.remove('arrastrando'); }
overlay.addEventListener('pointerup', stopDrag);
overlay.addEventListener('pointercancel', stopDrag);
overlay.addEventListener('lostpointercapture', stopDrag);
overlay.addEventListener('keydown', event => {
    const directions = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
    if (!directions[event.key] || !viewport) return;
    event.preventDefault();
    const [dx, dy] = directions[event.key];
    const step = event.shiftKey ? 10 : 1;
    moveTo(number('x') + dx * step, number('y') - dy * step);
});
pageSelect.addEventListener('change', () => { field('pagina').value = pageSelect.value; renderPage(); });
field('pagina').addEventListener('change', renderPage);
for (const name of appearanceFields) {
    field(name).addEventListener('input', () => {
        positionOverlay();
        if (name === 'titulo' || name === 'detalle' || !stampReady) {
            stampReady = false;
            ++stampVersion;
            stampController?.abort();
            clearTimeout(stampTimer);
            stampTimer = setTimeout(updateStamp, 250);
            updateStatus();
        }
    });
}
form.addEventListener('submit', event => {
    if (!updateStatus()) { event.preventDefault(); return; }
    submitting = true;
    submit.disabled = true;
    document.getElementById('progreso').hidden = false;
});
let resizeTimer;
new ResizeObserver(() => {
    clearTimeout(resizeTimer);
    if (pdf) resizeTimer = setTimeout(renderPage, 150);
}).observe(document.getElementById('preview-scroll'));
window.addEventListener('pageshow', () => { submitting = false; document.getElementById('progreso').hidden = true; updateStatus(); });

try {
    pdfjs = await import(new URL(form.dataset.pdfjsUrl, location.href).href);
    pdfjs.GlobalWorkerOptions.workerSrc = new URL(form.dataset.workerUrl, location.href).href;
    field('documento')?.addEventListener('change', loadFile);
    await Promise.all([updateStamp(), loadFile()]);
} catch {
    documentError = 'No se pudo iniciar el visor PDF. Recargue la página o contacte al administrador.';
    updateStatus();
}
