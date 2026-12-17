from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone, timedelta
from bson import ObjectId
from database import get_db
from utils.auth import get_current_user
import uuid
from utils.legacy_security import module_access, audit, HR
from utils.employee_access import find_linked_record
from utils.employee_integrity import tenant_of, tenant_query, integrity_write, find_employee, employee_key
from utils.solver_access import own_solver, solver_key
from pymongo.errors import DuplicateKeyError

TYPES = {"alignment_fte", "alignment_solver", "engagement_fte", "satisfaction_solver"}

async def eligible(db, user, window):
    module_access(user, "M06")
    if user.get("role") == "solver":
        subject = await own_solver(db, user)
        kind, key = "Solver", solver_key(subject)
    else:
        subject = await find_employee(db, user.get("employee_id"), tenant_of(user))
        kind, key = "FTE", employee_key(subject) if subject else None
    if not subject or subject.get("lifecycle_state") not in {"Active", "Probation", "Onboarding", "On Leave", "On_Leave"}:
        raise HTTPException(403, "An eligible workforce link is required")
    if window.get("survey_type") not in TYPES or window["survey_type"].endswith("solver") != (kind == "Solver"):
        raise HTTPException(403, "Survey is not assigned to this workforce")
    return kind, key


router = APIRouter(prefix="/surveys", tags=["surveys"])

# Approved Solvit Alignment Survey framework supplied on 20 November 2026.
FTE_ALIGNMENT_QUESTIONS = [
    {
        "id": "q1",
        "pillar": 1,
        "text": "My work at Solvit regularly challenges me to grow and develop my skills."
    },
    {
        "id": "q2",
        "pillar": 1,
        "text": "I am trusted to make decisions and take action without unnecessary oversight."
    },
    {
        "id": "q3",
        "pillar": 1,
        "text": "I feel genuinely appreciated for the contribution I make to this team."
    },
    {
        "id": "q4",
        "pillar": 1,
        "text": "Solvit provides a professional, effective, and growth-oriented environment."
    },
    {
        "id": "q5",
        "pillar": 2,
        "text": "I consistently demonstrate Solvit's five non-negotiables in my day-to-day work."
    },
    {
        "id": "q6",
        "pillar": 2,
        "text": "My colleagues consistently demonstrate Solvit's five non-negotiables."
    },
    {
        "id": "q7",
        "pillar": 2,
        "text": "Solvit holds people accountable when the non-negotiables are not upheld."
    },
    {
        "id": "q8",
        "pillar": 2,
        "text": "The values Solvit states publicly are the values Solvit actually lives internally."
    },
    {
        "id": "q9",
        "pillar": 3,
        "text": "My compensation is fair relative to the work I do and the results I deliver."
    },
    {
        "id": "q10",
        "pillar": 3,
        "text": "When I perform well, I am recognised for it in a meaningful and specific way."
    },
    {
        "id": "q11",
        "pillar": 3,
        "text": "The bonus and incentive structure at Solvit motivates me to perform at my best."
    },
    {
        "id": "q12",
        "pillar": 3,
        "text": "Overall, I feel valued and rewarded for my contribution to Solvit."
    }
]

SOLVER_ALIGNMENT_QUESTIONS = [
    {"id": "q1", "pillar": 1, "text": "The work I do as a Solvit Solver challenges me to use my skills fully."},
    {"id": "q2", "pillar": 1, "text": "I feel trusted by Solvit to do my job well without being micromanaged."},
    {"id": "q3", "pillar": 1, "text": "When I do great work, I feel that Solvit notices and appreciates it."},
    {"id": "q4", "pillar": 1, "text": "Being part of the Solvit Solver network helps me grow professionally."},
    {"id": "q5", "pillar": 2, "text": "I try to live the Solvit values in every inspection I do."},
    {"id": "q6", "pillar": 2, "text": "Solvit treats all Solvers fairly and consistently."},
    {"id": "q7", "pillar": 2, "text": "When I raise a concern with Solvit support, it is handled professionally."},
    {"id": "q8", "pillar": 2, "text": "Solvit enforces its standards consistently."},
    {"id": "q9", "pillar": 3, "text": "The payment I receive for each completed inspection feels fair."},
    {"id": "q10", "pillar": 3, "text": "I know how my performance is scored and what I need to do to earn recognition."},
    {"id": "q11", "pillar": 3, "text": "The recognition Solvit gives to top-performing Solvers motivates me."},
    {"id": "q12", "pillar": 3, "text": "If I perform consistently well, I believe Solvit will reward me appropriately."},
]


class SurveyWindowCreate(BaseModel):
    survey_type: str  # alignment_fte, alignment_solver, engagement_fte, satisfaction_solver
    title: str
    open_date: str
    close_date: str


