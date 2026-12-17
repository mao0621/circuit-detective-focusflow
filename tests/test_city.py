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
    assert call(a,15,'answer',i=1,pick=0)['me']['score']==90
    assert call(b,23)['phase']=='done'

def test_points():
    call,a,b=start('points')
    call(a,4,'answer',i=0,pick=0)
    call(b,4,'answer',i=0,pick=1)
    assert call(b,12)['me']['alive']
    assert call(a,13,'answer',i=0,pick=0)['me']['pick'] is None
    r=call(a,75)
    assert r['me']['score']==20 and r['phase']=='show'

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
