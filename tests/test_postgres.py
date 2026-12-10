# Test settings. DB_BACKEND=postgresql runs the suite on PostgreSQL (default: sqlite3);
# libpq reads the connection from PGHOST, PGPORT, PGUSER, PGPASSWORD and PGDATABASE.
import os

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BASE_DIR = os.path.dirname(PROJECT_DIR)

DB_BACKEND = os.environ.get("DB_BACKEND", "sqlite3")
if DB_BACKEND == "postgresql":
    DB_NAME = os.environ.get("PGDATABASE", "erp_framework")
else:
    DB_NAME = os.path.join(BASE_DIR, "db.sqlite3")
DATABASES = {
    "default": {
        "ENGINE": f"django.db.backends.{DB_BACKEND}",
        "NAME": DB_NAME,
    }
}
SECRET_KEY = "django_tests_secret_key"

# Use a fast hasher to speed up tests.
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]
STATICFILES_FINDERS = (
    'django.contrib.staticfiles.finders.FileSystemFinder',
    'django.contrib.staticfiles.finders.AppDirectoriesFinder',
)
CRISPY_TEMPLATE_PACK = 'bootstrap4'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
