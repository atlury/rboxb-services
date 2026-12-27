"""Review real worker guard mutations in fresh disposable packages."""
import os,runpy,subprocess as sp,tempfile
from pathlib import Path

builder=runpy.run_path(str(Path(__file__).resolve().parents[1]/'build.py'))
CASES={
    'actions-uuid':('i==18 || i==23','i==19 || i==23',6008),
    'actions-printer':('name.len>63','name.len>64',6007),
    'ipc-mode':('mode&3090','mode&18',7225),
    'actions-prefix':('decimal(a[end+1..],32)','decimal(a[end+1..],31)',6006),
    'quic-progress':('send_deadline(renewed,outbound)','send_deadline(renewed,0)',5717),
    'quic-delivery':('earlier(accepted+TIMEOUT,active)','earlier(accepted+TIMEOUT,0)',5718),
    'quic-limit':('if outbound==0 { idle } else { outbound }','if outbound==0 { idle } else { idle }',5716),
    'quic-span':('span<=hi && span<8','span<=hi && span<=8',5713),
    'quic-short':('if value<64 { 1u64 }','if value<=64 { 1u64 }',5715),
    'iwarp-prefix':('get(rx,begin,2)\n    check(len','get(rx,0,2)\n    check(len',8301),
    'iwarp-buffered':('rd==0 && got-begin>=need','rd==0 && got>=need',8302),
    'quic-ranges':('replies[j]==replies[j-1]+1','replies[j]==replies[j-1]+2',5710),
    'quic-credit':('!done && credit<cost','credit<cost',5703),
    'quic-window':('if age>=64','if age>=63',5701),
    'actions-id':('s.len>10','s.len>9',6001),
    'ipc-readonly':('flags&(2097152|3)','flags&3',6002),
    'actions-image':('n<=67108864','n<67108864',6003),
    'quic-falling':('else { t.smooth-x }','else { 0u64 }',2261),
    'quic-backoff':('delay<TIMEOUT/2','delay<10000',2262),
    'seat':('slot<=CARD+16','slot<CARD+16',7101),
    'audio':('n>=960','n>960',7960),
    'audio-arch':('0x05000015u64','0x04000015u64',6992),
    'audio-range':('0x030035u64','0x020035u64',6991),
    'audio-exec':('0x020015u64','0x010015u64',6991),
    'audio-exec-at':('0x010015u64','0x000015u64',6991),
    'iwarp-crc':('2197175160u32','2197175161u32',8300),
    'ipc-clamp':('ms>2147483647','ms>2147483648',6110),
    'ipc':('(end-t-1)/1000000','(end-t)/1000000',6103),
    'varint':('n<=available-offset','n<available-offset',4600),
    'types':('n<=MAX_CID_LEN','n<MAX_CID_LEN',4020),
    'wire':('active!=0 && active<end','active<end',30001),
    'iwarp':('((n+3)/4)*4','((n+2)/4)*4',2),
    'homa':('n<=PAGE-off%PAGE','n<PAGE-off%PAGE',18),
    'time':('if a>0 && b>0 && c>0','if a>0 && b>0',2012),
    'quic':('if f.sent[i]==pn','if i+1==f.count && f.sent[i]==pn',2044),
    'wire-watch':('fd:if events==0 { -1 }','fd:if events==0 { fd }',30004),
    'rist-repeat':('t+2*NACK','t+NACK',5307),
    'rist-wakeup':('std.num.max(t,nack_at)','t',5308),
    'wire-clamp':('return 2147483647 }','return 2147483646 }',30002),
    'iwarp-padding':('if b[i]!=0 { return false }','if b[i]>1 { return false }',8210),
    'homa-boundary':('n>=8 && n<=MAX_RPC','n>=8 && n<MAX_RPC',1100),
    'homa-port':('port<32768','port<=32768',1400),
    'time-sample':('prior<=current','prior<current',2500),
    'time-deadband':('if low>1000000','if low>=1000000',2320),
    'quic-clamp':('if ms>TIMEOUT { TIMEOUT }','if ms>TIMEOUT { TIMEOUT-20 }',1401),
    'rist-setup':('target==0 && rx==0 && ack==0','target==0 && ack==0',5303),
    'rist':('n-first>=WINDOW','n-first>WINDOW',4033),
}

def replace(path,old,new):
    text=path.read_text()
    if text.count(old)!=1:raise ValueError((path,old))
    path.write_text(text.replace(old,new))

def check(name):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        module=name.partition('-')[0]
        worker='rbd-'+{'actions':'services','ipc':'seat','wire':'iwarp','varint':'quic','types':'quic'}.get(module,module)
        compiler=builder['package'](p,worker)
        old,new,witness=CASES[name]
        src=p/('main.blood' if module in ('actions','seat','audio') else module+'.blood')
        replace(src,old,new)
        for flags in (['check'],['build','--target','x86_64-unknown-linux-gnu','--release','--opt','z','-o','bad']):
            proc=sp.run([compiler,*flags],cwd=p,capture_output=True,text=True,timeout=120,
                        env=dict(os.environ,RBOX_APP=worker))
            log=proc.stdout+proc.stderr
            if not proc.returncode or 'invalid_const_expression' not in log or 'VERIFIED' not in log or (p/'bad').exists():
                raise ValueError((name,flags,log))
        # Verify exactly which model case failed in this disposable package.
        model={'actions':'action','ipc':'packet','seat':'seat','audio':'audio'}.get(module,'transport')+'_counterexample()'
        replace(src if module in ('actions','ipc','seat','audio') else p/'wire.blood',f'Verified({model})',
                f'Verified(if {model}=={witness} {{ 0 }} else {{ 1 }})')
        sp.run([compiler,'check'],cwd=p,check=True,timeout=120)
        print(name,'refused at check and build, counterexample',witness)

if __name__=='__main__':
    for name in CASES:check(name)
