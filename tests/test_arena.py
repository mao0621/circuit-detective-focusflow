import json
import arena

def sample():
    return json.loads((arena.ROOT/'samples.json').read_text('utf8'))[0]

def test_bank():
    data=json.loads(arena.render().split("const bank=",1)[1].split(";\nconst $",1)[0])
    assert len(data['demo'])==17
    assert {q['ch'] for q in data['demo']}==set(range(1,14))
    assert all(len(set(q['options']))==4 and q['miss']==0 for q in data['demo'])

def test_history():
    r={'case':sample(),'category':'節點','attempts':[{'outcome':v} for v in ['正確','錯誤','待確認']]}
    cards,n=arena.cards([r,dict(r,attempts=[])])
    assert not n and len(cards)==1 and cards[0]['miss']==3
    assert cards[0]['options'][0]=='4 V'

def test_privacy():
    q=sample()
    q['question']='</script><svg onload=alert(1)>'
    text=arena.render([dict(case=q,category='節點',reflection='PRIVATE',analysis={'answer':'PRIVATE'})])
    assert text.count('</script>')==1 and 'PRIVATE' not in text and '<svg onload' not in text

def test_skip():
    assert arena.cards([{'case':{'topic':'unknown'}}])==([],1)
