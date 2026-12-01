(() => {
    let pending = Promise.resolve();

    const request = (url, options = {}) => {
        const method = (options.method || 'GET').toUpperCase();
        const send = async () => {
            try {
                const headers = new Headers(options.headers);
                if (options.body && typeof options.body === 'string') {
                    headers.set('Content-Type', 'application/json');
                }
                const response = await fetch(url, {...options, headers, credentials: 'same-origin'});
                if (!response.ok || response.redirected || !response.headers.get('Content-Type')?.includes('application/json')) {
                    throw new Error('No se pudo completar la operación. Revisa tu sesión y vuelve a intentarlo.');
                }
                return response;
            } catch (error) {
                window.alert(error.message || 'No se pudo conectar con el servidor.');
                throw error;
            }
        };
        // Keep autosaves in the order entered, including edits made during a slow request.
        const result = pending.then(send);
        if (method !== 'GET') pending = result.catch(() => {});
        return result;
    };

    const bindSettings = () => {
        const form = document.getElementById('setting-form');
        if (!form) return;
        const select = document.getElementById('establecimientos-select');
        const renderEstablecimientos = () => {
            const badges = document.getElementById('selected-establecimientos');
            const warning = document.getElementById('establecimientos-warning');
            if (warning) warning.style.display = select.selectedOptions.length ? 'none' : 'block';
            if (!badges) return;
            badges.replaceChildren();
            for (const option of select.selectedOptions) {
                const badge = document.createElement('span');
                badge.className = 'badge bg-primary me-2 mb-2';
                badge.textContent = option.text;
                badges.appendChild(badge);
            }
        };
        if (select) {
            renderEstablecimientos();
            select.addEventListener('change', renderEstablecimientos);
        }
        form.addEventListener('submit', async event => {
            event.preventDefault();
            const data = {};
            for (const id of ['collect_email', 'collect_rut', 'collect_token', 'is_quiz', 'is_public',
                'authenticated_responder', 'edit_after_submit', 'allow_view_score']) {
                const field = document.getElementById(id);
                if (field) data[id] = field.checked;
            }
            for (const id of ['start_date', 'end_date']) {
                const field = document.getElementById(id);
                if (field) data[id] = field.value;
            }
            data.confirmation_message = document.getElementById('comfirmation_message').value;
            const establecimientos = document.getElementById('establecimientos-select');
            if (establecimientos) data.establecimientos = [...establecimientos.selectedOptions].map(option => Number(option.value));
            const button = form.querySelector('[type=submit]') || document.querySelector('[form="setting-form"][type=submit]');
            if (button) button.disabled = true;
            try {
                await request(`${window.location.pathname.replace(/\/(edit|responses|score)$/, '')}/edit_setting`, {
                    method: 'POST',
                    headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
                    body: JSON.stringify(data),
                });
                // Render all collection fields and quiz controls from the saved settings.
                window.location.reload();
            } catch (error) {
                console.error(error);
            } finally {
                if (button) button.disabled = false;
            }
        });
    };

    const applyTheme = () => {
        const module = document.querySelector('.formularios-module');
        if (!module) return;
        const background = document.getElementById('bg-color')?.textContent.trim();
        const text = document.getElementById('text-color')?.textContent.trim();
        if (background) module.style.backgroundColor = background;
        if (text) module.querySelectorAll('.txtClr, .txt-clr').forEach(element => { element.style.color = text; });
    };

    const copyText = async text => {
        if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
        const field = document.createElement('textarea');
        field.value = text;
        field.style.cssText = 'position:fixed;left:-9999px;top:0';
        // Keep the fallback inside the active modal's focus trap.
        (document.querySelector('.modal.show') || document.body).appendChild(field);
        field.select();
        try {
            if (!document.execCommand('copy')) throw new Error('No fue posible copiar el enlace.');
        } finally { field.remove(); }
    };

    const bindEditor = () => {
        bindSettings();
        const baseUrl = window.location.pathname.replace(/\/(edit|responses|score)$/, '');
        const csrf = document.querySelector('meta[name="csrf-token"]').content;
        for (const [id, endpoint, key] of [
            ['input-bg-color', 'edit_background_color', 'bgColor'],
            ['input-text-color', 'edit_text_color', 'textColor'],
        ]) {
            document.getElementById(id)?.addEventListener('input', async event => {
                const value = event.target.value;
                const marker = document.getElementById(key === 'bgColor' ? 'bg-color' : 'text-color');
                if (marker) marker.textContent = value;
                applyTheme();
                try {
                    await request(`${baseUrl}/${endpoint}`, {
                        method: 'POST', headers: {'X-CSRFToken': csrf}, body: JSON.stringify({[key]: value}),
                    });
                } catch (error) { console.error(error); }
            });
        }
        for (const suffix of ['', '-public']) {
            document.querySelector(`[copy-btn${suffix}]`)?.addEventListener('click', async () => {
                try {
                    await copyText(document.getElementById(`copy-url${suffix}`).value);
                    const modal = document.getElementById(`send-form${suffix}`);
                    window.bootstrap.Modal.getInstance(modal)?.hide();
                } catch (error) { window.alert(error.message || 'No fue posible copiar el enlace.'); }
            });
        }
        document.getElementById('delete-form')?.addEventListener('submit', async event => {
            event.preventDefault();
            if (!window.confirm('¿Eliminar este formulario y todas sus respuestas? Esta acción no se puede deshacer.')) return;
            try {
                await request(`${baseUrl}/delete`, {method: 'DELETE', headers: {'X-CSRFToken': csrf}});
                window.location.assign(window.APP_URL_PREFIX || '/');
            } catch (error) { console.error(error); }
        });
    };

    document.addEventListener('DOMContentLoaded', () => {
        applyTheme();
        document.querySelectorAll('.input-form-title').forEach(field => {
            field.addEventListener('input', async () => {
                const title = field.value;
                document.querySelectorAll('.input-form-title').forEach(input => { input.value = title; });
                try {
                    await request(`${window.location.pathname.replace(/\/(edit|responses|score)$/, '')}/edit_title`, {
                        method: 'POST',
                        headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
                        body: JSON.stringify({title}),
                    });
                    document.title = `${title} ~ Formularios`;
                } catch (error) { console.error(error); }
            });
        });
    });

    window.Formularios = {request, bindSettings, bindEditor, applyTheme};
})();
