#!/usr/bin/env python3
"""jira_assign.json 으로 work_roya/index.htm 의 "업무할당" 정적 표(asgTable)와 기준 시각(asgNote)을 다시 쓴다.

토큰이 없는 외부 브라우저에서도 같은 표가 보이도록 HTML 자체를 갱신하기 위함.
사용: python3 jira_assign_html.py <jira_assign.json> <index.htm>
"""
import datetime
import html
import json
import re
import sys


def main():
    data = json.load(open(sys.argv[1], encoding='utf-8'))
    path = sys.argv[2]
    src = open(path, encoding='utf-8', newline='').read()
    e = lambda v: html.escape(str(v), quote=True)

    rows = ['<tr><th>#</th><th>이슈</th><th>프로젝트</th><th>유형</th><th>상태</th>'
            '<th>우선순위</th><th>기한</th><th>생성일</th><th>요약</th></tr>']
    for i, it in enumerate(data['issues'], 1):
        rows.append('<tr><td>%d</td><td><a href="%s/browse/%s" target="_blank" rel="noopener">%s</a></td>'
                    '<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                    % (i, e(data['jiraUrl']), e(it['key']), e(it['key']), e(it['project']), e(it['type']),
                       e(it['status']), e(it['priority']), e(it['due']), e(it['created']), e(it['summary'])))
    table = '<table class="asg" id="asgTable">\n' + '\n'.join(rows) + '\n</table>'

    kst = (datetime.datetime.strptime(data['updatedAt'], '%Y-%m-%dT%H:%M:%SZ')
           + datetime.timedelta(hours=9)).strftime('%Y-%m-%d %H:%M')
    note = '<span class="note" id="asgNote">(%s 기준, %d건)</span>' % (kst, len(data['issues']))

    src, n1 = re.subn(r'<table class="asg" id="asgTable">.*?</table>', lambda m: table, src, count=1, flags=re.S)
    src, n2 = re.subn(r'<span class="note" id="asgNote">.*?</span>', lambda m: note, src, count=1)
    if n1 != 1 or n2 != 1:
        sys.exit('asgTable/asgNote 를 찾지 못함')
    open(path, 'w', encoding='utf-8', newline='').write(src)
    print('index.htm 갱신: %d건, %s 기준' % (len(data['issues']), kst))


if __name__ == '__main__':
    main()
