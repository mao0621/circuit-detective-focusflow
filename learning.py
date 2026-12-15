"""Check supplied, structured steps without evaluating student code or equations."""
import math
from core import solve_case, ANSWER_UNITS

def review_numeric_steps(case,rows):
    reference=solve_case(case)['result']; checks=[]; first=None
    for i,row in enumerate(rows or [],1):
        if not row or not str(row[0]).strip():continue
        label,key,value,unit,note=(list(row)+['']*5)[:5]
        key=str(key).strip();unit=str(unit).strip()
        if key not in reference: raise ValueError(f"第{i}步量名不在本模型輸出中：{key}")
        q=reference[key]
        try:
            number=float(value);factor=ANSWER_UNITS[q['unit']][unit]
        except (ValueError,TypeError,KeyError): raise ValueError(f"第{i}步數值或單位不正確。") from None
        if not math.isfinite(number):raise ValueError("步驟數值必須有限。")
        matched=math.isclose(number*factor,q['value'],rel_tol=.01,abs_tol=1e-9)
        item={"step":i,"label":str(label),"quantity":key,"student_value":number,"unit":unit,"reference":q,"matched":matched,"reasoning":str(note)}
        checks.append(item)
        if not matched and first is None:first=i
    return {"first_numeric_mismatch":first,"checks":checks,"scope":"僅核對已提供且屬於工具支援的中間量；未解析任意代數式，數值符合不代表推導正確。"}

def review_nodal_branches(case,node,voltage,rows):
    if case.get('topic')!='nodal':raise ValueError("這項支路核對僅適用 DC 節點模型。")
    solved=solve_case(case);params=case['params'];node=str(node).strip()
    if node not in params['unknown_nodes']:raise ValueError("請選未知節點。")
    voltage=float(voltage)
    if not math.isfinite(voltage):raise ValueError("節點電壓需有限。")
    potentials=dict(params['known_voltages'])
    potentials.update({n:solved['result']['voltage_'+n]['value'] for n in params['unknown_nodes']});potentials[node]=voltage
    branches={r['id']:r for r in params['resistors'] if node in (r['n1'],r['n2'])}
    seen=set();checks=[];first=None
    for i,row in enumerate(rows or [],1):
        if not row or not str(row[0]).strip():continue
        rid=str(row[0]).strip()
        if rid not in branches or rid in seen:raise ValueError("支路 ID 不存在、未接此節點或重複："+rid)
        seen.add(rid);r=branches[rid];other=r['n2'] if r['n1']==node else r['n1']
        factor={'Ω':1,'kΩ':1000,'MΩ':1e6}[r['resistance']['unit']]
        expected=(potentials[node]-potentials[other])/(r['resistance']['value']*factor)
        try:actual=float(row[1])*{'A':1,'mA':.001,'uA':1e-6}[str(row[2])]
        except (ValueError,KeyError,TypeError):raise ValueError("請填支路電流及 A/mA/uA 單位。") from None
        if not math.isfinite(actual):raise ValueError("電流需有限。")
        matched=math.isclose(actual,expected,rel_tol=.01,abs_tol=1e-9)
        checks.append({"step":i,"resistor":rid,"expected_outward_current_A":expected,"student_outward_current_A":actual,"matched":matched,"written_equation":str(row[3]) if len(row)>3 else ''})
        if not matched and first is None:first=i
    missing=sorted(set(branches)-seen)
    return {"missing_branches":missing,"first_current_mismatch":first,"checks":checks,"scope":"以流出節點為正；支路式文字只保存，不執行或自動解析。其餘未知節點暫用參考解，不能據此判定完整推導。"}
