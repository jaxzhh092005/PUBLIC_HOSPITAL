from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class NurseRequiredMixin(LoginRequiredMixin):
    login_url = "signin:login"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role != "NURSE":
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
