import pytest
import city_server as s
import json,arena

def bank(n=2):
    q=dict(options=['A','B','C','D'],prompt='choose A',answer=0,level=2,fig='node')
    return dict(subject='A',name='exercise',questions=[q for _ in range(n)])

def start(mode='fall',n=2):
    host=s.dispatch(dict(action='create',bank=bank(n),name='a',mode=mode),0)
    peer=s.dispatch(dict(action='join',code=host['code'],name='b'),1)
    def call(who,now,action='poll',**data):
        return s.dispatch(dict(action=action,code=who['code'],token=who['token'],**data),now)
    with pytest.raises(ValueError):call(peer,2,'start')
    assert 'answer' not in call(host,3,'start')['q']
    return call,host,peer

def test_fall():
    call,a,b=start()
    assert call(a,4,'answer',i=0,pick=0)['phase']=='play'
    assert call(a,5,'answer',i=0,pick=3)['me']['pick']==0
    assert not call(b,6,'answer',i=0,pick=1)['me']['alive']
    assert call(b,14)['i']==1
    assert call(a,15,'answer',i=1,pick=0)['me']['score']==60
    assert call(b,23)['phase']=='done'

def test_points():
    call,a,b=start('points')
    call(a,4,'answer',i=0,pick=0)
    call(b,4,'answer',i=0,pick=1)
    assert call(b,12)['me']['alive']
    assert call(a,13,'answer',i=0,pick=0)['me']['pick'] is None
    r=call(a,400)
    assert r['me']['score']==20 and r['phase']=='show'

def test_full_clear_bonus_needs_five_questions():
    for n,expected in ((1,30),(4,120),(5,180)):
        call,a,b=start('points',n)
        for i in range(n):
            t=10+20*i
            call(a,t,'answer',i=i,pick=0)
            score=call(b,t+1,'answer',i=i,pick=1)['players'][0]['score']
            call(a,t+10)
        assert score==expected

def test_limits():
    assert len(s.validate(bank(40))['questions'])==40
    for n in [0,41]:
        with pytest.raises(ValueError):s.validate(bank(n))
    data=bank()
    data['questions'][0]['answer']=False
    with pytest.raises(ValueError):s.validate(data)

def test_library():
    k=s.dispatch({'action':'publish','bank':bank()},1)['key']
    assert k in s.dispatch({'action':'list'},2)['banks']
    assert s.dispatch({'action':'get','key':k},3)['subject']=='A'

def test_city_export():
    assert '/*BANK*/null' not in arena.city()
    assert len(json.loads(arena.city().split('const bank=')[1].split(';\nconst $')[0])['demo'])==17

def test_resume_only_reveals_completed_questions():
    call,a,b=start('points')
    call(a,4,'answer',i=0,pick=1)
    x=call(a,5,'resume')
    assert not x['progress'] and 'answer' not in x['q']
    assert x['me']['pick']==1 and call(b,5)['players'][0]['pick'] is None
    call(b,6,'answer',i=0,pick=0)
    y=call(a,14,'resume')
    assert y['progress'][0]['pick']==1 and 'answer' not in y['q']
    assert y['game']==x['game'] and len(y['progress'])==1
    call(a,15,'answer',i=1,pick=0)
    call(b,16,'answer',i=1,pick=0)
    for t in (24,25):
        result=call(b,t,'resume')
        assert len(result['progress'])==2 and result['me']['score']==60

def test_eliminated_history_stops():
    call,a,b=start()
    call(a,4,'answer',i=0,pick=3)
    call(b,5,'answer',i=0,pick=0)
    call(b,13)
    call(b,14,'answer',i=1,pick=0)
    assert len(call(a,22,'resume')['progress'])==1

def test_discussion_counts_only_active_players():
    call,a,b=start()
    assert not call(a,4,'answer',i=0,pick=1)['recap']
    assert not call(b,5,'answer',i=0,pick=0)['recap']
    call(b,13)
    call(b,400)
    rows=call(b,408)['recap']
    assert rows[0]['counts']==[1,1,0,0,0]
    assert rows[1]['counts']==[0,0,0,0,1]
    assert all(r['errors']==1 for r in rows)

def test_duplicate_ids():
    data=bank()
    for item in data['questions']:item['id']='same'
    with pytest.raises(ValueError):s.validate(data)

