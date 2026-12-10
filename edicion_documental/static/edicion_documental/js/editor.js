document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-editor-documental]').forEach(target => {
        if (!window.tinymce || tinymce.get(target.id)) return;
        tinymce.init({
            target, license_key: 'gpl', height: 800, min_height: 560, resize: true, promotion: false,
            menubar: 'edit view insert format tools table help',
            plugins: 'advlist autolink lists link image table charmap searchreplace visualblocks code fullscreen preview wordcount help',
            paste_data_images: true,
            automatic_uploads: false,
            extended_valid_elements: 'span[style|data-word-tab],img[src|alt|width|height|style|title],div[style|data-word-section|data-word-page-width|data-word-page-height|data-word-margin-top|data-word-margin-right|data-word-margin-bottom|data-word-margin-left]',
            toolbar: 'undo redo | blocks fontfamily fontsize | bold italic underline | forecolor backcolor | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | link image table | removeformat | preview fullscreen code',
            content_style: 'body { font-family: Arial, sans-serif; font-size: 12pt; line-height: 1.6; margin: 0; background:#d9dde3; } table { border-collapse: collapse; max-width: 100%; } td, th { overflow-wrap: anywhere; } p { min-height: 1em; } img { max-width:100%; height:auto; }',
            setup(editor) {
                editor.on('init', () => window.paginarEditorDocumental(editor));
                editor.on('GetContent', event => {
                    event.content = event.content.replace(/ data-pagination-section="[^"]*"/g, '');
                });
                editor.on('change input undo redo SetContent', () => {
                    editor.save();
                    target.dispatchEvent(new Event('input', {bubbles: true}));
                });
                target.form?.addEventListener('submit', () => editor.save(), true);
            }
        });
    });
});
