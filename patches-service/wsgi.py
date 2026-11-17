# -*- coding: utf-8 -*-
"""WSGI-точка входа: `gunicorn wsgi:application`.

Переменные окружения читаются из .env рядом с проектом (если есть),
затем из реального окружения процесса.
"""
from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402

application = create_app()

if __name__ == '__main__':
    application.run(host='127.0.0.1', port=5050, debug=False)
