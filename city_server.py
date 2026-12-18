"""Small classroom LAN host. Only course content in memory, no filesystem uploads."""
from math import ceil
import base64, hashlib, json, os, re, secrets, socket, time, threading, sys, unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

rooms,library,plaza={},{},{}
lock=threading.Lock()
FULL=5  # 滿 5 題全對才有獎勵，與 city.html 一致
def require(ok,msg='資料格式錯誤'):
    if not ok: raise ValueError(msg)
def string(x,n=100):
    require(isinstance(x,str) and 0<len(x.strip())<=n)
    return x.strip()
# ---- 社群安全：不雅字詞、網址與個資。網頁版的詞庫由這裡帶出，兩邊一致 ----
# 中文會先去掉空格與符號再比對；加上前後文，避免擋到「線性交流」「路口交會」「低能階」這類正常用語
WORDS=['[幹干操][你妳您林恁][娘媽妈老]','肏','[機机雞鸡][掰巴歪]','[雞鸡]八','他[媽妈]的','你他[媽妈]','靠北(?![邊边側侧方部端面的])','靠杯','王八蛋','混[蛋帳]','狗娘[養养]','白[癡痴]','智障','腦殘|脑残','低能兒|低能儿','[賤贱][人貨货]','婊子','破麻','妓女','[蕩荡][婦妇]','騷貨|骚货','淫[蕩荡穢秽亂乱水]','屌','[你妳他她]去死','去死(?:吧|啦|一死)','死全家','死gay',
 '支那(?![支條条個个])','尼哥','[強强輪轮][姦奸]','[強强]暴','性侵(?![蝕蚀入])','(?<![線线極极中])性交(?![流換换替錯错互界叉點点集通疊叠談])','做愛(?!哭)|做爱(?!哭)','口交(?![流換换替錯错會会通叉界接談谈易出給给])','肛交','手淫','自慰','打手[槍枪]','[約约][炮砲]','援交','色情','情色','[裸][照體体露聊]','全裸','露點照|露点照','[陰阴][莖茎道]','奶子','巨乳','成人[影網网片]','看a片|a片網','謎片','無碼片|无码片']
LATIN=[r'\bf+[\W_]*[u*@]+[\W_]*c+[\W_]*k',r'\bmotherf',r'\bsh[i1!*]t(?:ty|s|head)?\b',r'\bbullshit',r'\bb[i1!*]tch',r'\bassholes?\b',r'\bcunts?\b',r'\bpuss(?:y|ies)\b',r'\bporn',r'\bnudes?\b',r'\bnaked\b',r'\bblow ?jobs?\b',r'\bsluts?\b',r'\bwhores?\b',r'\bnigg(?:er|a)',r'\bfag(?:got)?s?\b',r'\bhentai\b',r'\bonlyfans\b',r'\bsexy?\b',r'\bdickheads?\b',r'\bpenis\b',r'\bvagina\b',r'\brap(?:e[ds]?|ist)\b',r'\bkys\b',r'\bkill yourself\b']
LINK=r'https?:|www\.|data:image|\b[a-z0-9-]{2,}\.(?:com|net|org|tw|cc|io|me|tv|xyz|top|link|club|info|app|site|online|ly|gg|vip)\b'
PRIVATE=r'[a-z0-9._%+-]+@[a-z0-9-]+\.[a-z]|(?<![\d.])09\d\d[- ]?\d{3}[- ]?\d{3}(?!\d)|\b[a-z][12]\d{8}\b'
_words=[re.compile(v,re.A) for v in WORDS];_latin=[re.compile(v,re.A) for v in LATIN];_link=re.compile(LINK,re.A);_private=re.compile(PRIVATE,re.A)
def foul(*parts):
    """回傳不能公開的原因，沒有問題就回傳空字串。"""
    for part in parts:
        a=re.sub('[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufe00-\ufe0f\ufeff]','',unicodedata.normalize('NFKC',str(part or ''))).lower()
        b=re.sub(r"""[ \t.*_\-~|/\\^+=#`'"()\[\]{}<>·•]""",'',a)
        if any(v.search(b) for v in _words) or any(v.search(a) for v in _latin):return '內容含有不雅、色情或攻擊性字詞，請修改後再送出'
        if _link.search(a):return '公開內容不能放網址或圖片連結'
        if _private.search(str(part or '').lower()):return '內容像是有電話、電子信箱或證件號碼，請先移除'
    return ''
def decent(*parts):
    why=foul(*parts);require(not why,why)
