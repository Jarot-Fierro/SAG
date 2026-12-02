document.addEventListener('DOMContentLoaded', function () {
    if (!document.querySelector('#recepcionesTable')) return;
    const text = DataTable.render.text();
    new DataTable('#recepcionesTable', {
        processing: true,
        serverSide: true,
        responsive: true,
        pageLength: 10,
        lengthMenu: [10, 25, 50, 100],
        order: [[1, 'desc']],
        ajax: {
            url: window.location.pathname,
            type: 'POST',
            headers: {'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value},
            data: {action: 'search'}
        },
        columns: [
            {data: 'id'}, {data: 'fecha', render: text},
            {data: 'producto', render: text}, {data: 'contrato', render: text},
            {data: 'cantidad_inicial'}, {data: 'cantidad_registrada'},
            {data: 'ajuste_url', orderable: false, searchable: false, render: function (url, type) {
                if (type !== 'display') return url;
                const link = document.createElement('a');
                link.href = url;
                link.className = 'btn btn-sm btn-outline-primary';
                link.textContent = 'Consultar / Reajustar';
                return link.outerHTML;
            }}
        ],
        language: {
            search: 'Buscar:', lengthMenu: 'Mostrar _MENU_ registros',
            info: 'Mostrando _START_ a _END_ de _TOTAL_ registros',
            infoEmpty: 'Sin registros', infoFiltered: '(filtrados de _MAX_)',
            emptyTable: 'No hay llegadas registradas', zeroRecords: 'Sin coincidencias',
            processing: 'Cargando...', paginate: {first: 'Primero', last: 'Último', next: 'Siguiente', previous: 'Anterior'}
        }
    });
});
