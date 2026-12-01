document.addEventListener('DOMContentLoaded', () => {
    const csrf = document.querySelector('meta[name="csrf-token"]').content;
    window.Formularios.bindEditor();
    document.getElementById('input-form-description').addEventListener('input', async event => {
        try {
            await window.Formularios.request(`${window.location.pathname.replace(/\/edit$/, '')}/edit_description`, {
                method: 'POST', headers: {'X-CSRFToken': csrf}, body: JSON.stringify({description: event.target.value}),
            });
        } catch (error) { console.error(error); }
    });
    const questionList = document.getElementById('form-question-list');
    const baseUrl = window.location.pathname.replace(/\/edit$/, '');
    const send = async (endpoint, data, method = 'POST') => {
        const response = await window.Formularios.request(`${baseUrl}/${endpoint}`, {
            method, headers: {'X-CSRFToken': csrf},
            ...(method === 'POST' ? {body: JSON.stringify(data)} : {}),
        });
        return response.json();
    };
    const saveQuestion = question => send('edit_question', {
        id: question.dataset.id,
        question: question.querySelector('.input-question').value,
        question_type: question.querySelector('.input-question-type').value,
        required: question.querySelector('.required-checkbox').checked,
    });
    const createChoice = (choice, type) => {
        const row = document.createElement('div');
        row.className = 'choice d-flex align-items-center gap-2 mb-2';
        const preview = document.createElement('input');
        preview.type = type === 'checkbox' ? 'checkbox' : 'radio';
        preview.disabled = true;
        preview.className = 'form-check-input m-0';
        const input = document.createElement('input');
        input.type = 'text';
        input.value = choice.choice;
        input.className = 'edit-choice form-control';
        input.dataset.id = choice.id;
        input.setAttribute('aria-label', 'Texto de la opción');
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'remove-option btn btn-outline-danger btn-sm';
        remove.setAttribute('aria-label', 'Eliminar opción');
        remove.textContent = '\u00d7';
        remove.dataset.id = choice.id;
        row.append(preview, input, remove);
        return row;
    };
    const renderAnswers = (question, type, choices = []) => {
        question.querySelectorAll('.choices, .answers').forEach(element => element.remove());
        const answers = document.createElement('div');
        answers.dataset.id = question.dataset.id;
        if (type === 'multiple choice' || type === 'checkbox') {
            answers.className = 'choices';
            choices.forEach(choice => answers.appendChild(createChoice(choice, type)));
            const add = document.createElement('button');
            add.type = 'button';
            add.className = 'add-option btn btn-outline-primary btn-sm';
            add.textContent = 'Agregar opci\u00f3n';
            add.dataset.question = question.dataset.id;
            add.dataset.type = type;
            answers.appendChild(add);
        } else {
            answers.className = 'answers';
            const preview = document.createElement(type === 'paragraph' ? 'textarea' : 'input');
            preview.className = 'form-control';
            preview.disabled = true;
        preview.className = 'form-check-input m-0';
            answers.appendChild(preview);
        }
        question.insertBefore(answers, question.querySelector('.choice-option'));
    };
    questionList.addEventListener('input', async event => {
        const target = event.target;
        const question = target.closest('.question');
        if (!question) return;
        try {
            if (target.matches('.input-question, .required-checkbox, .input-question-type')) {
                await saveQuestion(question);
                if (target.matches('.input-question-type')) {
                    const data = await send(`get_choice/${question.dataset.id}`, null, 'GET');
                    renderAnswers(question, question.querySelector('.input-question-type').value, data.choices);
                }
            } else if (target.matches('.edit-choice')) {
                await send('edit_choice', {id: target.dataset.id, choice: target.value});
            }
        } catch (error) { console.error(error); }
    });
    questionList.addEventListener('click', async event => {
        const target = event.target.closest('.add-option, .remove-option, .delete-question');
        if (!target) return;
        event.preventDefault();
        const question = target.closest('.question');
        if (!question) return;
        try {
            if (target.matches('.add-option')) {
                const data = await send('add_choice', {question: question.dataset.id});
                const anchor = target.closest('.choice') || target;
                anchor.parentNode.insertBefore(createChoice(data, question.querySelector('.input-question-type').value), anchor);
            } else if (target.matches('.remove-option')) {
                await send('remove_choice', {id: target.dataset.id});
                target.closest('.choice').remove();
            } else {
                await send(`delete_question/${question.dataset.id}`, null, 'DELETE');
                question.remove();
            }
        } catch (error) { console.error(error); }
    });
    document.getElementById('add-question').addEventListener('click', async event => {
        const button = event.currentTarget;
        button.style.pointerEvents = 'none';
        try {
            const data = await send('add_question', {});
            const question = document.createElement('div');
            question.className = 'question card card-outline card-primary p-4 mb-4';
            question.dataset.id = data.question.id;
            question.innerHTML = `
                <label class="form-label" for="question-title-${data.question.id}">Pregunta</label><input id="question-title-${data.question.id}" type="text" class="input-question form-control form-control-lg mb-3">
                <label class="form-label" for="question-type-${data.question.id}">Tipo de respuesta</label><select id="question-type-${data.question.id}" class="input-question-type form-select mb-3">
                    <option value="short">Texto corto</option><option value="paragraph">P\u00e1rrafo</option>
                    <option value="multiple choice">Opciones</option><option value="checkbox">Casillas de verificación</option>
                </select>
                <div class="choice-option d-flex align-items-center justify-content-between mt-3 pt-3 border-top">
                    <label class="form-check"><input type="checkbox" class="required-checkbox form-check-input"> Requerido</label>
                    <button type="button" class="delete-question btn btn-outline-danger btn-sm"><i class="bi bi-trash me-1" aria-hidden="true"></i>Eliminar pregunta</button>
                </div>`;
            question.querySelector('.input-question').value = data.question.question;
            question.querySelector('.input-question-type').value = data.question.question_type;
            question.querySelector('.required-checkbox').checked = data.question.required;
            renderAnswers(question, data.question.question_type, [data.choices]);
            questionList.appendChild(question);
        } catch (error) { console.error(error); }
        finally { button.style.pointerEvents = ''; }
    });
});
