# -*- coding: utf-8 -*-
"""HTTP API сервиса шаблонов."""
from flask import Blueprint

api = Blueprint('api', __name__)

from . import nodes, templates  # noqa: E402,F401
