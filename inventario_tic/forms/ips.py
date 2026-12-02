from django.db.models import Q

from ..models.mantenedores import Ips


class IpEquipoFormMixin:
    def __init__(self, *args, **kwargs):
        request = kwargs.get('request')
        super().__init__(*args, **kwargs)
        current = self.instance.ip_id if self.instance.pk else None
        available = Ips.objects.filter(
            Q(is_active=True, asignado=False) | Q(pk=current),
        )
        if request is not None and not request.user.is_superuser:
            available = available.filter(establecimiento_id=request.user.establecimiento_id)
        self.fields['ip'].queryset = available.order_by('ip')
        self.fields['ip'].empty_label = ''
        self.fields['ip'].widget.attrs.update({
            'class': 'form-select tom-select', 'id': f'ip_{self._meta.model._meta.model_name}',
        })
