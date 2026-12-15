#!/usr/bin/env python3
"""work_roya/index.htm 의 "업무할당" 표 데이터를 Jira 에서 조회해 JSON 으로 저장한다.

GitHub Actions(jira-assign.yml)에서 실행. 인증은 환경변수
JIRA_USER_EMAIL / JIRA_API_KEY (Actions secret) 를 쓴다.
사용: python3 jira_assign.py <출력 json 경로> [work_roya 폴더]

표는 월별 (사용자 요청 2026-12-04). JSON 은 {"months": [{month, createdAt, final, issues}, ...]} (최근 달 먼저).
- 이번 달 표: 처음 만들 때(월초 첫 실행) 그때 open 인 할당 이슈로 시작하고, 매 실행마다 지금 open 인 할당 이슈와
  그 달 업무로그(work_roya/timereport<YY>/<YYYY-MM>.txt, CVE 제외)에 적은 이슈를 더한다. 한 번 들어간 이슈는
  완료돼도 그 달 표에 남는다(완료 표시). 시간 열은 그 달에 입력한 내 worklog 만.
- 지난달 표: 달이 바뀐 뒤 첫 실행 때 한 번 마지막으로 갱신하고 final 로 고정(이후 조회 안 함).
- 예전 형식 JSON 이거나 표가 없는 지난달은 업무로그 txt 가 있는 달만 그 txt 이슈로 만든다.
"""
import base64
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

JIRA_URL = os.environ.get('JIRA_INSTANCE_URL', 'https://obigoinc.atlassian.net').rstrip('/')

# work_roya/index.htm "Jira에서 보기" 링크와 같은 조건
JQL = (
    '(project = "GR_HKMC_CCNC_MOBIS_AGB " OR project = GR_HKMC_CCIC_LGE_AGB OR project = GR_HKMC_GEN6_LGE_AGB'
    ' OR project = GR_HKMC_WEBSOLUTION OR project = GR_MOTREX_CCNC_PICKNOW OR project = AppFramework1'
    ' OR project = GR_WEBENGINE_UPGRADE_RND OR project = GR_KGM_SE10_PICKNOW OR project = MF1)'
    ' AND issuetype in (Bug, Sub-task, subTaskIssueTypes())'
    ' AND status not in (DONE, CLOSED, MODIFIED, "INTERNAL RELEASED", PENDING, VERIFIED, CONFIRMED, Cancelled, "완료")'
    ' AND assignee = 5aa9c90bbbead52a7eed8f13 ORDER BY duedate ASC'
)
FIELDS = ['summary', 'project', 'issuetype', 'status', 'priority', 'duedate', 'created']
# 위 JQL 이 빼는 상태 = 완료로 보고 행을 이탤릭 (statusCategory done 도 완료)
DONE_STATUS = {'DONE', 'CLOSED', 'MODIFIED', 'INTERNAL RELEASED', 'PENDING', 'VERIFIED', 'CONFIRMED', 'CANCELLED', '완료'}  # 완료(MF1 등) = INTERNAL RELEASED 와 같이 처리 (2026-12-14)
CVE_KEYS = re.compile(r'^(OSSW-\d+|HKMCCCNCMO-5846)$')   # 업무로그 규칙과 같이 CVE 는 제외
LINE_RE = re.compile(r'^\s*-\s+([A-Z][A-Z0-9]+-\d+)\s+\d+h\s')


