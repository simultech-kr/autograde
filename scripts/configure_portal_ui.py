#!/usr/bin/env python3
"""Review/apply the Next results opt-in without changing listeners or identities.

Run with the server's Python environment. By default this only previews changes;
--apply validates a candidate in the same directory, saves a byte-exact backup,
and atomically replaces the CSV. No database, Nginx or service is changed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def catalog(config):
    from autograde.portal_ui_config import catalog as read_catalog
    return read_catalog(config)


def list_courses(path):
    from autograde.portal_ui_config import list_courses as read_courses
    return read_courses(path, catalog_reader=catalog)


def configure(path, courses, *, apply=False, action="replace"):
    from autograde.portal_ui_config import configure as configure_portal
    return configure_portal(path, courses, apply=apply, action=action, catalog_reader=catalog)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='pilot/portal.https.local')
    operations = parser.add_mutually_exclusive_group(required=True)
    operations.add_argument('--list', action='store_true', help='분반 키, 운영 상태와 새 결과 화면 허용 여부 조회')
    operations.add_argument('--enable', nargs='+', help='운영 중인 분반 키를 기존 허용 목록에 추가')
    operations.add_argument('--disable', nargs='+', help='지정한 분반 키만 허용 목록에서 제외')
    operations.add_argument('--courses', nargs='+', help='전체 목록 교체 (예: come2201 come3105)')
    parser.add_argument('--apply', action='store_true', help='백업 후 검증된 변경을 적용합니다. 생략하면 미리보기만 합니다.')
    args = parser.parse_args(argv)
    try:
        if args.list:
            if args.apply:
                parser.error('--list에는 --apply를 사용할 수 없습니다.')
            result = list_courses(Path(args.config))
        else:
            action = 'enable' if args.enable else 'disable' if args.disable else 'replace'
            result = configure(Path(args.config), args.enable or args.disable or args.courses,
                               apply=args.apply, action=action)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
