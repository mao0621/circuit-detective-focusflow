"""Small classroom LAN host. Only course content in memory, no filesystem uploads."""
import json, secrets, socket, time, threading, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

rooms,library={},{}
lock=threading.Lock()
def require(ok,msg='資料格式錯誤'):
    if not ok: raise ValueError(msg)
def string(x,n=100):
    require(isinstance(x,str) and 0<len(x.strip())<=n)
    return x.strip()
def validate(bank):
    require(isinstance(bank,dict))
    items=bank.get('questions')
    require(isinstance(items,list) and 1<=len(items)<=40,'每份題庫須有 1 到 40 題')
    out=[]
    for q in items:
        require(isinstance(q,dict))
        opts=q.get('options')
        require(isinstance(opts,list) and len(opts)==4 and len(set(string(v,150) for v in opts))==4)
        a=q.get('answer')
        require(type(a)==int and 0<=a<4)
        level=q.get('level',1)
        require(type(level)==int and 1<=level<=3)
        fig=q.get('fig','')
        require(fig in ('','ohm','node','rlc','divider','rc','ac','star','delta'))
        out.append(dict(prompt=string(q.get('prompt'),900),options=opts,answer=a,level=level,
          kind=string(q.get('kind','綜合')),hint=string(q.get('hint','請重看題意。'),450),
          fig=fig,id=string(q.get('id',secrets.token_hex(6))),ch=string(str(q.get('ch','綜合')),20)))
    return dict(subject=string(bank.get('subject'),40),name=string(bank.get('name'),60),questions=out)

def enter(r,name):
    name=string(name,16)
    require(r['phase']=='wait' and len(r['players'])<40,'已開局或房間已滿')
    require(all(p['name']!=name for p in r['players'].values()),'暱稱重複')
    token=secrets.token_hex(16)
    r['players'][token]=dict(name=name,score=0,alive=True,pick=None,right=0)
    return token

def begin(r,now):
    r['i']+=1
    if r['i']>=len(r['questions']) or not any(p['alive'] for p in r['players'].values()):
        r.update(phase='done',end=now)
        return
    for p in r['players'].values():p['pick']=None
    r.update(phase='play',end=now+(60 if r['questions'][r['i']]['fig'] else 90))

def tick(r,now):
    players=r['players'].values()
    if r['phase']=='play' and (now>=r['end'] or all(not p['alive'] or p['pick'] is not None for p in players)):
        q=r['questions'][r['i']]
        for p in players:
            if not p['alive']:continue
            if p['pick']==q['answer']:
                p['score']+=q['level']*15
                p['right']+=1
                if p['right']==len(r['questions']):p['score']+=30
            else:
                p['score']=max(0,p['score']-10)
                if r['mode']=='fall':p['alive']=False
        r.update(phase='show',end=now+7)
    elif r['phase']=='show' and now>=r['end']:begin(r,now)

def dispatch(data,now):
    action=data.get('action')
    for code in list(rooms):
        if now-rooms[code]['touch']>7200: del rooms[code]
    if action=='publish':
        require(len(library)<100,'題庫已滿')
        key=secrets.token_hex(5)
        library[key]=validate(data.get('bank'))
        return {'key':key}
    if action=='list':return {'banks':{k:[v['subject'],v['name'],len(v['questions'])] for k,v in library.items()}}
    if action=='get':
        key=string(data.get('key'))
        require(key in library,'找不到題庫')
        return library[key]
    if action=='create':
        require(len(rooms)<100,'房間已滿')
        b=validate(data.get('bank'))
        code=str(100000+secrets.randbelow(900000))
        while code in rooms:code=str(100000+secrets.randbelow(900000))
        require(data.get('mode') in ['fall','points'])
        r=dict(**b,players={},i=-1,phase='wait',end=0,mode=data['mode'],touch=now)
        token=enter(r,data.get('name'))
        r['owner']=token
        rooms[code]=r
    else:
        code=string(data.get('code'),6)
        require(code in rooms,'找不到房間，請確認代碼或重新開房')
        r=rooms[code]
        token=enter(r,data.get('name')) if action=='join' else string(data.get('token'))
        require(token in r['players'],'不在房間內')
    r['touch']=now
    tick(r,now)
    p=r['players'][token]
    if action=='start':
        require(r['owner']==token and r['phase']=='wait' and len(r['players'])>=2,'至少兩位玩家，由房主開始')
        begin(r,now)
    if action=='answer':
        a=data.get('pick')
        require(type(a)==int and a in range(4))
        if r['phase']=='play' and data.get('i')==r['i'] and p['alive'] and p['pick'] is None:
            p['pick']=a
            tick(r,now)
    q=dict(r['questions'][r['i']]) if r['phase'] in ['play','show'] else None
    if r['phase']=='play':q.pop('answer')
    peers=[dict(x,pick=x['pick'] if r['phase']=='show' else None,ready=x['pick'] is not None) for x in r['players'].values()]
    return dict(code=code,token=token,host=token==r['owner'],phase=r['phase'],i=r['i'],total=len(r['questions']),
                remaining=max(0,r['end']-now),q=q,me=p,players=peers,mode=r['mode'],subject=r['subject'])

class Handler(BaseHTTPRequestHandler):
    def send(self,payload,mime='application/json',code=200):
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def do_GET(self):
        if self.path not in ['/','/index.html']:return self.send_error(404)
        self.send(Path(__file__).with_name('CircuitCity.html').read_bytes(),'text/html')
    def do_POST(self):
        try:
            require(self.path=='/api' and self.headers.get_content_type()=='application/json')
            require(not self.headers.get('Origin') or urlparse(self.headers['Origin']).netloc==self.headers['Host'])
            length=int(self.headers.get('Content-Length','0'))
            require(0<length<=400000)
            obj=json.loads(self.rfile.read(length))
            require(isinstance(obj,dict))
            with lock:resp=json.dumps(dispatch(obj,time.monotonic()),ensure_ascii=False).encode()
            self.send(resp)
        except (ValueError,TypeError,KeyError,RecursionError) as exc:
            self.send(json.dumps({'error':str(exc)[:120]}).encode(),code=400)
    def log_message(self,*args):pass
if __name__=='__main__':
    lan='--lan' in sys.argv
    port=8790
    server=ThreadingHTTPServer(('0.0.0.0' if lan else '127.0.0.1',port),Handler)
    print('http://127.0.0.1:8790/',flush=True)
    if lan:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith('127.'):print('http://'+ip+':8790/',flush=True)
    server.serve_forever()
