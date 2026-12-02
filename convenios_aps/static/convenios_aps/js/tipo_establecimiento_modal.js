document.addEventListener('DOMContentLoaded', () => {
    const table = document.getElementById('tipo_establecimientoTable');
    table.addEventListener('click', async (event) => {
        const button = event.target.closest('.btn-desactivar');
        if (!button) return;
        const result = await Swal.fire({title: '¿Desactivar este registro?', icon: 'warning',
            showCancelButton: true, confirmButtonText: 'Desactivar', cancelButtonText: 'Cancelar', focusCancel: true});
        if (!result.isConfirmed) return;
        Swal.fire({title: 'Desactivando...', allowOutsideClick: false, didOpen: () => Swal.showLoading()});
        try {
            const response = await fetch(button.dataset.url, {method: 'POST', headers: {
                'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value,
                'Accept': 'application/json'
            }});
            const data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.message || 'No fue posible desactivar el registro.');
            await Swal.fire({icon: 'success', text: data.message, timer: 1500, showConfirmButton: false});
            new DataTable(table).ajax.reload(null, false);
        } catch (error) {
            Swal.fire({icon: 'error', title: 'Error', text: error.message});
        }
    });
});
