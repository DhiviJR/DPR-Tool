from django.conf import settings
from django.shortcuts import redirect


class EmployeePortalMiddleware:
    """Keep employee logins inside their own employee self-service area."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.allowed_prefixes = (
            '/employees/',
            '/login/',
            '/logout/',
            self._url_prefix(settings.STATIC_URL),
            self._url_prefix(settings.MEDIA_URL),
        )

    @staticmethod
    def _url_prefix(url):
        return '/' + str(url or '').strip('/') + '/'

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and request.user.is_employee
            and not request.path_info.startswith(self.allowed_prefixes)
        ):
            return redirect('employee_self_service')
        return self.get_response(request)