def test_plaza_presence():
    def visit(i,t,x=1):
        return s.dispatch(dict(action='plaza',id=i,name='visitor',x=x,z=1,wave=True),t)['others']
    assert not visit('one',10)
    assert visit('two',11)==[dict(name='visitor',x=1,z=1,wave=True)]
    assert not visit('two',15)
    with pytest.raises(ValueError):visit('one',16,999)

def test_forest_exchange(tmp_path,monkeypatch):
    monkeypatch.setattr(s,'board_path',tmp_path/'forest_private.json')
    def act(user,op='read',ref='1',**kw):
        return s.dispatch(dict(action='forest',op=op,ref=ref,name=user,identity=user*32,subject='電路學',**kw),1)
    for _ in range(2):
        assert len(act('a','ask',value=20,text='x')['posts'])==1
    own=act('a','reply',text='補充條件')['posts'][0]['answers'][0]['id']
    with pytest.raises(ValueError):act('a','accept',answer=own)  # 可以回話，但不能採納自己
    b=act('b','reply',text='result')
    ans=b['posts'][0]['answers'][1]['id']
    assert 'owner' not in str(b)
    with pytest.raises(ValueError):act('b','accept',answer=ans)
    with pytest.raises(ValueError):act('a','cancel')
    assert not act('a','accept',answer=ans)['credits']
    with pytest.raises(ValueError):act('a','accept',answer=ans)
    assert act('b')['credits']==[dict(id='1',value=20)]
    act('a','ask','2',value=10,text='y')
    assert act('a','cancel','2')['credits']==[dict(id='2',value=10)]
    with pytest.raises(ValueError):act('a','cancel','2')
    act('c','note','3',text='hi')
    assert act('a','reply','3',text='hello')['posts'][0]['answers'][0]['text']=='hello'
    assert act('b')['posts'][0]['text']=='hi'
    for v in [0,-1,501,5.5]:
        with pytest.raises(ValueError):act('c','ask','4',text='z',value=v)

def test_raid_death_and_choice():
    for vote in ('go','leave',None):
        call,a,b=start('raid',8)
        for i in range(5):
            t=5+i*10
            x=call(a,t,'answer',i=i,pick=0)
            y=call(b,t,'answer',i=i,pick=0 if not i else 2)
            if not i:
                assert y['enemy']['damage']==60 and y['enemy']['hp']==0
            assert y['enemy']['boss']==(i==4)
            call(a,t+8)
        assert y['me']['hp']==0 and y['me']['score']==15 and y['me']['loss']==15
        assert call(a,54)['phase']=='choice'
        z=call(a,55,'decide',vote=vote,i=4) if vote else call(a,80)
        assert z['me']['score']==150
        if vote=='go':
            assert z['phase']=='play' and z['enemy']['party']==1 and z['enemy']['hp']==47
            assert call(b,56,'answer',i=5,pick=0)['me']['score']==15
        else:assert z['phase']=='done' and z['me']['retired']

def test_raid_wipe():
    call,a,b=start('raid',8)
    for i in range(4):
        t=5+i*10
        call(a,t,'answer',i=i,pick=2)
        call(b,t,'answer',i=i,pick=1)
        end=call(a,t+8)
    assert end['phase']=='done' and end['me']['hp']==0

def test_final_boss_can_be_defeated():
    call,a,b=start('raid',5)
    for i in range(5):
        t=5+i*10
        call(a,t,'answer',i=i,pick=0)
        end=call(b,t,'answer',i=i,pick=0)
        if i<4:call(a,t+8)
    assert end['enemy']['boss'] and end['enemy']['hp']==0

def test_leaving_does_not_stall_the_team():
    call,a,b=start('points',5)
    call(b,5,'leave')
    z=call(a,6,'answer',i=0,pick=0)
    assert z['phase']=='show' and z['players'][1]['score']==0

def test_leaving_the_lobby_hands_over_the_room():
    host=s.dispatch(dict(action='create',bank=bank(5),name='a',mode='raid'),0)
    peer=s.dispatch(dict(action='join',code=host['code'],name='b'),1)
    s.dispatch(dict(action='leave',code=host['code'],token=host['token']),2)
    left=s.dispatch(dict(action='poll',code=host['code'],token=peer['token']),3)
    assert left['host'] and len(left['players'])==1

