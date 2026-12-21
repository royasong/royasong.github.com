#!/usr/bin/env python3
"""jira_assign.json 으로 work_roya/index.htm 의 "업무할당" 월별 정적 표(asgMonths)와 기준 시각(asgNote)을 다시 쓴다.
이번 달 표는 펼쳐 두고 지난달 표는 접어 둔다(<details>, 사용자 요청 2026-12-04).

토큰이 없는 외부 브라우저에서도 같은 표가 보이도록 HTML 자체를 갱신하기 위함.
사용: python3 jira_assign_html.py <jira_assign.json> <index.htm>
"""
import datetime
import html
import json
import re
import sys


def pr_cell(prs):
    """PR 열: PR 마다 칸을 나눠(점선) 상태 라벨 + 저장소#번호 링크 + (open 이면) 리뷰어별 리뷰 상태.
    PR 이 2개 이상이면 칸 안이 PR 수만큼 분할된다 (사용자 요청 2026-12-04, 2026-12-09). index.htm 의 asgPrCell(JS) 과 같은 모양."""
    if not prs:
        return '-'
    e = lambda v: html.escape(str(v), quote=True)
    return ''.join('<div class="prb"><span class="prst %s">%s</span><br><a href="%s" target="_blank" rel="noopener">%s#%d</a>%s</div>'
                   % (e(p['state']), e(p['state']), e(p['url']), e(p['repo']), p['number'],
                      rv_html(p.get('reviewers')) if p['state'] == 'open' else '')
                   for p in prs)


RV_LABEL = {'approved': '승인', 'changes': '수정요청', 'commented': '코멘트', 'pending': '대기'}


def rv_html(rvs):
    """open PR 아래 리뷰어별 리뷰 상태 'jije 승인' (사용자 요청 2026-12-09). index.htm 의 asgRvHtml 과 같은 모양."""
    e = lambda v: html.escape(str(v), quote=True)
    return ''.join('<br><span class="rv %s">%s %s</span>' % (e(r['state']), e(r['login']), RV_LABEL.get(r['state'], e(r['state'])))
                   for r in rvs or [])


def hours_cell(it):
    """내 worklog: 합계 + 입력한 날짜별 시간 나열 '12/03(4h)' (올해가 아니면 '2025/12/03(4h)').
    없으면 '-'. index.htm 의 asgHours 와 같은 모양 (사용자 요청 2026-12-04)."""
    ws = it.get('worklogs') or []
    if not ws:
        return '-'
    y = datetime.date.today().strftime('%Y')
    day = lambda d: d[5:].replace('-', '/') if d[:4] == y else d.replace('-', '/')
    return ('<b>%gh</b>' % it.get('hours', 0) + ''.join('<br><span class="wl">%s(%gh)</span>' % (day(w['date']), w['hours'])
                                                        for w in ws))


def comment_cell(c):
    """마지막 코멘트(누구든 1건): 작성자·날짜 + 첫 줄, 펼치면 전문. index.htm 의 asgCmCell 과 같은 모양."""
    if not c:
        return '-'
    e = lambda v: html.escape(str(v), quote=True)
    first = (c['body'].strip().split('\n') or [''])[0][:80]
    return ('<details class="cm"><summary><span class="note">%s · %s</span><br>%s</summary><pre>%s</pre></details>'
            % (e(c['author']), e(c['date']), e(first), e(c['body'])))


def row_class(it):
    """행 class: 완료=done(이탤릭·회색), 제목에 [Pre-G4] = urgent(빨간 글씨, 사용자 요청 2026-12-21). index.htm 의 asgRowCls 와 같은 규칙."""
    cls = (['done'] if it.get('done') else []) + (['urgent'] if '[pre-g4]' in (it.get('summary') or '').lower() else [])
    return ' class="%s"' % ' '.join(cls) if cls else ''


def table_html(issues, jira_url):
    e = lambda v: html.escape(str(v), quote=True)
    # 상태·생성일은 한 칸 (좌우 스크롤 방지, 사용자 요청 2026-12-09). 시간은 맨 끝.
    # 메모 열은 index.htm 의 asgMemo 가 상태/생성일 오른쪽(요약 앞)에 붙인다.
    rows = ['<tr><th>#</th><th>이슈</th><th>PR</th><th>상태<br>생성일</th><th>요약</th>'
            '<th>마지막 코멘트</th><th>시간</th></tr>']
    for i, it in enumerate(issues, 1):
        rows.append('<tr%s><td>%d</td><td><a href="%s/browse/%s" target="_blank" rel="noopener">%s</a></td>'
                    '<td>%s</td><td>%s<br><span class="note cr">%s</span></td><td>%s</td><td>%s</td><td>%s</td></tr>'
                    % (row_class(it), i, e(jira_url), e(it['key']), e(it['key']),
                       pr_cell(it.get('prs') or []), e(it['status']), e(it['created']), e(it['summary']),
                       comment_cell(it.get('comment')), hours_cell(it)))
    return '<table class="asg">\n' + '\n'.join(rows) + '\n</table>'


def month_html(m, jira_url, first):
    """한 달 표. 맨 앞(이번 달)만 펼침. index.htm 의 asgMonthHtml 과 같은 모양."""
    n, done = len(m['issues']), sum(1 for it in m['issues'] if it.get('done'))
    hrs = sum(it.get('hours') or 0 for it in m['issues'])
    return ('<details class="mon"%s><summary><b>%s</b> <span class="note">(생성 %s · %d건 · 완료 %d · %gh)</span></summary>\n%s\n</details>'
            % (' open' if first else '', m['month'], m.get('createdAt', '-'), n, done, hrs,
               table_html(m['issues'], jira_url)))


def main():
    data = json.load(open(sys.argv[1], encoding='utf-8'))
    path = sys.argv[2]
    src = open(path, encoding='utf-8', newline='').read()
    months = data.get('months') or []
    body = ('<div id="asgMonths">\n' + '\n'.join(month_html(m, data['jiraUrl'], i == 0) for i, m in enumerate(months))
            + '\n</div><!--/asgMonths-->')
    kst = (datetime.datetime.strptime(data['updatedAt'], '%Y-%m-%dT%H:%M:%SZ')
           + datetime.timedelta(hours=9)).strftime('%Y-%m-%d %H:%M')
    note = '<span class="note" id="asgNote">(%s 기준)</span>' % kst

    src, n1 = re.subn(r'<div id="asgMonths">.*?</div><!--/asgMonths-->', lambda m: body, src, count=1, flags=re.S)
    src, n2 = re.subn(r'<span class="note" id="asgNote">.*?</span>', lambda m: note, src, count=1)
    if n1 != 1 or n2 != 1:
        sys.exit('asgMonths/asgNote 를 찾지 못함')
    open(path, 'w', encoding='utf-8', newline='').write(src)
    print('index.htm 갱신: %s, %s 기준' % (', '.join('%s %d건' % (m['month'], len(m['issues'])) for m in months), kst))


if __name__ == '__main__':
    main()
