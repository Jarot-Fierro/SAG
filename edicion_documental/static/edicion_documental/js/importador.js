document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-importador-documental]').forEach(container => {
        const button = container.querySelector('[data-importar-word]');
        const download = container.querySelector('[data-descargar-html]');
        const input = container.querySelector('input[type=file]');
        const status = container.querySelector('[role=status]');
        const target = document.getElementById(container.dataset.target);
        async function convert() {
            const editor = window.tinymce?.get(target.id);
            if (!input.files.length) { status.textContent = 'Seleccione un archivo .docx.'; return; }
            const file = input.files[0];
            if ((editor ? editor.getContent() : target.value).trim() &&
                !window.confirm('La importación reemplazará el contenido actual del editor. ¿Continuar?')) return;
            button.disabled = input.disabled = true;
            status.textContent = 'Importando…';
            const data = new FormData();
            data.append('archivo', file);
            try {
                const response = await fetch(container.dataset.url, {
                    method: 'POST', credentials: 'same-origin', body: data,
                    headers: {'X-CSRFToken': target.form.querySelector('[name=csrfmiddlewaretoken]').value}
                });
                if (response.redirected) throw new Error('La sesión finalizó. Vuelva a iniciar sesión.');
                if (!(response.headers.get('Content-Type') || '').includes('application/json')) {
                    throw new Error('No se pudo convertir el documento. Revise su sesión e inténtelo nuevamente.');
                }
                const result = await response.json();
                if (!response.ok) throw new Error(result.error || 'No se pudo importar el documento.');
                target.value = result.html;
                if (editor) { editor.setContent(result.html); editor.save(); editor.setDirty(true); }
                else target.dispatchEvent(new Event('input', {bubbles: true}));
                status.textContent = ['Documento importado. Guarde el borrador para conservarlo.', ...result.advertencias].join(' ');
            } catch (error) {
                status.textContent = error.message;
            } finally { button.disabled = input.disabled = false; }
        }
        button.addEventListener('click', convert);
        download?.addEventListener('click', () => {
            if (!input.files.length) { status.textContent = 'Seleccione un archivo .docx.'; return; }
            const id = 'descarga-html-' + Date.now() + '-' + Math.random().toString(36).slice(2);
            const frame = document.createElement('iframe');
            frame.name = id;
            frame.title = 'Descarga de HTML convertido';
            frame.hidden = true;
            const form = document.createElement('form');
            form.id = id + '-form';
            form.method = 'post';
            form.enctype = 'multipart/form-data';
            form.action = container.dataset.downloadUrl;
            form.target = id;
            form.hidden = true;
            const csrf = document.createElement('input');
            csrf.type = 'hidden';
            csrf.name = 'csrfmiddlewaretoken';
            csrf.value = target.form.querySelector('[name=csrfmiddlewaretoken]').value;
            form.append(csrf);
            const cleanup = () => { frame.remove(); form.remove(); };
            frame.addEventListener('load', () => {
                try {
                    if (frame.contentWindow.location.href === 'about:blank') return;
                    let error = 'No se pudo descargar el HTML. Revise el archivo y su sesión.';
                    try { error = JSON.parse(frame.contentDocument.body.textContent).error || error; } catch (_) {}
                    status.textContent = error;
                } catch (_) { status.textContent = 'No se pudo completar la descarga. Revise su sesión.'; }
                cleanup();
            });
            document.body.append(frame, form);
            const previousForm = input.getAttribute('form');
            const previousName = input.getAttribute('name');
            try {
                // Asociar temporalmente el archivo al formulario independiente evita
                // enviar o validar el resto del convenio. submit() captura el archivo
                // y deja que el navegador gestione Content-Disposition: attachment.
                input.setAttribute('form', form.id);
                input.name = 'archivo';
                form.submit();
                status.textContent = 'Convirtiendo el Word. La descarga del HTML comenzará cuando termine.';
            } catch (error) {
                status.textContent = 'No se pudo iniciar la descarga: ' + error.message;
                cleanup();
            } finally {
                if (previousForm === null) input.removeAttribute('form');
                else input.setAttribute('form', previousForm);
                if (previousName === null) input.removeAttribute('name');
                else input.setAttribute('name', previousName);
                setTimeout(cleanup, 120000);
            }
        });
    });
});
