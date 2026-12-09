document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-documental-preview]').forEach(container => {
        const find = name => container.querySelector(`[data-preview-${name}]`);
        const target = document.getElementById(container.dataset.editor);
        if (!target) return;
        const generate = find('generate'), refresh = find('refresh'), panel = find('panel');
        const zoom = find('zoom'), total = find('total'), message = find('message');
        const stale = find('stale'), scroll = find('scroll'), pages = find('pages');
        let pdfjsPromise, pdf, loadingTask, controller, view;
        let generation = 0, layoutVersion = 0, busy = false, snapshot = '';
        const content = () => window.tinymce?.get(target.id)?.getContent() ?? target.value;
        const changed = () => { stale.hidden = panel.hidden || content() === snapshot; };
        target.addEventListener('input', changed);

        function pdfjs() {
            if (!pdfjsPromise) pdfjsPromise = import(new URL(container.dataset.pdfjsUrl, location.href).href).then(module => {
                module.GlobalWorkerOptions.workerSrc = new URL(container.dataset.workerUrl, location.href).href;
                return module;
            }).catch(error => { pdfjsPromise = undefined; throw error; });
            return pdfjsPromise;
        }

        function clearCanvas(record) {
            record.canvas.hidden = true;
            record.canvas.width = record.canvas.height = 0;
            record.rendered = false;
            record.placeholder.hidden = false;
        }

        function stopView() {
            const old = view;
            view = undefined;
            if (old) {
                old.disposed = true;
                old.observer?.disconnect();
                old.task?.cancel();
                old.records.forEach(clearCanvas);
            }
            pages.replaceChildren();
            return old?.task?.promise.catch(() => {});
        }

        async function release() {
            ++layoutVersion;
            const task = loadingTask;
            loadingTask = pdf = undefined;
            zoom.disabled = true;
            total.textContent = '0 páginas';
            await stopView();
            await task?.destroy();
        }

        // Todas las páginas tienen su espacio desde el inicio. Liberar los bitmaps
        // lejanos permite recorrer documentos largos sin acumular cientos de MB.
        async function paintVisible(context) {
            if (context.running || context.disposed) return;
            context.running = true;
            try {
                while (!context.disposed) {
                    const record = context.records.find(item => item.visible && !item.rendered && !item.failed);
                    if (!record) break;
                    try {
                        const ratio = Math.min(window.devicePixelRatio || 1, 2,
                            Math.sqrt(12000000 / (record.viewport.width * record.viewport.height)));
                        record.canvas.width = Math.ceil(record.viewport.width * ratio);
                        record.canvas.height = Math.ceil(record.viewport.height * ratio);
                        context.task = record.page.render({canvasContext: record.canvas.getContext('2d'),
                            viewport: record.viewport, transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0]});
                        await context.task.promise;
                        if (context.disposed) return;
                        record.rendered = true;
                        record.canvas.hidden = false;
                        record.placeholder.hidden = true;
                    } catch (error) {
                        if (context.disposed) return;
                        if (error.name !== 'RenderingCancelledException') {
                            record.failed = true;
                            record.placeholder.textContent = 'No se pudo mostrar esta página. Actualice la vista previa para reintentar.';
                        }
                    } finally {
                        context.task = undefined;
                        if (!record.visible || context.disposed) clearCanvas(record);
                    }
                }
            } finally { context.running = false; }
        }

        async function layoutPages(preservePosition = false) {
            if (!pdf || panel.hidden) return;
            const id = generation, layout = ++layoutVersion, documentPdf = pdf;
            const fraction = preservePosition ? scroll.scrollTop / Math.max(1, scroll.scrollHeight - scroll.clientHeight) : 0;
            await stopView();
            if (id !== generation || layout !== layoutVersion || documentPdf !== pdf || panel.hidden) return;
            const context = {records: [], disposed: false, running: false};
            view = context;
            zoom.disabled = true;
            message.textContent = 'Preparando documento completo…';
            message.classList.remove('text-danger');
            try {
                const fragment = document.createDocumentFragment();
                for (let number = 1; number <= documentPdf.numPages; number++) {
                    const page = await documentPdf.getPage(number);
                    if (context.disposed || view !== context) return;
                    const base = page.getViewport({scale: 1});
                    const scale = zoom.value === 'fit' ? Math.min(2, Math.max(100, scroll.clientWidth - 44) / base.width) : Number(zoom.value);
                    const viewport = page.getViewport({scale});
                    const frame = document.createElement('section');
                    frame.className = 'documental-pdf-page';
                    frame.style.width = `${viewport.width}px`;
                    frame.style.height = `${viewport.height}px`;
                    frame.dataset.pageLabel = `Página ${number} de ${documentPdf.numPages}`;
                    frame.setAttribute('aria-label', frame.dataset.pageLabel);
                    const canvas = document.createElement('canvas');
                    canvas.hidden = true;
                    canvas.setAttribute('role', 'img');
                    canvas.setAttribute('aria-label', frame.dataset.pageLabel);
                    const placeholder = document.createElement('span');
                    placeholder.className = 'documental-pdf-placeholder';
                    placeholder.textContent = `Página ${number}`;
                    frame.append(canvas, placeholder);
                    fragment.append(frame);
                    context.records.push({page, viewport, frame, canvas, placeholder, visible: false, rendered: false});
                }
                pages.append(fragment);
                scroll.scrollTop = fraction * Math.max(0, scroll.scrollHeight - scroll.clientHeight);
                if (!preservePosition) scroll.scrollLeft = 0;
                const byElement = new Map(context.records.map(record => [record.frame, record]));
                context.observer = new IntersectionObserver(entries => {
                    if (context.disposed) return;
                    for (const entry of entries) {
                        const record = byElement.get(entry.target);
                        record.visible = entry.isIntersecting;
                        if (!record.visible && record.rendered) clearCanvas(record);
                    }
                    paintVisible(context);
                }, {root: scroll, rootMargin: '900px 0px'});
                context.records.forEach(record => context.observer.observe(record.frame));
                message.textContent = 'Documento completo. Desplácese para recorrer todas las páginas.';
            } catch (error) {
                if (context.disposed || id !== generation) return;
                message.textContent = 'No se pudo preparar el documento. Actualice la vista previa para reintentar.';
                message.classList.add('text-danger');
            } finally {
                if (view === context) zoom.disabled = false;
            }
        }

        async function generatePreview() {
            const id = ++generation;
            controller?.abort();
            controller = new AbortController();
            const signal = controller.signal;
            snapshot = content();
            panel.hidden = false;
            if (!panel.open) panel.showModal();
            generate.setAttribute('aria-expanded', 'true');
            generate.disabled = refresh.disabled = true;
            generate.textContent = 'Generando PDF…';
            busy = true;
            message.textContent = 'Generando vista previa…';
            message.classList.remove('text-danger');
            stale.hidden = true;
            try {
                await release();
                if (id !== generation) return;
                const data = new FormData();
                data.append('contenido', snapshot);
                if (container.dataset.registroId) data.append('registro_id', container.dataset.registroId);
                const response = await fetch(container.dataset.url, {
                    method: 'POST', credentials: 'same-origin', body: data, signal,
                    headers: {'X-CSRFToken': target.form.querySelector('[name=csrfmiddlewaretoken]').value}
                });
                if (response.redirected) throw new Error('La sesión finalizó. Vuelva a iniciar sesión.');
                if (!response.ok) {
                    const result = (response.headers.get('Content-Type') || '').includes('application/json') ? await response.json() : {};
                    throw new Error(result.error || 'No se pudo generar la vista previa. Revise su acceso e inténtelo nuevamente.');
                }
                if (!(response.headers.get('Content-Type') || '').startsWith('application/pdf')) throw new Error('La respuesta no contiene un PDF válido.');
                const bytes = new Uint8Array(await response.arrayBuffer());
                const module = await pdfjs();
                if (id !== generation) return;
                loadingTask = module.getDocument({data: bytes, isEvalSupported: false,
                    cMapUrl: new URL('cmaps/', new URL(container.dataset.assetsUrl, location.href)).href,
                    cMapPacked: true,
                    standardFontDataUrl: new URL('standard_fonts/', new URL(container.dataset.assetsUrl, location.href)).href,
                    wasmUrl: new URL('wasm/', new URL(container.dataset.assetsUrl, location.href)).href});
                const loaded = await loadingTask.promise;
                if (id !== generation) return;
                pdf = loaded;
                total.textContent = `${pdf.numPages} páginas`;
                await layoutPages();
                changed();
            } catch (error) {
                if (id !== generation || error.name === 'AbortError') return;
                message.textContent = error.message || 'No se pudo cargar la vista previa.';
                message.classList.add('text-danger');
            } finally {
                if (id === generation) {
                    busy = false;
                    generate.disabled = refresh.disabled = false;
                    generate.textContent = 'Vista previa PDF';
                }
            }
        }
        generate.addEventListener('click', generatePreview);
        refresh.addEventListener('click', generatePreview);
        zoom.addEventListener('change', () => layoutPages(true));
        async function closePreview() {
            ++generation;
            controller?.abort();
            panel.hidden = true;
            if (panel.open) panel.close();
            busy = false;
            generate.disabled = refresh.disabled = false;
            generate.textContent = 'Vista previa PDF';
            generate.setAttribute('aria-expanded', 'false');
            generate.focus();
            await release();
        }
        find('close').addEventListener('click', closePreview);
        panel.addEventListener('cancel', event => { event.preventDefault(); closePreview(); });
        let resizeTimer, lastWidth = 0;
        new ResizeObserver(() => {
            const width = scroll.clientWidth;
            if (width === lastWidth) return;
            lastWidth = width;
            clearTimeout(resizeTimer);
            resizeTimer = setTimeout(() => { if (!busy && pdf && !panel.hidden && zoom.value === 'fit') layoutPages(true); }, 150);
        }).observe(scroll);
    });
});
