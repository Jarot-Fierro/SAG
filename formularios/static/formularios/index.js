document.addEventListener('DOMContentLoaded', () => {
    const templates = {
        '#create-blank-form': '/form/create',
        '#create-contact-form': '/form/create/contact',
        '#create-customer-feedback': '/form/create/feedback',
        '#create-event-registration': '/form/create/event',
    };
    for (const [selector, endpoint] of Object.entries(templates)) {
        const button = document.querySelector(selector);
        if (!button) continue;
        let creating = false;
        button.addEventListener('click', async event => {
            event.preventDefault();
            if (creating) return;
            creating = true;
            try {
                const response = await window.Formularios.request(`${window.APP_URL_PREFIX}${endpoint}`, {
                    method: 'POST',
                    headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
                    body: JSON.stringify({title: 'Formulario en Blanco'}),
                });
                const result = await response.json();
                if (!result.code) throw new Error('El servidor no devolvio el codigo del formulario.');
                window.location.assign(`${window.APP_URL_PREFIX}/form/${encodeURIComponent(result.code)}/edit`);
            } catch (error) {
                console.error(error);
                creating = false;
            }
        });
    }
});
