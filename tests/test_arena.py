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

def ranks(questions):
    out=[]
    for q in questions:
        try: values=[abs(float(x.split()[0])) for x in q['options']]
        except ValueError: continue
        out.append(sorted(values).index(values[q.get('answer',0)])+1)
    return out

def test_option_size_gives_no_clue():
    demo=json.loads(arena.render().split("const bank=",1)[1].split(";\nconst $",1)[0])['demo']
    assert set(ranks(demo[:10]))=={1,2,3,4}
    bank=json.loads((arena.ROOT/'circuits40.json').read_text('utf8'))['questions']
    assert len(bank)==40
    for kind in {q['kind'] for q in bank}:
        assert sorted(ranks([q for q in bank if q['kind']==kind]))==[1,1,2,2,3,3,4,4]

def test_distractors_follow_known_mistakes():
    case=sample()
    solved=arena.solve_case(case)['result']
    wrong=arena.mistakes(case,'voltage_A',solved)
    assert 6 in wrong and 8 in wrong          # 漏列一條接地支路、取到 R1 兩端電壓
    for seed in range(4):
        values=arena.choose(4,wrong,f'{seed:08x}')
        assert len(values)==3 and sum(abs(v)<4 for v in values)==seed

def test_privacy():
    q=sample()
    q['question']='</script><svg onload=alert(1)>'
    text=arena.render([dict(case=q,category='節點',reflection='PRIVATE',analysis={'answer':'PRIVATE'})])
    assert text.count('</script>')==1 and 'PRIVATE' not in text and '<svg onload' not in text

def test_skip():
    assert arena.cards([{'case':{'topic':'unknown'}}])==([],1)
