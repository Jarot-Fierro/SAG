from django.core.exceptions import ValidationError
from django.db import transaction


class IpEquipoViewMixin:
    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
