#!/usr/bin/env python3
"""Pure helper functions in utils.py.

Covers date parsing, the collaboration score, the response-time summary, and
the Gitea/GitHub and OpsGenie/Grafana IRM merges. Anything that touches the
network (create_session, safe_api_request) is deliberately left out. The
out-of-hours helpers are covered in more depth by test_work_hours.py; only
their basic contracts are pinned here.
"""

from datetime import datetime, time, timezone, timedelta

import _support  # noqa: F401 - sets sys.path and the matplotlib backend
from _support import Results

from utils import (DEFAULT_BUSINESS_HOURS, _merge_response_times,
                   calculate_collaboration_score, classify_work_time,
                   merge_alert_metrics, merge_git_metrics, parse_business_hours,
                   parse_datetime_with_timezone, parse_jira_date, resolve_timezone,
                   summarize_ack_minutes)

r = Results('utils helpers')

UTC = timezone.utc

r.section('parse_datetime_with_timezone')
r.equals('Z suffix is UTC', parse_datetime_with_timezone('2025-03-25T08:03:29Z'),
         datetime(2025, 3, 25, 8, 3, 29, tzinfo=UTC))
r.equals('fractional seconds with Z',
         parse_datetime_with_timezone('2025-03-25T08:03:29.123Z'),
         datetime(2025, 3, 25, 8, 3, 29, 123000, tzinfo=UTC))
r.equals('negative offset kept',
         parse_datetime_with_timezone('2025-03-25T08:03:29-04:00'),
         datetime(2025, 3, 25, 8, 3, 29, tzinfo=timezone(timedelta(hours=-4))))
r.equals('positive offset kept',
         parse_datetime_with_timezone('2025-03-25T08:03:29+05:30'),
         datetime(2025, 3, 25, 8, 3, 29, tzinfo=timezone(timedelta(hours=5, minutes=30))))
naive = parse_datetime_with_timezone('2025-03-25T08:03:29')
r.equals('no offset assumes UTC', naive, datetime(2025, 3, 25, 8, 3, 29, tzinfo=UTC))
r.check('no offset result is aware', naive is not None and naive.tzinfo is not None)
r.equals('empty string is None', parse_datetime_with_timezone(''), None)
r.equals('None is None', parse_datetime_with_timezone(None), None)
r.equals('garbage is None', parse_datetime_with_timezone('not a date'), None)

r.section('parse_jira_date')
r.equals('ISO date and time', parse_jira_date('2025-03-25 08:03'),
         datetime(2025, 3, 25, 8, 3, tzinfo=UTC))
r.equals('surrounding whitespace stripped', parse_jira_date('  2025-03-25 08:03 \n'),
         datetime(2025, 3, 25, 8, 3, tzinfo=UTC))
r.equals('day-first with time', parse_jira_date('25/03/2025 08:03'),
         datetime(2025, 3, 25, 8, 3, tzinfo=UTC))
r.equals('month-first when day-first is impossible', parse_jira_date('12/25/2025 08:03'),
         datetime(2025, 12, 25, 8, 3, tzinfo=UTC))
r.equals('ambiguous slash date reads day-first', parse_jira_date('03/04/2025'),
         datetime(2025, 4, 3, tzinfo=UTC))
r.equals('ISO date only', parse_jira_date('2025-03-25'), datetime(2025, 3, 25, tzinfo=UTC))
r.equals('Jira UI format', parse_jira_date('25/Mar/25 2:15 PM'),
         datetime(2025, 3, 25, 14, 15, tzinfo=UTC))
r.equals('REST format with millis and offset',
         parse_jira_date('2025-03-25T08:03:29.000+0000'),
         datetime(2025, 3, 25, 8, 3, 29, tzinfo=UTC))
r.equals('REST format keeps non-UTC offset', parse_jira_date('2025-03-25T08:03:29+0100'),
         datetime(2025, 3, 25, 8, 3, 29, tzinfo=timezone(timedelta(hours=1))))
r.equals('empty is None', parse_jira_date(''), None)
r.equals('unrecognised is None', parse_jira_date('yesterday'), None)

r.section('calculate_collaboration_score')
r.equals('no activity scores zero', calculate_collaboration_score(0, 0, 0, 0), 0.0)
r.equals('half of every cap', calculate_collaboration_score(25, 5, 5, 7.5), 50.0)
r.equals('caps sum to 100', calculate_collaboration_score(50, 10, 10, 15), 100.0)
r.equals('each component is capped',
         calculate_collaboration_score(1000, 1000, 1000, 1000), 100.0)
r.equals('commits alone cap at 30', calculate_collaboration_score(500, 0, 0, 0), 30.0)
r.equals('reviews alone cap at 25', calculate_collaboration_score(0, 0, 0, 99), 25.0)
r.equals('merges scored as a volume', calculate_collaboration_score(0, 0, 5, 0), 10.0)

