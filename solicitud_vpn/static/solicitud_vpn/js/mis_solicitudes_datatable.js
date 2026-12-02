/**
 * DataTables para Mis Solicitudes de VPN
 */
let table;

$(document).ready(function () {
    const $table = $('#myTable');
    if (!$table.length) return;

    const ajaxUrl = $table.data('ajax-url') || window.location.href;
    const csrfToken = $('input[name="csrfmiddlewaretoken"]').val();

    table = $table.DataTable({
        paging: true,
        pageLength: 10,
        lengthChange: true,
        lengthMenu: [10, 25, 50, 100],
        searching: true,
        ordering: {
            indicators: false,
            handler: false
        },
        columnControl: ['order'],
        info: true,
        autoWidth: false,
        responsive: true,
        processing: true,
        serverSide: true,
        order: [[1, 'desc']],
        ajax: {
            url: ajaxUrl,
            type: 'POST',
            data: function (d) {
                d.action = 'search';
                d.csrfmiddlewaretoken = csrfToken;
            },
            dataSrc: function (json) {
                return json.data || [];
            },
            error: function (xhr, error, thrown) {
                console.error("Error en la carga de datos de Solicitudes VPN:", error, thrown);
            }
        },
        columns: [
            {
                data: 'numero_solicitud',
                name: 'numero_solicitud',
                orderable: true
            },
            {
                data: 'fecha_solicitud',
                name: 'fecha_solicitud',
                orderable: true
            },
            {
                data: 'establecimiento',
                name: 'establecimiento__nombre',
                orderable: true
            },
            {
                data: 'accion',
                name: 'accion',
                orderable: true,
                className: 'text-center'
            },
            {
                data: 'beneficiarios',
                name: 'beneficiarios',
                orderable: false,
                columnControl: [],
                className: 'text-center'
            },
            {
                data: 'estado',
                name: 'estado',
                orderable: true,
                className: 'text-center'
            },
            {
                data: 'acciones',
                name: 'acciones',
                orderable: false,
                columnControl: [],
                searchable: false,
                className: 'text-center not-export'
            }
        ],
        buttons: {
            dom: {
                button: {
                    className: 'btn btn-sm btn-outline-secondary'
                }
            },
            buttons: [
                {
                    extend: 'copy',
                    text: '<i class="bi bi-copy"></i> Copiar',
                    attr: {title: 'Copiar', 'aria-label': 'Copiar'},
                    exportOptions: {columns: ':visible:not(.not-export)'}
                },
                {
                    extend: 'csv',
                    text: '<i class="bi bi-filetype-csv"></i> CSV',
                    attr: {title: 'Exportar CSV', 'aria-label': 'Exportar CSV'},
                    exportOptions: {columns: ':visible:not(.not-export)'}
                },
                {
                    extend: 'excel',
                    text: '<i class="bi bi-file-earmark-excel"></i> XLS',
                    attr: {title: 'Exportar Excel', 'aria-label': 'Exportar Excel'},
                    exportOptions: {columns: ':visible:not(.not-export)'}
                },
                {
                    extend: 'pdf',
                    text: '<i class="bi bi-file-earmark-pdf"></i> PDF',
                    attr: {title: 'Exportar PDF', 'aria-label': 'Exportar PDF'},
                    orientation: 'landscape',
                    pageSize: 'A4',
                    exportOptions: {columns: ':visible:not(.not-export)'}
                },
                {
                    extend: 'print',
                    text: '<i class="bi bi-printer"></i> Imprimir',
                    attr: {title: 'Imprimir', 'aria-label': 'Imprimir'},
                    exportOptions: {columns: ':visible:not(.not-export)'}
                },
                {
                    text: '<i class="bi bi-arrow-clockwise"></i> Recargar',
                    attr: {title: 'Recargar tabla', 'aria-label': 'Recargar tabla'},
                    action: function (e, dt) {
                        dt.ajax.reload(null, false);
                    }
                },
                {
                    text: '<i class="bi bi-eraser"></i> Limpiar',
                    attr: {title: 'Limpiar filtros', 'aria-label': 'Limpiar filtros'},
                    action: function () {
                        window.location.reload();
                    }
                },
                {
                    extend: 'colvis',
                    text: '<i class="bi bi-layout-three-columns"></i> Columnas',
                    attr: {title: 'Mostrar columnas', 'aria-label': 'Mostrar columnas'}
                }
            ]
        },
        layout: {
            topStart: 'pageLength',
            top: 'buttons',
            topEnd: 'search',
            bottomStart: 'info',
            bottomEnd: 'paging'
        },
        language: {
            url: "https://cdn.datatables.net/plug-ins/2.3.6/i18n/es-ES.json",
            search: "_INPUT_",
            searchPlaceholder: "Buscar por folio, beneficiario, grupo...",
            processing: '<div class="spinner-border text-primary" role="status"><span class="visually-hidden">Cargando...</span></div>'
        },
        drawCallback: function () {
            const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
            tooltipTriggerList.map(function (tooltipTriggerEl) {
                return new bootstrap.Tooltip(tooltipTriggerEl);
            });
        }
    });

    // Auto-recarga cada 3 minutos
    setInterval(function () {
        if (table) {
            table.ajax.reload(null, false);
        }
    }, 180000);
});
