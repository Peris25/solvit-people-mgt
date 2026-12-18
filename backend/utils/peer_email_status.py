"""HR-scoped, read-only replacement email delivery diagnostics."""
from utils import performance_v3 as process,performance_workflows as flow,peer_rounds
from utils.runtime_controls import outbound_email_enabled


async def status(db,user,reference):
    flow.require_hr(user)
    cycle=await process.cycle(db,user,reference);round=await peer_rounds.active(db,user,cycle)
    if not round:flow.fail('No replacement round is active.',409)
    tasks=await db.performance_peer_tasks.find(process.scoped(user,{'round_id':round['id']})).to_list(None)
    current=[task for task in tasks if peer_rounds.effective(task,round)]
    identities=[]
    for task in current:
        review={'id':task['review_id'],'tenant_id':process.tenant_of(user),'cycle_id':cycle['id'],'employee_id':task['employee_id']}
        identities.append(peer_rounds.task_notice(review,task)['_id'])
    notices=await db.notifications.find(process.scoped(user,{'_id':{'$in':identities}}),{'_id':1,'v3_email_pending':1,'v3_email_delivery_state':1}).to_list(None)
    events=['performance-v3:'+str(identity) for identity in identities]
    claims=await db.email_log.find(process.scoped(user,{'delivery_claim':True,'event_key':{'$in':events}}),{'event_key':1,'status':1}).to_list(None)
    counts={'accepted':0,'failed':0,'skipped':0,'processing_or_uncertain':0,'not_attempted':0,'portal_notice_missing':0}
    for identity in identities:
        records=[claim for claim in claims if claim.get('event_key')=='performance-v3:'+str(identity)]
        states={claim.get('status') for claim in records}
        if 'sent' in states:counts['accepted']+=1
        elif 'dispatching' in states or 'uncertain' in states:counts['processing_or_uncertain']+=1
        elif 'failed' in states:counts['failed']+=1
        elif states:counts['skipped']+=1
        elif any(n['_id']==identity for n in notices):counts['not_attempted']+=1
        else:counts['portal_notice_missing']+=1
    config=await db.email_delivery_config.find_one({'tenant_id':process.tenant_of(user)},{'active_mode':1,'production.provider':1,'testing.provider':1}) or {}
    mode=config.get('active_mode') or 'testing'
    return {'round_id':round['id'],'tasks':len(current),'counts':counts,'email_enabled':outbound_email_enabled(),'active_mode':mode,'provider':(config.get(mode) or {}).get('provider','smtp'),
            'message':'Accepted means the original send attempt was accepted by the email service; inbox delivery is not confirmed. Failed emails may have separate provider retries. No reviews or notifications have been recreated.'}