r.section('summarize_ack_minutes')
empty = summarize_ack_minutes([])
r.equals('empty input', empty, {'avg_ack_minutes': 0, 'median_ack_minutes': 0,
                                'slowest_ack_minutes': 0, 'acks_measured': 0,
                                'ack_minutes': []})
odd = summarize_ack_minutes([9, 1, 5])
r.equals('odd count median is the middle value', odd['median_ack_minutes'], 5)
r.equals('odd count average', odd['avg_ack_minutes'], 5.0)
r.equals('slowest is the max', odd['slowest_ack_minutes'], 9)
r.equals('samples are carried sorted', odd['ack_minutes'], [1, 5, 9])
r.equals('count measured', odd['acks_measured'], 3)
even = summarize_ack_minutes([4, 1, 3, 2])
r.equals('even count median averages the middle pair', even['median_ack_minutes'], 2.5)
rounded = summarize_ack_minutes([1.234, 2.345])
r.equals('average rounded to 2dp', rounded['avg_ack_minutes'], 1.79)
r.equals('samples rounded to 2dp', rounded['ack_minutes'], [1.23, 2.35])

r.section('_merge_response_times')
exact = _merge_response_times(summarize_ack_minutes([1, 2]), summarize_ack_minutes([10]))
r.equals('samples on both sides merge exactly', exact, summarize_ack_minutes([1, 2, 10]))
r.equals('two empty blocks merge to the empty summary',
         _merge_response_times({}, {}), summarize_ack_minutes([]))
r.equals('empty side with no samples needed merges cleanly',
         _merge_response_times(summarize_ack_minutes([3, 5]), {'acks_measured': 0}),
         summarize_ack_minutes([3, 5]))
legacy = _merge_response_times(
    {'avg_ack_minutes': 4.0, 'median_ack_minutes': 3.0, 'slowest_ack_minutes': 8.0,
     'acks_measured': 3},
    summarize_ack_minutes([10]))
r.equals('legacy side falls back to a weighted average', legacy['avg_ack_minutes'], 5.5)
r.equals('legacy median is the weighted estimate', legacy['median_ack_minutes'], 4.75)
r.equals('legacy slowest is exact', legacy['slowest_ack_minutes'], 10)
r.equals('legacy count sums', legacy['acks_measured'], 4)
r.check('legacy merge carries no samples', 'ack_minutes' not in legacy)

r.section('merge_git_metrics')
gitea_only = {'jsmith': {'contributions': {'total_commits': 3}}}
r.check('empty GitHub returns Gitea unchanged', merge_git_metrics(gitea_only, {}) is gitea_only)
r.check('empty Gitea returns GitHub unchanged', merge_git_metrics({}, gitea_only) is gitea_only)

gitea = {
    'jsmith': {
        'contributions': {'total_commits': 10, 'lines_changed': 100,
                          'repos_contributed': ['infra', 'apps'],
                          'commit_types': {'feature': 2, 'fix': 1}},
        'pull_requests': {'created': 2, 'merged': 1, 'reviewed': 3},
        'actions': {'total_runs': 4, 'successful_runs': 3, 'failed_runs': 1,
                    'manual_runs': 1},
        'collaboration': {'cross_repo_contributions': 10, 'documentation_contributions': 1},
        'repos_scanned': 5, 'personal_repos': 1, 'org_repos': 4,
    },
    'aramirez': {'contributions': {'total_commits': 1}},
}
github = {
    'jsmith': {
        'contributions': {'total_commits': 5, 'lines_changed': 50,
                          'repos_contributed': ['apps', 'site'],
                          'commit_types': {'fix': 2, 'docs': 1}},
        'pull_requests': {'created': 3, 'merged': 4, 'reviewed': 0},
        'actions': {'total_runs': 4, 'successful_runs': 1, 'failed_runs': 3},
        'collaboration': {'cross_repo_contributions': 50},
        'repos_scanned': 2, 'org_repos': 2,
    },
    'lchen': {'contributions': {'total_commits': 7}},
}
merged = merge_git_metrics(gitea, github)
js = merged['jsmith']
r.equals('member order: Gitea first, then GitHub-only', list(merged),
         ['jsmith', 'aramirez', 'lchen'])
r.equals('commits summed', js['contributions']['total_commits'], 15)
r.equals('lines summed', js['contributions']['lines_changed'], 150)
r.equals('repos unioned', sorted(js['contributions']['repos_contributed']),
         ['apps', 'infra', 'site'])
r.equals('commit types summed with every key present', js['contributions']['commit_types'],
         {'feature': 2, 'fix': 3, 'docs': 1, 'refactor': 0, 'other': 0})
r.equals('PR counts summed',
         (js['pull_requests']['created'], js['pull_requests']['merged'],
          js['pull_requests']['reviewed']), (5, 5, 3))
