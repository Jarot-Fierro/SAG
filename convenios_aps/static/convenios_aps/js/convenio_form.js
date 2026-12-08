(() => {
    function initialize() {
        const selects = [...document.querySelectorAll('select[data-dependent-options]')];
        const initial = new Map(selects.map(select => [select, select.value]));
        // Habilitar el destinatario solo al seleccionar un tipo de convenio.
        selects.forEach((select) => {
            if (select.dataset.dependentInitialized) return;
            const parent = select.form?.elements.namedItem(select.dataset.parentField);
            if (!parent) return;
            select.dataset.dependentInitialized = 'true';
            const options = JSON.parse(select.dataset.dependentOptions);
            const refresh = (selected = '') => {
                select.replaceChildren(new Option(select.dataset.placeholder, ''));
                if (parent.value && !parent.disabled) {
                    options.filter(item => item.parents.some(id => String(id) === parent.value))
                        .forEach(item => select.add(new Option(item.nombre, item.id)));
                }
                select.value = [...select.options].some(option => option.value === String(selected)) ? selected : '';
                select.disabled = !parent.value || parent.disabled || select.options.length <= 1;
                select.setAttribute('aria-disabled', String(select.disabled));
                select.dispatchEvent(new Event('change', {bubbles: true}));
            };
            parent.addEventListener('change', () => refresh());
            refresh(initial.get(select));
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialize);
    } else {
        initialize();
    }
    document.addEventListener('htmx:afterSwap', initialize);
})();
