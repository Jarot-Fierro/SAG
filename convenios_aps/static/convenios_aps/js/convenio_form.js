(() => {
    function initialize() {
        document.querySelectorAll('select[data-unidades-operativas]').forEach((tipo) => {
            if (tipo.dataset.unidadesInitialized) return;
            const form = tipo.form;
            const unidad = form?.elements.namedItem(tipo.dataset.unidadField);
            if (!unidad) return;
            tipo.dataset.unidadesInitialized = 'true';
            const unidades = JSON.parse(tipo.dataset.unidadesOperativas);
            const refresh = (selected = '') => {
                unidad.replaceChildren(new Option('Seleccione una unidad operativa', ''));
                unidades.filter((item) => String(item.tipo_establecimiento_id) === tipo.value)
                    .forEach((item) => unidad.add(new Option(item.nombre, item.id)));
                unidad.value = selected;
                unidad.disabled = !tipo.value;
                unidad.dispatchEvent(new Event('change', {bubbles: true}));
            };
            tipo.addEventListener('change', () => refresh());
            refresh(unidad.value);
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialize);
    } else {
        initialize();
    }
    document.addEventListener('htmx:afterSwap', initialize);
})();
