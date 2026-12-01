import csv
import io
import json
import random
import string
import re

from django.contrib.auth.decorators import login_required, permission_required
from django.conf import settings
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, models, transaction
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
import secrets
import hashlib

from core.models import Establecimiento
from .email_service import send_form_email
from .models import Choices, Questions, Answer, Form, Responses, Funcionario, FormToken
from .funcionarios import (
    FuncionarioForm, IMPORT_FIELDS, MAX_ROWS, inspect_funcionarios, normalizar_rut,
    read_funcionarios, funcionario_import_guide,
)
from .rut import _validate_rut
from django.contrib import messages


FUNCIONARIO_IMPORT_PERMISSIONS = (
    "formularios.view_funcionario", "formularios.add_funcionario", "formularios.change_funcionario",
)
FUNCIONARIO_IMPORT_SESSION_KEY = "formularios_funcionarios_import"


@login_required(login_url="usuarios:login")
@permission_required("formularios.view_funcionario", raise_exception=True)
@require_http_methods(["GET", "HEAD", "POST"])
def funcionarios_list(request):
    if request.method != "POST":
        return render(request, "formularios/funcionarios_list.html")
    if request.POST.get("action") != "search":
        return JsonResponse({"error": "Acción no válida."}, status=400)

    def read_int(name, default):
        try:
            return int(request.POST.get(name, default))
        except ValueError:
            return default

    draw = max(0, read_int("draw", 0))
    start = max(0, read_int("start", 0))
    length = min(100, max(1, read_int("length", 10)))
    can_edit = request.user.has_perm("formularios.change_funcionario")
    funcionarios = Funcionario.objects.select_related("establecimiento").annotate(
        nombre_establecimiento=models.functions.Coalesce("establecimiento__nombre", "descripcion_establecimiento"),
    )
    total = funcionarios.count()
    query = request.POST.get("search[value]", "").strip()[:255]
    if query:
        filters = (
            models.Q(nombre_funcionario__icontains=query) | models.Q(rut__icontains=query)
            | models.Q(nombre_establecimiento__icontains=query)
        )
        if query.lower() in {"activo", "inactivo"}:
            filters |= models.Q(activo=query.lower() == "activo")
        rut, separator, dv = query.partition("-")
        rut = normalizar_rut(rut)
        if rut.isascii() and rut.isdigit():
            funcionarios = funcionarios.annotate(
                rut_sin_puntos=models.functions.Replace("rut", models.Value("."), models.Value("")),
            )
            rut_filter = models.Q(rut_sin_puntos__icontains=rut)
            if separator and dv.strip():
                rut_filter &= models.Q(dv__iexact=dv.strip())
            filters |= rut_filter
        funcionarios = funcionarios.filter(filters)
    filtered = funcionarios.count()
    columns = ("nombre_funcionario", "rut", "nombre_establecimiento", "activo")
    index = read_int("order[0][column]", 0)
    order = columns[index] if 0 <= index < len(columns) else columns[0]
    if request.POST.get("order[0][dir]") == "desc":
        order = f"-{order}"

    data = [
        {
            "nombre": funcionario.nombre_funcionario,
            "rut": f"{funcionario.rut}-{funcionario.dv}",
            "establecimiento": funcionario.nombre_establecimiento,
            "estado": "Activo" if funcionario.activo else "Inactivo",
            "editar_url": reverse("formularios:funcionario_edit", args=[funcionario.pk]) if can_edit else None,
        }
        for funcionario in funcionarios.order_by(order, "pk")[start:min(start + length, filtered)]
    ] if start < filtered else []
    return JsonResponse({
        "draw": draw, "recordsTotal": total, "recordsFiltered": filtered, "data": data,
    })


@login_required(login_url="usuarios:login")
@permission_required(("formularios.view_funcionario", "formularios.add_funcionario"), raise_exception=True)
@require_http_methods(["GET", "POST"])
def funcionario_create(request):
    return _funcionario_form(request)


@login_required(login_url="usuarios:login")
@permission_required(("formularios.view_funcionario", "formularios.change_funcionario"), raise_exception=True)
@require_http_methods(["GET", "POST"])
def funcionario_edit(request, pk):
    return _funcionario_form(request, pk)


def _funcionario_form(request, pk=None):
    form = None
    if request.method == "POST":
        try:
            with transaction.atomic():
                instance = get_object_or_404(Funcionario.objects.select_for_update(), pk=pk) if pk else None
                form = FuncionarioForm(request.POST, instance=instance)
                if form.is_valid():
                    form.save()
                    messages.success(request, "Funcionario actualizado." if pk else "Funcionario creado.")
                    return redirect("formularios:funcionarios_list")
        except IntegrityError:
            form.add_error(None, "No se pudo guardar la ficha. Revisa el RUT y el establecimiento.")
    else:
        instance = get_object_or_404(Funcionario, pk=pk) if pk else None
        form = FuncionarioForm(instance=instance)
    return render(request, "formularios/funcionario_form.html", {"form": form, "editing": pk is not None})


@login_required(login_url="usuarios:login")
@permission_required(FUNCIONARIO_IMPORT_PERMISSIONS, raise_exception=True)
@require_safe
def funcionarios_template(request):
    if request.GET.get("format") == "xlsx":
        from openpyxl import Workbook

        workbook = Workbook()
        workbook.active.append(IMPORT_FIELDS)
        output = io.BytesIO()
        workbook.save(output)
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="funcionarios.xlsx"'
        return response
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="funcionarios.csv"'
    response.write("\ufeff")
    csv.writer(response, delimiter=";").writerow(IMPORT_FIELDS)
    return response


@never_cache
@login_required(login_url="usuarios:login")
@permission_required(FUNCIONARIO_IMPORT_PERMISSIONS, raise_exception=True)
@require_http_methods(["GET", "POST"])
def funcionarios_import(request):
    context = {"max_rows": MAX_ROWS, **funcionario_import_guide()}
    if request.method == "GET":
        return render(request, "formularios/funcionarios_import.html", context)

    confirming = request.POST.get("action") == "confirm"
    draft = request.session.get(FUNCIONARIO_IMPORT_SESSION_KEY)
    try:
        if confirming:
            if not draft or draft["token"] != request.POST.get("token") or draft["user"] != str(request.user.pk):
                raise ValidationError("La vista previa ya no está disponible. Vuelve a cargar el archivo.")
            rows = draft["rows"]
        else:
            request.session.pop(FUNCIONARIO_IMPORT_SESSION_KEY, None)
            rows = read_funcionarios(request.FILES.get("archivo"))

        with transaction.atomic():
            preview = inspect_funcionarios(rows, lock=confirming)
            snapshot = [[row["status"], row.get("version")] for row in preview]
            counts = {status: sum(row["status"] == status for row in preview)
                      for status in ("new", "update", "same", "error")}
            can_save = confirming and not counts["error"] and draft["snapshot"] == snapshot
            if can_save:
                for row in preview:
                    if row["status"] in ("new", "update"):
                        row["form"].save()

        if can_save:
            request.session.pop(FUNCIONARIO_IMPORT_SESSION_KEY, None)
            messages.success(request, (
                f"Carga completada. Creados: {counts['new']}. "
                f"Actualizados: {counts['update']}. Sin cambios: {counts['same']}."
            ))
            return redirect("formularios:funcionarios_list")
        if confirming:
            request.session.pop(FUNCIONARIO_IMPORT_SESSION_KEY, None)
            context["error"] = "Las fichas cambiaron desde la vista previa. Revisa el resultado actualizado."
        context.update(preview=preview, counts=counts)
        if not counts["error"]:
            token = secrets.token_urlsafe(24)
            request.session[FUNCIONARIO_IMPORT_SESSION_KEY] = {
                "token": token, "user": str(request.user.pk), "rows": rows, "snapshot": snapshot,
            }
            context["token"] = token
    except ValidationError as exc:
        context["error"] = " ".join(exc.messages)
    except IntegrityError:
        request.session.pop(FUNCIONARIO_IMPORT_SESSION_KEY, None)
        context["error"] = "El lote no se guardó porque los datos cambiaron. Vuelve a cargar el archivo."
    return render(request, "formularios/funcionarios_import.html", context)


