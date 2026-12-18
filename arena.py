"""Build a portable, offline quiz from trusted calculations and minimal review data."""
import json
import hashlib
import html
import math
from pathlib import Path
from core import solve_case, _quantity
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

def mistakes(case, key, solved):
    """Values produced by common misconceptions, in SI units. Nothing here is a student record."""
    p, topic, out = case['params'], case['topic'], []
    def si(name, kind):
        return _quantity(p, name, kind)
    def add(*values):
        out.extend(values)
    value = solved[key]['value']
    if topic == 'ohm':
        v, r, raw = si('voltage','voltage'), si('resistance','resistance'), p['resistance']['value']
        if key == 'current':
            add(v/raw, raw/v, v/r/1000, v*raw)        # 漏換 kΩ、分子分母顛倒、重複換算、誤用相乘
        else:
            add(v*v/raw, v/r, v*r, value/2)           # 漏換 kΩ、把電流當功率、誤用 V×R
    elif topic == 'divider':
        v, a, b = si('voltage','voltage'), si('r1','resistance'), si('r2','resistance')
        add(v*b/(a+b), v-value, v*a/(a+b))            # 忽略負載、取到上臂電壓、上下臂顛倒
        if 'load' in p:
            c = si('load','resistance')
            add(v*b/(a+b+c), v*c/(a+c))               # 三顆當串聯、漏掉 R2
    elif topic == 'nodal':
        sources = [x for x in p['known_voltages'].values() if x]
        if sources:
            add(max(sources, key=abs)-value)          # 取到電源側電阻兩端的電壓
        for i in range(len(p['resistors'])):          # 逐一漏列支路後重算
            short = dict(case, params=dict(p, resistors=p['resistors'][:i]+p['resistors'][i+1:]))
            try:
                add(solve_case(short)['result'][key]['value'])
            except (KeyError,TypeError,ValueError,ArithmeticError):
                pass
    elif topic == 'rc':
        v, r, c, t = si('voltage','voltage'), si('resistance','resistance'), si('capacitance','capacitance'), si('time','time')
        if key == 'capacitor_voltage':
            add(v*math.exp(-t/(r*c)), v, v*min(t/(r*c),1)/2)   # 用成放電式、以為已充飽、當成線性上升
    elif topic == 'second_order_rlc':
        v, r, l, c, t = (si(n,k) for n,k in (('voltage','voltage'),('resistance','resistance'),('inductance','inductance'),('capacitance','capacitance'),('time','time')))
        if key == 'capacitor_voltage':
            add(v, v*(1-math.exp(-t/(r*c))), v*(1-math.exp(-r*t/(2*l))), 2*v-value)  # 穩態值、當成一階 RC、漏掉振盪項、超越量正負號相反
        elif key == 'alpha':
            add(r/l, 1/(2*r*c), 1/math.sqrt(l*c))     # 漏 1/2、誤用並聯式、與 ω0 混淆
    elif topic == 'phasor' and key == 'voltage_rms':
        peak = si('voltage_peak','voltage')
        add(peak, peak*math.sqrt(2), peak/2, peak/math.sqrt(3))  # 直接用峰值、乘成 √2、除以 2、與三相 √3 混淆
    elif topic == 'ac_rlc' and key == 'imag_impedance':
        f, l, c = si('frequency','frequency'), si('inductance','inductance'), si('capacitance','capacitance')
        xl, xc = 2*math.pi*f*l, 1/(2*math.pi*f*c)
        add(-value, xl, -xc, xl+xc, f*l-1/(f*c))      # 符號相反、只算 L、只算 C、相加、漏 2π
    elif topic == 'power_factor' and key == 'power_factor':
        loads = [(_quantity(x,'power','power'), x['pf']) for x in p['loads']]
        pfs, total = [x for _,x in loads], sum(w for w,_ in loads)
        add(sum(pfs)/len(pfs), math.prod(pfs), min(pfs), total/sum(w/x for w,x in loads))  # 平均、相乘、取最小、視在功率直接相加
    elif topic == 'balanced_three_phase' and key == 'line_current':
        v, r, x = si('line_voltage','voltage'), si('phase_resistance','resistance'), p['phase_reactance']['value']
        add(value*math.sqrt(3), value/math.sqrt(3), v/math.sqrt(3)/r, v/math.sqrt(3)/(r+abs(x)))  # √3 用反、漏電抗、阻抗直接相加
    elif topic == 'coupled_inductors' and key == 'equivalent_inductance':
        a, b, m = si('inductance_1','inductance'), si('inductance_2','inductance'), solved['mutual_inductance']['value']
        add(a+b, a+b+m, a+b-m, 2*(a+b)-value)         # 忽略互感、只算一次 M、點標示方向相反
    # 把題目中的其他同單位物理量當成答案
    add(*(q['value'] for k,q in solved.items() if k != key and q['unit'] == solved[key]['unit']))
    return out

def choose(value, wrong, ident, bounded=False):
    """Three distractors. The rank of the answer depends on the card, so size gives no clue."""
    def usable(v, kept):
        return math.isfinite(v) and not (bounded and not 0 <= v <= 1) and all(
            abs(v-k) > .01*max(abs(v),abs(k),1e-30) for k in kept)
    seed, pool, kept = int(ident[:8],16), [], [value]
    for v in wrong:
        if usable(v, kept+pool):
            pool.append(v)
    below = seed % 4                                  # 目標：有幾個誘答的絕對值比正解小
    picked = []
    for side, need in ((-1,below),(1,3-below)):
        found = [v for v in pool if (abs(v) < abs(value)) == (side < 0)][:need]
        factors = [.5,1/math.sqrt(2),.25,1/3,.1] if side < 0 else [2,math.sqrt(2),4,3,10]
        if bounded and side > 0:
            factors = [(1-(1-abs(value))*k)/(abs(value) or 1) for k in (.5,.25,.75,0)]
        for k in factors:                             # 觀念誘答不足時，以倍率錯誤補足
            if len(found) < need and usable((value or 1)*k, kept+picked+found+pool):
                found.append((value or 1)*k)
        picked += found
    picked += [v for v in pool if v not in picked][:3-len(picked)]
    return picked[:3]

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
            fingerprint = json.dumps(['category' in record,topic,case['params'],key],sort_keys=True,ensure_ascii=False)
            ident = hashlib.sha256(fingerprint.encode()).hexdigest()[:20]
            values = [value] + choose(value, mistakes(case,key,result), ident, key in ('power_factor','charge_fraction'))
            choices = [f'{v:.5g} {unit if unit!="1" else ""}'.strip() for v in values]
            if len(set(choices)) != 4:
                raise ValueError('ambiguous')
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
