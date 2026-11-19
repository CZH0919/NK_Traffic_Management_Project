from datetime import timedelta
from django.shortcuts import render, get_object_or_404
from django.core.cache import cache
from django.db.models import Max
import hashlib
import json
from django.core.paginator import Paginator
from apps.collisions.models import Collision, Vehicle, Person
from apps.traffic.models import TrafficObservation
from apps.ingestion.models import Snapshot
from .audit import ACTION_LABELS
from .models import AuditEvent, DataRevision
from .permissions import require_capability


def help_page(request, topic=None):
    from django.http import Http404
    from .help_content import available_topics, search_topics, ALIASES
    topics = available_topics(request.user)
    selected = next((item for item in topics if item['slug'] == topic), None)
    if topic and selected is None:
        raise Http404
    query = request.GET.get('q', '').strip()[:100]
    return render(request, 'core/help.html', {'topics': topics, 'topic': selected,
                  'help_query': query, 'help_results': search_topics(topics, query),
                  'help_aliases': {key: '/help/' + value + '/' if value else '/help/'
                                   for key, value in ALIASES.items() if not value or any(t['slug'] == value for t in topics)}})

def label_events(events):
    for event in events:
        event.action_label = ACTION_LABELS.get(event.action, event.action)
        if event.object_type == 'account' and event.object_id == str(event.actor_id):
            event.object_label = event.actor_label
        else:
            kind = {'authentication':'身份认证', 'account':'账户', 'collision':'事故', 'crashes':'事故','vehicles':'车辆','persons':'人员','quality':'质量问题','category':'类别映射','source':'数据来源','borough':'行政区','saved_query':'个人查询','ImportJob':'文件任务','import':'导入批次', 'ImportBatch':'导入批次', 'Snapshot':'数据快照','RiskRun':'风险计算','ForecastRun':'预测计算','Report':'分析报告','ExportJob':'导出任务','AIBrief':'AI 简报','RuleVersion':'规则版本','SpatialRun':'空间关联任务','MaintenanceRun':'运行维护','road':'道路','junction':'路口','site':'采样地点'}.get(event.object_type, event.object_type)
            reference = str(event.object_id)
            event.object_label = f'{kind} {reference[:8] + chr(8230) if len(reference) > 16 else reference}'.strip()
    return events

def merged_periods(periods, step):
    merged = []
    for start, end in sorted(periods):
        if merged and start - merged[-1][1] <= step:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


@require_capability('view_workspace')
def dashboard(request):
    published = Snapshot.objects.filter(status='published')
    has_data = published.exists()
    catalog=list(Snapshot.objects.order_by('pk').values_list('pk','status','source__kind'))
    revision=DataRevision.objects.aggregate(value=Max('id'))['value'] or 0
    key='workspace-counts:v2:'+hashlib.sha256(repr((catalog,revision)).encode()).hexdigest()
    metrics=cache.get(key)
    if metrics is None:
        metrics=[]
        for label, unit, kind, model in (
            ('事故记录', '起', 'crashes', Collision),
            ('涉事车辆', '条', 'vehicles', Vehicle),
            ('涉事人员', '条', 'persons', Person),
            ('流量观测', '条', 'traffic', TrafficObservation),
        ):
            source_states=[state for _,state,source_kind in catalog if source_kind==kind]
            count=None
            if 'published' in source_states:
                qs=model.objects.filter(origin='official',is_active=True)
                # Official-reference constraints guarantee every row has a raw snapshot.
                # If every snapshot in this domain is published, avoid a multi-million-row join.
                if any(state!='published' for state in source_states): qs=qs.filter(raw_record__snapshot__status='published')
                count=qs.count()
            metrics.append({'label': label, 'unit': unit, 'value': count})
        cache.set(key,metrics,60)
    recent = AuditEvent.objects.all() if request.user.has_perm('core.view_audit') else AuditEvent.objects.filter(actor=request.user)
    coverage = {}
    business_years = []
    for snapshot in published.select_related('source').order_by('source_id', 'period_start'):
        item = coverage.setdefault(snapshot.source_id, {
            'name': snapshot.source.name, 'periods': [], 'versions': set(),
        })
        if snapshot.period_start and snapshot.period_end:
            item['periods'].append((snapshot.period_start, snapshot.period_end))
            if snapshot.source.kind in ('crashes', 'vehicles', 'persons', 'traffic'):
                business_years.append((snapshot.period_start.year, snapshot.period_end.year))
        version = snapshot.manifest.get('version')
        if version:
            item['versions'].add(version)
    for item in coverage.values():
        item['periods'] = merged_periods(item['periods'], timedelta(days=1))
        item['versions'] = '、'.join(sorted(item['versions']))
    return render(request, 'core/dashboard.html', {
        'metrics': metrics, 'coverage': list(coverage.values()), 'has_data': has_data,
        'year_ranges': merged_periods(business_years, 1),
        'events': label_events(list(recent[:3])),
    })

@require_capability('view_audit')
def audit_log(request):
    outcome = request.GET.get('outcome', '')
    events = AuditEvent.objects.all()
    if outcome in ('success','failure'):
        events = events.filter(outcome=outcome)
    page = Paginator(events, 25).get_page(request.GET.get('page'))
    label_events(page.object_list)
    return render(request, 'core/audit.html', {'page_obj':page, 'outcome':outcome})

@require_capability('view_audit')
def audit_detail(request,pk):
    event=get_object_or_404(AuditEvent.objects.prefetch_related('fieldchange_set'),pk=pk)
    label_events([event])
    from apps.collisions.constants import LABELS
    rows=[]
    for change in event.fieldchange_set.all():
        rows.append({'field':LABELS.get(change.field_name,change.field_name),
            'before':json.dumps(change.previous_value,ensure_ascii=False,indent=2),
            'after':json.dumps(change.new_value,ensure_ascii=False,indent=2),'reason':change.reason})
    return render(request,'core/audit_detail.html',{'event':event,'changes':rows})

def forbidden(request, exception=None):
    return render(request, 'errors/403.html', status=403)

def not_found(request, exception=None):
    return render(request, 'errors/404.html', status=404)

def server_error(request):
    from django.template.loader import get_template
    from django.http import HttpResponse
    return HttpResponse(get_template('errors/unavailable.html').render({}), status=500)