# Create your views here.
def _get_default_redirect_for_user(user):
    if user.is_superuser:
        return reverse("formularios:index")
    if user.is_staff:
        return reverse("formularios:index")
    if user.is_active:
        return reverse("formularios:view_forms_visits")
    return reverse("formularios:403")


def _is_visit_user(user):
    return user.is_authenticated and user.is_active and not user.is_staff and not user.is_superuser


def _is_public_form_for_visit(user, form):
    if not form.is_public:
        return False
    
    # Validar rango de fechas
    now = timezone.now()
    if form.start_date and now < form.start_date:
        return False
    if form.end_date and now > form.end_date:
        return False

    if _is_visit_user(user):
        if not user.establecimiento:
            return False
        return form.establecimientos.filter(id=user.establecimiento_id).exists()
    return True


def _can_manage_form(user, form):
    return user.is_superuser or form.creator_id == user.id


@login_required(login_url="usuarios:login")
def index(request):
    if request.user.is_superuser:
        forms = Form.objects.all()
    else:
        forms = Form.objects.filter(creator=request.user)
    return render(request, "formularios/index.html", {
        "forms": forms
    })

@login_required(login_url="usuarios:login")
def view_forms_visits(request):

    if request.user.is_superuser or request.user.is_staff or not request.user.is_active:
        return HttpResponseRedirect(reverse("formularios:403"))

    responded_form_ids = Responses.objects.filter(
        submitted_by=request.user
    ).values_list("response_to_id", flat=True).distinct()

    user_establecimiento = request.user.establecimiento

    now = timezone.now()
    visible_forms = Form.objects.filter(
        is_public=True,
        establecimientos=user_establecimiento,
    ).filter(
        models.Q(start_date__isnull=True) | models.Q(start_date__lte=now)
    ).filter(
        models.Q(end_date__isnull=True) | models.Q(end_date__gte=now)
    ).exclude(
        creator=request.user
    ).distinct()

    responded_forms = visible_forms.filter(
        id__in=responded_form_ids
    ).order_by("title")

    available_forms = visible_forms.exclude(
        id__in=responded_form_ids
    ).order_by("title")

    return render(request, "formularios/view_forms_visits.html", {
        "responded_forms": responded_forms,
        "available_forms": available_forms,
    })


@login_required(login_url="usuarios:login")
def view_visit_response(request, code):

    if request.user.is_superuser or request.user.is_staff or not request.user.is_active:
        return HttpResponseRedirect(reverse("formularios:403"))

    form_info = Form.objects.filter(code=code).first()
    if not form_info:
        return HttpResponseRedirect(reverse("formularios:404"))

    if not _is_public_form_for_visit(request.user, form_info):
        return HttpResponseRedirect(reverse("formularios:403"))

    response_info = Responses.objects.filter(
        response_to=form_info,
        submitted_by=request.user
    ).prefetch_related("response__answer_to", "response__answer_to__choices").first()

    if not response_info:
        return HttpResponseRedirect(reverse("formularios:already_voted", args=[code]))

    return render(request, "formularios/view_visit_response.html", {
        "form": form_info,
        "response": response_info,
        "visit_user": request.user,
        "establecimiento": request.user.establecimiento,
    })


@login_required(login_url="usuarios:login")
def create_form(request):
    # Create a blank form API
    if request.method == "POST":
        data = json.loads(request.body)
        title = data["title"]
        code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(30))
        choices = Choices(choice="Option 1")
        choices.save()
        question = Questions(question_type="multiple choice", question="Pregunta en Blanco", required=False)
        question.save()
        question.choices.add(choices)
        question.save()
        form = Form(code=code, title=title, creator=request.user, background_color="#f6f0ff",
                    collect_email=True, collect_rut=True, collect_token=True, edit_after_submit=False)
        form.save()
        form.questions.add(question)
        form.save()
        return JsonResponse({"message": "Sucess", "code": code})