r.equals('collaboration score recomputed from combined PRs',
         js['pull_requests']['collaboration_score'],
         calculate_collaboration_score(0, 5, 5, 3))
r.equals('action success rate recomputed', js['actions']['success_rate'], 50.0)
r.equals('manual runs summed', js['actions']['manual_runs'], 1)
r.equals('team support score capped at 100', js['collaboration']['team_support_score'], 100)
r.equals('repo counts summed', (js['repos_scanned'], js['personal_repos'], js['org_repos']),
         (7, 1, 6))
r.equals('Gitea-only member keeps its commits',
         merged['aramirez']['contributions']['total_commits'], 1)
r.equals('GitHub-only member keeps its commits',
         merged['lchen']['contributions']['total_commits'], 7)
r.equals('no runs gives zero success rate', merged['lchen']['actions']['success_rate'], 0)

r.section('merge_alert_metrics')
ops_only = {'jsmith': {'alert_response': {'acknowledged': 1}}}
r.check('empty IRM returns OpsGenie unchanged', merge_alert_metrics(ops_only, {}) is ops_only)
r.check('empty OpsGenie returns IRM unchanged', merge_alert_metrics({}, ops_only) is ops_only)

opsgenie = {
    'jsmith': {
        'alert_response': {'acknowledged': 2, 'closed': 1, 'notes_added': 3, 'assigned': 1,
                           'alerts_involved': 4},
        'escalations': {'escalated_by': 1, 'escalated_to': 2},
        'response_times': summarize_ack_minutes([2, 6]),
        'alert_distribution': {'priority_distribution': {'P1': 1, 'P2': 1}},
        'on_call_burden': {'after_hours_alerts': 1, 'weekend_alerts': 0},
    },
}
irm = {
    'jsmith': {
        'alert_response': {'acknowledged': 1, 'closed': 1, 'alerts_involved': 2},
        'response_times': summarize_ack_minutes([10]),
        'alert_distribution': {'priority_distribution': {'critical': 1, 'P1': 2}},
        'on_call_burden': {'after_hours_alerts': 2, 'weekend_alerts': 1},
    },
    'lchen': {'alert_response': {'acknowledged': 5}},
}
alerts = merge_alert_metrics(opsgenie, irm)
ja = alerts['jsmith']
r.equals('member order: OpsGenie first, then IRM-only', list(alerts), ['jsmith', 'lchen'])
r.equals('alert response summed', ja['alert_response'],
         {'acknowledged': 3, 'closed': 2, 'notes_added': 3, 'assigned': 1,
          'alerts_involved': 6})
r.equals('escalations carry OpsGenie only', ja['escalations'],
         {'escalated_by': 1, 'escalated_to': 2})
r.equals('response times recombined from samples', ja['response_times'],
         summarize_ack_minutes([2, 6, 10]))
r.equals('priority labels summed side by side',
         ja['alert_distribution']['priority_distribution'],
         {'P1': 3, 'P2': 1, 'critical': 1})
r.equals('on-call burden summed', ja['on_call_burden'],
         {'after_hours_alerts': 3, 'weekend_alerts': 1})
r.equals('IRM-only member keeps its acks',
         alerts['lchen']['alert_response']['acknowledged'], 5)

r.section('out-of-hours helpers (basic contracts)')
r.equals('blank business hours use the default', parse_business_hours('  '),
         DEFAULT_BUSINESS_HOURS)
r.equals('business hours parsed', parse_business_hours('09:00-17:30'),
         (time(9, 0), time(17, 30)))
r.raises('reversed window rejected', lambda: parse_business_hours('17:00-09:00'),
         ValueError, 'start before it ends')
r.raises('out-of-range time rejected', lambda: parse_business_hours('09:00-24:00'),
         ValueError, 'out-of-range')
r.raises('malformed window rejected', lambda: parse_business_hours('nine to five'),
         ValueError)
r.check('no timezone name is UTC', resolve_timezone(None) is UTC)
r.check('unknown timezone falls back to UTC', resolve_timezone('Not/AZone') is UTC)
# 2026-07-15 is a Wednesday; 2026-07-18 is a Saturday.
r.equals('weekday midday is business',
         classify_work_time(datetime(2026, 7, 15, 12, tzinfo=UTC)), 'business')
r.equals('end of window is exclusive',
         classify_work_time(datetime(2026, 7, 15, 18, tzinfo=UTC)), 'after_hours')
r.equals('naive datetime treated as UTC',
         classify_work_time(datetime(2026, 7, 15, 7)), 'after_hours')
r.equals('epoch milliseconds accepted',
         classify_work_time(int(datetime(2026, 7, 18, 12, tzinfo=UTC).timestamp() * 1000)),
         'weekend')

r.exit()
