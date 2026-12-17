from unittest.mock import AsyncMock,patch
from routes import surveys
from utils import performance_v3_alignment as alignment
from .test_profile_self_service import run,fixture
from .integrity_fakes import Collection
from bson import ObjectId


def test_general_survey_route_passes_late_reason_to_performance_alignment():
    db,users=fixture();db.survey_windows=Collection([{'_id':ObjectId(),'id':'survey','tenant_id':'solvit','performance_workflow_version':3,'cycle_id':'cycle'}])
    body=surveys.SurveyResponse(survey_window_id='survey',respondent_type='FTE',responses={'q1':4},late_reason='Approved delayed completion')
    with patch.object(surveys,'get_db',return_value=db),patch.object(surveys,'get_current_user',AsyncMock(return_value=users['staff'])),patch.object(alignment,'submit',AsyncMock(return_value={'status':'Submitted'})) as submit:
        assert run(surveys.submit_response(body,None))['status']=='Submitted'
        submit.assert_awaited_once_with(db,users['staff'],'cycle',{'q1':4},'Approved delayed completion')
