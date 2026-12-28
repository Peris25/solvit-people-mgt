from copy import deepcopy
from utils.performance_result_copy import for_recipient
from utils.notification_centre import category_of
from .test_performance_email_body import fixture
from .test_profile_self_service import run

def test_published_own_results_have_specific_approved_copy_without_changing_records():
 db,review,notice=fixture('released')
 review.update(released_at='2026-12-22T10:00:00Z',released_by='hr',status='Completed')
 before=deepcopy(review)
 copy=run(for_recipient(db,notice,'staff'))
 assert copy['title']=='Your Year End 2026 performance review results are ready'
 assert copy['link_label']=='View my results'
 assert 'scores and manager feedback' in copy['message'] and 'acknowledge' in copy['message']
 assert run(for_recipient(db,notice,'manager')) is None
 review.pop('released_by')
 assert run(for_recipient(db,notice,'staff')) is None
 review['released_by']='hr'
 assert review==before

def test_performance_routing_overrides_mislabelled_recognition_but_real_recognition_stays_separate():
 db,review,notice=fixture('released');notice['category']='Recognition'
 assert category_of(notice)=='Performance'
 assert category_of({'category':'Recognition','data':{'employee_id':'staff'}})=='Recognition'
 notice['data']['performance_event']='opened'
 assert run(for_recipient(db,notice,'staff')) is None