def decent_bank(b):
    decent(b['subject'],b['name'],*[v for q in b['questions'] for v in (q['prompt'],*q['options'],q['hint'],q.get('why'),q['kind'],q['ch'])])
    return b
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
        extra={}
        if q.get('time') is not None:
            require(type(q['time'])==int and 30<=q['time']<=900,'作答時間須為 30 到 900 秒')
            extra['time']=q['time']
        if q.get('why'):extra['why']=string(q['why'],600)
        if q.get('art'):
            extra['art']=string(q['art'],1500)
            require(not set('<>&"')&set(extra['art']),'電路圖格式不符')
        if q.get('image'):
            require(isinstance(q['image'],str) and len(q['image'])<=90000 and q['image'].startswith('data:image/jpeg;base64,'),'題目圖片需為 JPG 且小於 65 KB')
            try:raw=base64.b64decode(q['image'][23:],validate=True)
            except ValueError:raise ValueError('題目圖片不完整') from None
            require(raw[:3]==b'\xff\xd8\xff','題目圖片格式錯誤')
            extra['image']=q['image']
        out.append(dict(extra,prompt=string(q.get('prompt'),900),options=[v.strip() for v in opts],answer=a,level=level,
          kind=string(q.get('kind','綜合')),hint=string(q.get('hint','請重看題意。'),450),
          fig=fig,id=string(q.get('id',secrets.token_hex(6))),ch=string(str(q.get('ch','綜合')),20)))
    require(len({q['id'] for q in out})==len(out),'題目識別碼不能重複')
    return dict(subject=string(bank.get('subject'),40),name=string(bank.get('name'),60),questions=out)

# 每題被答錯的比例，只記題目雜湊值與次數，主機關閉後清空
tally={}
def mark(q):return hashlib.sha256((q['prompt']+'|'+'|'.join(sorted(q['options']))).encode()).hexdigest()[:20]
def note_answer(key,ok):
    if key not in tally and len(tally)>=5000:tally.pop(next(iter(tally)))
    row=tally.setdefault(key,[0,0]);row[0]+=1;row[1]+=not ok
def wrong_bonus(n,wrong):
    """至少三次作答才有參考價值。錯六成以上加 60 秒，錯四成以上加 30 秒。"""
    if n<3:return 0
    return 60 if wrong/n>=.6 else 30 if wrong/n>=.4 else 0
