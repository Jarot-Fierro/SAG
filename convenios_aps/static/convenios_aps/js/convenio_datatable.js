document.addEventListener('DOMContentLoaded', () => {
    const escapeHtml = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
    const element = document.getElementById('convenioTable');
    const token = document.querySelector('[name=csrfmiddlewaretoken]').value;
    new DataTable(element, {
        serverSide: true, processing: true, responsive: true, select: 'single',
        pageLength: 10, lengthMenu: [10, 25, 50, 100], order: [[0, 'asc']],
        ajax: {url: window.location.pathname + window.location.search, type: 'POST',
               headers: {'X-CSRFToken': token}, data: {action: 'search'}, dataSrc: 'data'},
        columns: [
            {data: 'tipo_convenio__nombre', defaultContent: '', render: DataTable.render.text()},
            {data: 'tipo_establecimiento__nombre', defaultContent: '', render: DataTable.render.text()},
            {data: 'unidad_operativa__nombre', defaultContent: '', render: DataTable.render.text()},
            {data: 'nombre_contacto', defaultContent: '', render: DataTable.render.text()},
            {data: 'correo_electronico', defaultContent: '', render: DataTable.render.text()},
            {data: 'numero_telefono', defaultContent: '', render: DataTable.render.text()},
            {data: null, orderable: false, searchable: false, columnControl: [], render: (data, type, row) => {
                if (type !== 'display') return '';
                const edit = element.dataset.urlEdit.replace('/0/', `/${row.id}/`);
                const remove = element.dataset.urlDelete.replace('/0/', `/${row.id}/`);
                return `<a class="btn btn-sm btn-outline-primary me-1" href="${escapeHtml(edit)}">Editar</a><button type="button" class="btn btn-sm btn-outline-danger btn-desactivar" data-url="${escapeHtml(remove)}">Desactivar</button>`;
            }}
        ],
        buttons: {dom: {button: {className: 'btn btn-sm btn-outline-secondary'}}, buttons: [
            {extend: 'copy', text: 'Copiar', exportOptions: {columns: ':not(:last-child)'}},
            {extend: 'csv', text: 'CSV', exportOptions: {columns: ':not(:last-child)'}},
            {extend: 'excel', text: 'Excel', exportOptions: {columns: ':not(:last-child)'}},
            {extend: 'pdf', text: 'PDF', exportOptions: {columns: ':not(:last-child)'}},
            {extend: 'print', text: 'Imprimir', exportOptions: {columns: ':not(:last-child)'}},
            {text: 'Recargar', action: (e, dt) => dt.ajax.reload(null, false)},
            {text: 'Limpiar', action: (e, dt) => dt.search('').columns().search('').draw()}
        ]},
        layout: {topStart: 'pageLength', top: 'buttons', topEnd: 'search', bottomStart: 'info', bottomEnd: 'paging'},
        columnControl: ['order'],
        language: {url: 'https://cdn.datatables.net/plug-ins/2.3.6/i18n/es-ES.json', processing: 'Cargando datos...'}
    });
});