class SurveyResponse(BaseModel):
    survey_window_id: str
    respondent_type: str  # FTE or Solver
    responses: Dict[str, int]  # question_id: score (1-5)
    late_reason: Optional[str] = None


def fmt(doc):
    if not doc:
        return None
    doc["id"] = str(doc["_id"])
    doc["_id"] = str(doc["_id"])
    return doc


def calc_pillar_score(responses: dict, questions: list, pillar: int) -> float:
    pillar_qs = [q["id"] for q in questions if q["pillar"] == pillar]
    scores = [responses.get(qid, 0) for qid in pillar_qs if responses.get(qid)]
    if not scores:
        return 0.0
    return round((sum(scores) / (len(scores) * 5)) * 100, 1)


def survey_today():
    return datetime.now(timezone(timedelta(hours=3))).date()


async def submission_state(db,user,window):
    state={'can_submit':False,'submitted':False,'is_late':False,'late_reason_required':False}
    try:kind,subject=await eligible(db,user,window)
    except HTTPException:return state
    if window.get('performance_workflow_version')==3:
        from utils import performance_v3 as process,performance_v3_alignment as alignment
        try:cycle=await process.cycle(db,user,window['cycle_id'])
        except HTTPException:return state
        person=await find_employee(db,user.get('employee_id'),tenant_of(user))
        participation=await db.performance_reviews.find_one(process.scoped(user,{'cycle_id':cycle['id'],'employee_id':{'$in':process.reference_ids(person)},'workflow_version':3,'status':{'$nin':['Archived','Cancelled']}}))
        if not participation:return state
        state.update(alignment.collection_state(cycle))
        marker=process.key('alignment-answer',tenant_of(user),cycle['id'],subject)
        state['submitted']=bool(await db.survey_responses.find_one({'_id':marker},{'_id':1}))
    else:
        try:
            original=datetime.fromisoformat(window['close_date']).date();opened=datetime.fromisoformat(window['open_date']).date()
        except (KeyError,TypeError,ValueError):return state
        state.update(can_submit=window.get('status')=='Open' and survey_today()>=opened,is_late=survey_today()>original)
        aliases=[str(window.get('id') or window['_id']),str(window['_id'])]
        state['submitted']=bool(await db.survey_responses.find_one({'$and':[tenant_query(tenant_of(user)),{'survey_window_id':{'$in':aliases}},{'$or':[{'respondent_id':user['id']},{'subject_id':subject}]}]},{'_id':1}))
    state['can_submit']=state['can_submit'] and not state['submitted']
    state['late_reason_required']=state['can_submit'] and state['is_late']
    return state


@router.get("/windows")
async def list_survey_windows(request: Request):
    user = await get_current_user(request)
    db = get_db()
    module_access(user, "M06")
    windows = await db.survey_windows.find(tenant_query(tenant_of(user))).sort("open_date", -1).to_list(50)
    visible = []
    for row in windows:
        if user["role"] not in HR:
            try: await eligible(db, user, row)
            except HTTPException: continue
        visible.append({**fmt(dict(row)), **await submission_state(db,user,row)})
    return visible


