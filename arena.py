"""Build a portable, offline quiz from trusted calculations and minimal review data."""
import json
import hashlib
import html
from pathlib import Path
from core import solve_case
from forms import RESULT_LABELS

ROOT = Path(__file__).parent
# chapter, base difficulty, default target, concept, first hint
MODELS = {
    'ohm': (2,1,'current','單位換算','先把 kΩ 換成 Ω，再用 I = V / R。'),
    'divider': (2,2,'loaded_voltage','負載效應','先合併輸出端並聯的電阻，再做分壓。'),
    'nodal': (3,2,'voltage_A','節點電流','每條相連的支路各寫一項，檢查流出電流總和。'),
    'rc': (7,2,'capacitor_voltage','時間常數','先求 RC，再把觀測時間除以 RC。'),
    'second_order_rlc': (8,3,'capacitor_voltage','阻尼判斷','串聯電路先比較 R/(2L) 和 1/√(LC)，再選響應式。'),
    'phasor': (9,1,'voltage_rms','峰值與有效值','正弦波的峰值和有效值相差 √2 倍。'),
    'ac_rlc': (10,2,'imag_impedance','電抗符號','以 ω = 2πf 算出感抗與容抗，再檢查兩者符號。'),
    'power_factor': (11,3,'power_factor','複功率','先分別加總 P 與帶正負號的 Q，再求視在功率。'),
    'balanced_three_phase': (12,2,'line_current','線量與相量','先辨別 Y 或 Δ，再決定哪個電壓施加於每相阻抗。'),
    'coupled_inductors': (13,3,'equivalent_inductance','互感方向','先求 M，再從點標示判斷互感項應相加或相減。')
}
LABELS = dict(current='電流',loaded_voltage='負載輸出電壓',capacitor_voltage='電容電壓',
              voltage_rms='電壓有效值',imag_impedance='阻抗虛部',power_factor='功率因數',
              line_current='線電流大小',equivalent_inductance='等效電感',alpha='衰減係數',
              active_power='有功功率',reactive_power='無功功率',apparent_power='視在功率',
              phase_voltage='相電壓大小',power='功率',tau='時間常數',mutual_inductance='互感')
CONCEPTS = [
(1,1,'物理量','2 秒內有 6 C 電荷通過截面，平均電流是多少？','3 A','12 A','0.33 A','6 A','以通過電荷量除以時間。'),
(4,2,'等效電路','戴維寧電壓 12 V、等效電阻 3 Ω，對應的諾頓電流大小為何？','4 A','36 A','9 A','0.25 A','思考輸出端短路時，電流流過哪個電阻。'),
(5,1,'負回授','理想運放在線性負回授下，兩輸入端電位差約為多少？','0 V','電源電壓','輸出電壓','無限大','有限輸出除以非常大的開迴路增益。'),
(6,1,'連續性','電容電流有限，切換前電容電壓是 3 V，切換瞬間之後為何？','3 V','0 V','6 V','−3 V','檢查瞬間改變電壓需要多大的電流。'),
(12,1,'符號辨識','三相供電中，求負載吸收的平均功率占電源輸出平均功率的比例。兩者皆取正值，應選哪個式子？','P負載 / P電源','P電源 / P負載','Q負載 / P電源','P負載 / S電源','想像線路有損耗，比值應小於 1。先標清分子與分母。'),
(12,2,'相量方向','四線式 Y 接，三相電流流入負載，中性線電流由負載流回電源。如何計算中性線電流？','三相電流相量和','三相電流大小相加','必為零','只取最大相電流','先標示節點電流方向，再用複數形式列 KCL。'),
(12,3,'線量與相量','平衡 Δ 負載的每相電流為 5 A rms。線電流大小為何？','5√3 A','5 A','5/√3 A','15 A','線電流是兩支路電流的相量差，兩支路相差 120°。')
]

def cards(records):
    groups = {}
    skipped = 0
    for record in records:
        try:
            case = record['case']
            topic = case['topic']
            ch, level, default, kind, hint = MODELS[topic]
            result = solve_case(case)['result']
            key = (case.get('student_answer') or {}).get('quantity') or default
            if key not in result:
                key = next(iter(result))
            value, unit = result[key]['value'], result[key]['unit']
            label = RESULT_LABELS.get(key, LABELS.get(key, key.replace('voltage_', '節點電壓 ')))
            step = abs(value) or 1
            values = [value, value + step*.5, value - step*.5, value * 2 if value else -1]
            if key in ('power_factor','charge_fraction'):
                values = [value] + [v for v in (.5,.7071,.8,.95,1) if abs(v-value)>.02][:3]
            choices = [f'{v:.5g} {unit if unit!="1" else ""}'.strip() for v in values]
            if len(set(choices)) != 4:
                raise ValueError('ambiguous')
            fingerprint = json.dumps(['category' in record,topic,case['params'],key],sort_keys=True,ensure_ascii=False)
            ident = hashlib.sha256(fingerprint.encode()).hexdigest()[:20]
            card = groups.setdefault(ident, dict(id=ident,ch=ch,level=level,kind=record.get('category') or kind,
                prompt=case['question'].split('，並檢查下面')[0]+' ｜本關求「'+label+'」',
                params=case['params'],options=choices,hint=hint,miss=0))
            card['miss'] += int('category' in record) + sum(a['outcome']=='錯誤' for a in record.get('attempts',[]))
        except (KeyError,TypeError,ValueError,ArithmeticError,IndexError):
            skipped += 1
    return list(groups.values()), skipped

def render(records=()):
    personal, skipped = cards(records)
    demo, _ = cards([{'case':q} for q in json.loads((ROOT/'samples.json').read_text('utf8'))])
    demo.extend(dict(id=f'concept{i}',ch=ch,level=lv,kind=k,prompt=q,options=opts,hint=h,miss=0)
                for i,(ch,lv,k,q,*opts,h) in enumerate(CONCEPTS))
    data = json.dumps(dict(personal=personal,demo=demo,skipped=skipped),ensure_ascii=False,allow_nan=False)
    return (ROOT/'arena.html').read_text('utf8').replace('/*BANK*/null',data.replace('<','\\u003c'))

def frame(records=()):
    return '<iframe title="電路闖關" style="width:100%;height:820px;border:none;border-radius:18px" srcdoc="'+html.escape(render(records),quote=True)+'"></iframe>'

def city(records=()):
    data=render(records).split("const bank=",1)[1].split(";\nconst $",1)[0]
    return (ROOT/'city.html').read_text('utf8').replace('/*BANK*/null',data)

def city_frame(records=()):
    return '<iframe title="迴路城" style="width:100%;height:1080px;border:none" srcdoc="'+html.escape(city(records),quote=True)+'"></iframe>'

if __name__ == '__main__':
    (ROOT/'CircuitCity.html').write_text(city(),encoding='utf8')
    Path('CircuitQuest.html').write_text(render(),encoding='utf8')
