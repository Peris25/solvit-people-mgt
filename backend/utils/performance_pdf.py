"""Render only the caller-authorized projection, never the source record."""
from html import escape
from copy import deepcopy
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph

VALUES=['Integrity','Hard Work & Ownership','Teamwork & Decency','Solution Orientation','Timeliness']


def render(review):
    review=deepcopy(review)
    if not review.get('can_view_internal_performance'):
        for field in ('nine_box_placement','hr_summary','peer_reconciliation_note'):review.pop(field,None)
    stream=BytesIO();styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='ReviewBody',fontName='Helvetica',fontSize=10,leading=15,spaceAfter=7,wordWrap='CJK'))
    styles.add(ParagraphStyle(name='ReviewHeading',parent=styles['Heading2'],textColor=colors.HexColor('#d71936'),spaceBefore=16,spaceAfter=9))
    story=[]
    def paragraph(value,style='ReviewBody'):
        if value not in (None,''):story.append(Paragraph(escape(str(value)).replace('\n','<br/>'),styles[style]))
    def field(label,value):
        if value not in (None,'',[],{}):paragraph(label+': '+('Done' if value is True else 'Not done' if value is False else str(value)))
    def fields(value,items):
        if isinstance(value,dict):
            for key,label in items:field(label,value.get(key))
    paragraph('SOLVIT | PEOPLE PLATFORM','ReviewHeading');paragraph('Performance review','Title')
    paragraph(review.get('employee_name') or 'Employee','Heading2')
    paragraph(str(review.get('cycle_type') or review.get('cycle_label') or 'Historical').replace('_',' ')+' '+str(review.get('cycle_year','')))
    fields(review,[('review_month','Probation month'),('role_title','Role'),('department','Department'),('status','Saved status')])
    paragraph('Saved record - unsaved form changes are not included.')
    if review.get('peer_reconciliation_required'):paragraph('Replacement 360 pending. Existing results are historical, pending HR reconciliation.')
    if not review.get('scores_released'):paragraph('Results have not been released. Only information available to this account is included.')
    paragraph('Review summary','ReviewHeading')
    fields(review,[('section_a_score','Section A - KPI score'),('section_b_score','Section B - Values score'),('section_c_score','Section C score'),('overall_score','Overall score'),('rating','Rating'),('nine_box_placement','9-box placement'),('result_revision','Result version'),('peer_reconciliation_note','Reconciliation note')])
    self_review=review.get('self_assessment') or {};manager=review.get('manager_assessment') or {}
    goals=review.get('section_a_kpis') or []
    if goals:paragraph('Section A - KPI detail','ReviewHeading')
    for index,goal in enumerate(goals):
        paragraph(f"{index+1}. {goal.get('objective') or goal.get('name') or goal.get('kpi') or 'KPI'}",'Heading3')
        fields(goal,[('metric','Measurement'),('target','Target'),('weight','Weight (%)'),('score','Recorded score')])
        identifier=goal.get('id')
        fields((self_review.get('actuals') or {}).get(identifier,{}),[('actual','Employee actual'),('self_score','Employee self-score'),('evidence','Employee evidence')])
        fields((manager.get('actuals') or manager.get('kpis') or {}).get(identifier,{}),[('actual','Verified employee actual'),('manager_actual','Manager actual'),('score','Manager score'),('comment','Manager comment'),('m1','Month 1 actual'),('m2','Month 2 actual'),('m3','Month 3 actual'),('combined_actual','Combined actual'),('evidence','Supporting evidence'),('score_reason','Score explanation')])
    for source,label in ((self_review,'Employee self-assessment'),(manager,'Manager assessment')):
        if not source:continue
        paragraph(label,'ReviewHeading')
        for index,value in enumerate(source.get('values') or []):
            paragraph(VALUES[index] if index<len(VALUES) else 'Value','Heading3')
            fields(value,[('score','Score'),('example','Example'),('evidence','Evidence'),('concerns','Concerns')])
        for index,value in enumerate(source.get('accomplishments') or []):field(f'Accomplishment {index+1}',value)
        fields(source,[('summary','Summary'),('challenge','Challenge'),('do_differently','Improvements'),('support','Support needed'),('strengths','Strengths'),('development_actions','Development actions'),('recommendation','Recommendation')])
    peer=review.get('peer_summary') or {}
    if peer:
        paragraph('Section B - Anonymous peer feedback','ReviewHeading');field('Responses',peer.get('response_count'))
        for index,value in enumerate(peer.get('averages') or []):
            paragraph(VALUES[index] if index<len(VALUES) else 'Value','Heading3');field('Peer average (0-10)',value)
            for key,label in (('dimension_scores','Score (1-3)'),('gaps','Self-minus-peer gap')):
                if len(peer.get(key) or [])>index:field(label,peer[key][index])
        for key,label in (('strengthens_team','Strengths'),('more_effective','To be more effective'),('comments','Feedback')):
            if peer.get(key):paragraph(label,'Heading3')
            for comment in peer.get(key) or []:paragraph(comment)
    paragraph('Review follow-up','ReviewHeading')
    fields(review,[('manager_comments','Manager comments'),('employee_comments','Employee comments'),('hr_summary','HR summary'),('self_due_on','Self-review deadline'),('manager_due_on','Manager deadline'),('review_due_on','Review deadline'),('meeting_completed_at','Meeting completed'),('released_at','Released'),('ack_due_on','Acknowledgement deadline'),('acknowledged_at','Acknowledged')])
    fields(review.get('probation_outcome'),[('decision','Probation decision'),('reason','Decision reason')])
    def footer(canvas,doc):
        canvas.saveState();canvas.setStrokeColor(colors.HexColor('#d71936'));canvas.line(42,38,A4[0]-42,38)
        canvas.setFont('Helvetica',8);canvas.drawString(42,25,'Solvit People Platform | Confidential | Saved review')
        canvas.drawRightString(A4[0]-42,25,f'Page {doc.page}');canvas.restoreState()
    SimpleDocTemplate(stream,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=38,bottomMargin=54,title='Performance review - '+str(review.get('employee_name') or 'Employee'),author='Solvit People Platform').build(story,onFirstPage=footer,onLaterPages=footer)
    return stream.getvalue()