@router.post("/windows")
async def create_survey_window(sw: SurveyWindowCreate, request: Request):
    user = await get_current_user(request)
    if user["role"] not in ["hr_admin", "hr_manager", "general_manager"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    db = get_db()
    module_access(user, "M06", write=True)
    if sw.survey_type not in TYPES:
        raise HTTPException(422, "Unknown survey type")
    try:
        start = datetime.fromisoformat(sw.open_date).date()
        end = datetime.fromisoformat(sw.close_date).date()
        if start > end: raise ValueError()
    except ValueError:
        raise HTTPException(422, "Valid ordered survey dates are required")
    doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": tenant_of(user),
        **sw.model_dump(),
        "status": "Open",
        "response_count": 0,
        "created_by": user["id"],
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    async with integrity_write(db):
        await audit(db, user, "survey.window.created", doc["id"])
        result = await db.survey_windows.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return doc


@router.post("/launch-quick")
async def launch_quick_survey(request: Request):
    """One-click survey launch — creates the window, fires notifications + emails to target audience.
    Body: { survey_type: 'alignment_fte' | 'alignment_solver' | 'engagement_fte', period_label?: 'Q3 2026' }
    """
    user = await get_current_user(request)
    if user["role"] not in ["hr_admin", "hr_manager", "general_manager"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    body = await request.json()
    module_access(user, "M06", write=True)
    survey_type = body.get("survey_type", "alignment_fte")
    if survey_type not in TYPES:
        raise HTTPException(422, "Unknown survey type")
    period = body.get("period_label") or f"Q{((datetime.now(timezone.utc).month - 1) // 3) + 1} {datetime.now(timezone.utc).year}"

    db = get_db()
    is_solver = survey_type.endswith("solver")
    target_audience = "solver" if is_solver else "FTE"

    today = datetime.now(timezone.utc).date()
    close = today + timedelta(days=14)
    window_doc = {
        "id": str(uuid.uuid4()),
        "tenant_id": tenant_of(user),
        "survey_type": survey_type,
        "title": f"{period} {'Solver' if is_solver else 'FTE'} Alignment Survey",
        "open_date": today.isoformat(),
        "close_date": close.isoformat(),
        "status": "Open",
        "response_count": 0,
        "target_audience": target_audience,
        "created_by": user["id"],
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    async with integrity_write(db):
        await audit(db, user, "survey.window.launched", window_doc["id"])
        await db.survey_windows.insert_one(window_doc)

    # Determine recipients
    if is_solver:
        recipients = await db.solvers.find({"tenant_id": tenant_of(user), "lifecycle_state": "Active"}, {"_id": 0, "id": 1, "full_name": 1, "phone_number": 1}).to_list(500)
        recipient_emails = []
    else:
        active_states = ["Active", "Probation", "Onboarding", "On_Leave"]
        recipients = await db.employees.find({"tenant_id": tenant_of(user), "lifecycle_state": {"$in": active_states}}, {"_id": 0, "id": 1, "full_name": 1, "work_email": 1}).to_list(500)
        recipient_emails = [r.get("work_email") for r in recipients if r.get("work_email")]

    # Fire in-app notifications
    notif_docs = []
    for r in recipients:
        notif_docs.append({
            "id": str(uuid.uuid4()),
            "tenant_id": tenant_of(user),
            "recipient_id": r.get("id"),
            "recipient_role": "employee" if not is_solver else "solver",
            "category": "Survey",
            "title": f"[{period}] {window_doc['title']}",
            "message": f"Your {period} alignment survey is now open. Please respond by {close.strftime('%d %b %Y')}. It takes 5 minutes.",
            "data": {"survey_window_id": window_doc["id"], "survey_type": survey_type},
            "is_read": False,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
    if notif_docs:
        await db.notifications.insert_many(notif_docs)

    # Fire emails (best-effort — silent if provider not configured)
    email_results = {"sent": 0, "skipped": 0, "failed": 0}
    if recipient_emails:
        try:
            from utils.email_service import send_email, EmailDeliveryError
            for email in recipient_emails:
                try:
                    res = await send_email(
                        db, email,
                        subject=f"[Solvit] {period} Alignment Survey is now open",
                        html=f"""
                        <p>Hi,</p>
                        <p>Your <strong>{period}</strong> alignment survey is now open.</p>
                        <p>It takes about 5 minutes and is fully confidential. Please respond by <strong>{close.strftime('%d %b %Y')}</strong>.</p>
                        <p><a href='https://solvit-people-mgmt.preview.emergentagent.com/surveys'>Take the survey →</a></p>
                        <p style='color:#525252;font-size:12px'>Solvit People Platform</p>
                        """
                    )
                    if res.get("status") == "sent":
                        email_results["sent"] += 1
                    else:
                        email_results["skipped"] += 1
                except EmailDeliveryError:
                    email_results["failed"] += 1
        except Exception:
            pass

    return {
        "status": "success",
        "survey_window": {"id": window_doc["id"], "title": window_doc["title"], "open_date": window_doc["open_date"], "close_date": window_doc["close_date"]},
        "recipients": len(recipients),
        "notifications_sent": len(notif_docs),
        "emails": email_results,
        "period": period
    }


@router.get("/questions/{survey_type}")
async def get_survey_questions(survey_type: str, request: Request):
    user = await get_current_user(request)
    module_access(user, "M06")
    survey_type = {"FTE": "alignment_fte", "Solver": "alignment_solver"}.get(survey_type, survey_type)
    if survey_type not in TYPES:
        raise HTTPException(422, "Unknown survey type")
    if survey_type in ["alignment_solver", "satisfaction_solver"]:
        return {"questions": SOLVER_ALIGNMENT_QUESTIONS, "survey_type": survey_type}
    return {"questions": FTE_ALIGNMENT_QUESTIONS, "survey_type": survey_type}


@router.get('/windows/{window_id}/completion')
async def survey_completion(window_id: str, request: Request):
    from utils.survey_completion import pending
    return await pending(get_db(),await get_current_user(request),window_id)


@router.post("/respond")
async def submit_response(resp: SurveyResponse, request: Request):
    user = await get_current_user(request)
    db = get_db()
    window = await find_linked_record(db.survey_windows, resp.survey_window_id, user)
    if window.get('performance_workflow_version') == 3:
        from utils.performance_v3_alignment import submit
        async with integrity_write(db):
            return await submit(db, user, window['cycle_id'], resp.responses, resp.late_reason)
    kind, subject = await eligible(db, user, window)
    if resp.respondent_type != kind:
        raise HTTPException(403, "Respondent identity is server-owned")
    try:
        today = survey_today()
        opened = datetime.fromisoformat(window["open_date"]).date()
        closed = datetime.fromisoformat(window["close_date"]).date()
        if window.get("status") != "Open" or today < opened: raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise HTTPException(409, "Survey is not open for responses")
    reason=None
    if today>closed:
        if not isinstance(resp.late_reason,str) or not resp.late_reason.strip() or len(resp.late_reason)>4000:
            raise HTTPException(422,'Enter a reason for submitting this survey late (up to 4,000 characters).')
        reason=resp.late_reason.strip()
    questions = SOLVER_ALIGNMENT_QUESTIONS if kind == "Solver" else FTE_ALIGNMENT_QUESTIONS
    if set(resp.responses) != {q["id"] for q in questions} or any(type(v) is not int or not 1 <= v <= 5 for v in resp.responses.values()):
        raise HTTPException(422, "Provide one score from 1 to 5 for every question")
    canonical = str(window.get("id") or window["_id"])
    aliases = [canonical, str(window["_id"])]
    p1, p2, p3 = [calc_pillar_score(resp.responses, questions, pillar) for pillar in (1, 2, 3)]
    overall = round((p1 + p2 + p3) / 3, 1)
    import hashlib
    key = hashlib.sha256(f"{tenant_of(user)}:{window['_id']}:{kind}:{subject}".encode()).hexdigest()
    doc = {"_id": "survey:" + key, "id": str(uuid.uuid4()), "tenant_id": tenant_of(user),
        "survey_window_id": canonical, "respondent_type": kind, "respondent_id": user["id"],
        "subject_id": subject, "line_manager_id": (await find_employee(db, subject, tenant_of(user)) or {}).get("line_manager_id") if kind == "FTE" else None,
        "responses_json": resp.responses, "pillar_1_score": p1, "pillar_2_score": p2, "pillar_3_score": p3,
        "overall_alignment_score": overall, "submitted_at": datetime.now(timezone.utc).isoformat()}
    async with integrity_write(db):
        duplicate = {"$and": [tenant_query(tenant_of(user)), {"survey_window_id": {"$in": aliases}},
            {"$or": [{"respondent_id": user["id"]}, {"subject_id": subject}]}]}
        if await db.survey_responses.find_one(duplicate):
            raise HTTPException(409, "Survey response already recorded")
        if reason:
            await db.audit_logs.insert_one({'tenant_id':tenant_of(user),'actor_id':user['id'],'event':'survey.response.late','entity_id':canonical,
                'timestamp':datetime.now(timezone.utc).isoformat(),'metadata':{'reason':reason,'original_due_on':window['close_date']}})
        await audit(db, user, "survey.response.submitted", doc["id"])
        try: await db.survey_responses.insert_one(doc)
        except DuplicateKeyError: raise HTTPException(409, "Survey response already recorded")
        # Count is a cache; aggregate reporting derives from actual response rows.
        count = await db.survey_responses.count_documents({"$and": [tenant_query(tenant_of(user)), {"survey_window_id": {"$in": aliases}}]})
        await db.survey_windows.update_one({"_id": window["_id"]}, {"$set": {"response_count": count}})
    return {"message": "Response submitted", "overall_score": overall}


@router.get("/results/{window_id}")
async def get_survey_results(window_id: str, request: Request):
    user = await get_current_user(request)
    if user["role"] not in ["hr_admin", "hr_manager", "general_manager", "executive"]:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    db = get_db()
    module_access(user, "M06")
    window = await find_linked_record(db.survey_windows, window_id, user)
    responses = await db.survey_responses.find({"$and": [tenant_query(tenant_of(user)), {"survey_window_id": {"$in": [str(window.get("id") or window["_id"]), str(window["_id"])]}}]}).to_list(500)
    if not responses:
        return {"window_id": window_id, "response_count": 0, "overall": 0, "pillar_1": 0, "pillar_2": 0, "pillar_3": 0}

    avg_p1 = round(sum(r.get("pillar_1_score", 0) for r in responses) / len(responses), 1)
    avg_p2 = round(sum(r.get("pillar_2_score", 0) for r in responses) / len(responses), 1)
    avg_p3 = round(sum(r.get("pillar_3_score", 0) for r in responses) / len(responses), 1)
    avg_overall = round(sum(r.get("overall_alignment_score", 0) for r in responses) / len(responses), 1)

    return {
        "window_id": window_id,
        "response_count": len(responses),
        "overall": avg_overall,
        "pillar_1": avg_p1,
        "pillar_2": avg_p2,
        "pillar_3": avg_p3,
        "pillar_labels": ["Environment", "Values", "Rewards"]
    }
