from copy import deepcopy
from io import BytesIO
from unittest.mock import patch,AsyncMock
import pytest
from fastapi import HTTPException
from pypdf import PdfReader
from routes import performance
from utils.performance_pdf import render
from .test_performance_v3_end_to_end import ready_for_hr
from .test_profile_self_service import run


def test_manager_download_is_pdf_and_hides_unreleased_peer_and_hr_results():
    db,users,cycle,row=ready_for_hr()
    row.update(peer_summary={'response_count':4,'averages':[9]*5,'comments':['PRIVATE PEER COMMENT']},hr_summary='PRIVATE HR SUMMARY',overall_score=1.234)
    before=deepcopy(row)
    with patch.object(performance,'get_db',return_value=db),patch.object(performance,'get_current_user',AsyncMock(return_value=users['manager'])):
        response=run(performance.download_review_pdf(row['id'],None))
    assert response.media_type=='application/pdf' and response.body.startswith(b'%PDF')
    assert 'attachment;' in response.headers['content-disposition'] and response.headers['cache-control']=='no-store'
    text=' '.join(page.extract_text() for page in PdfReader(BytesIO(response.body)).pages)
    assert 'Performance review' in text and 'Manager score' in text and 'Employee self-score' in text
    assert 'PRIVATE PEER COMMENT' not in text and 'PRIVATE HR SUMMARY' not in text and '1.234' not in text
    assert row==before and any(a.get('event')=='performance.pdf.downloaded' for a in db.audit_logs.docs)


def test_unrelated_employee_cannot_download_review():
    db,users,cycle,row=ready_for_hr()
    with patch.object(performance,'get_db',return_value=db),patch.object(performance,'get_current_user',AsyncMock(return_value=users['other'])):
        with pytest.raises(HTTPException):run(performance.download_review_pdf(row['id'],None))


def sample():
    return {'employee_name':'Synthetic Employee','role_title':'Account Manager','cycle_type':'Year_End','cycle_year':2026,'status':'Completed','scores_released':True,
      'overall_score':1.75,'section_a_kpis':[{'id':'kpi','objective':'Client retention','metric':'Share of retained clients','target':'95%','weight':100}],
      'self_assessment':{'actuals':{'kpi':{'actual':94,'self_score':1.5,'evidence':'Client records verified'}},'values':[{'score':8,'example':'Supported the team'}]*5,'accomplishments':['Retained key accounts']},
      'manager_assessment':{'actuals':{'kpi':{'manager_actual':93,'score':2,'comment':('Detailed evidence & <literal> text. '*100)+'FINAL COMMENT'}},'summary':'Manager conclusion'},
      'peer_summary':{'response_count':4,'averages':[8]*5,'strengthens_team':['Supports colleagues'],'retention_average':10,'reviewer_name':'NEVER EXPORT IDENTITY'},
      'manager_due_on':'2026-12-06','review_due_on':'2026-12-20'}


def test_multpage_pdf_preserves_long_comments_and_escapes_markup_without_retention_or_identity():
    data=render(sample());reader=PdfReader(BytesIO(data));text=' '.join(page.extract_text() for page in reader.pages)
    assert len(reader.pages)>1 and 'FINAL COMMENT' in text and '<literal>' in text
    assert 'NEVER EXPORT IDENTITY' not in text and 'retention_average' not in text
    assert 'Supports colleagues' in text


def test_probation_pdf_includes_monthly_actuals_values_and_recommendation():
    row=sample();row.update(cycle_type='Probation',review_month=3,manager_assessment={'kpis':{'kpi':{'m2':'Month two work','m3':'Month three work','combined_actual':95,'score':1.5,'evidence':'Verified records'}},'values':[{'score':1.5,'evidence':'Observed behaviour'}]*5,'recommendation':'Confirm employment'})
    text=' '.join(page.extract_text() for page in PdfReader(BytesIO(render(row))).pages)
    for expected in ('Month two work','Month three work','Observed behaviour','Confirm employment'):assert expected in text
