(() => {
    const panel = document.querySelector('[data-aps-word]');
    if (!panel) return;

    const form = panel.closest('form');
    const selector = panel.querySelector('[type=file]');
    const boton = panel.querySelector('[data-word-upload]');
    const estado = panel.querySelector('[data-word-status]');
    const marco = panel.querySelector('[data-word-frame]');
    const campo = form.elements.namedItem('word');
    const csrf = form.elements.namedItem('csrfmiddlewaretoken').value;
    let pendiente = false;
    let subiendo = false;
    let ultimaCopia = null;
    let consulta;

    function mostrar(mensaje) {
        estado.textContent = mensaje;
    }

    async function confirmarGuardado(url) {
        if (!pendiente || consulta) return;
        consulta = true;
        try {
            const respuesta = await fetch(url, {cache: 'no-store'});
            if (!respuesta.ok) return;
            const datos = await respuesta.json();
            if (datos.guardado && datos.guardado !== ultimaCopia) {
                ultimaCopia = datos.guardado;
                pendiente = false;
                mostrar('Word guardado en SAG.');
            }
        } catch {
            mostrar('SAG aún no pudo confirmar el guardado.');
        } finally {
            consulta = false;
        }
    }

    function abrir(datos) {
        if (!datos.config || !window.DocsAPI) {
            mostrar('No se pudo conectar con ONLYOFFICE.');
            return false;
        }
        ultimaCopia = datos.guardado ?? null;
        marco.hidden = false;
        datos.config.events = {
            onDocumentStateChange(evento) {
                if (evento.data === true) {
                    pendiente = true;
                    mostrar('Hay cambios. Pulsa Guardar en el editor.');
                }
            },
            onError() {
                mostrar('ONLYOFFICE informó un problema al abrir o guardar el Word.');
            }
        };
        new DocsAPI.DocEditor('aps-word-editor', datos.config);
        window.setInterval(() => confirmarGuardado(datos.estado), 1500);
        mostrar('Word disponible en SAG.');
        return true;
    }

    const inicial = JSON.parse(document.getElementById('aps-word-inicial').textContent);
    if (inicial) abrir(inicial);

    boton?.addEventListener('click', async () => {
        if (!selector.files.length) {
            mostrar('Selecciona un archivo .docx.');
            return;
        }
        if (!window.DocsAPI) {
            mostrar('No se pudo conectar con ONLYOFFICE.');
            return;
        }
        const datos = new FormData();
        datos.append('archivo', selector.files[0]);
        subiendo = true;
        boton.disabled = true;
        try {
            const respuesta = await fetch(panel.dataset.upload, {
                method: 'POST', headers: {'X-CSRFToken': csrf}, body: datos
            });
            const word = await respuesta.json();
            if (!respuesta.ok) throw new Error(word.error);
            if (abrir(word)) {
                campo.value = word.id;
                boton.closest('.input-group').hidden = true;
                selector.value = '';
                selector.disabled = true;
            }
        } catch (error) {
            mostrar(error.message || 'No se pudo subir el Word.');
        } finally {
            subiendo = false;
            boton.disabled = Boolean(campo.value);
        }
    });

    form.addEventListener('submit', evento => {
        if (subiendo || pendiente || (selector?.files.length && !campo.value)) {
            evento.preventDefault();
            mostrar(subiendo ? 'Espera a que termine la subida.' :
                (pendiente ? 'Pulsa Guardar en ONLYOFFICE y espera la confirmación.' :
                    'Pulsa Abrir Word para subir el documento seleccionado.'));
        }
    });
})();
