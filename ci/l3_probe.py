#!/usr/bin/env python3
"""30-minute synthetic fixture observation; only numeric/categorical output."""
import json, os, pathlib, re, subprocess, sys, threading, time
import xml.etree.ElementTree as ET
import l12_probe as base
DURATION=1800
INTERVAL=30
PACKAGE=base.PACKAGE
TAG='SyntheticL3'

def host(pid):
    p=pathlib.Path('/proc')/str(pid)
    stat=(p/'stat').read_text().rsplit(')',1)[1].split()
    rss=int(re.search(r'^VmRSS:\s+(\d+)',(p/'status').read_text(),re.M)[1])
    if not base.host_alive(pid):raise ValueError('qemu_missing')
    return dict(rss_kib=rss,ticks=int(stat[11])+int(stat[12]),start_ticks=int(stat[19]))

def incident(line):
    if re.search(r'\bam_anr\b|\bANR in\s',line):return 'anr'
    if re.search(r'\bam_crash\b|\bFATAL EXCEPTION\b|\bFatal signal\b',line):return 'crash'
    return None

class Monitor:
    def __init__(self):
        self.ready=threading.Event();self.end=threading.Event();self.stop=threading.Event();self.broken=threading.Event();self.count={'anr':0,'crash':0};self.target={'anr':0,'crash':0}
    def start(self):
        self.p=subprocess.Popen(['adb','-s',base.SERIAL,'logcat','-b','events','-b','crash','-b','main','-b','system','-v','brief','-T','1'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        self.thread=threading.Thread(target=self.read,daemon=True);self.thread.start()
    def read(self):
        try:
            for raw in iter(self.p.stdout.readline,b''):
                line=raw.decode('utf-8','replace')
                if TAG in line and line.rstrip().endswith('L3_MONITOR_READY'):self.ready.set()
                if TAG in line and line.rstrip().endswith('L3_MONITOR_END'):self.end.set()
                k=incident(line)
                if k and self.ready.is_set():
                    self.count[k]+=1
                    if PACKAGE in line:self.target[k]+=1
        except Exception:self.broken.set()
        finally:
            if not self.stop.is_set():self.broken.set()
    def marker(self,s,event):
        rc,_=base.ad('shell','log','-t',TAG,s)
        return rc==0 and event.wait(8) and not self.broken.is_set()
    def close(self):
        self.stop.set()
        if self.p.poll() is None:self.p.terminate()
        try:self.p.wait(timeout=3)
        except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
        self.thread.join(timeout=3);self.p.stdout.close()

def parse_ui(data,clicks):
    try:root=ET.fromstring(data)
    except ET.ParseError:return None
    values=[n.get('text','') or n.get('content-desc','') for n in root.iter('node') if n.get('package')==PACKAGE]
    beats=[int(m[1]) for v in values if (m:=re.fullmatch(r'HEARTBEAT (\d+)',v))]
    label='TAPPED' if clicks==1 else f'TAPPED {clicks}'
    center=base.node_center(data,label)
    return (beats[0],center) if len(beats)==1 and center else None

def ui(clicks):
    rc,_=base.ad('shell','uiautomator','dump','/sdcard/synthetic-l3.xml',timeout=15)
    if rc:return None
    rc,data=base.ad('exec-out','cat','/sdcard/synthetic-l3.xml')
    return parse_ui(data,clicks) if rc==0 else None

def pss():
    rc,data=base.ad('shell','dumpsys','meminfo',PACKAGE)
    m=re.search(rb'TOTAL PSS:\s*(\d+)',data)
    return int(m[1]) if rc==0 and m else None

def fixture_pid():
    rc,out=base.ad('shell','pidof',PACKAGE,timeout=3)
    return out.strip().decode('ascii','ignore') if rc==0 and re.fullmatch(rb'\d+',out.strip()) else None

def run(pid,monitor):
    if not monitor.marker('L3_MONITOR_READY',monitor.ready):raise ValueError('logcat_not_ready')
    original=fixture_pid()
    if not original:raise ValueError('fixture_missing')
    prev=host(pid);start=time.monotonic();last_t=start;last_beat=-1;clicks=1;rows=[];ui_count=0;mem=[]
    for i in range(DURATION//INTERVAL+1):
        time.sleep(max(0,start+i*INTERVAL-time.monotonic()));t=time.monotonic()
        if t-start-i*INTERVAL>10:raise ValueError('sample_late')
        a=time.monotonic_ns();rc,out=base.ad('shell','echo','synthetic',timeout=3);ms=(time.monotonic_ns()-a)/1e6
        h=host(pid);cpu=None if i==0 else 100*(h['ticks']-prev['ticks'])/os.sysconf('SC_CLK_TCK')/(t-last_t)
        ok=rc==0 and out.strip()==b'synthetic' and fixture_pid()==original and h['start_ticks']==prev['start_ticks'] and not monitor.broken.is_set()
        row=dict(ok=ok,ms=round(ms,3));rows.append(row)
        base.emit(phase='L3_sample',i=i,elapsed_s=round(t-start,3),**row,qemu_rss_kib=h['rss_kib'],qemu_cpu_pct=round(cpu,2) if cpu is not None else None)
        if not ok or any(monitor.count.values()):raise ValueError('runtime_or_incident')
        prev=h;last_t=t
        if i%10==0:
            v=pss();mem.append(v);base.emit(phase='L3_pss',i=i,pss_kib=v)
            if v is None:raise ValueError('guest_memory_unavailable')
        if i%2==0:
            u=ui(clicks)
            if not u or u[0]<=last_beat:raise ValueError('ui_or_js_not_progressing')
            last_beat=u[0];ui_count+=1;base.emit(phase='L3_ui',i=i,heartbeat=last_beat,verified_clicks=clicks-1)
            if i<DURATION//INTERVAL:
                rc,_=base.ad('shell','input','tap',str(u[1][0]),str(u[1][1]));clicks+=1
                if rc:raise ValueError('tap_failed')
    elapsed=time.monotonic()-start
    if not monitor.marker('L3_MONITOR_END',monitor.end):raise ValueError('logcat_end_unverified')
    if any(monitor.count.values()):raise ValueError('incident_observed')
    base.emit(phase='L3_summary',elapsed_s=round(elapsed,3),ui_checks=ui_count,verified_taps=clicks-1,pss_samples=len(mem),**base.summarize(rows),incidents=monitor.count)
    return elapsed>=DURATION and len(rows)==61 and ui_count==31 and clicks==31 and len(mem)==7

def main():
    monitor=Monitor();ok=False;started=False
    try:
        monitor.start();started=True;ok=run(int(sys.argv[1]),monitor)
    except (OSError,ValueError,TypeError,IndexError) as e:
        known={'logcat_not_ready','fixture_missing','sample_late','runtime_or_incident','guest_memory_unavailable','ui_or_js_not_progressing','tap_failed','logcat_end_unverified','incident_observed','qemu_missing'}
        base.emit(phase='L3_failure',category=str(e) if str(e) in known else 'observation_or_runtime_failure')
    finally:
        if started:
            # Record diagnostic availability while the guest still exists, without exposing dumps or stacks.
            rc,out=base.ad('shell','dumpsys','activity','exit-info',PACKAGE)
            if not ok:
                for name,cmd in [('lastanr',['shell','dumpsys','activity','lastanr']),('trace_list',['shell','ls','/data/anr'])]:
                    r,d=base.ad(*cmd);base.emit(phase='L3_diagnostic',kind=name,rc=r,bytes=len(d))
            ok=ok and not monitor.broken.is_set() and not any(monitor.count.values())
            base.emit(phase='L3_final',exit_info_rc=rc,exit_info_bytes=len(out),logcat_broken=monitor.broken.is_set(),incidents=monitor.count,target_markers=monitor.target,ok=ok)
            monitor.close()
    return int(not ok)
if __name__=='__main__':raise SystemExit(main())
