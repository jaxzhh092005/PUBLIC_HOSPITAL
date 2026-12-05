#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'public_hospital_scheduling.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        project_root = Path(__file__).resolve().parent
        venv_python = (
            project_root / ".venv" / "Scripts" / "python.exe"
            if os.name == "nt"
            else project_root / ".venv" / "bin" / "python"
        )
        if (
            venv_python.is_file()
            and Path(sys.executable).resolve() != venv_python.resolve()
        ):
            raise SystemExit(
                subprocess.call(
                    [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]]
                )
            )
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available in this Python environment? Install the project "
            "requirements or use the project's .venv interpreter."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
