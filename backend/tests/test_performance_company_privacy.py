from copy import deepcopy
from io import BytesIO
import pytest
from fastapi import HTTPException
from pypdf import PdfReader
from utils import performance_v3 as process,performance_company as company
from utils.performance_pdf import render
from .test_performance_v3_end_to_end import ready_for_hr
from .test_profile_self_service import run

def fixture():
 db,users,cycle,row=ready_for_hr()
 row.update(status='Completed',released_at='2026-12-20T10:00:00+00:00',released_by='synthetic-hr',overall_score=2.27,rating='Below',nine_box_placement='Exit_Track',section_b_score=2.0,peer_summary={'response_count':3,'score':2.0,'averages':[8]*5,'retention_average':5},hr_summary='PRIVATE INTERNAL DECISION',outcomes=[{'key':'development','title':'INTERNAL EXIT FOLLOW-UP'}])
 employee=next(e for e in db.employees.docs if e['id']=='staff')
 return db,users,cycle,row,employee

@pytest.mark.parametrize('actor',['staff','manager'])
def test_employee_and_manager_released_projections_hide_internal_decisions_and_pdf(actor):
 db,users,cycle,row,employee=fixture();before=deepcopy(row)
 visible=process.projection(row,users[actor],employee)
 assert visible['overall_score']==2.27 and not visible['can_view_internal_performance']
 assert 'nine_box_placement' not in visible and 'hr_summary' not in visible and not visible['outcomes']
 text=' '.join(p.extract_text() for p in PdfReader(BytesIO(render(visible))).pages)
 assert 'Exit_Track' not in text and 'PRIVATE INTERNAL DECISION' not in text and 'INTERNAL EXIT FOLLOW-UP' not in text
 assert row==before

def test_company_oversight_is_read_only_and_executive_sees_company_records():
 db,users,cycle,row,employee=fixture();executive={**users['manager'],'role':'executive'}
 listing=run(company.overview(db,executive,cycle['id']))
 target=next(r for r in listing['reviews'] if r['id']==row['id'])
 assert target['nine_box_placement']=='Exit_Track'
 detail=run(company.detail(db,executive,row['id']))
 assert detail['company_readonly'] and detail['nine_box_placement']=='Exit_Track'
 assert not any(detail[k] for k in ('can_manage','can_hr_review','can_self_assess','can_delete'))
 assert 'retention_average' not in detail.get('peer_summary',{})
 for role in ('staff','manager','other'):
  with pytest.raises(HTTPException):run(company.overview(db,users[role]))

def test_talent_density_exposes_partial_coverage_without_publishing_incomplete_company_total():
 db,users,cycle,row,employee=fixture();executive={**users['manager'],'role':'executive'}
 cycle['alignment_collection_closed_at']='2026-12-20T10:00:00+00:00'
 db.survey_responses.docs=[{'tenant_id':'solvit','cycle_id':cycle['id'],'performance_workflow_version':3,'overall_alignment_score':80} for _ in range(3)]
 result=run(company.density(db,executive,cycle))
 assert result['score_pct'] is None and result['coverage']['released']==1 and result['coverage']['eligible']>1
 assert result['components']=={'primary_stars_core_pct':0.0,'secondary_values_avg_pct':50.0,'alignment_survey_pct':80.0}
 assert result['missing'] and result['missing_reasons']
 db.survey_responses.docs.pop()
 result=run(company.density(db,executive,cycle))
 assert result['components']['alignment_survey_pct'] is None
 assert 'at least three' in ' '.join(result['missing_reasons']).lower()


def test_hr_own_internal_placement_remains_private_and_executive_can_read_non_team_review():
 db,users,cycle,row,employee=fixture()
 own_hr={**users['staff'],'role':'hr_admin'}
 visible=process.projection(row,own_hr,employee)
 assert not visible['can_view_internal_performance'] and 'nine_box_placement' not in visible
 executive={**users['manager'],'role':'executive'}
 other=db.performance_reviews.docs[1]
 detail=run(company.detail(db,executive,other['id']))
 assert detail['id']==other['id'] and detail['company_readonly'] and not detail['can_manage']
 with pytest.raises(HTTPException):run(company.detail(db,users['other'],row['id']))


def test_complete_company_coverage_uses_the_approved_composite_without_inventing_inputs():
 db,users,cycle,row,employee=fixture();executive={**users['manager'],'role':'executive'}
 cycle['alignment_collection_closed_at']='2026-12-20T10:00:00+00:00'
 eligible=[p for p in db.employees.docs if process.enabled(p) and process.fte(p)]
 db.performance_reviews.docs=[{**deepcopy(row),'_id':process.key('complete-review',p['id']),'id':'complete-'+p['id'],'employee_id':p['id'],'nine_box_placement':'Core_Contributor','section_b_score':1.8,'peer_reconciliation_required':False} for p in eligible]
 db.survey_responses.docs=[{'tenant_id':'solvit','cycle_id':cycle['id'],'performance_workflow_version':3,'overall_alignment_score':80} for _ in range(3)]
 result=run(company.density(db,executive,cycle))
 assert result['score_pct']==84.0 and result['coverage']['complete'] and not result['missing']
 assert result['components']['secondary_values_avg_pct']==60.0


def test_executive_matrix_is_read_only_and_employee_matrix_is_forbidden():
 from unittest.mock import patch
 from routes import performance
 db,users,cycle,row,employee=fixture()
 before=deepcopy(db.performance_reviews.docs)
 executive={**users['manager'],'role':'executive'}
 with patch.object(performance,'get_db',return_value=db),patch.object(performance,'get_current_user',return_value=executive):
  matrix=run(performance.get_nine_box_matrix(None,2026))
  assert any(r['employee_id']=='staff' for r in matrix['Exit_Track'])
  with pytest.raises(HTTPException):run(performance.update_nine_box_placement('staff',None))
 with patch.object(performance,'get_db',return_value=db),patch.object(performance,'get_current_user',return_value=users['staff']):
  with pytest.raises(HTTPException):run(performance.get_nine_box_matrix(None,2026))
 assert db.performance_reviews.docs==before


def test_open_alignment_uses_linked_survey_results_without_exposing_answers():
 db,users,cycle,row,employee=fixture();executive={**users['manager'],'role':'executive'}
 cycle.pop('alignment_collection_closed_at',None);cycle['alignment_window_id']='linked-window'
 db.survey_responses.docs=[{'tenant_id':'solvit','survey_window_id':'linked-window','overall_alignment_score':80.1,'pillar_1_score':81.3,'pillar_2_score':84.3,'pillar_3_score':74.7,'respondent_id':'private'} for _ in range(3)]
 db.survey_responses.docs.append({'tenant_id':'other-tenant','survey_window_id':'linked-window','overall_alignment_score':0})
 before=deepcopy(db.survey_responses.docs)
 result=run(company.density(db,executive,cycle))
 assert result['components']['alignment_survey_pct']==80.1
 assert result['alignment']=={'response_count':3,'provisional':True,'pillars':{'Environment':81.3,'Values Alignment':84.3,'Rewards & Recognition':74.7}}
 assert result['score_pct'] is None and 'respondent_id' not in str(result)
 assert db.survey_responses.docs==before
 db.survey_responses.docs.pop(0)
 assert run(company.density(db,executive,cycle))['components']['alignment_survey_pct'] is None
