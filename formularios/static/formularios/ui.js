/* Module UI: SVG icons, RUT formatting and the shared core theme controls.
 * No icon font, jQuery or external runtime dependency is needed. */
(() => {
    const paths = {
        'list': '<path d="M4 6h16M4 12h16M4 18h16"/>',
        'three-dots': '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
        'house-door': '<path d="m3 10 9-7 9 7v11h-7v-7h-4v7H3z"/>',
        'person-circle': '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="9" r="3"/><path d="M5 19c0-6 14-6 14 0"/>',
        'people': '<circle cx="9" cy="8" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 5a3 3 0 0 1 0 6m3 10v-3a9 9 0 0 0-2-5"/>',
        'person-badge': '<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="12" cy="9" r="3"/><path d="M7 18c0-5 10-5 10 0"/>',
        'envelope': '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m2 5 10 8L22 5"/>',
        'box-arrow-right': '<path d="M10 3H3v18h7m5-15 6 6-6 6M8 12h13"/>',
        'check-lg': '<path d="m4 12 5 5L21 5"/>',
        'check-circle-fill': '<circle cx="12" cy="12" r="10"/><path d="m7 12 3 3 7-7"/>',
        'x-lg': '<path d="m5 5 14 14M5 19 19 5"/>',
        'plus-lg': '<path d="M12 3v18M3 12h18"/>',
        'plus-square': '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 7v10M7 12h10"/>',
        'trash': '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
        'eye': '<path d="M2 12s4-8 10-8 10 8 10 8-4 8-10 8S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
        'pencil-square': '<path d="M12 3H3v18h18v-9M9 15l1-5L19 1l4 4-9 9z"/>',
        'calendar-event': '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 2v6m10-6v6M3 11h18m-14 4h3m4 0h3"/>',
        'chat-left-text': '<path d="M3 3h18v14H8l-5 4zM7 7h10M7 12h7"/>',
        'bar-chart': '<path d="M3 21h18M5 18V10h3v8m3 0V3h3v15m3 0V7h3v11"/>',
        'clipboard': '<rect x="5" y="4" width="14" height="18" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/>',
        'share': '<circle cx="18" cy="4" r="3"/><circle cx="5" cy="12" r="3"/><circle cx="18" cy="20" r="3"/><path d="m8 10 7-4M8 14l7 4"/>',
        'palette': '<path d="M12 2a10 10 0 1 0 0 20h2a3 3 0 0 0 0-6h-1a2 2 0 0 1 0-4h5a4 4 0 0 0 4-4c0-3-5-6-10-6z"/><path d="M7 7h.01M12 5h.01M5 12h.01"/>',
        'sun-fill': '<circle cx="12" cy="12" r="4"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
        'moon-fill': '<path d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10z"/>',
        'circle-half': '<circle cx="12" cy="12" r="10"/><path d="M12 2v20"/>',
        'hospital': '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M12 6v8M8 10h8m-7 11v-4h6v4"/>',
        'diagram-3': '<rect x="9" y="2" width="6" height="6"/><path d="M12 8v5H4v3m8-3h8v3"/><rect x="1" y="16" width="6" height="6"/><rect x="17" y="16" width="6" height="6"/>',
        'database': '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',
        'gear-fill': '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="3"/><path d="M12 1v4m0 14v4M1 12h4m14 0h4M4 4l3 3m10 10 3 3M4 20l3-3M17 7l3-3"/>',
        'mortarboard': '<path d="m1 8 11-5 11 5-11 5zM5 10v7c4 4 10 4 14 0v-7m4-2v10"/>',
        'grid-3x3-gap': '<path d="M3 3h6v6H3zm12 0h6v6h-6zM3 15h6v6H3zm12 0h6v6h-6z"/>',
        'ui-checks': '<path d="m2 5 2 2 4-4m3 2h11M2 12h5m4 0h11M2 19h5m4 0h11"/>',
        'list-check': '<path d="m2 5 2 2 4-4m3 2h11M2 12h5m4 0h11M2 19h5m4 0h11"/>',
        'check2-square': '<path d="M10 3H3v18h18V11M8 10l4 4L22 3"/>',
        'person-lines-fill': '<circle cx="7" cy="7" r="3"/><path d="M1 21v-4a6 6 0 0 1 12 0v4M16 5h7m-7 6h7m-7 6h7"/>',
    };
    paths.gear = paths['gear-fill'];
    const renderIcons = () => {
        document.querySelectorAll('i.bi:not([data-svg-icon])').forEach(element => {
            const name = [...element.classList].find(name => name.startsWith('bi-'))?.slice(3);
            element.dataset.svgIcon = name || '';
            element.setAttribute('aria-hidden', 'true');
            element.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" focusable="false">${paths[name] || paths['ui-checks']}</svg>`;
        });
    };
    document.addEventListener('DOMContentLoaded', () => {
        renderIcons();
        new MutationObserver(renderIcons).observe(document.body, {subtree: true, childList: true});
        document.querySelectorAll('.id_rut, #id_rut').forEach(field => {
            const format = () => {
                const value = field.value.replace(/[^0-9kK]/g, '').toUpperCase();
                if (value.length < 2) return;
                field.value = value.slice(0, -1).replace(/\B(?=(\d{3})+(?!\d))/g, '.') + '-' + value.slice(-1);
            };
            field.addEventListener('input', () => { field.value = field.value.replace(/[^0-9kK]/g, ''); });
            field.addEventListener('blur', format);
            format();
        });
        if (!document.querySelector('[data-bs-theme-value]')) return;
        const setTheme = theme => {
            const resolved = theme === 'auto' ? 'light' : theme;
            document.documentElement.setAttribute('data-bs-theme', resolved);
            document.querySelectorAll('[data-bs-theme-value]').forEach(button => {
                const active = button.dataset.bsThemeValue === theme;
                button.classList.toggle('active', active);
                button.setAttribute('aria-pressed', String(active));
                button.querySelector('.bi-check-lg')?.classList.toggle('d-none', !active);
            });
            document.querySelectorAll('[data-lte-theme-icon]').forEach(icon => icon.classList.toggle('d-none', icon.dataset.lteThemeIcon !== theme));
        };
        let preferred = 'light';
        try { preferred = localStorage.getItem('lte-theme') || 'light'; } catch (error) { /* Storage may be disabled. */ }
        setTheme(preferred);
        document.querySelectorAll('[data-bs-theme-value]').forEach(button => button.addEventListener('click', () => {
            const theme = button.dataset.bsThemeValue;
            try { localStorage.setItem('lte-theme', theme); } catch (error) { /* Keep the current tab functional. */ }
            setTheme(theme);
        }));
    });
})();
