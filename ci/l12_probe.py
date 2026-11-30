#!/usr/bin/env python3
"""Synthetic emulator only. Publish metrics, not raw guest output."""
import json, math, os, pathlib, re, statistics, struct, subprocess, sys, time
import xml.etree.ElementTree as ET
SERIAL='emulator-5554'
PACKAGE='lab.synthetic.webview'
def summarize(samples):
    good=[x['ms'] for x in samples if x['ok']]
    return {'samples':len(samples),'passed':len(good),'failed':len(samples)-len(good),'median_ms':statistics.median(good) if good else None,'p95_ms':sorted(good)[math.ceil(.95*len(good))-1] if good else None,'max_ms':max(good) if good else None}
def ad(*args, timeout=8):
    try:
        p=subprocess.run(['adb','-s',SERIAL,*args],capture_output=True,timeout=timeout)
        return p.returncode,p.stdout
    except subprocess.TimeoutExpired:return 124,b''
    except OSError:return 125,b''
def emit(**d):print(json.dumps(d,sort_keys=True),flush=True)
def host_alive(pid):
    try:return pathlib.Path(f'/proc/{pid}/comm').read_text().strip().startswith('qemu-system')
    except OSError:return False
def soak(pid):
    samples=[];start=time.monotonic()
    for i in range(24):
        t=time.monotonic_ns();rc,out=ad('shell','echo','synthetic',timeout=3)
        sample=dict(i=i+1,rc=rc,ok=rc==0 and out.strip()==b'synthetic' and host_alive(pid),ms=round((time.monotonic_ns()-t)/1e6,3))
        samples.append(sample);emit(phase='L1',**sample)
        if i<23:time.sleep(max(0,start+(i+1)*5-time.monotonic()))
    result=summarize(samples);emit(phase='L1_summary',elapsed_s=round(time.monotonic()-start,3),**result)
    return result['failed']==0
def node_center(data,label):
    try:root=ET.fromstring(data)
    except ET.ParseError:return None
    for node in root.iter('node'):
        if node.get('package')!=PACKAGE or label not in (node.get('text'),node.get('content-desc')):continue
        b=re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',node.get('bounds',''))
        if b:
            x,y,X,Y=map(int,b.groups())
            if X>x and Y>y:return ((x+X)//2,(y+Y)//2)
    return None
def hierarchy(label):
    for i in range(3):
        rc,_=ad('shell','uiautomator','dump','/sdcard/synthetic-l12.xml',timeout=15)
        if rc==0:
            rc,data=ad('exec-out','cat','/sdcard/synthetic-l12.xml')
            if rc==0:
                center=node_center(data,label)
                if center:return center
        if i<2:time.sleep(2)
    return None
def png_size(data):
    if len(data)<33 or data[:8]!=b'\x89PNG\r\n\x1a\n' or data[12:16]!=b'IHDR':return None
    w,h=struct.unpack('>II',data[16:24]);return (w,h) if w>0 and h>0 else None
def webview(apk):
    rc,out=ad('install','-t',apk,timeout=60);ok=rc==0 and b'Success' in out;emit(phase='L2_install',rc=rc,ok=ok)
    if not ok:return False
    rc,out=ad('shell','am','start','-W','-n',PACKAGE+'/.MainActivity',timeout=30);ok=rc==0 and bool(re.search(rb'^\s*Status:\s*ok\s*$',out,re.M));emit(phase='L2_launch',rc=rc,ok=ok)
    if not ok:return False
    tap=hierarchy('TAP');rc,log=ad('logcat','-d','-v','brief','-s','SyntheticWebView:I','*:S')
    dom=rc==0 and bool(re.search(rb':\s*DOM_READY\s*$',log,re.M));emit(phase='L2_dom',ok=dom,tap_node=bool(tap))
    if not (dom and tap):return False
    rc,_=ad('shell','input','tap',str(tap[0]),str(tap[1]));tapped=rc==0 and bool(hierarchy('TAPPED'));emit(phase='L2_touch',rc=rc,ok=tapped)
    rc,png=ad('exec-out','screencap','-p');size=png_size(png) if rc==0 else None;emit(phase='L2_capture',rc=rc,dimensions=size,ok=bool(size))
    return tapped and bool(size)
def main():
    pid=int(sys.argv[1]);apk=sys.argv[2]
    if not host_alive(pid):return 1
    l1=soak(pid)
    if not l1:emit(phase='L2',state='blocked_by_L1');return 1
    rc,_=ad('shell','input','keyevent','KEYCODE_WAKEUP');emit(phase='L2_wake',rc=rc)
    if rc!=0:return 1
    l2=webview(apk);emit(phase='L12_summary',L1=l1,L2=l2);return int(not l2)
if __name__=='__main__':raise SystemExit(main())
