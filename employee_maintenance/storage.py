from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateEmployeeProofStorage(FileSystemStorage):
    """Store sensitive employee documents outside the public MEDIA_ROOT."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('location', settings.BASE_DIR / 'private_employee_proofs')
        kwargs.setdefault('base_url', None)
        super().__init__(*args, **kwargs)
