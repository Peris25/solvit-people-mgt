from copy import deepcopy
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from utils import peer_rounds as rounds,peer_round_preview as planner,performance_v3 as process,performance_v3_peers as peers,performance_v3_reviews as reviews
from .test_peer_round_preview import configured as base_fixture
from .test_grace_kpi_repair import Session,SessionCollection
from .integrity_fakes import Collection,account
from .test_profile_self_service import run


class BatchCollection(SessionCollection):
    async def insert_many(self,docs,**kwargs):
        for doc in docs:await self.insert_one(doc)
    async def update_one(self,query,update,**kwargs):
        if kwargs.get('upsert') and not await self.find_one(query):await self.insert_one({**query,**deepcopy(update.get('$setOnInsert',{}))})
        return await Collection.update_one(self,query,update)


def fixture():
    db,_=base_fixture()
    for name in ('employees','users','system_settings','performance_reviews','performance_cycles','performance_peer_tasks','performance_peer_responses','notifications','audit_logs'):
        setattr(db,name,BatchCollection(getattr(db,name).docs))
    db.removed_employee_records=BatchCollection()
    users={}
    for person in db.employees.docs:
        user=account(person['work_email'],employee_id=person['id'],role='executive' if person['id']=='md' else 'employee')
        db.users.docs.append(user);users[person['id']]={**user,'id':str(user['_id'])}
    operator=account('hr-operator@example.com',role='hr_admin',account_type='system')
    users['hr']={**operator,'id':str(operator['_id'])}
    async def start_session():return Session(db)
    db.client=SimpleNamespace(start_session=start_session)
    # The fake supports collection-name lookup for transaction assertions.
    db.__class__=type('RoundDB',(db.__class__,),{'__getitem__':lambda self,name:getattr(self,name)})
    return db,users


def preview(db,users):
    return run(planner.preview(db,users['hr'],'cycle',{'starts_on':'2026-12-10','due_on':'2026-12-20','seed':'stable-round'}))


def activate(db,users,plan):
    return run(rounds.activate(db,users['hr'],'cycle',{'preview_id':plan['id'],'reason':'Redo skewed peer-review distribution','confirmed':True}))


def payload():return {'scores':[8]*5,'retain':10,'relationship':'Forged client value','strengthens_team':'Synthetic private feedback','more_effective':''}


def test_activation_preserves_all_original_work_and_results_and_is_retry_safe():
    db,users=fixture()
    source=db.performance_reviews.docs[0];source.update(status='Completed',released_at='2026-12-01T10:00:00Z',overall_score=1.5,peer_summary={'score':1.5})
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=preview(db,users)
        old_tasks=deepcopy(db.performance_peer_tasks.docs);old_responses=deepcopy(db.performance_peer_responses.docs);old_reviews=deepcopy(db.performance_reviews.docs)
        result=activate(db,users,plan)
        assert result['status']=='Active'
        assert db.performance_peer_tasks.docs[:len(old_tasks)]==old_tasks
        assert db.performance_peer_responses.docs==old_responses
        for before,after in zip(old_reviews,db.performance_reviews.docs):
            assert all(after[key]==value for key,value in before.items())
            assert after['peer_reconciliation_required']
        expected=len(old_tasks)+plan['summary']['assignments']
        assert len(db.performance_peer_tasks.docs)==expected
        assert len(db.removed_employee_records.docs)==1+len(old_tasks)+len(old_responses)+len(old_reviews)
        notices=len(db.notifications.docs)
        assert activate(db,users,plan)['already_active']
        assert len(db.performance_peer_tasks.docs)==expected and len(db.notifications.docs)==notices
        assert db.performance_reviews.docs[0]['overall_score']==1.5
        saved_round=run(rounds.active(db,users['hr'],db.performance_cycles.docs[0]))
        reproduced=planner.distribution(saved_round['roster_snapshot'],old_reviews,saved_round['seed'],saved_round['requested_cap'])
        assert reproduced['assignments']==plan['assignments']
        assert all('bank_account_number' not in p and 'work_email' not in p for p in saved_round['roster_snapshot'])


