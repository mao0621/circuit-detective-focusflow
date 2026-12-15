"""Chinese parameter forms for the supported, explicitly limited models."""
import copy
import math
from core import solve_case

R=["Ω","kΩ","MΩ"]; C=["F","mF","uF","nF"]; L=["H","mH"]
def p(key,label,value,units): return {"key":key,"label":label,"default":value,"units":units}
SPECS={
 "nodal":[p("supply","已知 S 節點電壓",12,["V"])],
 "ohm":[p("voltage","電壓",5,["V"]),p("resistance","電阻",2,["kΩ","Ω","MΩ"])],
 "divider":[p("voltage","輸入電壓",12,["V"]),p("r1","上臂 R1",10,["kΩ","Ω"]),p("r2","下臂 R2",10,["kΩ","Ω"]),p("load","負載 RL",10,["kΩ","Ω"])],
 "rc":[p("voltage","階躍電壓",5,["V"]),p("resistance","電阻",10,["kΩ","Ω"]),p("capacitance","電容",100,["uF","F","mF","nF"]),p("time","時間",1,["s","ms"])],
 "power_factor":[p("voltage","單相有效值電壓",120,["V"]),p("frequency","頻率",60,["Hz"])],
 "second_order_rlc":[p("voltage","階躍電壓",10,["V"]),p("resistance","串聯電阻",2,R),p("inductance","電感",1,L),p("capacitance","電容",0.25,C),p("time","時間",1,["s","ms"])],
 "phasor":[p("voltage_peak","餘弦電壓峰值",120,["V"]),p("phase","相位",30,["deg","°"]),p("frequency","頻率",60,["Hz"])],
 "ac_rlc":[p("voltage","單相有效值電壓",100,["V"]),p("frequency","頻率",50,["Hz"]),p("resistance","串聯電阻",10,R),p("inductance","電感",100,["mH","H"]),p("capacitance","電容",100,["uF","F","mF"])],
 "balanced_three_phase":[p("line_voltage","線電壓有效值",400,["V"]),p("phase_resistance","每相電阻",8,R),p("phase_reactance","每相電抗（容性填負）",6,R)],
 "coupled_inductors":[p("inductance_1","線圈 L1",4,["mH","H"]),p("inductance_2","線圈 L2",9,["mH","H"]),p("coupling","耦合係數 k",0.5,["1"]),p("frequency","頻率",50,["Hz"]),p("current_rms","線圈 1 電流有效值",2,["A","mA"])],
}
TOPICS={"second_order_rlc":"第8章｜串聯 RLC 二階階躍", "phasor":"第9章｜餘弦與 RMS 相量", "ac_rlc":"第10章｜串聯 RLC 正弦穩態", "power_factor":"第11章｜交流功率與功因", "balanced_three_phase":"第12章｜平衡三相 Y／Δ", "coupled_inductors":"第13章｜互感與串聯耦合", "nodal":"第2–4章｜DC 節點法", "ohm":"第1–2章｜歐姆定律", "divider":"第2章｜帶負載分壓", "rc":"第7章｜一階 RC"}
CHAPTERS={"second_order_rlc":8,"phasor":9,"ac_rlc":10,"power_factor":11,"balanced_three_phase":12,"coupled_inductors":13,"nodal":3,"ohm":2,"divider":2,"rc":7}
RESULT_LABELS={"voltage_A":"節點 A 電壓","current":"電流","power":"功率","loaded_voltage":"帶負載輸出","unloaded_voltage":"空載輸出","tau":"時間常數","capacitor_voltage":"電容電壓","charge_fraction":"充電比例","active_power":"有效功率","reactive_power":"無功功率","apparent_power":"視在功率","power_factor":"功率因數","capacitor":"補償電容量","alpha":"衰減係數 α","omega0":"自然角頻率 ω0","damping_ratio":"阻尼比 ζ","voltage_rms":"電壓有效值","omega":"角頻率","phasor_real":"相量實部","phasor_imag":"相量虛部","phase_deg":"相位","real_impedance":"阻抗實部","imag_impedance":"阻抗虛部","impedance_magnitude":"阻抗大小","current_rms":"電流有效值","phase_angle":"阻抗相角","phase_voltage":"相電壓有效值","phase_current":"相電流有效值","line_current":"線電流有效值","mutual_inductance":"互感 M","equivalent_inductance":"等效串聯電感","induced_voltage_rms":"互感感應電壓幅值"}
DEFAULT_BRANCHES=[["R1","S","A",2,"kΩ"],["R2","A","0",2,"kΩ"],["R3","A","0",2,"kΩ"]]
DEFAULT_LOADS=[[24,"kW",0.8,"lagging"],[40,"kW",0.95,"lagging"]]

def build_case(topic,values,units,connection="Y",orientation="aiding",loads=None,branches=None,unknown_nodes="A",question=""):
    if topic not in SPECS: raise ValueError("請選擇支援的驗算模型。")
    params={}
    for spec,value,unit in zip(SPECS[topic],values,units):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value): raise ValueError(spec['label']+"需填有限數值。")
        if unit not in spec['units']: raise ValueError(spec['label']+"的單位不支援。")
        params[spec['key']]=float(value) if spec['key']=='coupling' else {"value":float(value),"unit":unit}
    if len(params)!=len(SPECS[topic]): raise ValueError("請填妥所有參數。")
    if topic=='nodal':
        params={"known_voltages":{"0":0,"S":params['supply']['value']},"unknown_nodes":[x.strip() for x in unknown_nodes.split(',') if x.strip()],"resistors":[]}
        for row in branches or []:
            if not row or not str(row[0]).strip(): continue
            params['resistors'].append({"id":str(row[0]).strip(),"n1":str(row[1]).strip(),"n2":str(row[2]).strip(),"resistance":{"value":float(row[3]),"unit":str(row[4])}})
    if topic=='power_factor': params['loads']=[{"power":{"value":float(r[0]),"unit":str(r[1])},"pf":float(r[2]),"mode":str(r[3])} for r in loads or [] if r and str(r[0]).strip()]
    if topic=='balanced_three_phase':params['connection']=connection
    if topic=='coupled_inductors':params['orientation']=orientation
    case={"id":"practice-"+topic,"title":TOPICS[topic],"topic":topic,"chapter":CHAPTERS[topic],"params":params,"question":question.strip() or TOPICS[topic]+"：請依已確認條件列式並求各參考物理量。","source_note":"自製練習資料；使用者須核對是否符合題圖與模型假設。"}
    solve_case(case)
    return case

def default_case(topic):
    specs=SPECS[topic]
    return build_case(topic,[s['default'] for s in specs],[s['units'][0] for s in specs],loads=copy.deepcopy(DEFAULT_LOADS),branches=copy.deepcopy(DEFAULT_BRANCHES))
