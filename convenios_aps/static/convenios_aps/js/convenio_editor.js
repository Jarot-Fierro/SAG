document.addEventListener('DOMContentLoaded', () => {
    const target = document.getElementById('editor-convenio');
    if (!target || !window.tinymce || tinymce.get(target.id)) return;

    tinymce.init({
        target,
        license_key: 'gpl',
        height: 560,
        menubar: 'edit view insert format tools table help',
        plugins: 'advlist autolink lists link table charmap searchreplace visualblocks code fullscreen preview wordcount help',
        toolbar: 'undo redo | blocks fontfamily fontsize | bold italic underline | forecolor backcolor | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | link table charmap | removeformat | preview fullscreen code',
        toolbar_mode: 'sliding',
        promotion: false,
        resize: true,
        content_style: 'body { font-family: Arial, sans-serif; font-size: 12pt; line-height: 1.6; margin: 2rem; } h1, h2 { color: #234b56; }',
    });
});
