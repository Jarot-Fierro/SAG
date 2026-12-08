document.addEventListener('DOMContentLoaded', function () {
    const tableEl = document.querySelector('#convenioTable');
    const urlEditTemplate = tableEl?.dataset.urlEdit || '';
    const urlDeleteTemplate = tableEl?.dataset.urlDelete || '';

    function getEditUrl(id) {
        if (!urlEditTemplate || id === undefined || id === null || id === '') return '#';
        return urlEditTemplate.replace('/0/', `/${id}/`).replace('/0', `/${id}`);
    }

    function getDeleteUrl(id) {
        if (!urlDeleteTemplate || id === undefined || id === null || id === '') return '#';
        return urlDeleteTemplate.replace('/0/', `/${id}/`).replace('/0', `/${id}`);
    }

    const csrfToken = document.querySelector(
        '[name=csrfmiddlewaretoken]'
    ).value;

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, character => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;'
        })[character]);
    }

    function renderDireccion(data, type, row) {
        if (!data) {
            return type === 'display'
                ? '<span class="text-body-secondary">Sin asignar</span>'
                : '';
        }

        if (type !== 'display') {
            return data;
        }

        const label = escapeHtml(data);
        const enlace = row.unidad_organizacional__direccion__enlace_google_maps;

        if (!enlace) {
            return label;
        }

        // Solo generar enlaces HTTP o HTTPS válidos.
        let url;
        try {
            url = new URL(enlace);
            if (!['http:', 'https:'].includes(url.protocol)) {
                return label;
            }
        } catch {
            return label;
        }

        return `
        <a href="${escapeHtml(url.href)}"
           class="text-decoration-none text-primary"
           target="_blank"
           rel="noopener noreferrer"
           title="Abrir ubicación en Google Maps">
            <i class="bi bi-geo-alt-fill me-1"></i>${label}
        </a>
    `;
    }

    let table = new DataTable('#convenioTable', {
        paging: true,
        processing: true,
        select: {
            style: 'single',
            selector: 'td:not(:last-child)'
        },
        responsive: true,
        pageLength: 10,
        lengthMenu: [10, 25, 50, 100],
        keyTable: true,
        order: [[0, 'desc']],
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
                    attr: {title: 'Copiar', 'aria-label': 'Copiar'}
                },
                {
                    extend: 'csv',
                    text: '<i class="bi bi-filetype-csv"></i> CSV',
                    attr: {title: 'Exportar CSV', 'aria-label': 'Exportar CSV'}
                },
                {
                    extend: 'excel',
                    text: '<i class="bi bi-file-earmark-excel"></i> XLS',
                    attr: {title: 'Exportar Excel', 'aria-label': 'Exportar Excel'}
                },
                {
                    extend: 'pdf',
                    text: '<i class="bi bi-file-earmark-pdf"></i> PDF',
                    attr: {title: 'Exportar PDF', 'aria-label': 'Exportar PDF'}
                },
                {
                    extend: 'print',
                    text: '<i class="bi bi-printer"></i> Imprimir',
                    attr: {title: 'Imprimir', 'aria-label': 'Imprimir'}
                },
                {
                    text: '<i class="bi bi-arrow-clockwise"></i> Recargar',
                    attr: {
                        title: 'Recargar tabla',
                        'aria-label': 'Recargar tabla'
                    },
                    action: function (e, dt) {
                        dt.ajax.reload(null, false);
                    }
                },
                {
                    text: '<i class="bi bi-eraser"></i> Limpiar',
                    attr: {
                        title: 'Limpiar filtros',
                        'aria-label': 'Limpiar filtros'
                    },
                    action: function () {
                        window.location.reload();
                    }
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
        columnControl: ['order'],
        serverSide: true,

        ajax: {
            url: window.location.pathname + window.location.search,
            type: 'POST',
            headers: {
                'X-CSRFToken': csrfToken
            },
            data: {
                'action': 'search'
            },
            dataSrc: 'data'
        },

        columns: [
            {data: 'tipo_convenio__nombre', defaultContent: '', render: DataTable.render.text()},
            {data: 'tipo_establecimiento__nombre', defaultContent: '', render: DataTable.render.text()},
            {data: 'nombre_contacto', defaultContent: '', render: DataTable.render.text()},
            {data: 'correo_electronico', defaultContent: '', render: DataTable.render.text()},
            {data: 'numero_telefono', defaultContent: '', render: DataTable.render.text()},
            {
                data: null,
                defaultContent: '',
                orderable: false,
                searchable: false,
                className: 'text-center',
                render: function (data, type, row) {
                    if (type !== 'display') return '';
                    const rowId = row?.id ?? data?.id ?? '';
                    const rowName = row?.nombre || row?.nombre_contacto || row?.archivo || `ID ${rowId}`;
                    const editUrl = getEditUrl(rowId);
                    const deleteUrl = getDeleteUrl(rowId);
                    return `
                        <div class="d-flex gap-1 justify-content-center">
                            <a href="${escapeHtml(editUrl)}"
                               class="btn btn-sm btn-outline-primary"
                               title="Editar" aria-label="Editar" data-bs-toggle="tooltip">
                                <i class="bi bi-pencil" aria-hidden="true"></i>
                            </a>
                            <button type="button"
                                    class="btn btn-sm btn-outline-danger btn-desactivar"
                                    data-id="${escapeHtml(rowId)}"
                                    data-name="${escapeHtml(rowName)}"
                                    data-url="${escapeHtml(deleteUrl)}"
                                    title="Desactivar" aria-label="Desactivar" data-bs-toggle="tooltip">
                                <i class="bi bi-trash" aria-hidden="true"></i>
                            </button>
                        </div>
                    `;
                }
            }
        ],
        columnDefs: [
            {
                targets: [-1],
                columnControl: []
            },
        ],

        ordering: {
            indicators: false,
            handler: false
        },

        language: {
            url: 'https://cdn.datatables.net/plug-ins/2.3.6/i18n/es-ES.json',
            processing: 'Cargando datos, por favor espera...'
        }
    });

});
