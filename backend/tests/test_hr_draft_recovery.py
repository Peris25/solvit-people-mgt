from copy import deepcopy
import pytest
from utils import hr_draft_recovery as recovery, approved_hr_kpi_correction as kpis
from .test_hr_kpi_correction import fixture
from .test_profile_self_service import run


def test_recovery_fills_missing_content_without_replacing_new_answers_or_kpis():
    db=fixture();row=db.performance_reviews.docs[0]
    row['self_assessment']={'actuals':{'old':{'actual':5}},'values':[{'score':0,'example':'Old example'}],'accomplishments':['Old achievement'],'support':'Old support'}
    run(kpis.apply(db));row=db.performance_reviews.docs[0]
    row['self_assessment']={'actuals':{'new':{'actual':3}},'values':[{'score':9,'example':''}],'accomplishments':['New achievement'],'support':''}
    result=run(recovery.apply(db))
    assert result['status']=='restored_missing_fields'
    restored=db.performance_reviews.docs[0]['self_assessment']
    assert restored['actuals']=={'new':{'actual':3}}
    assert restored['values']==[{'score':9,'example':'Old example'}]
    assert restored['accomplishments']==['New achievement']
    assert restored['support']=='Old support'
    assert len(db.performance_reviews.docs[0]['section_a_kpis'])==8
    before=deepcopy(db.performance_reviews.docs)
    run(recovery.apply(db));assert db.performance_reviews.docs==before


def test_recovery_never_modifies_submitted_reviews_and_handles_missing_saved_draft():
    db=fixture();run(kpis.apply(db));db.performance_reviews.docs[0]['status']='Self_Submitted'
    before=deepcopy(db.performance_reviews.docs)
    assert run(recovery.apply(db))['submitted_review_preserved']
    assert db.performance_reviews.docs==before
    db=fixture();run(kpis.apply(db));result=run(recovery.apply(db))
    assert not result['backup_draft_present'] and not result['saved_draft_present']


def test_zero_value_is_preserved_and_old_kpi_answers_are_never_remapped():
    result=recovery.restore_missing({'values':[{'score':0,'example':'Current'}],'actuals':{}},{'values':[{'score':10,'example':'Old'}],'actuals':{'old':{'actual':42}}})
    assert result['values'][0]['score']==0 and result['actuals']=={}
