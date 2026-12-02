document.addEventListener('DOMContentLoaded', () => {
    const container = document.getElementById('anexos-formset');
    if (!container) return;
    const total = container.querySelector('[name="anexos-TOTAL_FORMS"]');
    const rows = container.querySelector('[data-anexos-rows]');
    const template = container.querySelector('[data-anexo-empty]');

    container.querySelector('[data-add-anexo]').addEventListener('click', () => {
        const index = Number(total.value);
        rows.insertAdjacentHTML('beforeend', template.innerHTML.replaceAll('__prefix__', index));
        total.value = index + 1;
        rows.lastElementChild.querySelector('input[type="file"]').focus();
    });

    rows.addEventListener('click', (event) => {
        const button = event.target.closest('[data-remove-anexo]');
        if (!button) return;
        const row = button.closest('[data-anexo-row]');
        row.querySelector('[name$="-DELETE"]').checked = true;
        row.querySelector('input[type="file"]').value = '';
        row.hidden = true;
    });
});
