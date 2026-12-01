document.addEventListener('DOMContentLoaded', () => {
    const csrf = document.querySelector('meta[name="csrf-token"]').content;
    window.Formularios.bindEditor();
    document.querySelectorAll(".input-score").forEach(element => {
        element.addEventListener("input", function(){
            window.Formularios.request(`${window.location.pathname.replace(/\/score$/, '')}/edit_score`, {
                method: "POST",
                headers: {'X-CSRFToken': csrf},
                body: JSON.stringify({
                    question_id: this.dataset.id,
                    score: this.value
                })
            })
        })
    })
    document.querySelectorAll("[answer-key]").forEach(element => {
        element.addEventListener("input", function(){
            if(this.dataset.questionType === "multiple choice"){
                window.Formularios.request(`${window.location.pathname.replace(/\/score$/, '')}/answer_key`, {
                    method: "POST",
                    headers: {'X-CSRFToken': csrf},
                    body: JSON.stringify({
                        "question_id": this.dataset.id,
                        "answer_key": document.querySelector(`input[name="${this.name}"]:checked`).value
                    })
                })
            }else if(this.dataset.questionType === "checkbox"){
                const answers = []
                document.getElementsByName(this.name).forEach(element => {
                    if(element.checked) answers.push(element.value)
                })
                window.Formularios.request(`${window.location.pathname.replace(/\/score$/, '')}/answer_key`, {
                    method: "POST",
                    headers: {'X-CSRFToken': csrf},
                    body: JSON.stringify({
                        "question_id": this.dataset.id,
                        "answer_key": answers
                    })
                })
            }
            else{
                window.Formularios.request(`${window.location.pathname.replace(/\/score$/, '')}/answer_key`, {
                    method: "POST",
                    headers: {'X-CSRFToken': csrf},
                    body: JSON.stringify({
                        "question_id": this.dataset.id,
                        "answer_key": this.value
                    })
                })
            }
        })
    })
    document.getElementsByName('feedback').forEach(element => {
        element.addEventListener("input", function(){
            window.Formularios.request(`${window.location.pathname.replace(/\/score$/, '')}/feedback`, {
                method: "POST",
                headers: {'X-CSRFToken': csrf},
                body: JSON.stringify({
                    "question_id": this.dataset.id,
                    "feedback": this.value
                })
            })
        })
    })
})
