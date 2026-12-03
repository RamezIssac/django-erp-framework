"""
Versions shown in the admin footer: the project's version plus the version of
every component registered here.

A package registers itself from its ``AppConfig.ready()``::

    from erp_framework import versions

    versions.register("Inventory", inventory.__version__)
"""

import subprocess
from functools import cache
from pathlib import Path

from django.conf import settings

_components = {}


def register(name, version):
    """Show ``name version`` in the footer; registering a name again replaces its version."""
    _components[name] = str(version)


def get_components():
    """The registered ``(name, version)`` pairs, in registration order."""
    return list(_components.items())


def get_project_version():
    """
    The project's version: the ``ERP_PROJECT_VERSION`` setting, else the
    ``VERSION`` file in ``BASE_DIR``, else ``git describe`` run in ``BASE_DIR``.
    Returns "" when none of them gives a version.
    """
    version = getattr(settings, "ERP_PROJECT_VERSION", None)
    if version:
        return str(version)
    base_dir = getattr(settings, "BASE_DIR", None)
    return _read_project_version(str(base_dir)) if base_dir else ""


@cache
def _read_project_version(base_dir):
    """Read ``base_dir/VERSION``, else ``git describe --tags --always``; cached per process."""
    version_file = Path(base_dir) / "VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip()
    try:
        result = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            cwd=base_dir,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()
