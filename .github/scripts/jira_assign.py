#!/usr/bin/env python3
"""work_roya/index.htm 의 "업무할당" 표 데이터를 Jira 에서 조회해 JSON 으로 저장한다.

GitHub Actions(jira-assign.yml)에서 실행. 인증은 환경변수
JIRA_USER_EMAIL / JIRA_API_KEY (Actions secret) 를 쓴다.
사용: python3 jira_assign.py <출력 json 경로>
"""
import base64
import datetime
import json
import os
import sys
import urllib.request

JIRA_URL = os.environ.get('JIRA_INSTANCE_URL', 'https://obigoinc.atlassian.net').rstrip('/')

# work_roya/index.htm "Jira에서 보기" 링크와 같은 조건
JQL = (
    '(project = "GR_HKMC_CCNC_MOBIS_AGB " OR project = GR_HKMC_CCIC_LGE_AGB OR project = GR_HKMC_GEN6_LGE_AGB'
    ' OR project = GR_HKMC_WEBSOLUTION OR project = GR_MOTREX_CCNC_PICKNOW OR project = AppFramework1'
    ' OR project = GR_WEBENGINE_UPGRADE_RND OR project = GR_KGM_SE10_PICKNOW OR project = MF1)'
    ' AND issuetype in (Bug, Sub-task, subTaskIssueTypes())'
    ' AND status not in (DONE, CLOSED, MODIFIED, "INTERNAL RELEASED", PENDING, VERIFIED, CONFIRMED, Cancelled)'
    ' AND assignee = 5aa9c90bbbead52a7eed8f13 ORDER BY duedate ASC'
)
FIELDS = ['summary', 'project', 'issuetype', 'status', 'priority', 'duedate', 'created']


def search():
    user, key = os.environ.get('JIRA_USER_EMAIL'), os.environ.get('JIRA_API_KEY')
    if not user or not key:
        # secret 미등록이면 Jira 가 익명 조회로 0건을 돌려줘 표가 비워진다 → 실패로 끝낸다
        sys.exit('JIRA_USER_EMAIL / JIRA_API_KEY secret 이 비어 있음 (Settings > Secrets > Actions 에 등록 필요)')
    auth = base64.b64encode(('%s:%s' % (user, key)).encode()).decode()
    issues, token = [], None
    while True:
        body = {'jql': JQL, 'fields': FIELDS, 'maxResults': 100}
        if token:
            body['nextPageToken'] = token
        req = urllib.request.Request(JIRA_URL + '/rest/api/3/search/jql', method='POST',
                                     data=json.dumps(body).encode())
        req.add_header('Authorization', 'Basic ' + auth)
        req.add_header('Accept', 'application/json')
        req.add_header('Accept-Language', 'ko-KR')
        req.add_header('Content-Type', 'application/json')
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        issues += d.get('issues', [])
        token = d.get('nextPageToken')
        if d.get('isLast', True) or not token:
            return issues


def name(f, k):
    v = f.get(k)
    return (v or {}).get('name') or '-'


def main():
    out = sys.argv[1]
    rows = []
    for it in search():
        f = it['fields']
        rows.append({
            'key': it['key'],
            'project': name(f, 'project'),
            'type': name(f, 'issuetype'),
            'status': name(f, 'status'),
            'priority': name(f, 'priority'),
            'due': f.get('duedate') or '-',
            'created': (f.get('created') or '-')[:10],
            'summary': f.get('summary') or '',
        })
    data = {
        'updatedAt': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'jiraUrl': JIRA_URL,
        'issues': rows,
    }
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False, indent=1)
        fp.write('\n')
    print('%d건 -> %s' % (len(rows), out))


if __name__ == '__main__':
    main()