def test_forest_pictures(tmp_path,monkeypatch):
    import base64
    monkeypatch.setattr(s,'board_path',tmp_path/'forest_private.json')
    jpg='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255,9])).decode()
    def act(op,ref,**kw):
        return s.dispatch(dict(action='forest',op=op,ref=ref,name='a',identity='a'*32,subject='電路學',**kw),1)
    posts=act('note','abc1',text='看圖',value=0,image=jpg)['posts']
    assert posts[0]['image'] is True and jpg not in str(posts)
    with pytest.raises(ValueError):s.dispatch(dict(action='picture',ref='abc1'),1)  # 還沒核可
    assert s.dispatch(dict(action='picture',ref='abc1',identity='a'*32),1)=={'image':jpg}
    number=act('reply','abc1',text='回覆',image=jpg)['posts'][0]['answers'][0]['id']
    assert s.dispatch(dict(action='picture',ref=number),1,True)['image']==jpg
    for bad in ('data:image/png;base64,AAAA','data:image/jpeg;base64,AAAA','https://example.com/a.jpg'):
        with pytest.raises(ValueError):act('note','abc2',text='x',value=0,image=bad)
    for bad in ('../forest_private','none'):
        with pytest.raises(ValueError):s.dispatch(dict(action='picture',ref=bad),1)
    assert len(act('read','x')['posts'])==1

def test_plaza_outfit():
    def visit(i,**kw):return s.dispatch(dict(action='plaza',id=i,name='v',x=1,z=1,**kw),100)['others']
    visit('look-a',look=25)
    assert visit('look-b')[0]['look']==25
    visit('look-a',look=125)
    assert visit('look-b')[0]['look']==125
    for bad in (21,28,121,225,-75,'25',True):
        with pytest.raises(ValueError):visit('look-a',look=bad)
    s.plaza.clear()

def test_textbook_shelf():
    from textbank import load
    books=load();ids=[]
    assert [b['subject'] for b in books][:5]==['電路學','電磁學','微積分','工程數學','複變函數']
    assert [len(b['volumes']) for b in books][:5]==[19,10,16,16,12]
    assert all(b.get('ai') for b in books[5:])
    for book in books:
        for v in book['volumes']:
            assert v['points'] and v['formulas'] and set(v['refs'])<=set(book['sources'])
            assert all(q['ch']==str(v['no']) for q in v['questions'])
            assert len(s.validate(dict(subject=book['subject'],name=v['title'],questions=v['questions']))['questions'])==len(v['questions'])
            ids+=[q['id'] for q in v['questions']]
    assert len(set(ids))==len(ids)

def test_answer_time_follows_the_question():
    s.tally.clear()
    q=dict(prompt='求電流。',options=['1 A','2 A','3 A','4 A'],level=1)
    assert s.seconds(q)==90
    for key in ('fig','art','image'):assert s.seconds(dict(q,**{key:'x'}))==120
    assert s.seconds(dict(q,level=2))==150 and s.seconds(dict(q,level=3))==210
    assert s.seconds(dict(q,prompt='長'*300))==150
    assert s.seconds(dict(q,level=3,time=45))==45
    for ok in (False,False,True):s.note_answer(s.mark(q),ok)
    assert s.seconds(q)==150
    for _ in range(2):s.note_answer(s.mark(q),True)
    assert s.seconds(q)==120
    s.tally.clear()

def test_rooms_use_the_chosen_time():
    b=bank(2)
    for q in b['questions']:q['time']=45
    host=s.dispatch(dict(action='create',bank=b,name='a',mode='points'),0)
    s.dispatch(dict(action='join',code=host['code'],name='b'),1)
    r=s.dispatch(dict(action='start',code=host['code'],token=host['token']),3)
    assert r['limit']==45 and r['remaining']==45
    assert s.dispatch(dict(action='poll',code=host['code'],token=host['token']),49)['phase']=='show'

