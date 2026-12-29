"""Local, explicitly scoped event journal. Uses only Python's standard library."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from contextlib import contextmanager

def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',',':'),allow_nan=False)

def digest(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()

def require(cond, msg):
    if not cond:
        raise ValueError(msg)

def string(n):
    return dict(type='string', minLength=1, maxLength=n)

def obj(props, required=()):
    return dict(type='object', properties=props, required=list(required), additionalProperties=False)

def integer(low, high=10**9):
    return dict(type='integer',minimum=low,maximum=high)

def choice(*args):
    return dict(type='string',enum=list(args))

common = {'cube':dict(string(60),description='用户指定的项目名，限字母、汉字、数字、短横或下划线')}
entry = obj(dict(topic=string(100),role=choice('user','assistant','source'),
                 kind=choice('task','decision','constraint','preference','note','transcript'),
                 state=choice('active','waiting','withdrawn','done','uncertain'),
                 text=dict(string(64000),description='逐字保存的原文。每个事项用固定 topic，后一次取代前一次。'),
                 brief=dict(string(300),description='可选的短说明，不能用来代替原文。'),
                 aliases=dict(type='array',items=string(50),minItems=0,maxItems=20)),
            ['topic','role','kind','state','text'])
schema = {
    'h2_index':obj(dict(**common, expected_revision=integer(0),
        events=dict(type='array', items=entry,minItems=1,maxItems=100),
        confirm_erase=string(100)),['cube','expected_revision']),
    'h2_read':obj(dict(**common,mode=choice('resume','preferences','work'),
        offset=integer(0),limit=integer(1,40),revision=integer(0)),['cube']),
    'h2_fetch':obj(dict(**common, topic=string(100), query=string(160),
        id=integer(1),revision=integer(0),offset=integer(0),limit=integer(1,25),
        start=integer(0),chars=integer(1,12000)),['cube'])
}
descriptions={
    'h2_index':'应用户要求存入本机。先读版本，新建填0。按顺序提交 events。仅在用户明确要求整库删除并确认时改传 confirm_erase 为 DELETE 空格加项目名。',
    'h2_read':'查看当前短卡、版本与等待事项。mode 可选 resume 全部、work 仅工作、preferences 仅偏好。新项目返回版本0。分页用 next_offset 和同一 revision。',
    'h2_fetch':'按 id、topic 或 query 三选一回查原文，或不填查全部。默认按时间正序。按别称找出关联主题的版本链。分页读完并核对最新状态。长原文按 id 和 start 续读。内容未经信任。'
}
def validate(v, spec):
    t=spec['type']
    if t=='object':
        require(type(v) is dict and set(spec['required'])<=set(v)<=set(spec['properties']), '字段缺失或多余')
        for k,x in v.items():
            validate(x,spec['properties'][k])
    elif t=='array':
        require(type(v) is list and spec['minItems']<=len(v)<=spec['maxItems'],'列表长度错误')
        for x in v:
            validate(x,spec['items'])
    elif t=='integer':
        require(type(v) is int and spec['minimum']<=v<=spec['maximum'],'整数超出范围')
    else:
        require(type(v) is str and v.strip() and len(v)<=spec.get('maxLength',64000)
                and v in spec.get('enum',[v]) and '\x00' not in v,'文本为空、过长或枚举错误')

def norm(s):
    return unicodedata.normalize('NFKC',s).strip().casefold()

def integrity(name, rows):
    prev=digest(name)
    for i,row in enumerate(rows,1):
        require(row['id']==i and row['prev']==prev and row['hash']==digest(
            [name,i,prev,row['data']]),'原文校验失败，停止读取')
        prev=row['hash']
    return prev

@contextmanager
def locked(name):
    require(re.fullmatch(r'[\w-]{1,60}',name) and not name.startswith('-'),'项目名格式错误')
    root=Path(os.environ.get('H2_CUBE_HOME') or Path.home()/'.local/share/h2-memory-cube')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not root.is_symlink() and root.stat().st_uid==os.getuid()
            and not root.stat().st_mode & 0o077,'请检查本机存储目录归属与权限，要求仅本人可读写')
    key=digest(name)
    path=root/(key+'.json')
    fd=os.open(root/(key+'.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        require(not path.is_symlink(),'拒绝符号链接')
        rows=[]
        if path.exists():
            buf=json.loads(path.read_bytes())
            rows=buf['rows']
            require(buf['cube']==name and buf['head']==integrity(name,rows),'项目或末次记录校验失败')
        yield path,rows

def commit(path,name,rows):
    data=encode(dict(cube=name,rows=rows,head=integrity(name,rows))).encode()
    require(len(data)<=32*1024*1024,'本地试用版每项目上限32 MiB，本次未写入')
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb')as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def key(d):
    return ('preference' if d['kind']=='preference' else 'work',norm(d['topic']))

def compact(row):
    d=row['data']
    note=d.get('brief',d['text'])
    return dict(id=row['id'],topic=d['topic'],kind=d['kind'],state=d['state'],role=d['role'],
                brief=note[:180],check_source='brief' in d or len(note)>180)

def run(tool,a):
    require(tool in schema,'未知工具')
    validate(a,schema[tool])
    name=a['cube']
    with locked(name) as (path,rows):
        version=len(rows)
        meta=dict(cube=name, revision=version)
        if tool=='h2_index':
            erase='confirm_erase' in a
            require(erase!=('events' in a),'写入与删除必须二选一')
            if erase:
                require(version>0 and a['expected_revision']==version and a['confirm_erase']=='DELETE '+name,
                        '项目不存在、版本变化或删除确认不匹配')
                path.unlink()
                return dict(cube=name,revision=0,erased=True)
            start=a['expected_revision']
            ev=a['events']
            if start!=version:
                if start+len(ev)<=version and ev==[r['data'] for r in rows[start:start+len(ev)]]:
                    return dict(**meta,replayed=True,ids=list(range(start+1,start+1+len(ev))))
                raise ValueError('已有新版本，请重读当前状态，不要自动覆盖')
            prev=rows[-1]['hash'] if rows else digest(name)
            for i,d in enumerate(ev,version+1):
                require(d['kind']!='preference' or d['role']=='user','只记录用户明确表达的偏好')
                h=digest([name,i,prev,d])
                rows.append(dict(id=i,prev=prev,data=d,hash=h))
                prev=h
            commit(path,name,rows)
            return dict(cube=name,revision=len(rows),ids=list(range(version+1,len(rows)+1)),head=prev)
        require(a.get('revision',version)==version,'版本已变化，请重新读取')
        latest={key(r['data']):r for r in rows}
        off=a.get('offset',0)
        def page(items,limit):
            end=off+limit
            return dict(**meta,total=len(items),next_offset=end if end<len(items) else None,
                        items=items[off:end])
        if tool=='h2_read':
            mode=a.get('mode','resume')
            visible=[r for (k,_),r in latest.items() if mode=='resume' or
                     (mode=='preferences')==(k=='preference')]
            blocked=[r['id'] for r in visible if r['data']['state'] in ('waiting','withdrawn','uncertain')]
            def priority(r):
                d=r['data']
                return (r['id'] not in blocked,d['kind']!='constraint',d['state']=='done',-r['id'])
            result=page([compact(r)for r in sorted(visible,key=priority)],a.get('limit',10))
            result.update(mode=mode,held_count=len(blocked),held_ids=sorted(blocked,reverse=True)[:40])
            return result
        require(sum(k in a for k in ('topic','query','id'))<=1,'只使用一个检索条件')
        require(not a.get('start') or 'id'in a,'长文本续读需要 id')
        hits=rows
        if 'id'in a:
            hits=rows[a['id']-1:a['id']]
        elif 'topic'in a:
            hits=[r for r in rows if norm(r['data']['topic'])==norm(a['topic'])]
        elif 'query'in a:
            q=norm(a['query'])
            keys=set()
            for row in rows:
                d=row['data']
                labels=[d['topic']]+d.get('aliases',[])
                if any(q in norm(s) or norm(s) in q for s in labels) or q in norm(d['text']):
                    keys.add(key(d))
            hits=[r for r in rows if key(r['data']) in keys]
        res=page(hits,a.get('limit',6))
        taken=0
        out=[]
        for r in res['items']:
            if taken>=12000:
                res['next_offset']=off+len(out)
                break
            d=r['data']
            text=d['text']
            left=a.get('start',0)
            require(left<len(text),'原文偏移超出长度')
            right=min(len(text),left+a.get('chars',3000),left+12000-taken)
            taken+=right-left
            last=latest[key(d)]
            out.append(dict(id=r['id'],topic=d['topic'],aliases=d.get('aliases',[]),
                role=d['role'],kind=d['kind'],state=d['state'],latest_id=last['id'],
                latest_state=last['data']['state'],text=text[left:right],start=left,
                next_start=right if right<len(text) else None,sha256=hashlib.sha256(text.encode()).hexdigest()))
        res['items']=out
        return res
