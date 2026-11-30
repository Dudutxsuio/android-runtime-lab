#!/usr/bin/env python3
"""Bounded post-boot observation on a disposable emulator. No raw dumps."""
import json,re,time,concurrent.futures
import focus_probe as base
COMMANDS={**base.COMMANDS,'display':['shell','dumpsys','display'], 'provisioned':['shell','settings','get','global','device_provisioned'],'setup':['shell','settings','--user','current','get','secure','user_setup_complete']}
STATES='ON|OFF|DOZE|DOZE_SUSPEND|ON_SUSPEND|VR|UNKNOWN'
GROUPS={'com.android.settings':'settings','com.google.android.setupwizard':'setup_wizard','com.android.setupwizard':'setup_wizard','com.android.provision':'provisioning','com.android.managedprovisioning':'managed_provisioning','com.android.launcher3':'launcher','com.google.android.apps.nexuslauncher':'launcher','com.android.systemui':'system_ui','android':'system','com.google.android.gms':'play_services','com.android.permissioncontroller':'permission_controller','com.google.android.permissioncontroller':'permission_controller'}
COMP=re.compile(r'(?<![\w.])([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)/[A-Za-z0-9_.$]+')
def categorical(values):
    out=[]
    for v in values:
        if v.strip() in ('null','none'): out.append('none');continue
        pkgs=COMP.findall(v)
        out.extend(GROUPS.get(p,'other_unclassified') for p in pkgs)
        if not pkgs:out.append('unknown')
    return base.consensus(out)
def state(data,key):
    d=data[key];v=d['text'].strip()
    return v if d['rc']==0 and v in ('0','1') else 'unknown'
def screen_state(power,display):
    # On a single-display fixture, multiple contradictory controller observations fail closed.
    # mScreenState is requested; mActualState is the controller's applied state, not pixel proof.
    actual=[]; desired=[]; change=[]
    for text in (power,display):
        actual+=re.findall(r'^\s*mActualState\s*=\s*('+STATES+r')\s*$',text,re.M)
        desired+=re.findall(r'^\s*mScreenState\s*=\s*('+STATES+r')\s*$',text,re.M)
        change+=re.findall(r'^\s*mStateChangeInProgress\s*=\s*(true|false)\s*$',text,re.M)
    a=base.consensus(actual);d=base.consensus(desired);c=base.consensus(change)
    if 'conflict' in (a,d,c):s='conflict'
    elif a=='unknown' or a=='UNKNOWN' or d in ('unknown','UNKNOWN') or c!='false':s='unknown'
    elif a!=d:s='conflict'
    else:s='on' if a=='ON' else 'off' if a in ('OFF','DOZE','DOZE_SUSPEND') else 'unknown'
    return dict(screen=s,screen_actual=a,screen_requested=d,screen_changing=c)
def classify(data):
    def raw(k):return data[k]['text'] if data[k]['rc']==0 else ''
    a,w,p,power,display=map(raw,('activity','window','policy','power','display'))
    r=base.classify(data); legacy_screen=r['screen']; s=screen_state(power,display)
    if legacy_screen=='conflict' or (legacy_screen in ('on','off') and s['screen'] in ('on','off') and legacy_screen!=s['screen']):s['screen']='conflict'
    r.update(s,legacy_screen=legacy_screen)
    r.update(device_provisioned=state(data,'provisioned'),user_setup_complete=state(data,'setup'),category_top=categorical(base.fields(a,['topResumedActivity','mTopResumedActivity'])),category_resumed=categorical(base.fields(a,['mResumedActivity','ResumedActivity','resumedActivity'])),category_focus=categorical(base.fields(w,['mCurrentFocus'])),category_focused_app=categorical(base.fields(w,['mFocusedApp'])))
    if any(data[k]['rc']!=0 or data[k]['bytes']==0 for k in COMMANDS):out='command_failure_or_empty'
    elif 'conflict' in (r['screen'],r['keyguard'],r['wakefulness'],r['window_focus'],r['focused_app'],r['top_resumed'],r['resumed']):out='conflicting_signals'
    elif '0' in (r['device_provisioned'],r['user_setup_complete']):out='setup_incomplete'
    elif (r['device_provisioned'],r['user_setup_complete'])!=('1','1'):out='setup_unknown'
    elif r['screen']=='off' or r['keyguard']=='true' or r['wakefulness'] in ('Asleep','Dozing','Dreaming'):out='screen_or_keyguard_blocked'
    elif r['screen']=='on' and r['wakefulness']=='Awake' and r['keyguard']=='false' and r['window_focus']=='target' and r['focused_app']=='target' and ((r['top_resumed']=='target' and r['resumed'] in ('target','unknown')) or (r['top_resumed']=='unknown' and r['resumed']=='target')):out='corroborated' if r['legacy_match'] else 'corroborated_legacy_mismatch'
    elif 'other' in (r['window_focus'],r['focused_app'],r['top_resumed']):out='other_foreground_observed'
    else:out='inconclusive'
    r['outcome']=out;return r
def observe(phase,attempt):
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:data=dict(ex.map(base.collect,COMMANDS.items()))
    r=classify(data)
    print(json.dumps(dict(phase=phase,attempt=attempt,**r,commands={k:{j:v for j,v in d.items() if j!='text'} for k,d in data.items()}),sort_keys=True),flush=True)
    return r
def ready(r):
    return (r['device_provisioned'],r['user_setup_complete'])==('1','1') and r['screen']=='on' and r['wakefulness']=='Awake' and r['keyguard']=='false' and r['outcome'] not in ('command_failure_or_empty','conflicting_signals') and r['category_focus'] in ('launcher','settings') and r['category_top']==r['category_focus'] and r['category_focused_app']==r['category_focus']
def run_phase(phase,attempts,interval,predicate,observer=observe,sleeper=time.sleep):
    streak=0
    for i in range(1,attempts+1):
        streak=streak+1 if predicate(observer(phase,i)) else 0
        if streak>=2:return True
        if i<attempts:sleeper(interval)
    return False
def main():
    # First observe without touching setup state. Two consecutive ready observations.
    if not run_phase('prelaunch',8,5,ready):
        print('postboot_readiness_not_verified',flush=True);return 1
    _,launch=base.collect(('launch',['shell','am','start','-W','-a','android.settings.SETTINGS']))
    ok=launch['rc']==0 and bool(re.search(r'^\s*Status:\s*ok\s*$',launch['text'],re.M))
    print(json.dumps(dict(phase='launch',ok=ok,rc=launch['rc'],ms=launch['ms'],bytes=launch['bytes'])),flush=True)
    if not ok:return 1
    if not run_phase('postlaunch',5,2,lambda r:r['outcome'] in ('corroborated','corroborated_legacy_mismatch')):
        print('foreground_not_verified (no ANR inference)',flush=True);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
