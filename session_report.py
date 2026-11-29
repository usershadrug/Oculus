"""Deterministic Markdown report from structured VLM evidence, not invented commands."""
from datetime import datetime
from insights import all_patterns, rabbit_holes


def clock(ts):
    return datetime.fromtimestamp(ts).strftime('%H:%M:%S')


def build_report(session, rows):
    lines = [f"# Сессия: {session['goal'] or 'Без заданной цели'}", '',
             f"Начало: {clock(session['started'])}. Режим: {session['mode']}.", '',
             '> Оценки модели — гипотезы по выборке кадров. Чтение, видео и документация могут быть работой. '
             'Незаписанные интервалы и приватные окна не оцениваются. Скрытые вкладки и точные нажатия неизвестны.', '',
             '## Таймлайн и связь с целью', '', '| Время | Категория | Наблюдение / основание |', '|---|---|---|']
    for r in rows:
        text = (r.get('description','') + ' — ' + r.get('task_link','')).replace('|', '\\|').replace('\n',' ')
        lines.append(f"| {clock(r['timestamp'])} | {r.get('category','unknown')} ({r.get('confidence',0):.0%}) | {text} |")
    lines += ['', '## Переключения и продуктивность']
    switches = sum(a.get('window') != b.get('window') and b.get('category') == 'off_task'
                   and b.get('confidence',0) >= .7 for a,b in zip(rows, rows[1:]))
    if not session['goal'].strip():
        lines.append('- Цель не задана: продуктивность и нецелевые переключения не оцениваются.')
    else:
        lines.append(f'- Подтверждаемые выборкой переходы в нецелевой контекст: {switches}. '
                 'Связка редактор → терминал → документация в рамках цели не считается потерей фокуса.')
    idle = max((r.get('idle_seconds') or 0 for r in rows), default=0)
    if idle >= 900:
        lines.append(f'- Наблюдалось отсутствие ввода около {idle/60:.0f} мин; это может быть чтение или перерыв, не доказательство имитации работы.')
    patterns = all_patterns(rows)
    lines += ['- ' + p['text'] + ' Основания: ' + ', '.join(clock(t) for t in p['evidence']) for p in patterns]
    if not patterns:
        lines.append('- Недостаточно устойчивых свидетельств тупика, повторяющегося цикла или пробуксовки.')
    lines += ['', '## Карта отвлечений']
    chains = rabbit_holes(rows)
    for chain in chains:
        lines.append('- ' + ' → '.join(f"{clock(r['timestamp'])} {r['description']}" for r in chain))
    if not chains:
        lines.append('- Уверенно распознанных цепочек отвлечения нет.')
    lines += ['', '## Рабочие артефакты и конспект']
    seen = set()
    for r in rows:
        artifact = r.get('artifact','')
        if artifact and artifact not in seen and (r.get('artifact_verified') or r.get('artifact_kind') in ('formula','diagram','educational_code','note')) and r.get('confidence',0) >= .7:
            seen.add(artifact)
            # Choose a fence longer than any run of backticks in extracted code.
            import re
            fence = '`' * max(3, max((len(m) + 1 for m in re.findall(r'`+', artifact)), default=3))
            lines += [f"\nАртефакт ({r.get('artifact_kind', 'command')}), {clock(r['timestamp'])}; успех подтверждён: {bool(r.get('artifact_verified'))} (проверьте перед повтором):", fence, artifact, fence]
    if not seen:
        lines.append('- Финальная рабочая последовательность не подтверждена кадрами; неудачные команды не включены.')
    notes = list(dict.fromkeys(r.get('progress','') for r in rows if r.get('progress')))
    lines += ['- ' + note for note in notes]
    lines += ['', '## Хоткеи и улучшения процесса']
    coaching = list(dict.fromkeys(r['shortcut'] for r in rows if r.get('shortcut') and r.get('inefficient_action') and r.get('confidence',0) >= .7))
    lines += ['- ' + tip for tip in coaching] or ['- Нет уверенно распознанных рекомендаций.']
    last = rows[-1] if rows else {}
    file_line = next((r['file_line'] for r in reversed(rows) if r.get('file_line')), 'Не распознано')
    restorer = dict(file_line=file_line,
                    problem=last.get('error_signature') or last.get('description') or 'Недостаточно данных',
                    unread_tabs=last.get('unread_tabs',[]),
                    next_step=last.get('next_step') or 'Уточните следующий шаг',
                    evidence_timestamp=last.get('timestamp'))
    lines += ['', '## Точка сохранения', f"- Файл / строка: {restorer['file_line']}",
              f"- Последняя проблема: {restorer['problem']}",
              '- Видимые недочитанные вкладки (не полный список): ' + (', '.join(restorer['unread_tabs']) or 'не распознаны'),
              f"- Предлагаемый следующий шаг: {restorer['next_step']}"]
    return '\n'.join(lines) + '\n', restorer
