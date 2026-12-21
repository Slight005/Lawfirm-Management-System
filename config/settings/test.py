import os

from .base import *

SECRET_KEY = "test-only-key"
DATABASES["default"]["TEST"] = {
    "NAME": os.getenv(
        "LFMS_TEST_DB_NAME",
        f"test_{DATABASES['default']['NAME']}",
    )
}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
