/* Visual pagination is transient: bogus spacers never enter saved HTML. */
window.paginarEditorDocumental = function (editor) {
    let timer, running = false;
    const schedule = () => { clearTimeout(timer); timer = setTimeout(layout, 180); };
    function layout() {
        if (running || editor.composing || !editor.getBody()) return;
        running = true;
        const body = editor.getBody(), doc = editor.getDoc();
        const bookmark = editor.selection.getBookmark(2, true);
        editor.undoManager.ignore(() => {
            body.querySelectorAll('[data-pagination-gap]').forEach(n => n.remove());
            body.normalize();
            let sections = [...body.querySelectorAll(':scope > div[data-word-section]')];
            if (!sections.length) sections = [body];
            for (const section of sections) {
                const number = (key, fallback) => {
                    const value = Number(section.getAttribute('data-word-' + key));
                    return section.hasAttribute('data-word-' + key) && Number.isFinite(value) && value >= 0 ? value : fallback;
                };
                const width = Math.max(144, number('page-width', 595.28)) * 4 / 3;
                const height = Math.max(144, number('page-height', 841.89)) * 4 / 3;
                const top = Math.min(height / 3, number('margin-top', 72) * 4 / 3);
                const bottom = Math.min(height / 3, number('margin-bottom', 72) * 4 / 3);
                const left = Math.min(width / 3, number('margin-left', 72) * 4 / 3);
                const right = Math.min(width / 3, number('margin-right', 72) * 4 / 3);
                // Styles live in a stylesheet, not in document content.
                const id = sections.indexOf(section);
                section.setAttribute('data-pagination-section', id);
                const rule = `[data-pagination-section="${id}"]`;
                style.sheet.insertRule(`${rule}{box-sizing:border-box;width:${width}px;min-height:${height}px;padding:${top}px ${right}px ${bottom}px ${left}px;margin:24px auto;background:repeating-linear-gradient(to bottom,white 0px,white ${height}px,#d9dde3 ${height}px,#d9dde3 ${height + 24}px);}`, style.sheet.cssRules.length);
                const origin = section.getBoundingClientRect().top;
                let page = 0;
                const gap = (range, y) => {
                    const spacer = doc.createElement('span');
                    spacer.dataset.paginationGap = 'true';
                    spacer.setAttribute('data-mce-bogus', 'all');
                    spacer.contentEditable = 'false';
                    spacer.style.cssText = `display:block;height:${Math.max(0, (page + 1) * (height + 24) + top - y)}px;line-height:0;margin:0;padding:0;`;
                    range.insertNode(spacer);
                    page++;
                };
                const walker = doc.createTreeWalker(section, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
                const nodes = [];
                while (walker.nextNode()) nodes.push(walker.currentNode);
                for (let node of nodes) {
                    if (!node.isConnected || node.parentElement?.closest('[data-mce-bogus]')) continue;
                    if (node.nodeType === 1) {
                        const css = doc.defaultView.getComputedStyle(node);
                        if (css.breakBefore === 'page' || node.tagName === 'IMG') {
                            const rect = node.getBoundingClientRect(), y = rect.top - origin;
                            if ((css.breakBefore === 'page' && y > page * (height + 24) + top + 1) || rect.bottom - origin > page * (height + 24) + height - bottom) {
                                const range = doc.createRange(); range.setStartBefore(node); range.collapse(true); gap(range, y);
                            }
                        }
                        continue;
                    }
                    // Word boundaries allow the browser to wrap and preserve inline formatting.
                    const offsets = [...node.textContent.matchAll(/\S+/g)].map(m => m.index);
                    let consumed = 0;
                    for (const offset of offsets) {
                        const range = doc.createRange();
                        range.setStart(node, offset - consumed);
                        range.setEnd(node, Math.min(node.length, offset - consumed + 1));
                        const rect = range.getBoundingClientRect();
                        if (rect.height && rect.bottom - origin > page * (height + 24) + height - bottom + 1) {
                            range.collapse(true); gap(range, rect.top - origin);
                            node = range.startContainer.nodeType === 3 ? range.startContainer : null;
                            // insertNode splits the text; continue in its remaining sibling.
                            node = range.startContainer.nextSibling?.nextSibling;
                            if (!node || node.nodeType !== 3) break;
                            consumed = offset;
                        }
                    }
                }
                style.sheet.insertRule(`${rule}{min-height:${(page + 1) * (height + 24) - 24}px;}`, style.sheet.cssRules.length);
            }
            editor.selection.moveToBookmark(bookmark);
        });
        running = false;
    }
    const style = editor.getDoc().createElement('style');
    editor.getDoc().head.append(style);
    const originalLayout = layout;
    layout = function () { while (style.sheet.cssRules.length) style.sheet.deleteRule(0); originalLayout(); };
    editor.on('input change SetContent Undo Redo', schedule);
    editor.getBody().addEventListener('load', schedule, true);
    editor.getDoc().fonts?.ready.then(schedule);
    editor.on('remove', () => clearTimeout(timer));
    schedule();
};