def test_question_extras_are_checked():
    import base64
    b=bank(1);q=b['questions'][0]
    q.update(time=240,art='R 0 0 2 0|4 Ω',why='V = IR',image='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255,1])).decode())
    out=s.validate(b)['questions'][0]
    assert all(out[k]==q[k] for k in ('time','art','why','image'))
    for bad in (dict(time=5),dict(time=True),dict(time=5000),dict(art='<script>'),dict(image='https://x.tw/a.jpg'),dict(image='data:image/jpeg;base64,AAAA')):
        with pytest.raises(ValueError):s.validate(dict(b,questions=[dict(q,**bad)]))

def test_solo_results_feed_the_tally():
    s.tally.clear();q=dict(prompt='求電壓。',options=['1 V','2 V','3 V','4 V'])
    for _ in range(3):s.dispatch(dict(action='tally',rows=[dict(q=q,ok=False)]),1)
    mixed=dict(q,options=q['options'][::-1])
    assert s.dispatch(dict(action='stats',items=[mixed]),1)=={'stats':[[3,3]]}
    for bad in ([dict(q=q,ok=1)],[dict(ok=True)],'x',[dict(q=q,ok=True)]*6):
        with pytest.raises(ValueError):s.dispatch(dict(action='tally',rows=bad),1)
    s.tally.clear()

def test_circuit_bank_is_mostly_textbook_level():
    from textbank import load
    qs=[q for v in load()[0]['volumes'] for q in v['questions']]
    assert sum(q['level']>1 for q in qs)>=.8*len(qs) and sum('art' in q for q in qs)>=100
    assert all(q.get('why') for q in qs if 'art' in q)

def plus(jobs=('', ''),n=8,levels=(1,1)):
    host=s.dispatch(dict(action='create',bank=bank(n),name='a',mode='raid',plus=True,job=jobs[0],level=levels[0]),0)
    peer=s.dispatch(dict(action='join',code=host['code'],name='b',job=jobs[1],level=levels[1]),0)
    call=lambda who,t,action='poll',**kw:s.dispatch(dict(action=action,code=host['code'],token=who['token'],**kw),t)
    call(host,0,'start');return call,host,peer,s.rooms[host['code']]

def test_plus_speed_and_level():
    call,a,b,r=plus(levels=(1,51));r['enemy'].update(hp=9999,cap=9999)
    assert r['players'][b['token']]['cap']==200
    call(a,0,'answer',i=0,pick=0);z=call(b,r['limit']/2,'answer',i=0,pick=0)
    q=r['questions'][0]['level']*15
    assert r['players'][a['token']]['damage']==round(q*1.3) and z['me']['damage']==round(q*1.5*1.15)

def test_plus_share_and_cards():
    call,a,b,r=plus(('knight',''));r['enemy'].update(hp=9999,cap=9999,attack=40)
    z=call(b,1,'card',i=0,kind='hint');assert len(z['me']['out'])==2 and 0 not in z['me']['out']
    call(b,2,'card',i=0,kind='cheer');assert not r['cheer']
    call(a,3,'answer',i=0,pick=0);z=call(b,4,'answer',i=0,pick=1)
    assert z['me']['hit']==28 and r['players'][a['token']]['hit']==12 and z['log']

def test_plus_bard_and_route_vote():
    call,a,b,r=plus(('bard',''));r['enemy'].update(hp=1,cap=1)
    call(a,1,'answer',i=0,pick=0);z=call(b,2,'answer',i=0,pick=0)
    assert any('戰歌' in v for v in z['log']) and not z['enemy']['hp']
    z=call(a,10);assert z['phase']=='route' and len(z['routes'])==3
    r['routes']=['fight','rest','elite'];r['players'][a['token']]['hp']=10
    call(a,11,'route',i=0,pick=1);z=call(b,12,'route',i=0,pick=1)
    assert z['phase']=='play' and z['i']==1 and z['picked']['kind']=='rest' and r['players'][a['token']]['hp']==40

def test_forest_places(tmp_path,monkeypatch):
    monkeypatch.setattr(s,'board_path',tmp_path/'forest_private.json')
    go=lambda **kw:s.dispatch(dict(action='forest',name='a',identity='a'*32,subject='生活',text='hi',**kw),1)
    go(op='note',ref='x1');go(op='note',ref='x2',place='study');out=go(op='ask',ref='x3',value=5)
    assert [p['place'] for p in out['posts']]==['study','study','life']


def test_raid_party_limit_and_scaling():
    assert [round(s.crowd(n),1) for n in (1,2,3,4)]==[1,2.2,3.4,4.6]
    for n in (2,3,4):
        r=s.dispatch(dict(action='create',mode='raid',bank=bank(8),name='p0'),0);code=r['code'];mates=[r]
        for i in range(1,n):mates.append(s.dispatch(dict(action='join',code=code,name='p%d'%i),0))
        s.dispatch(dict(action='start',code=code,token=r['token']),1)
        e=s.rooms[code]['enemy'];assert e['party']==n and e['hp']==e['cap']==round(24*s.crowd(n))
    r=s.dispatch(dict(action='create',mode='raid',bank=bank(5),name='q0'),0)
    for i in range(1,4):s.dispatch(dict(action='join',code=r['code'],name='q%d'%i),0)
    with pytest.raises(ValueError):s.dispatch(dict(action='join',code=r['code'],name='q4'),0)

def test_foul_words_are_caught_without_blocking_circuit_talk():
    for bad in ('幹你娘','幹 你 娘','幹.你.娘','你他媽的','ｆｕｃｋ you','f*ck','F u c k','看porn','裸\u200b照','約炮嗎','白癡','www.abc.com','請看 http://a.b','bad-site.xyz','data:image/png;base64,AA','0912-345-678','a123456789','me@mail.com'):
        assert s.foul(bad),bad
    for fine in ('線性交流電路','極性交替變化','在路口交會的兩條線','窗口交換','低能階電子','過去死背公式，現在會列式','教室靠北邊那側','十六進位 C1580000₁₆','主幹線與支路','晶圓表面腐蝕性侵蝕','這支那支電阻','計算機八進位','操作點 Q','R1=2 kΩ, V=12 V','class A 放大器','assume i1=i2','電容 A 片面積','浸淫多年','0.0912345678 A','大家加油！','不要做愛哭的人'):
        assert not s.foul(fine),fine

def test_the_shipped_questions_pass_the_filter():
    import json,pathlib
    base = pathlib.Path(s.__file__).parent
    # Quiz files only. Firebase policy strings are not student submissions.
    for filename in ('circuits40.json', 'calculus.json', 'samples.json'):
        f = base / filename
        def walk(v):
            if isinstance(v,str):assert s.foul(v) in ('','公開內容不能放網址或圖片連結'),(f.name,v[:80])
            elif isinstance(v,dict):[walk(x) for x in v.values()]
            elif isinstance(v,list):[walk(x) for x in v]
        walk(json.loads(f.read_text('utf8')))

def test_foul_content_is_rejected_everywhere(tmp_path,monkeypatch):
    monkeypatch.setattr(s,'board_path',tmp_path/'forest_private.json')
    go=lambda **kw:s.dispatch({**dict(action='forest',op='note',ref='z1',name='a',identity='a'*32,subject='生活',text='hi'),**kw},1)
    for kw in (dict(text='幹你娘'),dict(name='幹你娘'),dict(subject='色情')):
        with pytest.raises(ValueError):go(**kw)
    b=bank(5);b['questions'][0]['hint']='看 porn'
    with pytest.raises(ValueError):s.dispatch(dict(action='publish',bank=b),0)
    with pytest.raises(ValueError):s.dispatch(dict(action='create',mode='points',bank=bank(5),name='白痴'),0)
    s.plaza.clear();s.dispatch(dict(action='plaza',id='p1',name='白痴',x=0,z=0),0)
    assert s.dispatch(dict(action='plaza',id='p2',name='乙',x=0,z=0),0)['others'][0]['name']=='旅人'

def test_photos_wait_for_the_host(tmp_path,monkeypatch):
    import base64
    monkeypatch.setattr(s,'board_path',tmp_path/'forest_private.json')
    jpg='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255,9])).decode()
    def act(user,op='read',local=False,**kw):return s.dispatch({**dict(action='forest',op=op,ref='w1',name=user,identity=user*32,subject='電路學'),**kw},1,local)['posts'][0]
    see=lambda user:s.dispatch(dict(action='picture',ref='w1',identity=user*32),1)
    row=act('a','ask',value=20,text='看圖',image=jpg);assert row['image'] and row['hold']
    row=act('b');assert row['hold'] and not row['image']
    with pytest.raises(ValueError):see('b')
    for op in ('approve','remove'):
        with pytest.raises(ValueError):act('a',op)
    act('h','approve',True);assert act('b')['image'] and see('b')['image']==jpg
    act('h','remove',True);row=act('b');assert row['gone'] and not row['image'] and row['winner']=='refund' and '看圖' not in str(row)
    assert not list((tmp_path/'forest_images').iterdir())
    with pytest.raises(ValueError):see('b')
    assert s.dispatch(dict(action='forest',op='read',identity='a'*32),1)['credits']==[{'id':'w1','value':20}]
