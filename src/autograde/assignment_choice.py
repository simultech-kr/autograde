"""Public context for distinguishing assignments with the same title in a course."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json


# Fixed table names only. Number all registrations in the course, including
# closed and soft-deleted rows. Registration order is independent of timestamps
# supplied by importers. Never send raw rowids, or use a number as an API key.
_SOURCES = {
    'bundle': ('bundle_assignment_releases', 'assignment_id', '과제'),
    'draft': ('instructor_assignment_drafts', 'draft_id', '초안'),
    'git': ('platform_assignments', 'assignment_id', 'Git'),
}


def numbered_registrations(kind):
    """SQL relation for a single course, before visibility and paging filters."""
    table, column, _ = _SOURCES[kind]
    return f"""SELECT {column} AS id, ROW_NUMBER() OVER (ORDER BY rowid) AS position
               FROM {table} WHERE course_key=:course"""


def display_numbers(db, course, ids, kind='bundle'):
    """Return only the requested labels from the caller's read snapshot."""
    keys = list(ids)
    if not keys:
        return {}
    return dict(db.execute(f"""
        SELECT id, position FROM ({numbered_registrations(kind)})
        WHERE id IN (SELECT value FROM json_each(:keys))
    """, dict(course=course, keys=json.dumps(keys))))


def due_label(due_at):
    if not due_at:
        return '마감일 미설정'
    instant = datetime.fromisoformat(due_at.replace('Z', '+00:00'))
    local = instant.astimezone(timezone(timedelta(hours=9)))
    return f'마감 {local:%Y-%m-%d %H:%M} KST'


def choice_context(due_at, number, *, kind='bundle'):
    return f'{_SOURCES[kind][2]} {number:02d} · {due_label(due_at)}'


def display_title(title, context=None, *, include_due=True):
    """Keep the distinguishing prefix visible in a narrow native selector."""
    if not context:
        return title
    label, _, deadline = context.partition(' · ')
    return ' · '.join(filter(None, (label, title, deadline if include_due else '')))


def add_choice_contexts(rows, db, course):
    """Annotate a full, unfiltered list of unique assignments in a single course."""
    # Match SQLite COLLATE NOCASE, which folds ASCII letters only.
    lowercase = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')
    groups = [row['title'].translate(lowercase) for row in rows]
    titles = Counter(groups)
    for kind in ('bundle', 'git'):
        duplicates = [row for row, title in zip(rows, groups)
                      if titles[title] > 1 and row.get('delivery_mode', 'bundle') == kind]
        numbers = display_numbers(db, course, (row['assignment_id'] for row in duplicates), kind)
        for row in duplicates:
            row['title_context'] = choice_context(row['due_at'], numbers[row['assignment_id']], kind=kind)