def test_round_submissions_are_separate_relationship_is_server_owned_and_old_results_cannot_compile():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        result=activate(db,users,preview(db,users));round_id=result['round']['id']
        task=next(t for t in db.performance_peer_tasks.docs if t.get('round_id')==round_id and t['reviewer_employee_id']=='md')
        actor=users['md'];visible=run(peers.listing(db,actor))
        assert all(t['selection_mode']=='automatic' and not t['can_remove'] for t in visible)
        assert all('relationship' not in t for t in visible)
        with pytest.raises(HTTPException):run(peers.remove(db,actor,task['id'],{}))
        old=deepcopy(db.performance_peer_responses.docs)
        assert run(peers.submit(db,actor,task['id'],payload()))['status']=='Submitted'
        response=db.performance_peer_responses.docs[-1]
        assert response['round_id']==round_id and response['relationship']==task['system_relationship']
        assert not {'reviewer_employee_id','actor_id','task_id'}&set(response)
        assert db.performance_peer_responses.docs[:len(old)]==old
        assert not run(peers.choices(db,actor))
        review=next(r for r in db.performance_reviews.docs if r['id']==task['review_id'])
        with pytest.raises(HTTPException) as error:run(reviews.compile_review(db,users['hr'],review['id'],{'expected_version':review['version'],'summary':'Not yet'}))
        assert 'reconciliation' in error.value.detail


def test_return_creates_private_linked_correction_and_keeps_original_submission_unchanged():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        result=activate(db,users,preview(db,users));rid=result['round']['id']
        task=next(t for t in db.performance_peer_tasks.docs if t.get('round_id')==rid)
        actor=users[task['reviewer_employee_id']]
        run(peers.submit(db,actor,task['id'],payload()))
        original=deepcopy(task);response=deepcopy(db.performance_peer_responses.docs[-1])
        body={'task_id':task['id'],'reason':'Please check the values carefully','due_on':'2026-12-22'}
        returned=run(rounds.return_for_correction(db,users['hr'],'cycle',body))
        assert task==original and db.performance_peer_responses.docs[-1]==response
        child=next(t for t in db.performance_peer_tasks.docs if t['id']==returned['task_id'])
        assert child['supersedes_task_id']==task['id'] and child['draft']['scores']==[8]*5
        visible=run(peers.listing(db,actor))
        assert task['id'] not in {t['id'] for t in visible}
        own=next(t for t in visible if t['id']==child['id'])
        assert own['draft']['strengthens_team']=='Synthetic private feedback' and 'relationship' not in own['draft']
        detail=run(rounds.detail(db,users['hr'],db.performance_cycles.docs[0]))
        assert 'Synthetic private feedback' not in str(detail) and 'scores' not in str(detail)
        notices=len(db.notifications.docs)
        assert run(rounds.return_for_correction(db,users['hr'],'cycle',body))['already_returned']
        assert len(db.notifications.docs)==notices
        run(peers.submit(db,actor,child['id'],payload()))
        round=run(rounds.active(db,users['hr'],db.performance_cycles.docs[0]))
        effective=run(db.performance_peer_responses.find(process.scoped(users['hr'],rounds.response_filter(users['hr'],round))).to_list(None))
        assert len(effective)==1 and effective[0]['_id']!=response['_id']


def test_stale_preview_and_transaction_failure_make_no_activation_changes():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=preview(db,users);db.employees.docs[0]['line_manager_id']='p1'
        before=deepcopy(db.performance_peer_tasks.docs)
        with pytest.raises(HTTPException):activate(db,users,plan)
        assert db.performance_peer_tasks.docs==before and not db.notifications.docs and not db.removed_employee_records.docs
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=preview(db,users);before=deepcopy(db.performance_peer_tasks.docs)
        async def fail(*args,**kwargs):raise RuntimeError('Synthetic audit failure')
        db.audit_logs.insert_one=fail
        with pytest.raises(RuntimeError):activate(db,users,plan)
        assert db.performance_peer_tasks.docs==before and not db.notifications.docs and not db.removed_employee_records.docs
        assert not db.performance_cycles.docs[0].get('peer_round_id')


def test_non_hr_cannot_activate_and_new_round_does_not_enable_regeneration():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        plan=preview(db,users)
        for actor in ('md','p1'):
            with pytest.raises(HTTPException):run(rounds.activate(db,users[actor],'cycle',{'preview_id':plan['id'],'reason':'Not authorized','confirmed':True}))
        activate(db,users,plan)
        with pytest.raises(HTTPException):preview(db,users)
        with pytest.raises(HTTPException):activate(db,users,{**plan,'id':'000000000000000000000001'})


