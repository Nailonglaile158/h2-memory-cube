import concurrent.futures
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

base=Path(__file__).resolve().parents[1]
server=base/'plugins/h2-memory-cube/server/main.py'
def card(topic,text,kind='decision',state='active',**extra):
    return dict(topic=topic,text=text,kind=kind,role='user',state=state,**extra)

class Cube(unittest.TestCase):
    def setUp(self):
        self.home=tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.home.cleanup)
    def send(self,reqs):
        data=''.join(json.dumps(dict(jsonrpc='2.0',**x))+'\n' for x in reqs)
        proc=subprocess.run([sys.executable,'-B',str(server)],input=data,text=True,capture_output=True,
                            env=dict(os.environ,H2_CUBE_HOME=self.home.name),check=True,timeout=10)
        self.assertEqual(proc.stderr,'')
        return [json.loads(s)for s in proc.stdout.splitlines()]
    def call(self,tool,cube='示例',err=False,**kw):
        r=self.send([dict(id=1,method='tools/call',params=dict(name='h2_'+tool,arguments=dict(cube=cube,**kw)))])[0]['result']
        self.assertEqual(r['isError'],err,r)
        if not err:return json.loads(r['content'][0]['text'])
    def save(self,*rows,rev=0,**kw):
        return self.call('index',expected_revision=rev,events=list(rows),**kw)
    def test_discovery(self):
        v,t,p=self.send([dict(id=1,method='initialize',params={'protocolVersion':'2025-06-18'}),
                 dict(method='notifications/initialized'),dict(id=2,method='tools/list'),dict(id=3,method='ping')])
        self.assertEqual(v['result']['protocolVersion'],'2025-06-18')
        self.assertEqual([x['name']for x in t['result']['tools']],['h2_index','h2_read','h2_fetch'])
        self.assertEqual(p['result'],{})
    def test_resume_and_revision(self):
        self.save(card('照片','裁边。'),card('照片','撤回裁边，等我选择。',state='waiting'))
        r=self.call('read')
        self.assertEqual([x['id']for x in r['items']],[2])
        self.assertEqual(r['held_ids'],[2])
        self.save(card('照片','改选调色。'),rev=2)
        self.assertEqual(self.call('read')['held_count'],0)
        self.assertEqual([x['text']for x in self.call('fetch',topic='照片')['items']],['裁边。','撤回裁边，等我选择。','改选调色。'])
    def test_alias_and_side_topic(self):
        self.save(card('东台项目','灯光师嘴里的白狐就是东台项目，原定水幕。',aliases=['白狐']),
                  card('西台项目','西台的白狐要等一晚。'),card('面包价格','隔壁面包每袋十二元。'),
                  card('东台项目','因为水泵空转，改投石壁。'))
        rows=self.call('fetch',query='白狐')['items']
        self.assertEqual([x['id']for x in rows],[1,2,4])
        self.assertEqual(rows[0]['latest_id'],4)
        self.assertEqual(self.call('fetch',query='面包')['items'][0]['id'],3)
        self.assertEqual(self.call('fetch',query='无此项')['total'],0)
    def test_preference_boundary(self):
        self.save(card('格式','数据禁止公开。'),card('格式','回答先说结论。','preference'))
        self.assertNotIn('数据',str(self.call('read',mode='preferences')))
        self.assertNotIn('回答',str(self.call('read',mode='work')))
        self.assertEqual(self.call('read',cube='另一项目')['revision'],0)
    def test_no_implicit_authorization(self):
        self.save(card('计划','还没定。',state='uncertain'),card('意见','已撤回。',state='withdrawn'),card('提醒','等通知。',state='waiting'))
        self.assertEqual(self.call('read',limit=1)['held_count'],3)
    def test_replay_and_conflict(self):
        e=card('时间','八点')
        self.save(e)
        self.assertTrue(self.save(e)['replayed'])
        self.save(card('时间','九点'),err=True)
        self.save(card('时间','九点'),e,rev=1)
        self.assertEqual(self.call('read')['revision'],3)
        self.call('fetch',revision=1,err=True)
    def test_parallel(self):
        def write(t):
            return self.send([dict(id=1,method='tools/call',params=dict(name='h2_index',arguments=dict(
                cube='示例',expected_revision=0,events=[card('并行',str(t))])))])[0]['result']['isError']
        with concurrent.futures.ThreadPoolExecutor(max_workers=4)as pool:
            self.assertEqual(sum(pool.map(write,range(4))),3)
        self.assertEqual(self.call('read')['revision'],1)
    def test_lossless(self):
        text='\r\n中文🚀  café\t'*3000
        self.save(card('原文',text,'transcript',brief='仅摘录'))
        self.assertTrue(self.call('read')['items'][0]['check_source'])
        pos=0;restored=''
        while pos is not None:
            row=self.call('fetch',id=1,start=pos,chars=11000)['items'][0]
            restored+=row['text'];pos=row['next_start']
        self.assertEqual(restored,text)
        self.assertEqual(row['sha256'],hashlib.sha256(text.encode()).hexdigest())
    def test_pages(self):
        self.save(*[card(str(i),'资料'*2500) for i in range(20)])
        pos=0;ids=[]
        while pos is not None:
            page=self.call('fetch',offset=pos,revision=20,limit=25,chars=5000)
            ids.extend(x['id'] for x in page['items']);pos=page['next_offset']
        self.assertEqual(ids,list(range(1,21)))
        self.assertEqual(self.call('read')['next_offset'],10)
    def test_bad_input(self):
        for bad in ['../a','..','a/b','x\\y','*','']:
            self.call('read',cube=bad,err=True)
        self.call('read',limit=True,err=True)
        self.call('read',extra='ignored',err=True)
        self.save(card('事项','1'),dict(card('偏好','2','preference'),role='assistant'),err=True)
        self.assertEqual(self.call('read')['revision'],0)
    def test_corruption(self):
        self.save(card('任务','核实'),card('决定','等待'))
        file=next(Path(self.home.name).glob('*.json'))
        self.assertEqual(file.stat().st_mode & 0o777,0o600)
        data=json.loads(file.read_bytes())
        data['rows'][0]['data']['text']='改写'
        file.write_text(json.dumps(data))
        self.call('read',err=True)
        self.save(card('其他','新版'),rev=2,err=True)
    def test_erasure(self):
        self.save(card('发货','撤回',state='withdrawn'))
        self.call('index',expected_revision=1,confirm_erase='DELETE 其他',err=True)
        self.assertTrue(self.call('index',expected_revision=1,confirm_erase='DELETE 示例')['erased'])
        self.assertEqual(self.call('read')['revision'],0)

if __name__=='__main__':unittest.main()
