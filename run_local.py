# -*- coding: utf-8 -*-
"""Локальный запуск: python run_local.py"""
from app import create_app

if __name__ == '__main__':
    create_app().run(host='127.0.0.1', port=5060, debug=True)