def seconds(q):
    """作答時間，與 city.html 的 seconds() 一致。出題人指定的時間優先。"""
    if q.get('time'):return q['time']
    base=120 if q.get('fig') or q.get('art') or q.get('image') else 90
    size=len(q['prompt'])+sum(len(v) for v in q['options'])//2
    return base+{1:0,2:60,3:120}[q['level']]+min(60,max(0,size-60)//20*10)+wrong_bonus(*tally.get(mark(q),(0,0)))

JOBS=('','knight','mage','ranger','cleric','bard')
ROUTES=('fight','elite','rest','chest','odd')
CARDS={'hint':'提示卡','share':'分擔卡','mend':'療傷卡','cheer':'鼓舞卡'}
# 與 city.html 的五層怪物同名，畫面才找得到造型
FOES=('青苔史萊姆','斑點菇妖','鍬角甲蟲','葉尾狐','霧眼貓頭鷹','苔殼蝸牛','蜜針巨蜂',
      '潮池鉗蟹','燈籠水母','提燈鮟鱇','陶罐寄居蟹','石柱海鰻','刺泡河豚','珊瑚海馬',
      '紫晶蝠','漏電火花','鑽頭鼴鼠','晶背蜘蛛','礦脈蠕蟲','磁晶蜥蜴','礦燈幽靈',
      '霜火靈','冰盔企鵝','霜牙狼','冰錐海豹','雪絨蛾','歪帽雪偶','冰角兔',
      '熔渣小鬼','熔岩蠑螈','燃骨頭顱','煤爪獵犬','火山龜','餘燼鴉','暴走火爐')
ELITES=('木牙野豬','鐮葉螳螂','古墨章魚','三叉魚衛','稜晶蠍','紫晶石像鬼','雪原巨猿','極光雄鹿','熔鏈巨蛇','獄火鍛匠')
BOSSES=('苔鬚老樹怪','鏽甲守衛','色環石像','相位魔導士','燼角守衛')
dice=secrets.SystemRandom()
PARTY=4  # 共鬥一隊最多 4 人：再多就等不到每個人動腦
crowd=lambda n:1+1.2*(n-1)  # 怪物血量倍率：2 人 2.2、3 人 3.4、4 人 4.6
def enter(r,name,level=None,job=None,branch=None):
    name=string(name,16);decent(name)
    require(r['phase']=='wait' and len(r['players'])<40,'已開局或房間已滿')
    require(r['mode']!='raid' or len(r['players'])<PARTY,f'共鬥一隊最多 {PARTY} 人')
    require(all(p['name']!=name for p in r['players'].values()),'暱稱重複')
    token=secrets.token_hex(16)
    r['players'][token]=dict(name=name,score=0,alive=True,pick=None,right=0,history=[],hp=100,damage=0,hit=0,retired=False,vote=None,loss=0)
    if r.get('plus'):
        # 等級只影響本房間的生命與傷害，限制在 1 到 100
        level=level if type(level)==int and 1<=level<=100 else 1
        cap=100+2*(level-1)
        r['players'][token].update(level=level,job=job if job in JOBS else '',branch=branch if level>=50 and branch in ('storm','chrono') else '',cap=cap,hp=cap,run=0,out=[],card=-1,share=False,note='',route=None,gift=None,pace=0)
    return token

def encounter(r):
    count=sum(p['alive'] for p in r['players'].values())
    level=1+r['i']//5
    boss=(r['i']+1)%5==0
    old=r.get('enemy')
    if boss or not old or not old['hp']:
        base=(60 if boss else 24)+6*(level-1)
        elite=r.get('plus') and not boss and r.pop('next','')=='elite'
        if r.get('plus'):
            living=[p['level'] for p in r['players'].values() if p['alive']]
            r['might']=1+.01*(sum(living)/max(1,len(living))-1)
            base=round(base*1.25*(1.6 if elite else 1)*r['might'])
        hp=round(base*crowd(count))
        if r['i']==len(r['questions'])-1:hp=min(hp,r['questions'][r['i']]['level']*10*count)  # 最後一題也打得倒
        r['enemy']=dict(name=dice.choice(BOSSES if boss else ELITES if elite else FOES) if r.get('plus') else '燼角守衛' if boss else ('青苔史萊姆','紫晶蝠')[level%2],
                        boss=boss,elite=bool(elite),hp=hp,cap=hp,level=level,party=count)
    e=r['enemy']
    if count!=e['party']:
        ratio=crowd(count)/crowd(e['party'])
        e['cap']=max(1,round(e['cap']*ratio))
        e['hp']=min(e['cap'],ceil(e['hp']*ratio-1e-9))
        e['party']=count
    e.update(damage=0,attack=min(65,20+min(12,2*(count-1))+4*(e['level']-1)+
                                (12 if e['boss'] else 0)+3*r['questions'][r['i']]['level']))
    if r.get('plus'):e['attack']=min(90,round((e['attack']*.8+(6 if e['elite'] else 0))*(1+.7*(r['might']-1))))
    for p in r['players'].values():
        if p['alive']:p.update(damage=0,hit=0,vote=None)
        if r.get('plus'):p.update(out=[],share=False,note='',route=None,gift=None,pace=0)
    r['cheer']=False;r['log']=[]

def begin(r,now):
    r['i']+=1
    if r['i']>=len(r['questions']) or not any(p['alive'] for p in r['players'].values()):
        r.update(phase='done',end=now)
        return
    if r['mode']=='raid':encounter(r)
    for p in r['players'].values():p['pick']=None
    r['limit']=seconds(r['questions'][r['i']])
    r.update(phase='play',end=now+r['limit'])

def fight_plus(r,q):
    """有職業與技能牌的共鬥結算：先算傷害，再分擔受傷。"""
    e,living=r['enemy'],[p for p in r['players'].values() if p['alive']]
    right=[p for p in living if p['pick']==q['answer']]
    for p in living:
        rank,notes=1+.25*(p['level']//20),[]
        if p in right:
            p['run']+=1;k=1+.3*p['pace']
            if p['pace']>.02:notes.append(f"快答 +{round(30*p['pace'])}%")
            if p['job']=='mage' and p['pace']>=.9 and p.get('branch')=='storm':k*=1.5;notes.append('雷霆 +50%')
            elif p['job']=='mage' and p['pace']>=.75:k*=1.3;notes.append('疾雷 +30%')
            elif p['job']=='mage' and p['pace']<.25 and p.get('branch')!='chrono':k*=.9;notes.append('雷勢減弱 −10%')
            if p['job']=='ranger' and p['run']>1:k*=1+.06*rank*min(5,p['run']-1);notes.append('連珠')
            if r.get('cheer'):k*=1.5;notes.append('鼓舞')
            if p['job']=='bard':notes.append(f"戰歌 {p['right']%4 or 4}/4")
            p['damage']=round(q['level']*15*(1+.01*(p['level']-1))*k)
            e['damage']+=p['damage']
            p['score']+=round(q['level']*15*(1.5 if e.get('elite') else 1))
        else:
            p['run']=0;p['hit']=round(e['attack']*(1-.15*rank if p['job']=='knight' else 1))
        p['note']='、'.join(notes)
    guards=[(p,.5 if p['share'] else .3) for p in living if p['share'] or p['job']=='knight']
    for p in living:
        helpers=[(g,f) for g,f in guards if g is not p]
        if p['hit'] and helpers:
            g,f=max(helpers,key=lambda v:v[1]);moved=round(p['hit']*f)
            p['hit']-=moved;g['hit']+=moved;r['log'].append(f"{g['name']} 替 {p['name']} 擋下 {moved} 傷害")
    # 戰歌：自己累積答對四題，或全隊都答對就追加，同一題只追加一次
    team=len(right)==len(living)>=2
    for p in right:
        if p['job']=='bard' and (team or p['right']%4==0):
            more=round(p['damage']*.5*(1+.25*(p['level']//20)));e['damage']+=more;r['log'].append(f"{'全隊答對' if team else '累積答對 4 題'}，{p['name']} 的戰歌追加 {more} 傷害")
    for p in living:
        p['hp']=max(0,p['hp']-p['hit'])
    for p in right:
        if p['job']=='cleric' and p['run']%3==0:
            for x in living:
                if x['hp']:x['hp']=min(x['cap'],x['hp']+round(x['cap']*.06*(1+.25*(p['level']//20))))
            r['log'].append(f"{p['name']} 的晨光治療了全隊")
    for p in living:
        if p['hp']==0:
            p['alive']=False;p['loss']=(p['score']+1)//2;p['score']-=p['loss']

def take_route(r,now):
    """票數最多的路線獲選，同票隨機。沒有人投票就走一般路線。"""
    votes=[p['route'] for p in r['players'].values() if p['alive'] and p['route'] is not None]
    kind=r['routes'][0]
    if votes:
        top=max(votes.count(k) for k in set(votes))
        kind=r['routes'][dice.choice([k for k in sorted(set(votes)) if votes.count(k)==top])]
    r['picked']=dict(kind=kind,at=r['i']+1);r['routes']=[]
    real=dice.choice(('rest','chest','elite')) if kind=='odd' else kind
    r['picked']['real']=real
    gifts={}
    for token,p in r['players'].items():
        if not p['alive']:continue
        if real=='rest':p['hp']=min(p['cap'],p['hp']+round(p['cap']*.3))
        if real=='chest':gifts[token]=dice.choice(tuple(CARDS))
    if real=='elite':r['next']='elite'
    begin(r,now)
    for token,card in gifts.items():r['players'][token]['gift']=card

def tick(r,now):
    players=r['players'].values()
    if r['phase']=='play' and (now>=r['end'] or all(not p['alive'] or p['pick'] is not None for p in players)):
        q=r['questions'][r['i']]
        for p in players:
            if not p['alive']:continue
            p['history'].append(p['pick'])
            note_answer(mark(q),p['pick']==q['answer'])
            if r.get('plus') and r['mode']=='raid':
                p['right']+=p['pick']==q['answer']
                if p['right']==len(r['questions'])>=FULL:p['score']+=30
            elif p['pick']==q['answer']:
                p['score']+=q['level']*15
                if r['mode']=='raid':
                    p['damage']=q['level']*15
                    r['enemy']['damage']+=p['damage']
                p['right']+=1
                if p['right']==len(r['questions'])>=FULL:p['score']+=30
            elif r['mode']=='raid':
                p['hit']=r['enemy']['attack']
                p['hp']=max(0,p['hp']-p['hit'])
                if p['hp']==0:
                    p['alive']=False
                    p['loss']=(p['score']+1)//2
                    p['score']-=p['loss']
            else:
                p['score']=max(0,p['score']-10)
                if r['mode']=='fall':p['alive']=False
        if r['mode']=='raid':
            e=r['enemy']
            if r.get('plus'):fight_plus(r,q)
            e['hp']=max(0,e['hp']-e['damage'])
            r['pause']=any(not x['alive'] and len(x['history'])==r['i']+1 for x in players)
        r.update(phase='show',end=now+7)
    elif r['phase']=='show' and now>=r['end']:
        if r.get('pause') and any(x['alive'] for x in players) and r['i']+1<len(r['questions']):
            r.update(phase='choice',end=now+25)
        elif r.get('plus') and r['mode']=='raid' and not r['enemy']['hp'] and r['i']+1<len(r['questions']) and any(x['alive'] for x in players) and r['i']-r.get('voted',-2)>=2:
            r['voted']=r['i'];boss_next=(r['i']+2)%5==0
            r['routes']=dice.sample(('rest','chest','odd') if boss_next else ROUTES,3)
            r.update(phase='route',end=now+20)
        else:begin(r,now)
    elif r['phase']=='route' and (now>=r['end'] or all(not x['alive'] or x['route'] is not None for x in players)):take_route(r,now)
    elif r['phase']=='choice' and (now>=r['end'] or all(not x['alive'] or x['vote'] for x in players)):
        for x in players:
            if x['alive'] and x['vote']!='go':x.update(alive=False,retired=True)
        begin(r,now)

# The host serializes board writes under the same lock as room actions.
board_path=None
pictures={}
def picture_file(key):
    require(len(key)<=64 and key.isalnum(),'圖片識別碼格式錯誤')
    return board_path.with_name('forest_images')/(key+'.jpg')
def keep_picture(key,url):
    """只收 JPEG，另存成檔案，避免每次同步都重傳圖片。"""
    head='data:image/jpeg;base64,'
    require(isinstance(url,str) and url.startswith(head) and len(url)<=350000,'圖片需為 JPG 且小於 250 KB')
    try:raw=base64.b64decode(url[len(head):],validate=True)
    except ValueError:raise ValueError('圖片內容不完整') from None
    require(raw[:3]==b'\xff\xd8\xff','圖片格式錯誤')
    if not board_path:
        require(len(pictures)<400,'圖片已滿')
        pictures[key]=url
        return
    path=picture_file(key);path.parent.mkdir(exist_ok=True)
    require(sum(1 for _ in path.parent.iterdir())<400,'圖片已滿')
    path.write_bytes(raw)
def picture(key,who='',local=False):
    key=string(key,64)
    if board_path:
        # 還沒核可的照片，只有主機電腦和貼的人看得到
        book=json.loads(board_path.read_text('utf8')) if board_path.exists() else {'posts':[]}
        item=next((v for p in book['posts'] for v in (p,*p['answers']) if v['id']==key and v.get('image')),None)
        require(item is not None,'找不到圖片')
        require(item.get('ok') or local or item['owner']==who,'照片還沒經過主機電腦核可')
    else:
        require(key in pictures,'找不到圖片')
        return {'image':pictures[key]}
    path=picture_file(key)
    require(path.is_file(),'找不到圖片')
    return {'image':'data:image/jpeg;base64,'+base64.b64encode(path.read_bytes()).decode()}
def forest(data,local=False):
    key=string(data.get('identity'),100)
    require(len(key)>=24,'需要旅人識別碼')
    who=hashlib.sha256(key.encode()).hexdigest()
    book=json.loads(board_path.read_text('utf8')) if board_path and board_path.exists() else {'posts':[]}
    posts=book['posts']
    op=data.get('op','read')
    if op!='read':
        ref=string(data.get('ref'),64)
        post=next((v for v in posts if v['id']==ref),None)
        if op in ('ask','note','reply'):decent(data.get('name'),data.get('subject') if op!='reply' else '',data.get('text'))
        if op in ('ask','note'):
            if post:require(post['owner']==who,'識別碼衝突')
            else:
                value=data.get('value',0)
                require(type(value)==int and ((op=='note' and value==0) or (op=='ask' and 5<=value<=500)),'懸賞限 5 至 500 點')
                require(len(posts)<500,'告示牌已滿')
                if data.get('image'):keep_picture(ref,data['image'])
                place=data.get('place') or ('study' if op=='ask' else 'life')
                require(place in ('life','study') and (op=='note' or place=='study'),'分區不正確')
                posts.insert(0,dict(id=ref,place=place,image=bool(data.get('image')),ok=local,owner=who,author=string(data.get('name'),16),subject=string(data.get('subject'),32),
                    text=string(data.get('text'),600),value=value,answers=[],winner='',date=time.strftime('%m/%d %H:%M')))
        else:
            require(post is not None,'找不到告示')
            if op=='reply':
                require(not post['winner'],'已結案')
                require(len(post['answers'])<40,'回覆已滿')
                number=secrets.token_hex(8)
                if data.get('image'):keep_picture(number,data['image'])
                post['answers'].append(dict(id=number,image=bool(data.get('image')),ok=local,owner=who,author=string(data.get('name'),16),text=string(data.get('text'),600)))
            elif op in ('approve','remove'):
                require(local,'只有主機電腦能核可或移除內容')
                item=post if not data.get('answer') else next((a for a in post['answers'] if a['id']==data['answer']),None)
                require(item is not None,'找不到內容')
                if op=='approve':item['ok']=True
                else:
                    if item.get('image') and board_path:picture_file(item['id']).unlink(missing_ok=True)
                    pictures.pop(item['id'],None)
                    item.update(text='（內容已由主機移除）',author='—',image=False,gone=True)
                    if item is post:
                        item['subject']='已移除'
                        if post['value'] and not post['winner']:post['winner']='refund'
            elif op in ('accept','cancel'):
                require(post['owner']==who and post['value'] and not post['winner'],'只有出題人能結案一次')
                if op=='cancel':
                    require(all(a['owner']==who for a in post['answers']),'有解答後不能撤回')
                    post['winner']='refund'
                else:
                    choice=next((a for a in post['answers'] if a['id']==data.get('answer')),None)
                    require(choice and choice['owner']!=who,'請選擇有效解答')
                    post['winner']=choice['id']
            else:require(False)
        if board_path:
            tmp=board_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(book,ensure_ascii=False),'utf8')
            tmp.replace(board_path)
    visible=[];credits=[]
    def look(v):
        mine=v['owner']==who;has=v.get('image',False);hold=has and not v.get('ok')
        row=dict(mine=mine,hold=hold,gone=v.get('gone',False),image=has and (not hold or mine or local))
        # 舊紙條沒有經過過濾，顯示前再檢查一次
        if not row['gone'] and foul(v['text'],v.get('subject'),v['author']):
            row.update(text='（內容不適合公開，已隱藏）',author='旅人')
            if 'subject' in v:row['subject']='已隱藏'
        return row
    for v in posts:
        mine=v['owner']==who
        if (v['winner']=='refund' and mine) or any(a['owner']==who and a['id']==v['winner'] for a in v['answers']):
            credits.append(dict(id=v['id'],value=v['value']))
        row={k:v[k] for k in ('id','author','subject','text','value','winner','date')}
        row.update(place=v.get('place') or ('study' if v['value'] else 'life'),**look(v),answers=[{**{k:a[k] for k in ('id','author','text')},**look(a)} for a in v['answers']])
        visible.append(row)
    return dict(posts=visible,credits=credits,host=local)


def dispatch(data,now,local=False):
    action=data.get('action')
    for code in list(rooms):
        if now-rooms[code]['touch']>7200: del rooms[code]
    if action=='forest':return forest(data,local)
    if action=='picture':return picture(data.get('ref'),hashlib.sha256(str(data.get('identity','')).encode()).hexdigest(),local)
    if action=='tally':
        # 單人練習也回報對錯次數，不含暱稱與作答內容
        rows=data.get('rows',[])
        require(isinstance(rows,list) and len(rows)<=5)
        for row in rows:
            require(isinstance(row,dict) and type(row.get('ok'))==bool)
            q=row.get('q');require(isinstance(q,dict))
            opts=q.get('options');require(isinstance(opts,list) and len(opts)==4)
            note_answer(mark(dict(prompt=string(q.get('prompt'),900),options=[string(v,150) for v in opts])),row['ok'])
        return {}
    if action=='stats':
        items=data.get('items',[])
        require(isinstance(items,list) and len(items)<=40)
        out=[]
        for q in items:
            require(isinstance(q,dict) and isinstance(q.get('options'),list) and len(q['options'])==4)
            out.append(tally.get(mark(dict(prompt=string(q.get('prompt'),900),options=[string(v,150) for v in q['options']])),[0,0]))
        return {'stats':out}
    if action=='plaza':
        for k in list(plaza):
            if now-plaza[k][0]>3:del plaza[k]
        who=string(data.get('id'),60)
        require(who in plaza or len(plaza)<40)
        x,z=data.get('x'),data.get('z')
        require(all(type(v) in (int,float) for v in (x,z)) and -14<=x<=14 and -6<=z<=6)
        name=string(data.get('name'),16)
        if foul(name):name='旅人'
        plaza[who]=(now,dict(x=x,z=z,name=name,wave=data.get('wave') is True))
        if 'a' in data:
            angle=data['a']
            require(type(angle) in (int,float) and -3.15<=angle<=3.15)
            plaza[who][1].update(a=angle,moving=data.get('moving') is True)
        if 'look' in data:
            require(type(data['look'])==int and data['look']//100 in (0,1) and 22<=data['look']%100<=27,'造型不存在')
            plaza[who][1]['look']=data['look']
        return dict(others=[p for k,(_,p) in plaza.items() if k!=who])
    if action=='publish':
        require(len(library)<100,'題庫已滿')
        key=secrets.token_hex(5)
        b=decent_bank(validate(data.get('bank')))
        require(local or not any(q.get('image') for q in b['questions']),'附照片的題庫要從主機電腦分享')
        library[key]=b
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
        require(data.get('mode') in ['fall','points','raid'])
        r=dict(**b,players={},i=-1,phase='wait',end=0,mode=data['mode'],touch=now,game=secrets.token_hex(10))
        if r['mode']=='raid' and data.get('plus') is True:r['plus']=True
        token=enter(r,data.get('name'),data.get('level'),data.get('job'),data.get('branch'))
        r['owner']=token
        rooms[code]=r
    else:
        code=string(data.get('code'),6)
        require(code in rooms,'找不到房間，請確認代碼或重新開房')
        r=rooms[code]
        token=enter(r,data.get('name'),data.get('level'),data.get('job'),data.get('branch')) if action=='join' else string(data.get('token'))
        require(token in r['players'],'不在房間內')
    r['touch']=now
    tick(r,now)
    p=r['players'][token]
    if action=='leave':
        # 離開的人不再拖住倒數，也不保留未結算點數
        if r['phase']=='wait':
            del r['players'][token]
            if not r['players']:del rooms[code]
            elif r['owner']==token:r['owner']=next(iter(r['players']))
        elif r['phase']!='done' and p['alive']:
            p.update(alive=False,score=0)
            tick(r,now)
        return {}
    if action=='start':
        require(r['owner']==token and r['phase']=='wait' and len(r['players'])>=2,'至少兩位玩家，由房主開始')
        begin(r,now)
    if action=='decide' and r['phase']=='choice' and r['i']==data.get('i') and p['alive'] and not p['vote']:
        require(data.get('vote') in ('go','leave'))
        p['vote']=data['vote']
        if p['vote']=='leave':p.update(alive=False,retired=True)
        tick(r,now)
    if action=='route' and r['phase']=='route' and p['alive'] and data.get('i')==r['i']:
        require(type(data.get('pick'))==int and 0<=data['pick']<len(r['routes']))
        p['route']=data['pick'];tick(r,now)
    if action=='card' and r.get('plus') and r['phase']=='play' and data.get('i')==r['i'] and p['alive'] and p['pick'] is None and p['card']!=r['i']:
        kind=data.get('kind');require(kind in CARDS,'沒有這種技能牌')
        p['card']=r['i']
        if kind=='hint':p['out']=dice.sample([k for k in range(4) if k!=r['questions'][r['i']]['answer']],2)
        if kind=='share':p['share']=True
        if kind=='cheer':r['cheer']=True
        if kind=='mend':
            for x in r['players'].values():
                if x['alive']:x['hp']=min(x['cap'],x['hp']+20)
        r['log'].append(f"{p['name']} 使用了{CARDS[kind]}")
    if action=='answer':
        a=data.get('pick')
        require(type(a)==int and a in range(4))
        if r['phase']=='play' and data.get('i')==r['i'] and p['alive'] and p['pick'] is None:
            p['pick']=a
            if r.get('plus'):p['pace']=max(0,min(1,(r['end']-now)/r['limit']))
            tick(r,now)
    q=dict(r['questions'][r['i']]) if r['phase'] in ['play','show'] else None
    if r['phase']=='play':q.pop('answer');q.pop('why',None)
    peers=[dict(name=x['name'],hp=x['hp'],retired=x['retired'],score=x['score'],alive=x['alive'],pick=x['pick'] if r['phase']=='show' else None,ready=x['pick'] is not None,**({'cap':x['cap'],'level':x['level'],'job':x['job'],'route':x['route']} if r.get('plus') else {})) for x in r['players'].values()]
    recap=[]
    if r['phase']=='done':
        for i,item in enumerate(r['questions']):
            votes=[x['history'][i] for x in r['players'].values() if len(x['history'])>i]
            if not votes:break
            recap.append(dict(number=i+1,counts=[votes.count(k) for k in (0,1,2,3,None)],
                              errors=len(votes)-votes.count(item['answer']),question=item))
        recap.sort(key=lambda row:-row['errors'])
    return dict(plus=bool(r.get('plus')),routes=r.get('routes',[]),picked=r.get('picked'),log=r.get('log',[]),enemy=r.get('enemy'),recap=recap,code=code,token=token,host=token==r['owner'],phase=r['phase'],i=r['i'],total=len(r['questions']),
                remaining=max(0,r['end']-now),q=q,me=p,players=peers,mode=r['mode'],subject=r['subject'],limit=r.get('limit',90),
                game=r['game'],progress=[dict(q=r['questions'][i],pick=a) for i,a in enumerate(p['history'])] if action=='resume' or r['phase']=='done' or not p['alive'] else [])

# 截圖出題在鎖外執行，等待模型時不會卡住同學的房間
ai_key=''
ai_busy=threading.Semaphore(2)
ai_last={}
def ai(data,client):
    global ai_key
    import ai_quiz
    action,local=data.get('action'),client in ('127.0.0.1','::1')
    key=ai_key or os.environ.get('GROQ_API_KEY','')
    if action=='status':return dict(ready=bool(key),local=local,model=os.environ.get('GROQ_MODEL') or ai_quiz.DEFAULT_MODEL)
    if action=='key':
        require(local,'只能在主機電腦上設定金鑰')
        ai_key=ai_quiz._credentials(data.get('key'),ai_quiz.DEFAULT_MODEL,1)[0]
        return {}
    if action=='prompt':return {'prompt':ai_quiz.prompt_for(data.get('count'),data.get('level'))}
    if action=='convert':return ai_quiz.convert(data.get('text'))
    if action=='paperPrompt':return {'prompt':ai_quiz.paper_prompt(data.get('count'),data.get('level'),data.get('subject'))}
    require(action in ('quiz','rate','ask','paper'))
    require(key,'主機尚未設定 Groq API 金鑰')
    now=time.monotonic()
    require(now-ai_last.get(client,-99)>=(8 if action=='quiz' else 3),'請稍等幾秒再出題')
    require(ai_busy.acquire(blocking=False),'其他同學正在出題，請稍後再試')
    try:
        ai_last[client]=now
        if action=='rate':return ai_quiz.rate(data.get('question'),key)
        if action=='ask':return ai_quiz.tutor(data.get('question'),data.get('subject'),data.get('image'),data.get('history'),key)
        if action=='paper':return ai_quiz.paper(data.get('text'),data.get('image'),data.get('count'),data.get('level'),data.get('subject'),key)
        return ai_quiz.make_quiz(data.get('image'),data.get('count'),data.get('level'),key)
    finally:ai_busy.release()

class Handler(BaseHTTPRequestHandler):
    timeout=15  # 未送完的請求不會一直佔用執行緒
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
            require(self.path in ('/api','/ai') and self.headers.get_content_type()=='application/json')
            require(not self.headers.get('Origin') or urlparse(self.headers['Origin']).netloc==self.headers['Host'])
            length=int(self.headers.get('Content-Length','0'))
            require(0<length<=(3000000 if self.path=='/ai' else 2500000),'傳送的資料過大')
            obj=json.loads(self.rfile.read(length))
            require(isinstance(obj,dict))
            if self.path=='/ai':resp=json.dumps(ai(obj,self.client_address[0]),ensure_ascii=False).encode()
            else:
                with lock:resp=json.dumps(dispatch(obj,time.monotonic(),self.client_address[0] in ('127.0.0.1','::1')),ensure_ascii=False).encode()
            self.send(resp)
        except (ValueError,TypeError,KeyError,RecursionError) as exc:
            self.send(json.dumps({'error':str(exc)[:120]}).encode(),code=400)
    def log_message(self,*args):pass
if __name__=='__main__':
    board_path=Path(__file__).with_name('forest_private.json')
    lan='--lan' in sys.argv
    port=8790
    server=ThreadingHTTPServer(('0.0.0.0' if lan else '127.0.0.1',port),Handler)
    print('http://127.0.0.1:8790/',flush=True)
    if lan:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith('127.'):print('http://'+ip+':8790/',flush=True)
    server.serve_forever()
