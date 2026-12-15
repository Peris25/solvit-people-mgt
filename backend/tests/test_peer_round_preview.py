from copy import deepcopy
from datetime import date
from unittest.mock import patch
import json
import pytest
from bson import ObjectId
from fastapi import HTTPException
from utils import peer_round_preview as planner, performance_v3 as process
from .integrity_fakes import employee, Collection
from .test_profile_self_service import fixture, run


def company(size=23):
    people=[employee('md','md@example.com',full_name='Director',role_title='Managing Director',line_manager_id=None)]
    for index in range(1,size):
        parent='md' if index<=3 else f'p{1+(index%3)}'
        people.append(employee(f'p{index}',f'p{index}@example.com',full_name=f'Person {index}',line_manager_id=parent))
    reviews=[{'id':'review-'+p['id'],'employee_id':p['id'],'workflow_version':3,'status':'Self_Draft'} for p in people]
    return people,reviews


def test_deterministic_balanced_plan_has_complete_reporting_lines_without_self_or_duplicates():
    people,reviews=company()
    plan=planner.distribution(people,reviews,'repeatable-seed')
    assert plan==planner.distribution(list(reversed(people)),list(reversed(reviews)),'repeatable-seed')
    pairs={(a['reviewer_employee_id'],a['employee_id']) for a in plan['assignments']}
    assert len(pairs)==len(plan['assignments']) and all(a!=b for a,b in pairs)
    parents={p['id']:p.get('line_manager_id') for p in people}
    for reviewer in parents:
        expected={p for p,parent in parents.items() if p!=reviewer and (p==parents[reviewer] or parent==reviewer or (parents[reviewer] and parent==parents[reviewer]))}
        assert expected<={b for a,b in pairs if a==reviewer}
    assert all(p['assigned_count']>=5 for p in plan['employees'])
    assert not plan['issues'] and not plan['summary']['below_three']
    assert not plan['can_activate'] and not plan['activation_available']
    assert sum(p['received_count'] for p in plan['employees'])==len(pairs)


def test_small_company_reports_shortfalls_and_soft_cap_relaxation_without_infinite_loop():
    people,reviews=company(3)
    plan=planner.distribution(people,reviews,'small',1)
    assert len(plan['assignments'])==6
    assert all(p['assigned_count']==2 and p['shortfall']==3 for p in plan['employees'])
    assert plan['summary']['shortfalls']==9
    people,reviews=company()
    plan=planner.distribution(people,reviews,'cap',1)
    assert plan['summary']['effective_cap']>=plan['summary']['proposed_cap']
    assert all(p['assigned_count']>=5 for p in plan['employees'])


def test_missing_manager_and_cycles_are_reported_and_ineligible_reviewees_are_never_assigned():
    people,reviews=company(8)
    people[4]['line_manager_id']='missing'
    people[5]['line_manager_id']='p6';people[6]['line_manager_id']='p5'
    reviews=[r for r in reviews if r['employee_id']!='p7']
    plan=planner.distribution(people,reviews,'exceptions')
    assert plan['issues']
    assert all(a['employee_id']!='p7' for a in plan['assignments'])
    assert any(a['reviewer_employee_id']=='p7' for a in plan['assignments'])
    assert any(w['employee_id']=='p7' for w in plan['warnings'])


def configured():
    db,users=fixture();people,reviews=company()
    db.employees=Collection(people)
    db.performance_reviews=Collection([{**r,'_id':ObjectId(),'tenant_id':'solvit','cycle_id':'cycle','version':'v1'} for r in reviews])
    db.performance_cycles=Collection([{'_id':ObjectId(),'id':'cycle','tenant_id':'solvit','workflow_version':3,'status':'Open'}])
    db.performance_peer_tasks=Collection([{'_id':ObjectId(),'id':'old-task','tenant_id':'solvit','cycle_id':'cycle','status':'Submitted','draft':{'private':'Never expose'}}])
    db.performance_peer_responses=Collection([{'_id':ObjectId(),'tenant_id':'solvit','cycle_id':'cycle','scores':[8]*5,'comment':'Private answer stays private'}])
    db.system_settings=Collection([{'_id':ObjectId(),'tenant_id':'solvit','category':'unrelated','value':'Preserve me'}])
    return db,users


def test_preview_only_adds_private_preview_and_audit_never_changes_existing_work_or_notifies():
    db,users=configured()
    protected=('employees','performance_cycles','performance_reviews','performance_peer_tasks','performance_peer_responses','notifications')
    before={name:deepcopy(getattr(db,name).docs) for name in protected}
    settings=deepcopy(db.system_settings.docs)
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=run(planner.preview(db,users['hr'],'cycle',{'starts_on':'2026-12-10','due_on':'2026-12-20','seed':'reproducible'}))
    for name in protected:assert getattr(db,name).docs==before[name]
    assert db.system_settings.docs[:1]==settings and len(db.system_settings.docs)==2
    assert plan['preserved']['responses']==1 and plan['preserved']['submitted_assignments']==1
    assert 'Private answer stays private' not in json.dumps(plan)
    assert 'Never expose' not in json.dumps(plan)
    assert db.system_settings.docs[1]['category']=='performance_peer_round_preview'


@pytest.mark.parametrize('actor',['staff','manager','other','finance'])
def test_non_hr_cannot_generate_assignment_preview(actor):
    db,users=configured()
    with pytest.raises(HTTPException):run(planner.preview(db,users[actor],'cycle',{}))
    assert len(db.system_settings.docs)==1


def test_ambiguous_employee_identity_and_bad_cap_fail_closed():
    people,reviews=company();people.append(deepcopy(people[0]))
    with pytest.raises(HTTPException):planner.distribution(people,reviews,'seed')
    people,reviews=company()
    for cap in (0,-1,True,2.5):
        with pytest.raises(HTTPException):planner.distribution(people,reviews,'seed',cap)


def test_saved_preview_is_hr_only_tenant_scoped_and_does_not_deliver_notifications():
    from routes import performance_v3 as route
    from utils import performance_v3_reminders as reminders
    from unittest.mock import AsyncMock
    db,users=configured()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=run(planner.preview(db,users['hr'],'cycle',{'starts_on':'2026-12-10','due_on':'2026-12-20','seed':'saved'}))
    with patch.object(process,'today',return_value=date(2026,12,10)),patch.object(route,'get_db',return_value=db),patch.object(route,'get_current_user',AsyncMock(return_value=users['hr'])),patch.object(reminders,'deliver',AsyncMock()) as deliver:
        saved=run(route.saved_peer_round_preview('cycle',None))
        assert saved['assignments']==plan['assignments'] and saved['seed']==plan['seed']
        assert saved['activation_available'] and saved['can_activate']
        deliver.assert_not_awaited()
    for actor in ('staff','manager'):
        with patch.object(route,'get_db',return_value=db),patch.object(route,'get_current_user',AsyncMock(return_value=users[actor])):
            with pytest.raises(HTTPException):run(route.saved_peer_round_preview('cycle',None))
    with patch.object(route,'get_db',return_value=db),patch.object(route,'get_current_user',AsyncMock(return_value={**users['hr'],'tenant_id':'other-tenant'})):
        with pytest.raises(HTTPException):run(route.saved_peer_round_preview('cycle',None))


def test_preview_rejects_past_dates_before_creating_anything():
    db,users=configured()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        with pytest.raises(HTTPException):run(planner.preview(db,users['hr'],'cycle',{'starts_on':'2026-11-23','due_on':'2026-11-29'}))
    assert len(db.system_settings.docs)==1
