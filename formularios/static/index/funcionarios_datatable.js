document.addEventListener('DOMContentLoaded', function () {
    const container = document.getElementById('funcionarios-listado');
    const element = container.querySelector('#funcionariosTable');
    const csrfToken = container.querySelector('[name="csrfmiddlewaretoken"]').value;
    const canEdit = Boolean(element.querySelector('[data-acciones]'));
    const text = DataTable.render.text();
    const columns = [
        {data: 'nombre', render: text},
        {data: 'rut', render: text},
        {data: 'establecimiento', render: text},
        {data: 'estado', render: text},
    ];

    if (canEdit) {
        columns.push({
            data: 'editar_url',
            className: 'all text-center',
            orderable: false,
            searchable: false,
            columnControl: [],
            render(url, type) {
                if (type !== 'display' || !url) {
                    return '';
                }
                const link = document.createElement('a');
                link.href = url;
                link.className = 'btn btn-sm btn-outline-primary';
                link.textContent = 'Editar';
                return link;
            },
        });
    }

    const exportOptions = {
        columns: [0, 1, 2, 3],
        modifier: {page: 'current', selected: null},
        escapeExcelFormula: true,
    };

    new DataTable(element, {
        serverSide: true,
        processing: true,
        responsive: true,
        keys: true,
        select: {style: 'single', selector: canEdit ? 'td:not(:last-child)' : 'td'},
        pageLength: 10,
        lengthMenu: [10, 25, 50, 100],
        order: [[0, 'asc']],
        columnControl: ['order'],
        ordering: {indicators: false, handler: false},
        search: {search: new URLSearchParams(window.location.search).get('q') || ''},
        layout: {
            topStart: 'pageLength',
            topEnd: 'search',
            top: 'buttons',
            bottomStart: 'info',
            bottomEnd: 'paging',
        },
        buttons: {
            dom: {button: {className: 'btn btn-sm btn-outline-secondary'}},
            buttons: [
                {extend: 'copy', text: 'Copiar página', exportOptions},
                {extend: 'csv', text: 'CSV de la página', exportOptions},
                {extend: 'excel', text: 'Excel de la página', exportOptions},
                {extend: 'pdf', text: 'PDF de la página', exportOptions},
                {extend: 'print', text: 'Imprimir página', exportOptions},
                {
                    text: 'Recargar',
                    action(event, table) {
                        table.ajax.reload(null, false);
                    },
                },
                {
                    text: 'Limpiar búsqueda',
                    action(event, table) {
                        table.search('').draw();
                    },
                },
            ],
        },
        ajax: {
            url: element.dataset.url,
            type: 'POST',
            headers: {'X-CSRFToken': csrfToken},
            data(data) {
                data.action = 'search';
            },
        },
        columns,
        language: {
            search: 'Buscar:',
            searchPlaceholder: 'Nombre, RUT, establecimiento o estado',
            lengthMenu: 'Mostrar _MENU_ funcionarios',
            info: 'Mostrando _START_ a _END_ de _TOTAL_ funcionarios',
            infoEmpty: 'Sin funcionarios para mostrar',
            infoFiltered: '(de _MAX_ en total)',
            emptyTable: 'No hay funcionarios registrados.',
            zeroRecords: 'No se encontraron funcionarios.',
            processing: 'Cargando funcionarios…',
            paginate: {first: 'Primera', previous: 'Anterior', next: 'Siguiente', last: 'Última'},
        },
    });
});
