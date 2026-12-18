import base64, json
import ai_quiz, city_server as s
from ai_client import AIClientError

GOOD={'prompt':'12 V 電源串聯 2 kΩ 與 4 kΩ，求 4 kΩ 兩端電壓。','kind':'分壓','level':1,'unit':'V','calc':'12*4/(2+4)','wrong':['12*2/(2+4)','12*4/2','12/(2+4)'],'hint':'先求總電阻'}

def fails(f,*a):
    try:f(*a)
    except ValueError:return True
    return False

def test_answer_is_computed_not_trusted():
    out=ai_quiz.build({'summary':'分壓','uncertain':[],'questions':[dict(GOOD,answer='999 V')]})
    q=out['questions'][0]
    assert q['options'][q['answer']]=='8 V' and len(set(q['options']))==4
    s.validate({'subject':'電路學','name':'AI','questions':out['questions']})

def test_bad_questions_are_dropped():
    bad=[dict(GOOD,prompt='a',calc='__import__("os")'),dict(GOOD,prompt='b',wrong=['8','8.01','12*4/6']),dict(GOOD,prompt='c',calc='1/0'),'x',{}]
    out=ai_quiz.build({'questions':[GOOD]+bad})
    assert len(out['questions'])==1 and out['dropped']==5
    assert fails(ai_quiz.build,{'questions':bad})

def test_expression_limits():
    assert abs(ai_quiz.compute('100*exp(-1)+sin(rad(30))')-37.2879)<.001
    for text in ('9**9**9','a+1','(1).real','[1]','sqrt(-1)','open(1)','True','','1'*201):assert fails(ai_quiz.compute,text),text

def test_image_must_match_its_type():
    ok='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255,0])).decode()
    assert ai_quiz.check_image(ok)==ok
    for bad in (ok.replace('jpeg','png'),'https://example.com/a.png',None,ok+'!'):assert fails(ai_quiz.check_image,bad)

def test_pasted_reply_and_key_rules(monkeypatch):
    out=ai_quiz.convert('好的：\n```json\n'+json.dumps({'questions':[GOOD]},ensure_ascii=False)+'\n```')
    assert out['questions'][0]['options'].count('8 V')==1
    monkeypatch.setattr(s,'ai_key','')
    assert fails(s.ai,{'action':'key','key':'abc'},'192.168.1.5')

def test_quiz_request_uses_the_image(monkeypatch):
    seen={}
    def fake(messages,key,model,timeout,*,max_tokens):
        seen.update(key=key,url=messages[1]['content'][1]['image_url']['url']);return json.dumps({'questions':[GOOD]})
    monkeypatch.setattr(ai_quiz,'_chat',fake)
    url='data:image/jpeg;base64,'+base64.b64encode(bytes([255,216,255,0])).decode()
    assert len(ai_quiz.make_quiz(url,3,0,'test-key')['questions'])==1
    assert seen=={'key':'test-key','url':url}

def test_suggested_time_is_limited():
    get=lambda v:ai_quiz.build({'questions':[dict(GOOD,seconds=v)]})['questions'][0].get('time')
    assert get(154)==150 and get(50)==60 and get(800)==600
    assert all(get(v) is None for v in (None,'150',True,5,99999))

def test_rating_returns_level_and_time(monkeypatch):
    monkeypatch.setattr(ai_quiz,'_chat',lambda *a,**k:'{"level":3,"seconds":247,"reason":"要解聯立"}')
    assert ai_quiz.rate('求 vₒ','test-key')==dict(level=3,seconds=250,reason='要解聯立')
    monkeypatch.setattr(ai_quiz,'_chat',lambda *a,**k:'{"level":9,"seconds":1}')
    assert fails(ai_quiz.rate,'求 vₒ','test-key') and fails(ai_quiz.rate,'','test-key')

def test_paper_mixes_concept_and_calculation(monkeypatch):
    import json, ai_quiz
    got={}
    def fake(messages,key,model,timeout,*,max_tokens=0):
        got['m']=messages
        return json.dumps(dict(points=['重點一'],questions=[
            dict(prompt='哪個量不會瞬間改變？',kind='電感',level=1,right='電感電流',wrong=['電感電壓','電阻電流','電源功率'],hint='想 v=L di/dt',why='電壓須有限'),
            dict(prompt='6 V 加在 3 Ω，電流多少？',kind='歐姆',level=1,unit='A',calc='6/3',wrong=['6*3','3/6','6+3'],hint='I=V/R'),
            dict(prompt='壞題',right='甲',wrong=['甲','乙','丙'])]))
    monkeypatch.setattr(ai_quiz,'_chat',fake)
    out=ai_quiz.paper('教材內容。'*20,None,2,0,'電路學','gsk_'+'x'*40)
    assert len(out['questions'])==2 and out['dropped']==1 and out['points']==['重點一']
    q=out['questions'];assert q[0]['options'][q[0]['answer']]=='電感電流' and q[1]['options'][q[1]['answer']]=='2 A'

def test_tutor_falls_back_without_card(monkeypatch):
    import json, ai_quiz
    monkeypatch.setattr(ai_quiz,'_chat',lambda *a,**k:json.dumps(dict(reply='先列 KCL',card=dict(prompt='壞'))))
    out=ai_quiz.tutor('這題怎麼算','電路學',None,[dict(role='ai',text='嗨')],'gsk_'+'x'*40)
    assert out['reply']=='先列 KCL' and out['card'] is None