def test_hr_progress_counts_only_effective_replacement_responses_not_originals():
    from utils.performance_v3_admin import peer_progress
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        activated=activate(db,users,preview(db,users));rid=activated['round']['id']
        tasks=[t for t in db.performance_peer_tasks.docs if t.get('round_id')==rid]
        task=tasks[0];actor=users[task['reviewer_employee_id']]
        run(peers.submit(db,actor,task['id'],payload()))
        people=[{'id':p['id'],'name':p['full_name']} for p in db.employees.docs]
        rows=run(peer_progress(db,users['hr'],db.performance_cycles.docs,people))
        assert sum(row['received'] for row in rows)==1
        assert sum(row['submitted'] for row in rows)==1
        assert all(row['assignment_mode']=='automatic' for row in rows)
        run(rounds.return_for_correction(db,users['hr'],'cycle',{'task_id':task['id'],'reason':'Check these values again please','due_on':'2026-12-21'}))
        rows=run(peer_progress(db,users['hr'],db.performance_cycles.docs,people))
        assert sum(row['received'] for row in rows)==0
        assert sum(row['submitted'] for row in rows)==0
        assert len(db.performance_peer_responses.docs)==2


def test_executive_director_can_complete_assigned_replacement_reviews_without_board_flow_changes():
    db,users=fixture();db.employees.docs[0]['role_title']='Executive Director'
    with patch.object(process,'today',return_value=date(2026,12,10)):
        activate(db,users,preview(db,users))
        visible=run(peers.listing(db,users['md']))
        assert visible and all(t['selection_mode']=='automatic' for t in visible)
        assert run(peers.submit(db,users['md'],visible[0]['id'],payload()))['status']=='Submitted'
        assert db.employees.docs[0]['line_manager_id'] is None


def test_failed_replacement_submission_preserves_saved_draft_and_creates_no_partial_response():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        result=activate(db,users,preview(db,users));rid=result['round']['id']
        task=next(t for t in db.performance_peer_tasks.docs if t.get('round_id')==rid)
        actor=users[task['reviewer_employee_id']]
        run(peers.draft(db,actor,task['id'],payload()))
        before=deepcopy(task);responses=deepcopy(db.performance_peer_responses.docs)
        async def fail(*args,**kwargs):raise RuntimeError('Synthetic response-write failure')
        db.performance_peer_responses.insert_one=fail
        with pytest.raises(RuntimeError):run(peers.submit(db,actor,task['id'],payload()))
        saved=next(t for t in db.performance_peer_tasks.docs if t['id']==task['id'])
        assert saved==before and saved['status']=='Assigned'
        assert db.performance_peer_responses.docs==responses


def test_compensation_report_does_not_calculate_new_multiplier_from_pending_historical_result():
    from routes import compensation
    from unittest.mock import AsyncMock
    db,users=fixture();row=db.performance_reviews.docs[0]
    row.update(released_at='2026-12-01T10:00:00Z',released_by='hr',cycle_type='Year_End',cycle_year=2026,overall_score=1.5,nine_box_placement='Core_Contributor',peer_reconciliation_required=True)
    with patch.object(compensation,'get_db',return_value=db),patch.object(compensation,'get_current_user',AsyncMock(return_value=users['hr'])):
        result=run(compensation.performance_handoffs(None,100))
        assert result[0]['final_score']==1.5 and result[0]['multiplier'] is None
        assert 'awaiting HR reconciliation' in result[0]['status']
        assert row['overall_score']==1.5


def test_active_round_view_uses_approved_preview_even_if_another_hr_saved_a_newer_preview():
    from routes import performance_v3 as route
    from unittest.mock import AsyncMock
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        approved=preview(db,users)
        newer=run(planner.preview(db,users['hr'],'cycle',{'starts_on':'2026-12-10','due_on':'2026-12-20','seed':'another-preview'}))
        assert approved['id']!=newer['id']
        activate(db,users,approved)
        with patch.object(route,'get_db',return_value=db),patch.object(route,'get_current_user',AsyncMock(return_value=users['hr'])):
            displayed=run(route.saved_peer_round_preview('cycle',None))
        assert displayed['id']==approved['id'] and displayed['seed']==approved['seed']
        assert displayed['active_round']['id']==db.performance_cycles.docs[0]['peer_round_id']
        assert not displayed['can_activate']
