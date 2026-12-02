document.addEventListener('DOMContentLoaded', function () {
    const contrato = document.querySelector('#id_contrato');
    if (contrato && typeof TomSelect !== 'undefined' && !contrato.tomselect) {
        new TomSelect(contrato, {
            create: false,
            allowEmptyOption: true,
            placeholder: 'Sin contrato'
        });
    }
});
