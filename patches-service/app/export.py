# -*- coding: utf-8 -*-
"""Сборка Excel-отчётов через openpyxl."""
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FONT = Font(bold=True, color='FFFFFF')
HEADER_FILL = PatternFill(start_color='2a5298', end_color='2a5298', fill_type='solid')
HEADER_ALIGN = Alignment(horizontal='center', vertical='center', wrap_text=True)
CENTER = Alignment(horizontal='center', vertical='center')
GREEN = PatternFill(start_color='d4edda', end_color='d4edda', fill_type='solid')
YELLOW = PatternFill(start_color='fff3cd', end_color='fff3cd', fill_type='solid')
RED = PatternFill(start_color='f8d7da', end_color='f8d7da', fill_type='solid')


def _style_header(ws, headers):
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGN


def build_compare_workbook(nodes_data, all_extensions):
    """Матрица присутствия расширений по нодам + лист со сводкой."""
    wb = Workbook()
    ws = wb.active
    ws.title = 'Матрица присутствия'

    headers = ['Расширение', 'Версия']
    for node in nodes_data:
        headers.append(f"{node['name']}\n({node['session_date']})")
    headers.extend(['Всего нод', '% присутствия'])
    _style_header(ws, headers)

    sorted_keys = sorted(all_extensions, key=lambda k: all_extensions[k]['name'].lower())
    total_nodes = len(nodes_data)

    for row, key in enumerate(sorted_keys, 2):
        info = all_extensions[key]
        ws.cell(row=row, column=1, value=info['name'])
        ws.cell(row=row, column=2, value=info['version'])

        present_count = 0
        col = 3
        for node in nodes_data:
            if info['presence'].get(node['id']):
                present_count += 1
                cell = ws.cell(row=row, column=col, value='✔')
                cell.fill = GREEN
                cell.font = Font(color='155724', bold=True)
            else:
                cell = ws.cell(row=row, column=col, value='✘')
                cell.fill = RED
                cell.font = Font(color='721c24')
            cell.alignment = CENTER
            col += 1

        ws.cell(row=row, column=col, value=present_count).alignment = CENTER
        col += 1

        percent = round(present_count / total_nodes * 100, 1) if total_nodes else 0
        percent_cell = ws.cell(row=row, column=col, value=f'{percent}%')
        percent_cell.alignment = CENTER
        if percent == 100:
            percent_cell.fill = GREEN
        elif percent >= 50:
            percent_cell.fill = YELLOW
        else:
            percent_cell.fill = RED

    ws.column_dimensions['A'].width = 35
    ws.column_dimensions['B'].width = 12
    for col in range(3, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 15

    ws2 = wb.create_sheet('Сводка')
    summary = [['Нода', 'Дата сессии', 'Всего расширений', 'Активных', 'Неактивных']]
    for node in nodes_data:
        summary.append([
            node['name'], node['session_date'], node['total'], node['active'], node['inactive'],
        ])
    for row_idx, row_data in enumerate(summary, 1):
        for col_idx, value in enumerate(row_data, 1):
            cell = ws2.cell(row=row_idx, column=col_idx, value=value)
            if row_idx == 1:
                cell.font = HEADER_FONT
                cell.fill = HEADER_FILL
    for col in range(1, 6):
        ws2.column_dimensions[get_column_letter(col)].width = 20

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output


def build_extensions_workbook(extensions):
    """Плоский список расширений (с фильтром по ноде или без)."""
    wb = Workbook()
    ws = wb.active
    ws.title = 'Расширения'

    headers = ['№', 'Нода', 'Имя', 'Версия', 'Статус', 'Назначение', 'Синоним']
    _style_header(ws, headers)

    for row, ext in enumerate(extensions, 2):
        node_name = ext.session.node.name if ext.session and ext.session.node else ''
        values = [
            row - 1,
            node_name,
            ext.name,
            ext.version or '',
            'Активно' if ext.is_active else 'Неактивно',
            ext.purpose or '',
            ext.synonym or '',
        ]
        for col, value in enumerate(values, 1):
            ws.cell(row=row, column=col, value=value)

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 20

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output
