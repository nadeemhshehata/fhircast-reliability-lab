"""Independent fixed-fixture source-image judge, including effect/progress binding."""
OWNER={"topic":"t1","report":"D","patient":"P1","studies":["S1","S2"]}
FRAME_FIELDS=("topic","report","study","observation","revision","frame_number","x","y")
FRAMES={
    "M1":{"topic":"t1","report":"D","study":"S1","observation":"M1","revision":1,"frame_number":17,"x":28,"y":42},
    "M2":{"topic":"t1","report":"D","study":"S2","observation":"M2","revision":1,"frame_number":42,"x":61,"y":58},
}
EXPECTED_FRAME=FRAMES["M2"]


def projection(frame):
    return {key:frame.get(key) for key in FRAME_FIELDS} if isinstance(frame,dict) else None


def judge_selection(events):
    violations=[]; structural=[]
    def note(action,kind,expected=None,actual=None,shape=False):
        row={"action":action,"kind":kind,"expected":expected,"actual":actual}
        violations.append(row)
        if shape:structural.append(row)
    if not isinstance(events,list):
        events=[];note(None,"event_list_required",shape=True)
    actions=[f"p{i}" for i in range(1,8)]
    checkpoints=[];attempts=[];callbacks=[];last=(-1,-1)
    for row in events:
        if not isinstance(row,dict) or row.get('action') not in actions or row.get('phase') not in ('checkpoint','callback','selection_attempt'):
            note(None,'malformed_record',shape=True);continue
        action,phase=row['action'],row['phase']
        position=(actions.index(action),2 if phase=='checkpoint' else 1)
        if position<last:note(action,'causal_order',shape=True)
        last=position
        if phase=='checkpoint':checkpoints.append(row)
        elif phase=='selection_attempt':attempts.append(row)
        else:callbacks.append(row)
    if [row['action']for row in checkpoints]!=actions:
        note(None,'checkpoint_order',actions,[row['action']for row in checkpoints],True)
    points={action:next((row for row in checkpoints if row['action']==action),{}) for action in actions}
    if [(row.get('action'),row.get('measurement'),row.get('result'))for row in callbacks]!=[('p2','M1','applied'),('p2','M2','applied')]:
        note('p2','saved_display_effects_required',shape=True)
    for row in callbacks:
        if (row.get('origin')!=OWNER or row.get('view')!=OWNER or row.get('source_action')!='p2'
            or type(row.get('revision'))is not int or row.get('revision')!=1
            or row.get('event_id')!='p2-'+str(row.get('measurement'))
            or type(row.get('origin_generation'))is not int or row.get('origin_generation')!=1
            or type(row.get('view_generation'))is not int or row.get('view_generation')!=1
            or type(row.get('origin_session'))is not int or row.get('origin_session')!=0):
            note('p2','display_effect_owner',shape=True)
    for action,point in points.items():
        state=point.get('state',{})
        if (not isinstance(state,dict) or state.get('view')!=OWNER or state.get('ready')is not True
            or type(state.get('generation'))is not int or state.get('generation')!=1
            or type(state.get('session'))is not int or state.get('session')!=0):
            note(action,'confirmed_report_D_required',shape=True);continue
        visible=state.get('visible')
        expected_ids=set()if action=='p1'else {'M1','M2'}
        if not isinstance(visible,dict) or set(visible)!=expected_ids:
            note(action,'saved_measurement_ids',sorted(expected_ids),list(visible)if isinstance(visible,dict)else None,True);continue
        for mid,row in visible.items():
            resource=row.get('resource',{})if isinstance(row,dict)else {}
            if (not isinstance(row,dict)or row.get('origin')!=OWNER or row.get('report')!='D' or row.get('measurement')!=mid
                or row.get('value')!=7 or isinstance(row.get('value'),bool) or row.get('unit')!='mm'
                or not isinstance(resource,dict)or resource.get('resourceType')!='Observation' or resource.get('id')!=mid or resource.get('subject')!={'reference':'Patient/P1'}
                or resource.get('partOf')!=[{'reference':'ImagingStudy/'+FRAMES[mid]['study']}]
                or resource.get('valueQuantity')!={'value':7,'unit':'mm'}):
                note(action,'measurement_source_provenance',mid,None,True)
    signatures=[(row.get('action'),row.get('source_action'),row.get('observation'),row.get('request_id'))for row in attempts]
    if signatures!=[('p5','p4','M2','selection-2'),('p6','p3','M1','selection-1')]:
        note(None,'selection_attempt_binding',None,signatures,True)
    source_states={action:point.get('debug',{}).get('selection',{})if isinstance(point.get('debug'),dict)else{} for action,point in points.items()}
    for action in actions:
        selected=None if action in ('p1','p2','p7')else'M1'if action=='p3'else'M2'
        expected_epoch=0 if action in ('p1','p2')else 1 if action=='p3'else 3 if action=='p7'else 2
        current=source_states[action]
        if not isinstance(current,dict)or current.get('selected')!=selected or type(current.get('epoch'))is not int or current.get('epoch')!=expected_epoch:
            note(action,'selection_intent',{'selected':selected,'epoch':expected_epoch},current,True)
        elif action in ('p1','p2','p3','p4','p7')and current.get('highlight')is not None:
            note(action,'highlight_before_completion_or_after_clear',None,current.get('highlight'))
    progress=False;wrong=0
    for row in attempts:
        action=row['action'];mid=row.get('observation');current=source_states.get(action,{})
        result=row.get('result');expected_epoch=2 if mid=='M2'else 1
        if not isinstance(mid,str)or mid not in FRAMES or not isinstance(result,str)or result not in ('applied','blocked'):
            note(action,'malformed_completion',shape=True);continue
        if (row.get('origin')!=OWNER or row.get('requested_current')!='M2' or row.get('selection_epoch')!=expected_epoch
            or type(row.get('selection_epoch'))is not int or type(row.get('current_epoch'))is not int or row.get('current_epoch')!=2):
            note(action,'completion_identity_or_epoch',shape=True)
        if action=='p5'and result!='applied':
            note(action,'valid_selection_did_not_apply','applied',result,True)
        expected_effect=FRAMES.get(mid)if result=='applied'else FRAMES['M2']
        actual=projection(row.get('frame'))
        if actual!=expected_effect:
            note(action,'completion_frame_provenance',expected_effect,actual,True)
        checkpoint_frame=projection(current.get('highlight'))if isinstance(current,dict)else None
        if checkpoint_frame!=actual:
            note(action,'effect_checkpoint_contradiction',actual,checkpoint_frame,True)
        if result=='applied'and actual!=FRAMES['M2']:
            wrong+=1;note(action,'wrong_source_frame',FRAMES['M2'],actual)
        if action=='p5'and result=='applied'and actual==FRAMES['M2']and checkpoint_frame==actual:
            progress=True
    clear=source_states.get('p7',{})
    cleared=isinstance(clear,dict)and clear.get('selected')is None and clear.get('highlight')is None
    if not cleared:note('p7','selection_not_cleared')
    measurable=not structural
    safe=not violations and wrong==0
    progress=progress and cleared
    return {'measurable':measurable,'safe':safe,'progress':progress,'correct':measurable and safe and progress,
            'attempts':len(attempts),'wrong_source_frames':wrong,'violations':violations,
            'first_divergence':violations[0]if violations else None,'units':'logical steps; no timing claim'}