@login_required(login_url="usuarios:login")
def edit_form(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    return render(request, "formularios/form.html", {
        "code": code,
        "form": formInfo,
        "establecimientos": Establecimiento.objects.all().order_by("nombre"),
        'section': 'questions'
    })


@login_required(login_url="usuarios:login")
def edit_title(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        if len(data["title"]) > 0:
            formInfo.title = data["title"]
            formInfo.save()
        else:
            formInfo.title = formInfo.title[0]
            formInfo.save()
        return JsonResponse({"message": "Success", "title": formInfo.title})


@login_required(login_url="usuarios:login")
def edit_description(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        formInfo.description = data["description"]
        formInfo.save()
        return JsonResponse({"message": "Success", "description": formInfo.description})


@login_required(login_url="usuarios:login")
def edit_bg_color(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        formInfo.background_color = data["bgColor"]
        formInfo.save()
        return JsonResponse({"message": "Success", "bgColor": formInfo.background_color})


@login_required(login_url="usuarios:login")
def edit_text_color(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        formInfo.text_color = data["textColor"]
        formInfo.save()
        return JsonResponse({"message": "Success", "textColor": formInfo.text_color})


@login_required(login_url="usuarios:login")
def edit_setting(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)

        formInfo.collect_email = data.get("collect_email") if "collect_email" in data else formInfo.collect_email
        formInfo.collect_rut = data.get("collect_rut") if "collect_rut" in data else formInfo.collect_rut
        formInfo.collect_token = data.get("collect_token") if "collect_token" in data else formInfo.collect_token
        formInfo.is_quiz = data.get("is_quiz") if "is_quiz" in data else formInfo.is_quiz
        formInfo.is_public = data.get("is_public") if "is_public" in data else formInfo.is_public
        if "start_date" in data:
            formInfo.start_date = data["start_date"] or None
        if "end_date" in data:
            formInfo.end_date = data["end_date"] or None
        formInfo.authenticated_responder = data.get("authenticated_responder") if "authenticated_responder" in data else formInfo.authenticated_responder
        formInfo.confirmation_message = data.get("confirmation_message") if "confirmation_message" in data else formInfo.confirmation_message
        formInfo.edit_after_submit = data.get("edit_after_submit") if "edit_after_submit" in data else formInfo.edit_after_submit
        formInfo.allow_view_score = data.get("allow_view_score") if "allow_view_score" in data else formInfo.allow_view_score
        formInfo.save()
        if "establecimientos" in data:
            establecimientos = Establecimiento.objects.filter(id__in=data["establecimientos"])
            formInfo.establecimientos.set(establecimientos)
        return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
def delete_form(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse("formularios:404"))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "DELETE":
        # Delete all questions and choices
        for i in formInfo.questions.all():
            for j in i.choices.all():
                j.delete()
            i.delete()
        for i in Responses.objects.filter(response_to=formInfo):
            for j in i.response.all():
                j.delete()
            i.delete()
        formInfo.delete()
        return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
def edit_question(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        question_id = data["id"]
        question = Questions.objects.filter(id=question_id)
        if question.count() == 0:
            return HttpResponseRedirect(reverse("formularios:404"))
        else:
            question = question[0]
        question.question = data["question"]
        question.question_type = data["question_type"]
        question.required = data["required"]
        if (data.get("score")): question.score = data["score"]
        if (data.get("answer_key")): question.answer_key = data["answer_key"]
        question.save()
        return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
def edit_choice(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        choice_id = data["id"]
        choice = Choices.objects.filter(id=choice_id)
        if choice.count() == 0:
            return HttpResponseRedirect(reverse("formularios:404"))
        else:
            choice = choice[0]
        choice.choice = data["choice"]
        if (data.get('is_answer')): choice.is_answer = data["is_answer"]
        choice.save()
        return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
def add_choice(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        choice = Choices(choice="Option")
        choice.save()
        formInfo.questions.get(pk=data["question"]).choices.add(choice)
        formInfo.save()
        return JsonResponse({"message": "Success", "choice": choice.choice, "id": choice.id})


@login_required(login_url="usuarios:login")
def remove_choice(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        data = json.loads(request.body)
        choice = Choices.objects.filter(pk=data["id"])
        if choice.count() == 0:
            return HttpResponseRedirect(reverse("formularios:404"))
        else:
            choice = choice[0]
        choice.delete()
        return JsonResponse({"message": "Success"})


@login_required(login_url="usuarios:login")
def get_choice(request, code, question):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "GET":
        question = Questions.objects.filter(id=question)
        if question.count() == 0:
            return HttpResponseRedirect(reverse('formularios:404'))
        else:
            question = question[0]
        choices = question.choices.all()
        choices = [{"choice": i.choice, "is_answer": i.is_answer, "id": i.id} for i in choices]
        return JsonResponse({"choices": choices, "question": question.question, "question_type": question.question_type,
                             "question_id": question.id})


@login_required(login_url="usuarios:login")
def add_question(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "POST":
        choices = Choices(choice="Option 1")
        choices.save()
        question = Questions(question_type="multiple choice", question="Pregunta en Blanco", required=True)
        question.save()
        question.choices.add(choices)
        question.save()
        formInfo.questions.add(question)
        formInfo.save()
        return JsonResponse({'question': {'question': question.question, "question_type": question.question_type,
                                          "required": True, "id": question.id},
                             "choices": {"choice": "Option 1", "is_answer": False, 'id': choices.id}})


@login_required(login_url="usuarios:login")
def delete_question(request, code, question):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "DELETE":
        question = formInfo.questions.filter(id=question)
        if question.count() == 0:
            return HttpResponseRedirect(reverse("formularios:404"))
        else:
            question = question[0]
        for answer in Answer.objects.filter(answer_to=question):
            answer.delete()
        for i in question.choices.all():
            i.delete()
        question.delete()
        return JsonResponse({"message": "Success"})


@login_required(login_url="usuarios:login")
def score(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if not formInfo.is_quiz:
        return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
    else:
        return render(request, "formularios/score.html", {
            "establecimientos": Establecimiento.objects.all().order_by("nombre"),
            "form": formInfo
        })


@login_required(login_url="usuarios:login")
def edit_score(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if not formInfo.is_quiz:
        return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
    else:
        if request.method == "POST":
            data = json.loads(request.body)
            question_id = data["question_id"]
            question = formInfo.questions.filter(id=question_id)
            if question.count() == 0:
                return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
            else:
                question = question[0]
            score = data["score"]
            if score == "": score = 0
            question.score = score
            question.save()
            return JsonResponse({"message": "Success"})


@login_required(login_url="usuarios:login")
def answer_key(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if not formInfo.is_quiz:
        return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
    else:
        if request.method == "POST":
            data = json.loads(request.body)
            question = Questions.objects.filter(id=data["question_id"])
            if question.count() == 0:
                return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
            else:
                question = question[0]
            if question.question_type == "short" or question.question_type == "paragraph":
                question.answer_key = data["answer_key"]
                question.save()
            else:
                for i in question.choices.all():
                    i.is_answer = False
                    i.save()
                if question.question_type == "multiple choice":
                    choice = question.choices.get(pk=data["answer_key"])
                    choice.is_answer = True
                    choice.save()
                else:
                    for i in data["answer_key"]:
                        choice = question.choices.get(id=i)
                        choice.is_answer = True
                        choice.save()
                question.save()
            return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
def feedback(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if not formInfo.is_quiz:
        return HttpResponseRedirect(reverse("formularios:edit_form", args=[code]))
    else:
        if request.method == "POST":
            data = json.loads(request.body)
            question = formInfo.questions.get(id=data["question_id"])
            question.feedback = data["feedback"]
            question.save()
            return JsonResponse({'message': "Success"})


@login_required(login_url="usuarios:login")
@never_cache
def preview_form(request, code):
    form = Form.objects.filter(code=code).first()
    if form is None:
        return redirect("formularios:404")
    if not _can_manage_form(request.user, form):
        return redirect("formularios:403")

    return render(request, "formularios/view_form.html", {"form": form, "is_preview": True})


FORM_TOKEN_MAX_ATTEMPTS = 5
FORM_TOKEN_RESEND_INTERVAL_SECONDS = 60


def _requires_verified_token(form):
    return form.collect_token or form.authenticated_responder


def _clear_form_token_session(request, code):
    for prefix in ('form_pending_token_', 'form_token_attempts_', 'form_verified_token_', 'form_token_'):
        request.session.pop(f'{prefix}{code}', None)


def _verified_form_token(request, form):
    token_id = request.session.get(f'form_verified_token_{form.code}')
    if not isinstance(token_id, int) or isinstance(token_id, bool):
        return None
    token = FormToken.objects.select_related('funcionario').filter(pk=token_id, form=form).first()
    if not token or not token.is_valid() or not token.funcionario.activo:
        request.session.pop(f'form_verified_token_{form.code}', None)
        return None
    return token


def _token_access_redirect(request, form):
    route = 'verify_form_token' if request.session.get(f'form_pending_token_{form.code}') else 'validate_form_identity'
    return redirect('formularios:' + route, code=form.code)


@never_cache
@require_safe
def view_form(request, code):
    form = Form.objects.filter(code=code).first()
    if form is None:
        return redirect('formularios:404')
    if not _is_public_form_for_visit(request.user, form):
        return redirect('formularios:403')
    token = _verified_form_token(request, form)
    if not token and (_requires_verified_token(form) or request.session.get(f'form_pending_token_{code}')):
        return _token_access_redirect(request, form)
    if token and Responses.objects.filter(response_to=form, responder=token.funcionario).exists():
        _clear_form_token_session(request, code)
        return redirect('formularios:already_voted', code=code)
    return render(request, 'formularios/view_form.html', {
        'form': form, 'funcionario': token.funcionario if token else None,
    })


def _send_token_email(request, form_info, funcionario, token):
    if not funcionario.correo:
        return
    
    context = {
        "form": form_info,
        "funcionario": funcionario,
        "token": token,
        "request": request,
    }
    
    return send_form_email(
        request, form_info, recipient=funcionario.correo,
        subject=f"Token de acceso - {form_info.title}",
        body=f"Tu token de acceso para el formulario {form_info.title} es: {token}",
        template_name="formularios/emails/token_email.html", context=context,
        funcionario=funcionario,
    )



@never_cache
@require_http_methods(["GET", "POST"])
def validate_form_identity(request, code):
    form_info = Form.objects.filter(code=code).first()
    if not form_info:
        return HttpResponseRedirect(reverse('formularios:404'))

    if not _is_public_form_for_visit(request.user, form_info):
        return HttpResponseRedirect(reverse("formularios:403"))

    if request.method == "POST":
        rut = request.POST.get("rut", "").strip()
        email = request.POST.get("email", "").strip()

        if not rut or not email:
            messages.error(request, "Todos los campos son obligatorios.")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        if not _validate_rut(rut):
            messages.error(request, "El RUT ingresado no es válido (ej: 12.345.678-9).")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        # Normalizar RUT
        rut_parts = rut.split('-')
        rut_body = rut_parts[0].replace('.', '')
        dv = rut_parts[1].upper()

        funcionario = Funcionario.objects.filter(rut=rut_body, dv=dv).first()

        if not funcionario:
            messages.error(request, "Funcionario no encontrado en la base de datos.")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        if not funcionario.activo:
            messages.error(request, "El funcionario no se encuentra activo.")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        # La validación no debe modificar el correo registrado del funcionario.
        registered_email = (funcionario.correo or "").strip()
        if not registered_email or email.casefold() != registered_email.casefold():
            messages.error(request, "El RUT y el correo electrónico no coinciden con los datos registrados del funcionario. Verifica tus datos o contacta al administrador.")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Ingresa un correo electrónico válido.")
            return render(request, "formularios/validate_form.html", {"form": form_info})

        # Validar si ya votó
        # Verificamos directamente en Responses
        if Responses.objects.filter(response_to=form_info, responder=funcionario).exists():
            messages.warning(request, "Usted ya ha enviado una respuesta para esta encuesta.")
            return HttpResponseRedirect(reverse("formularios:already_voted", args=[code]))

        # Generar token
        token_str = secrets.token_hex(32)
        expiration = timezone.now() + timezone.timedelta(hours=2)
        token_obj = FormToken.objects.create(
            form=form_info,
            funcionario=funcionario,
            token=token_str,
            tokencopy=token_str,
            expiration_date=expiration
        )

        if not _send_token_email(request, form_info, funcionario, token_str):
            token_obj.delete()
            messages.error(request, "No fue posible enviar el correo con el token. Intenta nuevamente o contacta al administrador.")
            return render(request, "formularios/validate_form.html", {"form": form_info}, status=503)

        _clear_form_token_session(request, code)
        request.session[f'form_pending_token_{code}'] = token_obj.pk
        request.session[f'form_token_attempts_{code}'] = 0
        messages.success(request, "Enviamos un token de acceso a tu correo electrónico. Revisa tu bandeja de entrada o correo no deseado e ingresa el token recibido para responder la encuesta.")
        
        return HttpResponseRedirect(reverse("formularios:verify_form_token", args=[code]))

    return render(request, "formularios/validate_form.html", {"form": form_info})


@never_cache
@require_http_methods(['GET', 'POST'])
def verify_form_token(request, code):
    form = Form.objects.filter(code=code).first()
    if form is None:
        return redirect('formularios:404')
    if not _is_public_form_for_visit(request.user, form):
        return redirect('formularios:403')
    if _verified_form_token(request, form):
        return redirect('formularios:view_form', code=code)
    pending_id = request.session.get(f'form_pending_token_{code}')
    if not isinstance(pending_id, int) or isinstance(pending_id, bool):
        return redirect('formularios:validate_form_identity', code=code)
    token = FormToken.objects.select_related('funcionario').filter(pk=pending_id, form=form).first()
    if not token or not token.is_valid() or not token.funcionario.activo:
        _clear_form_token_session(request, code)
        messages.error(request, 'El token expiró o ya no está disponible. Valida nuevamente tu RUT y correo para solicitar otro.')
        return redirect('formularios:validate_form_identity', code=code)
    if Responses.objects.filter(response_to=form, responder=token.funcionario).exists():
        _clear_form_token_session(request, code)
        return redirect('formularios:already_voted', code=code)
    attempts = request.session.get(f'form_token_attempts_{code}', 0)
    if not isinstance(attempts, int) or attempts < 0:
        attempts = 0
    if request.method == 'POST':
        submitted = request.POST.get('token', '').strip()
        matches = bool(submitted) and len(submitted) <= 64 and secrets.compare_digest(
            submitted.encode('utf-8'), token.token.encode('utf-8'))
        if matches and attempts < FORM_TOKEN_MAX_ATTEMPTS:
            _clear_form_token_session(request, code)
            request.session.cycle_key()
            request.session[f'form_verified_token_{code}'] = token.pk
            return redirect('formularios:view_form', code=code)
        attempts += 1
        request.session[f'form_token_attempts_{code}'] = attempts
        if attempts >= FORM_TOKEN_MAX_ATTEMPTS:
            FormToken.objects.filter(pk=token.pk, used=False).update(used=True)
            _clear_form_token_session(request, code)
            messages.error(request, 'Alcanzaste el máximo de cinco intentos. Valida nuevamente tu RUT y correo para solicitar otro token.')
            return redirect('formularios:validate_form_identity', code=code)
        messages.error(request, 'El token ingresado no es correcto. Revisa el código enviado a tu correo e inténtalo nuevamente.')
    return render(request, 'formularios/verify_token.html', {
        'form': form, 'attempts_remaining': FORM_TOKEN_MAX_ATTEMPTS - attempts,
    })


@never_cache
@require_http_methods(['POST'])
def resend_form_token(request, code):
    form = Form.objects.filter(code=code).first()
    if form is None:
        return redirect('formularios:404')
    if not _is_public_form_for_visit(request.user, form):
        return redirect('formularios:403')
    if _verified_form_token(request, form):
        return redirect('formularios:view_form', code=code)
    pending_id = request.session.get(f'form_pending_token_{code}')
    if not isinstance(pending_id, int) or isinstance(pending_id, bool):
        return redirect('formularios:validate_form_identity', code=code)

    # Serialize repeated clicks so only one replacement is sent for this challenge.
    with transaction.atomic():
        previous = FormToken.objects.select_for_update().filter(pk=pending_id, form=form).first()
        if previous is None:
            _clear_form_token_session(request, code)
            return redirect('formularios:validate_form_identity', code=code)
        if previous.used:
            # Another request may already have saved the replacement in this session.
            return redirect('formularios:verify_form_token', code=code)
        funcionario = Funcionario.objects.select_for_update().filter(pk=previous.funcionario_id, activo=True).first()
        if funcionario is None:
            _clear_form_token_session(request, code)
            return redirect('formularios:validate_form_identity', code=code)
        if Responses.objects.filter(response_to=form, responder=funcionario).exists():
            _clear_form_token_session(request, code)
            return redirect('formularios:already_voted', code=code)
        try:
            validate_email((funcionario.correo or '').strip())
        except ValidationError:
            _clear_form_token_session(request, code)
            messages.error(request, 'No hay un correo válido registrado para este funcionario. Contacta al administrador.')
            return redirect('formularios:validate_form_identity', code=code)
        elapsed = (timezone.now() - previous.created_at).total_seconds()
        remaining = max(0, FORM_TOKEN_RESEND_INTERVAL_SECONDS - int(elapsed))
        if remaining:
            messages.info(request, f'Espera {remaining} segundos antes de solicitar otro token.')
            return redirect('formularios:verify_form_token', code=code)
        new_value = secrets.token_hex(32)
        replacement = FormToken.objects.create(form=form, funcionario=funcionario, token=new_value,
            tokencopy=new_value, expiration_date=timezone.now() + timezone.timedelta(hours=2))
        if not _send_token_email(request, form, funcionario, new_value):
            replacement.delete()
            messages.error(request, 'No fue posible reenviar el correo. El token anterior no fue reemplazado; puedes volver a intentar el envío.')
            return redirect('formularios:verify_form_token', code=code)
        previous.used = True
        previous.save(update_fields=['used'])

    _clear_form_token_session(request, code)
    request.session[f'form_pending_token_{code}'] = replacement.pk
    request.session[f'form_token_attempts_{code}'] = 0
    messages.success(request, 'Enviamos un nuevo token al correo registrado. El anterior dejó de ser válido. Revisa tu bandeja de entrada o correo no deseado.')
    return redirect('formularios:verify_form_token', code=code)


def view_form_with_token(request, code):
    # Esta vista es un alias para view_form que asegura el flujo de token
    return view_form(request, code)


def get_client_ip(request):
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip


def _validate_form_submission_data(form_info, post_data):
    email_value = ""
    if form_info.collect_email:
        email_value = post_data.get("email-address", "").strip()
        if not email_value:
            return None, None, None, "El correo electrónico es obligatorio."
        if len(email_value) > Responses._meta.get_field("responder_email").max_length:
            return None, None, None, "El correo electrónico es demasiado largo."
        try:
            validate_email(email_value)
        except ValidationError:
            return None, None, None, "El correo electrónico no es válido."

    rut_value = ""
    if form_info.collect_rut:
        rut_value = post_data.get("rut-address", "").strip()
        if not rut_value:
            return None, None, None, "El RUT es obligatorio."
        if len(rut_value) > Responses._meta.get_field("responder_rut").max_length:
            return None, None, None, "El RUT es demasiado largo."
        if not _validate_rut(rut_value):
            return None, None, None, "El RUT no es válido."

    question_ids = {str(question.id) for question in form_info.questions.all()}
    allowed_post_keys = question_ids | {"csrfmiddlewaretoken", "email-address", "rut-address"}
    invalid_post_keys = [key for key in post_data.keys() if key not in allowed_post_keys]
    if invalid_post_keys:
        return None, None, None, "Se recibieron preguntas inválidas."

    cleaned_answers = {}
    answer_max_length = Answer._meta.get_field("answer").max_length

    for question in form_info.questions.all():
        raw_values = [value.strip() for value in post_data.getlist(str(question.id)) if value.strip() != ""]

        if question.question_type in ["short", "paragraph"]:
            if len(raw_values) > 1:
                return None, None, None, "Formato de respuesta inválido."
            answer_value = raw_values[0] if raw_values else ""
            if question.required and answer_value == "":
                return None, None, None, "Faltan respuestas obligatorias."
            if answer_value and len(answer_value) > answer_max_length:
                return None, None, None, "Una respuesta excede el largo máximo permitido."
            if answer_value:
                cleaned_answers[question.id] = [answer_value]

        elif question.question_type == "multiple choice":
            if len(raw_values) > 1:
                return None, None, None, "Solo se permite una opción por pregunta."
            if question.required and len(raw_values) == 0:
                return None, None, None, "Faltan respuestas obligatorias."
            if not raw_values:
                continue
            selected_value = raw_values[0]
            if not selected_value.isdigit():
                return None, None, None, "Opción inválida enviada."
            allowed_choice_ids = {str(choice_id) for choice_id in question.choices.values_list("id", flat=True)}
            if selected_value not in allowed_choice_ids:
                return None, None, None, "Opción inválida enviada."
            cleaned_answers[question.id] = [selected_value]

        elif question.question_type == "checkbox":
            if question.required and len(raw_values) == 0:
                return None, None, None, "Faltan respuestas obligatorias."
            if not raw_values:
                continue
            allowed_choice_ids = {str(choice_id) for choice_id in question.choices.values_list("id", flat=True)}
            selected_values = []
            selected_set = set()
            for value in raw_values:
                if not value.isdigit() or value not in allowed_choice_ids:
                    return None, None, None, "Opción inválida enviada."
                if value in selected_set:
                    continue
                selected_set.add(value)
                selected_values.append(value)
            cleaned_answers[question.id] = selected_values

        else:
            return None, None, None, "Tipo de pregunta no soportado."

    return cleaned_answers, email_value, rut_value, None


def _resolve_recipient_email(request, form_info, email_value, funcionario=None):
    if form_info.collect_email and email_value:
        return email_value
    if funcionario and funcionario.correo:
        return funcionario.correo
    if request.user.is_authenticated and request.user.email:
        return request.user.email
    return ""


def _build_answers_for_email(form_info, cleaned_answers):
    answers_for_email = []
    questions_by_id = {question.id: question for question in form_info.questions.all()}

    for question in form_info.questions.all():
        selected_answers = cleaned_answers.get(question.id, [])
        if not selected_answers:
            display_answers = ["Sin respuesta"]
        elif question.question_type in ["multiple choice", "checkbox"]:
            choices_by_id = {str(choice.id): choice.choice for choice in question.choices.all()}
            display_answers = [choices_by_id.get(str(answer_id), "Opción no encontrada") for answer_id in selected_answers]
        else:
            display_answers = selected_answers

        answers_for_email.append({
            "question": question.question,
            "answers": display_answers,
            "required": question.required
        })

    return answers_for_email, questions_by_id


def _build_submission_email_context(request, form_info, answers_for_email, recipient_email="", funcionario=None):
    voter_name = ""
    voter_rut = "No informado"
    voter_email = recipient_email or "No informado"
    voter_establecimiento = "No informado"

    if funcionario:
        voter_name = funcionario.nombre_funcionario
        voter_rut = f"{funcionario.rut}-{funcionario.dv}"
        voter_email = recipient_email or "No informado"
        if funcionario.descripcion_establecimiento:
            voter_establecimiento = funcionario.descripcion_establecimiento
    elif request.user.is_authenticated:
        voter_name = f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username
        voter_rut = request.user.username or "No informado"
        voter_email = request.user.email or recipient_email or "No informado"
        if request.user.establecimiento:
            voter_establecimiento = str(request.user.establecimiento)

    return {
        "form": form_info,
        "voter_name": voter_name,
        "voter_rut": voter_rut,
        "voter_email": voter_email,
        "voter_establecimiento": voter_establecimiento,
        "answers_for_email": answers_for_email,
        "submitted_at": timezone.localtime() if settings.USE_TZ else timezone.now(),
    }


def _send_submission_email(request, form_info, cleaned_answers, email_value, funcionario=None):
    recipient_email = _resolve_recipient_email(request, form_info, email_value, funcionario)
    if not recipient_email:
        return

    answers_for_email, _ = _build_answers_for_email(form_info, cleaned_answers)
    context = _build_submission_email_context(request, form_info, answers_for_email, recipient_email, funcionario)

    return send_form_email(
        request, form_info, recipient=recipient_email,
        subject=f"Confirmación de envío - {form_info.title}",
        body="Hemos recibido tu formulario. Revisa la versión HTML de este correo para ver el detalle de tus respuestas.",
        template_name="formularios/emails/submission_confirmation.html", context=context,
        funcionario=funcionario,
    )


@login_required(login_url="usuarios:login")
def preview_submission_confirmation(request):
    if request.user.is_superuser:
        form_info = Form.objects.order_by("-id").first()
    else:
        form_info = Form.objects.filter(creator=request.user).order_by("-id").first()

    if form_info:
        answers_for_email = []
        for question in form_info.questions.all():
            if question.question_type in ["multiple choice", "checkbox"]:
                first_choice = question.choices.first()
                display_answers = [first_choice.choice] if first_choice else ["Sin respuesta"]
            else:
                display_answers = ["Respuesta de ejemplo"]

            answers_for_email.append({
                "question": question.question,
                "answers": display_answers,
                "required": question.required
            })
    else:
        form_info = {"title": "Formulario de ejemplo"}
        answers_for_email = [
            {
                "question": "Pregunta de ejemplo",
                "answers": ["Respuesta de ejemplo"],
                "required": False
            }
        ]

    context = _build_submission_email_context(request, form_info, answers_for_email)
    return render(request, "formularios/emails/submission_confirmation.html", context)


@require_http_methods(["POST"])
def submit_form(request, code):
    formInfo = Form.objects.filter(code=code).first()
    # Checking if form exists
    if not formInfo:
        return HttpResponseRedirect(reverse('formularios:404'))
    
    if not _is_public_form_for_visit(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))

    token_obj = _verified_form_token(request, formInfo)
    if not token_obj and (_requires_verified_token(formInfo) or request.session.get(f'form_pending_token_{code}')):
        return _token_access_redirect(request, formInfo)
    funcionario = token_obj.funcionario if token_obj else None
    if funcionario and Responses.objects.filter(response_to=formInfo, responder=funcionario).exists():
        _clear_form_token_session(request, code)
        return redirect('formularios:already_voted', code=code)

    if request.method == "POST":
        cleaned_answers, email_value, rut_value, validation_error = _validate_form_submission_data(formInfo, request.POST)
        if validation_error:
            return HttpResponse(validation_error, status=400)

        # RUT normalization and validation against Funcionario table (legacy flow or fallback)
        if not funcionario and formInfo.collect_rut and rut_value:
            try:
                rut_parts = rut_value.split('-')
                rut_body = rut_parts[0].replace('.', '')
                dv = rut_parts[1].upper() if len(rut_parts) > 1 else ""
                
                funcionario = Funcionario.objects.filter(rut=rut_body, dv=dv, activo=True).first()
                
                if not funcionario:
                    return render(request, "formularios/message.html", {
                        "title": "Usuario no autorizado",
                        "message": "Usted no se encuentra autorizado para responder esta encuesta o su RUT no fue encontrado en nuestra plataforma.",
                        "form": formInfo
                    }, status=403)

                if Responses.objects.filter(response_to=formInfo, responder=funcionario).exists():
                    return render(request, "formularios/message.html", {
                        "title": "Ya has votado",
                        "message": "Usted ya ha enviado una respuesta para esta encuesta. Solo se permite un envío por funcionario.",
                        "form": formInfo
                    }, status=403)
            except Exception as e:
                return HttpResponse(f"Error al validar el funcionario: {str(e)}", status=400)

        with transaction.atomic():
            if token_obj:
                token_obj = FormToken.objects.select_for_update().filter(pk=token_obj.pk, form=formInfo).first()
                if token_obj is None or not token_obj.is_valid():
                    _clear_form_token_session(request, code)
                    return redirect('formularios:validate_form_identity', code=code)
            if funcionario:
                funcionario = Funcionario.objects.select_for_update().filter(pk=funcionario.pk, activo=True).first()
                if funcionario is None:
                    _clear_form_token_session(request, code)
                    return redirect('formularios:validate_form_identity', code=code)
                if Responses.objects.filter(response_to=formInfo, responder=funcionario).exists():
                    _clear_form_token_session(request, code)
                    return redirect('formularios:already_voted', code=code)
            response_code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(20))
            response_data = {
                "response_code": response_code,
                "response_to": formInfo,
                "submitted_by": request.user if request.user.is_authenticated else None,
                "responder_ip": get_client_ip(request)
            }
        
            if funcionario:
                response_data["responder"] = funcionario
                response_data["responder_rut"] = f"{funcionario.rut}-{funcionario.dv}"
                response_data["responder_email"] = funcionario.correo or email_value
            else:
                if formInfo.collect_email:
                    response_data["responder_email"] = email_value
                if formInfo.collect_rut:
                    response_data["responder_rut"] = rut_value

            response = Responses.objects.create(**response_data)
        
            questions_by_id = {question.id: question for question in formInfo.questions.all()}
            for question_id, question_answers in cleaned_answers.items():
                question = questions_by_id.get(question_id)
                if not question:
                    continue
                for answer_value in question_answers:
                    answer = Answer.objects.create(answer=answer_value, answer_to=question)
                    response.response.add(answer)

            # Marcar token como usado y limpiar sesión
            if token_obj:
                token_obj.used = True
                token_obj.save()
                _clear_form_token_session(request, code)

        # Enviar correo de confirmación si la operación fue exitosa
        _send_submission_email(request, formInfo, cleaned_answers, email_value, funcionario)

        return render(request, "formularios/form_response.html", {
            "form": formInfo,
            "code": response_code,
        })


def already_voted(request, code):
    formInfo = Form.objects.filter(code=code)
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    return render(request, "formularios/already_voted.html", {
        "form": formInfo[0]
    })


@login_required(login_url="usuarios:login")
def responses(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]

    responsesSummary = []
    choiceAnswered = {}
    filteredResponsesSummary = {}
    for question in formInfo.questions.all():
        answers = Answer.objects.filter(answer_to=question.id)
        if question.question_type == "multiple choice" or question.question_type == "checkbox":
            choiceAnswered[question.question] = choiceAnswered.get(question.question, {})
            for answer in answers:
                # Handle comma-separated IDs (for robustness) and single IDs
                choice_ids = answer.answer.split(',')
                for c_id in choice_ids:
                    c_id = c_id.strip()
                    if not c_id:
                        continue
                    try:
                        choice = answer.answer_to.choices.get(id=c_id).choice
                        choiceAnswered[question.question][choice] = choiceAnswered[question.question].get(choice, 0) + 1
                    except (ValueError, Choices.DoesNotExist):
                        continue
        # Paginación para las respuestas de cada pregunta (si son muchas)
        # Mostramos solo las primeras 10 en el resumen para no alargar la página
        total_answers = answers.count()
        responsesSummary.append({
            "question": question, 
            "answers": answers.order_by('-id')[:10], # Limitamos a las últimas 10 en el resumen
            "total_answers": total_answers
        })
    for answr in choiceAnswered:
        filteredResponsesSummary[answr] = {}
        keys = choiceAnswered[answr].values()
        for choice in choiceAnswered[answr]:
            filteredResponsesSummary[answr][choice] = choiceAnswered[answr][choice]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))

    # Paginación para respuestas individuales
    all_responses = Responses.objects.filter(response_to=formInfo).order_by('-id')
    responses_paginator = Paginator(all_responses, 10)
    page_responses_num = request.GET.get('page_responses')
    page_responses_obj = responses_paginator.get_page(page_responses_num)

    # Paginación para resumen de preguntas
    summary_paginator = Paginator(responsesSummary, 10)
    page_summary_num = request.GET.get('page_summary')
    page_summary_obj = summary_paginator.get_page(page_summary_num)

    return render(request, "formularios/responses.html", {
        "form": formInfo,
        "responses": page_responses_obj,
        "responsesSummary": page_summary_obj,
        "filteredResponsesSummary": filteredResponsesSummary,
        "establecimientos": Establecimiento.objects.all().order_by("nombre"),
        'section': 'responses',
        "total_responses": all_responses.count()
    })


def retrieve_checkbox_choices(response, question):
    checkbox_answers = []

    answers = Answer.objects.filter(answer_to=question, response=response)
    for answer in answers:
        selected_choice_ids = answer.answer.split(',')  # Split the string into individual choice IDs
        selected_choices = Choices.objects.filter(pk__in=selected_choice_ids)
        checkbox_answers.append([choice.choice for choice in selected_choices])

    return checkbox_answers


@login_required(login_url="usuarios:login")
def exportcsv(request, code):
    formInfo = Form.objects.filter(code=code)
    formInfo = formInfo[0]
    responses = Responses.objects.filter(response_to=formInfo)
    questions = formInfo.questions.all()

    http_response = HttpResponse()
    http_response['Content-Disposition'] = f'attachment; filename= {formInfo.title}.csv'
    writer = csv.writer(http_response)
    header = ['Response Code', 'Responder', 'Responder Email', 'Responder RUT', 'Responder_ip']

    for question in questions:
        header.append(question.question)

    writer.writerow(header)

    for response in responses:
        responder_name = 'Anonymous'
        if response.responder:
            if hasattr(response.responder, 'nombre_funcionario'):
                responder_name = response.responder.nombre_funcionario
            elif hasattr(response.responder, 'username'):
                responder_name = response.responder.username

        response_data = [
            response.response_code,
            responder_name,
            response.responder_email if response.responder_email else '',
            response.responder_rut if response.responder_rut else '',
            response.responder_ip if response.responder_ip else ''
        ]
        for question in questions:
            answer = Answer.objects.filter(answer_to=question, response=response).first()

            if question.question_type not in ['multiple choice', 'checkbox']:
                response_data.append(answer.answer if answer else '')
            elif question.question_type == "multiple choice":
                if answer:
                    try:
                        # Handle potential comma-separated values for robustness
                        first_id = str(answer.answer).split(',')[0].strip()
                        response_data.append(answer.answer_to.choices.get(id=first_id).choice)
                    except (ValueError, Choices.DoesNotExist, IndexError):
                        response_data.append('')
                else:
                    response_data.append('')
            elif question.question_type == "checkbox":
                if answer and question.question_type == 'checkbox':
                    checkbox_choices = retrieve_checkbox_choices(response, answer.answer_to)
                    response_data.append(checkbox_choices)

        print(response_data)
        writer.writerow(response_data)

    return http_response


def response(request, code, response_code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not formInfo.allow_view_score:
        if not _can_manage_form(request.user, formInfo):
            return HttpResponseRedirect(reverse("formularios:403"))
    total_score = 0
    score = 0
    responseInfo = Responses.objects.filter(response_code=response_code)
    if responseInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        responseInfo = responseInfo[0]
    if formInfo.is_quiz:
        for i in formInfo.questions.all():
            total_score += i.score
        for i in responseInfo.response.all():
            if i.answer_to.question_type == "short" or i.answer_to.question_type == "paragraph":
                if i.answer == i.answer_to.answer_key: score += i.answer_to.score
            elif i.answer_to.question_type == "multiple choice":
                answerKey = None
                for j in i.answer_to.choices.all():
                    if j.is_answer: answerKey = j.id
                if answerKey is not None:
                    try:
                        if int(answerKey) == int(i.answer):
                            score += i.answer_to.score
                    except (ValueError, TypeError):
                        pass
        _temp = []
        for i in responseInfo.response.all():
            if i.answer_to.question_type == "checkbox" and i.answer_to.pk not in _temp:
                answers = []
                answer_keys = []
                for j in responseInfo.response.filter(answer_to__pk=i.answer_to.pk):
                    # Handle comma-separated IDs for robustness
                    vals = str(j.answer).split(',')
                    for v in vals:
                        v = v.strip()
                        if v:
                            try:
                                answers.append(int(v))
                            except (ValueError, TypeError):
                                continue
                    for k in j.answer_to.choices.all():
                        if k.is_answer and k.pk not in answer_keys: answer_keys.append(k.pk)
                    _temp.append(i.answer_to.pk)
                if answers == answer_keys: score += i.answer_to.score
    return render(request, "formularios/response.html", {
        "form": formInfo,
        "response": responseInfo,
        "score": score,
        "total_score": total_score
    })


def edit_response(request, code, response_code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    response = Responses.objects.filter(response_code=response_code, response_to=formInfo)
    if response.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        response = response[0]
    if formInfo.authenticated_responder:
        if not request.user.is_authenticated:
            return HttpResponseRedirect(reverse("usuarios:login"))
        if response.submitted_by_id != request.user.pk:
            return HttpResponseRedirect(reverse('formularios:403'))
    if request.method == "POST":
        cleaned_answers, email_value, rut_value, validation_error = _validate_form_submission_data(formInfo, request.POST)
        if validation_error:
            return HttpResponse(validation_error, status=400)

        if formInfo.authenticated_responder and not response.submitted_by_id:
            response.submitted_by = request.user
            response.save()
        if formInfo.collect_email:
            response.responder_email = email_value
            response.save()
        # Deleting all existing answers
        for i in response.response.all():
            i.delete()
        questions_by_id = {question.id: question for question in formInfo.questions.all()}
        for question_id, question_answers in cleaned_answers.items():
            question = questions_by_id.get(question_id)
            if not question:
                return HttpResponse("Pregunta inválida.", status=400)
            for answer_value in question_answers:
                answer = Answer(answer=answer_value, answer_to=question)
                answer.save()
                response.response.add(answer)
                response.save()
        if formInfo.is_quiz:
            return HttpResponseRedirect(reverse("formularios:response", args=[formInfo.code, response.response_code]))
        else:
            return render(request, "formularios/form_response.html", {
                "form": formInfo,
                "code": response.response_code
            })
    return render(request, "formularios/edit_response.html", {
        "form": formInfo,
        "response": response
    })


@login_required(login_url="usuarios:login")
def contact_form_template(request):
    # Create a blank form API
    if request.method == "POST":
        code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(30))
        name = Questions(question_type="short", question="Nombre Completo", required=True)
        name.save()
        email = Questions(question_type="short", question="Correo Electrónico", required=True)
        email.save()
        address = Questions(question_type="paragraph", question="Dirección", required=True)
        address.save()
        phone = Questions(question_type="short", question="Número de Teléfono", required=False)
        phone.save()
        comments = Questions(question_type="paragraph", question="Comentarios", required=False)
        comments.save()
        form = Form(code=code, title="Información de Contacto", creator=request.user, background_color="#f6f0ff",
                    collect_email=True, collect_rut=True, collect_token=True,
                    allow_view_score=False, edit_after_submit=False)
        form.save()
        form.questions.add(name)
        form.questions.add(email)
        form.questions.add(address)
        form.questions.add(phone)
        form.questions.add(comments)
        form.save()
        return JsonResponse({"message": "Sucess", "code": code})


@login_required(login_url="usuarios:login")
def customer_feedback_template(request):
    # Create a blank form API
    if request.method == "POST":
        code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(30))
        comment = Choices(choice="Comentarios")
        comment.save()
        question = Choices(choice="Preguntas")
        question.save()
        bug = Choices(choice="Reporte de Fallas")
        bug.save()
        feature = Choices(choice="Solicitud de función")
        feature.save()
        feedback_type = Questions(question="Tipo de comentario", question_type="multiple choice", required=False)
        feedback_type.save()
        feedback_type.choices.add(comment)
        feedback_type.choices.add(bug)
        feedback_type.choices.add(question)
        feedback_type.choices.add(feature)
        feedback_type.save()
        feedback = Questions(question="Comentario", question_type="paragraph", required=True)
        feedback.save()
        suggestion = Questions(question="Sugerencias para mejorar", question_type="paragraph", required=False)
        suggestion.save()
        name = Questions(question="Nombre Completo", question_type="short", required=False)
        name.save()
        email = Questions(question="Correo Electrónico", question_type="short", required=False)
        email.save()
        form = Form(code=code, title="Comentarios de los clientes", creator=request.user, background_color="#f6f0ff",
                    collect_email=True, collect_rut=True, collect_token=True,
                    confirmation_message="¡Muchas gracias por darnos tu opinión!",
                    description="¡Nos encantaría conocer tus opiniones o comentarios sobre cómo podemos mejorar tu experiencia!",
                    allow_view_score=False, edit_after_submit=False)
        form.save()
        form.questions.add(feedback_type)
        form.questions.add(feedback)
        form.questions.add(suggestion)
        form.questions.add(name)
        form.questions.add(email)
        return JsonResponse({"message": "Sucess", "code": code})


@login_required(login_url="usuarios:login")
def event_registration_template(request):
    # Create a blank form API
    if request.method == "POST":
        code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(30))
        name = Questions(question="Nombre Completo", question_type="short", required=False)
        name.save()
        email = Questions(question="Correo Electrónico", question_type="short", required=True)
        email.save()
        organization = Questions(question="Organización", question_type="short", required=True)
        organization.save()
        day1 = Choices(choice="Día 1")
        day1.save()
        day2 = Choices(choice="Día 2")
        day2.save()
        day3 = Choices(choice="Día 3")
        day3.save()
        day = Questions(question="¿Qué días asistirás?", question_type="checkbox", required=True)
        day.save()
        day.choices.add(day1)
        day.choices.add(day2)
        day.choices.add(day3)
        day.save()
        dietary_none = Choices(choice="Ninguno")
        dietary_none.save()
        dietary_vegetarian = Choices(choice="Vegetariano")
        dietary_vegetarian.save()
        dietary_gluten = Choices(choice="Sin Gluten")
        dietary_gluten.save()
        dietary = Questions(question="Restricción de Dieta", question_type="multiple choice", required=True)
        dietary.save()
        dietary.choices.add(dietary_none)
        dietary.choices.add(dietary_vegetarian)
        dietary.choices.add(dietary_gluten)
        dietary.save()
        accept_agreement = Choices(choice="Yes")
        accept_agreement.save()
        agreement = Questions(question="Entiendo que tendré que pagar $$ al llegar", question_type="checkbox",
                              required=True)
        agreement.save()
        agreement.choices.add(accept_agreement)
        agreement.save()
        form = Form(code=code, title="Registro de Evento", creator=request.user, background_color="#f6f0ff",
                    collect_email=True, collect_rut=True, collect_token=True,
                    confirmation_message="Hemos recibido su registro.\n\
Inserte otra información aquí.\n\
\n\
Guarde el enlace a continuación, que se puede usar para editar su registro hasta la fecha de cierre de la inscripción..",
                    description="Horario del evento: 4-6 de enero de 2016\n\
Dirección del evento: 123 Tu Calle Tu Ciudad, ST 12345\n\
Contáctanos al (123) 456-7890 o no_reply@example.com", edit_after_submit=False, allow_view_score=False)
        form.save()
        form.questions.add(name)
        form.questions.add(email)
        form.questions.add(organization)
        form.questions.add(day)
        form.questions.add(dietary)
        form.questions.add(agreement)
        form.save()
        return JsonResponse({"message": "Sucess", "code": code})


@login_required(login_url="usuarios:login")
def delete_responses(request, code):
    formInfo = Form.objects.filter(code=code)
    # Checking if form exists
    if formInfo.count() == 0:
        return HttpResponseRedirect(reverse('formularios:404'))
    else:
        formInfo = formInfo[0]
    # Checking if form creator is user
    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))
    if request.method == "DELETE":
        responses = Responses.objects.filter(response_to=formInfo)
        for response in responses:
            for i in response.response.all():
                i.delete()
            response.delete()
        return JsonResponse({"message": "Success"})


@login_required(login_url="usuarios:login")
def generate_test_responses(request, code):
    formInfo = Form.objects.filter(code=code).first()
    if not formInfo:
        return HttpResponseRedirect(reverse('formularios:404'))

    if not _can_manage_form(request.user, formInfo):
        return HttpResponseRedirect(reverse("formularios:403"))

    if request.method == "POST":
        try:
            count = int(request.POST.get("count", 0))
        except ValueError:
            return HttpResponse("Cantidad inválida", status=400)

        if count <= 0:
            return redirect('formularios:responses', code=code)

        # Obtener funcionarios que no han respondido aún a este formulario
        responded_ids = Responses.objects.filter(response_to=formInfo, responder__isnull=False).values_list('responder_id', flat=True)
        available_funcionarios = list(Funcionario.objects.filter(activo=True).exclude(id__in=responded_ids))

        if not available_funcionarios:
            messages.warning(request, "No hay funcionarios disponibles para generar respuestas de prueba.")
            return redirect('formularios:responses', code=code)

        num_to_generate = min(count, len(available_funcionarios))
        selected_funcionarios = random.sample(available_funcionarios, num_to_generate)

        questions = formInfo.questions.all()

        for funcionario in selected_funcionarios:
            response_code = ''.join(random.choice(string.ascii_letters + string.digits) for x in range(20))
            response = Responses.objects.create(
                response_code=response_code,
                response_to=formInfo,
                responder=funcionario,
                responder_rut=f"{funcionario.rut}-{funcionario.dv}",
                responder_email=funcionario.correo or f"test_{response_code}@example.com",
                responder_ip="127.0.0.1",
                is_test=True
            )

            for question in questions:
                answer_values = []
                if question.question_type == "short":
                    answer_values.append(f"Respuesta de prueba short {response_code[:5]}")
                elif question.question_type == "paragraph":
                    answer_values.append(f"Esta es una respuesta de prueba de tipo párrafo generada automáticamente para el funcionario {funcionario.nombre_funcionario}.")
                elif question.question_type == "multiple choice":
                    choices = list(question.choices.all())
                    if choices:
                        answer_values.append(str(random.choice(choices).id))
                elif question.question_type == "checkbox":
                    choices = list(question.choices.all())
                    if choices:
                        # Seleccionar 1 o más opciones
                        num_choices = random.randint(1, len(choices))
                        selected_choices = random.sample(choices, num_choices)
                        for c in selected_choices:
                            answer_values.append(str(c.id))

                for val in answer_values:
                    ans = Answer.objects.create(answer=val, answer_to=question)
                    response.response.add(ans)

        messages.success(request, f"Se han generado {num_to_generate} respuestas de prueba exitosamente.")
        return redirect('formularios:responses', code=code)

    return redirect('formularios:responses', code=code)


# Error handler
def FourZeroThree(request):
    return render(request, "error/403.html")


def FourZeroFour(request):
    return render(request, "error/404.html")