def jira(method, path, body=None):
    user, key = os.environ.get('JIRA_USER_EMAIL'), os.environ.get('JIRA_API_KEY')
    if not user or not key:
        # secret 미등록이면 Jira 가 익명 조회로 0건을 돌려줘 표가 비워진다 → 실패로 끝낸다
        sys.exit('JIRA_USER_EMAIL / JIRA_API_KEY secret 이 비어 있음 (Settings > Secrets > Actions 에 등록 필요)')
    auth = base64.b64encode(('%s:%s' % (user, key)).encode()).decode()
    req = urllib.request.Request(JIRA_URL + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header('Authorization', 'Basic ' + auth)
    req.add_header('Accept', 'application/json')
    req.add_header('Accept-Language', 'ko-KR')
    req.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def search(jql):
    issues, token = [], None
    while True:
        body = {'jql': jql, 'fields': FIELDS, 'maxResults': 100}
        if token:
            body['nextPageToken'] = token
        d = jira('POST', '/rest/api/3/search/jql', body)
        issues += d.get('issues', [])
        token = d.get('nextPageToken')
        if d.get('isLast', True) or not token:
            return issues


def worklog_months(root):
    """업무로그 txt 가 있는 달 목록 ['2026-11', ...]."""
    return sorted(os.path.basename(f)[:7] for f in glob.glob(os.path.join(root, 'timereport*', '????-??.txt')))


def worklog_keys(root, month):
    """그 달 업무로그 txt(timereport<YY>/<YYYY-MM>.txt)에 시간을 적은 이슈 키 (CVE 제외, 최근 순)."""
    last = {}
    for f in glob.glob(os.path.join(root, 'timereport' + month[2:4], month + '.txt')):
        day = None
        for ln in open(f, encoding='utf-8', errors='replace'):
            m = re.match(r'^(\d{4}-\d{2}-\d{2}) \(', ln)
            if m:
                day = m.group(1)
                continue
            m = LINE_RE.match(ln)
            if m and day and not CVE_KEYS.match(m.group(1)):
                last[m.group(1)] = max(last.get(m.group(1), ''), day)
    return sorted(last, key=last.get, reverse=True)


def my_worklogs(key, me):
    """그 이슈에 내가 입력한 worklog 의 날짜별 시간 [{date, hours}] (최근 날짜 먼저). 시간 열에 나열 (사용자 요청 2026-12-04)."""
    per, at = {}, 0
    while True:
        d = jira('GET', '/rest/api/3/issue/%s/worklog?startAt=%d&maxResults=1000' % (key, at))
        ws = d.get('worklogs', [])
        for w in ws:
            if (w.get('author') or {}).get('accountId') == me:
                day = (w.get('started') or '')[:10]
                per[day] = per.get(day, 0) + w.get('timeSpentSeconds', 0)
        at += len(ws)
        if not ws or at >= d.get('total', 0):
            return [{'date': k, 'hours': round(v / 3600, 1)} for k, v in sorted(per.items(), reverse=True)]


def last_comment(key):
    """가장 최근 코멘트 1건(누구든) {author, date, body}. 없으면 None. body 는 wiki 텍스트(v2)."""
    d = jira('GET', '/rest/api/2/issue/%s/comment?orderBy=-created&maxResults=1' % key)
    cs = d.get('comments', [])
    if not cs:
        return None
    c = cs[0]
    body = c.get('body') if isinstance(c.get('body'), str) else ''
    body = re.sub(r'\[(https?://[^|\]]+)\|[^\]]*\]', r'\1', body).strip()   # [url|url|smart-link] → url
    return {'author': (c.get('author') or {}).get('displayName') or '-',
            'date': (c.get('created') or '')[:10], 'body': body}


def prs_for(key, token):
    """제목에 이 Jira 키가 있는 OBIGOGIT PR 목록 [{repo, number, url, state(merged/open)}].
    닫힌(미머지) PR 은 제외 (사용자 요청 2026-12-04, PR 열·상태 표시용)."""
    q = 'is:pr org:OBIGOGIT in:title "%s"' % key
    req = urllib.request.Request('https://api.github.com/search/issues?per_page=50&q=' + urllib.parse.quote(q))
    req.add_header('Authorization', 'Bearer ' + token)
    req.add_header('Accept', 'application/vnd.github+json')
    with urllib.request.urlopen(req, timeout=30) as r:
        items = json.loads(r.read()).get('items', [])
    pat = re.compile(r'(?<![A-Za-z0-9])%s(?![0-9])' % re.escape(key))
    out = []
    for it in items:
        st = 'merged' if (it.get('pull_request') or {}).get('merged_at') else ('open' if it['state'] == 'open' else '')
        if st and pat.search(it['title']):
            pr = {'repo': it['repository_url'].rsplit('/', 1)[-1], 'number': it['number'],
                  'url': it['html_url'], 'state': st}
            if st == 'open':
                try:
                    pr['reviewers'] = reviewers_for(pr['repo'], pr['number'], token)
                except Exception as e:
                    print('리뷰어 조회 실패 %s#%d: %s' % (pr['repo'], pr['number'], e))
            out.append(pr)
    return sorted(out, key=lambda p: (p['repo'], p['number']))


def gh_get(path, token):
    req = urllib.request.Request('https://api.github.com' + path)
    req.add_header('Authorization', 'Bearer ' + token)
    req.add_header('Accept', 'application/vnd.github+json')
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def reviewers_for(repo, number, token):
    """open PR 의 리뷰어별 리뷰 상태 [{login, state}] (사용자 요청 2026-12-09).
    state: approved / changes(수정요청) / commented / pending(요청됨·아직 리뷰 없음 또는 재요청).
    리뷰는 사람별 마지막 APPROVED·CHANGES_REQUESTED·DISMISSED 가 우선, 없으면 COMMENTED. 지금 요청 목록에 있으면 pending."""
    base = '/repos/OBIGOGIT/%s/pulls/%d' % (repo, number)
    req = gh_get(base + '/requested_reviewers', token)
    got = {}
    for rv in gh_get(base + '/reviews?per_page=100', token):
        who, st = (rv.get('user') or {}).get('login'), rv.get('state')
        if not who or st == 'PENDING':
            continue
        if st in ('APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'):
            got[who] = {'APPROVED': 'approved', 'CHANGES_REQUESTED': 'changes', 'DISMISSED': 'commented'}[st]
        else:
            got.setdefault(who, 'commented')
    out = dict(got)
    for u in req.get('users', []):
        out[u['login']] = 'pending'
    for t in req.get('teams', []):
        out['@' + t['slug']] = 'pending'
    return [{'login': k, 'state': v} for k, v in out.items()]


def add_prs(rows):
    """GH_TOKEN(Actions secret PR_REVIEW_PAT)이 있으면 각 이슈에 prs 를 채운다. 없으면 건너뜀(PR 칸 빈칸)."""
    token = os.environ.get('GH_TOKEN')
    if not token:
        print('GH_TOKEN 없음 → PR 조회 생략')
        return
    for i, row in enumerate(rows):
        if i:
            time.sleep(2.1)   # 검색 API 30회/분 제한
        try:
            row['prs'] = prs_for(row['key'], token)
        except Exception as e:
            print('PR 조회 실패 %s: %s' % (row['key'], e))


def name(f, k):
    v = f.get(k)
    return (v or {}).get('name') or '-'


def build_month(month, keys, me, with_open):
    """그 달 표의 행. with_open 이면 지금 open 인 할당 이슈(JQL)도 넣는다. 시간은 그 달 worklog 만."""
    issues = search(JQL) if with_open else []
    have = {it['key'] for it in issues}
    extra = [k for k in dict.fromkeys(keys) if k not in have]
    for i in range(0, len(extra), 50):
        # 담당자가 나인 이슈만 (사용자 규칙 2026-12-15: 리뷰만 한 남의 이슈 제외).
        # 해결 후 QA 등으로 담당자가 바뀐 내 이슈는 남긴다(assignee WAS 나).
        issues += search('key in (%s) AND (assignee = %s OR assignee WAS %s)' % (','.join(extra[i:i + 50]), me, me))
    rows = []
    for it in issues:
        f = it['fields']
        st = f.get('status') or {}
        wl = [w for w in my_worklogs(it['key'], me) if w['date'][:7] == month]
        rows.append({
            'key': it['key'],
            'project': name(f, 'project'),
            'type': name(f, 'issuetype'),
            'status': name(f, 'status'),
            'priority': name(f, 'priority'),
            'due': f.get('duedate') or '-',
            'created': (f.get('created') or '-')[:10],
            'summary': f.get('summary') or '',
            'done': st.get('name', '').upper() in DONE_STATUS
                    or (st.get('statusCategory') or {}).get('key') == 'done',
            'worklogs': wl,
            'hours': round(sum(w['hours'] for w in wl), 1),
            'comment': last_comment(it['key']),
        })
    # 진행 중 이슈를 위, 완료 이슈를 맨 아래로. 각 묶음 안에서는 [AVNSTDG6-n] 으로 시작하는(모비스) 이슈를 먼저 (사용자 요청 2026-12-04)
    rows.sort(key=lambda r: (r['done'], not r['summary'].lstrip('[').startswith('AVNSTDG6-')))
    add_prs(rows)
    return rows


def main():
    out = sys.argv[1]
    root = sys.argv[2] if len(sys.argv) > 2 else None
    old = json.load(open(out, encoding='utf-8')) if os.path.exists(out) else {}
    months = {m['month']: m for m in old.get('months', [])}
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))   # KST 기준 달
    cur, today = now.strftime('%Y-%m'), now.strftime('%Y-%m-%d')
    me = jira('GET', '/rest/api/3/myself')['accountId']
    wk = (lambda m: worklog_keys(root, m)) if root else (lambda m: [])
    # 지난달: 표가 없으면 업무로그 txt 로 만들고, 아직 final 이 아니면 마지막으로 한 번 갱신 후 고정
    for m in sorted(set(months) | set(worklog_months(root) if root else [])):
        if m >= cur or months.get(m, {}).get('final'):
            continue
        keys = [it['key'] for it in months.get(m, {}).get('issues', [])] + wk(m)
        months[m] = {'month': m, 'createdAt': months.get(m, {}).get('createdAt', m + '-01'), 'final': True,
                     'issues': build_month(m, keys, me, False)}
        print('%s 표 고정: %d건' % (m, len(months[m]['issues'])))
    # 이번 달: 처음이면 지금 open 인 할당 이슈로 생성, 이후 실행마다 open 할당·업무로그 이슈 추가
    c = months.get(cur, {})
    keys = [it['key'] for it in c.get('issues', [])] + wk(cur)
    months[cur] = {'month': cur, 'createdAt': c.get('createdAt', today), 'final': False,
                   'issues': build_month(cur, keys, me, True)}
    data = {
        'updatedAt': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'jiraUrl': JIRA_URL,
        'months': [months[m] for m in sorted(months, reverse=True)],
    }
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False, indent=1)
        fp.write('\n')
    print('%s %d건 -> %s' % (cur, len(months[cur]['issues']), out))


if __name__ == '__main__':
    main()
