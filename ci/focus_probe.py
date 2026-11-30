#!/usr/bin/env python3
"""Read-only probe for a disposable synthetic emulator. No raw dumps emitted."""
import json,re,subprocess,time,concurrent.futures
SERIAL='emulator-5554'
TARGET='com.android.settings'
COMMANDS={'activity':['shell','dumpsys','activity','activities'], 'window':['shell','dumpsys','window','displays'], 'policy':['shell','dumpsys','window','policy'], 'power':['shell','dumpsys','power']}
COMP=re.compile(r'(?<![\w.])([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)/[A-Za-z0-9_.$]+')
def consensus(values):
    values=set(values)
    return next(iter(values)) if len(values)==1 else ('conflict' if values else 'unknown')
def fields(text,names):
    pattern=r'^\s*(?:'+ '|'.join(map(re.escape,names))+r')\s*[:=]\s*(.*)$'
    return re.findall(pattern,text,re.M)
def target_status(values):
    result=[]
    for value in values:
        if value.strip() in ('null','none'): result.append('none');continue
        comps=COMP.findall(value)
        if comps: result.extend('target' if c==TARGET else 'other' for c in comps)
        else: result.append('unknown')
    return consensus(result)
def booleans(text,names):
    pattern=r'(?<![\w.])(?:'+'|'.join(map(re.escape,names))+r')\s*[:=]\s*(true|false)\b'
    return re.findall(pattern,text)
def classify(data):
    a,w,p,power=(data[k]['text'] if data[k]['rc']==0 else '' for k in COMMANDS)
    top=target_status(fields(a,['topResumedActivity','mTopResumedActivity']))
    resumed=target_status(fields(a,['mResumedActivity','ResumedActivity','resumedActivity']))
    # Exact legacy predicate independently retained for comparison (not a gate by itself).
    old=bool(re.search(r'(?:^|\s)(?:topResumedActivity|mResumedActivity|ResumedActivity)[\s:=][^\n]*(?:^|\s)com\.android\.settings/',a,re.M))
    focus=target_status(fields(w,['mCurrentFocus']))
    focused_app=target_status(fields(w,['mFocusedApp']))
    keyguard=consensus(booleans(a+'\n'+p,['mKeyguardShowing','keyguardShowing','mShowingLockscreen']))
    wake=consensus(re.findall(r'(?m)^\s*mWakefulness\s*=\s*(Awake|Asleep|Dozing|Dreaming)\b',power))
    screen=consensus(['on' if v=='ON' else 'off' for v in re.findall(r'(?m)^\s*Display Power:\s*state=(ON|OFF|DOZE|DOZE_SUSPEND)\b',power)] + ['on' if v=='true' else 'off' for v in booleans(p,['mScreenOnFully'])])
    # Top and per-task resumed can diverge in multi-window; require explicit corroboration.
    resumed_ok=(top=='target' and resumed in ('target','unknown')) or (top=='unknown' and resumed=='target')
    if any(data[k]['rc']!=0 or data[k]['bytes']==0 for k in COMMANDS): outcome='command_failure_or_empty'
    elif 'conflict' in (keyguard,screen,wake,focus,focused_app,top,resumed): outcome='conflicting_signals'
    elif keyguard=='true' or screen=='off' or wake in ('Asleep','Dozing','Dreaming'): outcome='screen_or_keyguard_blocked'
    elif screen=='on' and wake=='Awake' and keyguard=='false' and focus=='target' and focused_app=='target' and resumed_ok:
        outcome='corroborated' if old else 'corroborated_legacy_mismatch'
    elif focus=='other' or focused_app=='other' or top=='other': outcome='other_foreground_observed'
    else: outcome='inconclusive'
    return dict(outcome=outcome,legacy_match=old,top_resumed=top,resumed=resumed,window_focus=focus,focused_app=focused_app,keyguard=keyguard,wakefulness=wake,screen=screen)
def collect(item):
    name,cmd=item; t=time.monotonic(); rc=125; output=b''
    try:
        p=subprocess.run(['adb','-s',SERIAL,*cmd],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=8);rc=p.returncode;output=p.stdout
    except subprocess.TimeoutExpired as e:rc=124;output=e.stdout or b''
    except OSError:pass
    return name,dict(rc=rc,ms=round((time.monotonic()-t)*1000,1),bytes=len(output),text=output.decode('utf-8','replace'))
def main():
    streak=0
    for attempt in range(1,6):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: data=dict(ex.map(collect,COMMANDS.items()))
        result=classify(data)
        print(json.dumps(dict(attempt=attempt,**result,commands={k:{j:v for j,v in d.items() if j!='text'} for k,d in data.items()}),sort_keys=True),flush=True)
        streak=streak+1 if result['outcome'].startswith('corroborated') else 0
        if streak>=2:return 0
        if attempt<5:time.sleep(2)
    print('foreground_not_verified (no ANR inference)',flush=True);return 1
if __name__=='__main__':raise SystemExit(main())
