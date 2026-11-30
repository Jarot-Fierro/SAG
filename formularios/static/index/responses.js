document.addEventListener('DOMContentLoaded', () => {
    window.Formularios.bindEditor();
    document.getElementById('delete-responses')?.addEventListener('click', async () => {
        if (!window.confirm('¿Eliminar todas las respuestas? Esta acción no se puede deshacer.')) return;
        try {
            await window.Formularios.request(`${window.location.pathname}/delete`, {
                method: 'DELETE', headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
            });
            // Re-render both individual responses and question summaries from the server.
            window.location.reload();
        } catch (error) { console.error(error); }
    });
});
