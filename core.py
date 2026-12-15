"""Deterministic calculations and evidence-based review for Circuit Detective.

The models are idealized educational calculations. A numerical resemblance can
suggest an error to investigate, but cannot establish the student's reasoning.
All returned findings therefore describe candidate explanations explicitly.
"""
from __future__ import annotations

import copy
import cmath
import math


RELATIVE_TOLERANCE = 0.01
ABSOLUTE_TOLERANCE = 1e-9

INPUT_UNITS = {
    "voltage": {"V": 1.0},
    "resistance": {"Ω": 1.0, "kΩ": 1e3, "MΩ": 1e6},
    "capacitance": {"F": 1.0, "mF": 1e-3, "μF": 1e-6, "uF": 1e-6, "nF": 1e-9},
    "time": {"s": 1.0, "ms": 1e-3},
    "frequency": {"Hz": 1.0},
    "power": {"W": 1.0, "kW": 1e3},
    "inductance": {"H": 1.0, "mH": 1e-3},
    "current": {"A": 1.0, "mA": 1e-3},
    "angle": {"deg": 1.0, "°": 1.0},
}
ANSWER_UNITS = {
    "A": {"A": 1.0, "mA": 1e-3, "μA": 1e-6, "uA": 1e-6},
    "W": {"W": 1.0, "kW": 1e3, "mW": 1e-3},
    "V": {"V": 1.0, "mV": 1e-3, "kV": 1e3},
    "s": {"s": 1.0, "ms": 1e-3, "μs": 1e-6, "us": 1e-6},
    "F": {"F": 1.0, "mF": 1e-3, "μF": 1e-6, "uF": 1e-6, "nF": 1e-9, "pF": 1e-12},
    "var": {"var": 1.0, "kvar": 1e3},
    "VA": {"VA": 1.0, "kVA": 1e3},
    "1": {"1": 1.0, "%": 1e-2},
    "Ω": {"Ω": 1.0, "kΩ": 1e3, "MΩ": 1e6},
    "H": {"H": 1.0, "mH": 1e-3, "μH": 1e-6, "uH": 1e-6},
    "1/s": {"1/s": 1.0, "s^-1": 1.0},
    "rad/s": {"rad/s": 1.0},
    "deg": {"deg": 1.0, "°": 1.0, "rad": 180.0 / math.pi},
}
TOPIC_TITLES = {
    "ohm": "歐姆定律", "divider": "帶負載分壓器", "rc": "RC 充電",
    "power_factor": "並聯負載功率因數", "nodal": "節點電壓與 KCL 檢查",
    "second_order_rlc": "串聯 RLC 二階步階響應", "phasor": "正弦電壓與有效值相量",
    "ac_rlc": "串聯 RLC 正弦穩態", "balanced_three_phase": "平衡三相負載",
    "coupled_inductors": "互感與串聯耦合電感",
}


def _object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} 必須是物件。")
    return value


def _number(value, label, *, positive=False, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} 必須是有限數值，不能使用布林值或文字。")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{label} 超出可計算的數值範圍。") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} 必須是有限數值。")
    if positive and number <= 0:
        raise ValueError(f"{label} 必須大於 0。")
    if nonnegative and number < 0:
        raise ValueError(f"{label} 不能小於 0。")
    return number


def _quantity(container, key, kind, *, positive=False, nonnegative=False):
    if key not in container:
        raise ValueError(f"缺少必要欄位 {key}。")
    item = _object(container[key], key)
    if "value" not in item or "unit" not in item:
        raise ValueError(f"{key} 必須包含 value 與 unit。")
    unit = item["unit"]
    factors = INPUT_UNITS[kind]
    if not isinstance(unit, str) or unit not in factors:
        raise ValueError(f"{key} 的單位須為 {'、'.join(factors)}。")
    value = _number(item["value"], key, positive=positive, nonnegative=nonnegative)
    return _number(value * factors[unit], f"{key} 換算結果", positive=positive, nonnegative=nonnegative)


def _result(value, unit):
    return {"value": _number(value, "計算結果"), "unit": unit}


def _format(value):
    return f"{value:.9g}"


def _base(case, topic, results, steps, formulas, assumptions):
    return {
        "case_id": str(case.get("id", "manual")),
        "topic": topic,
        "title": str(case.get("title", TOPIC_TITLES[topic])),
        "result": results,
        "steps": steps,
        "formulas": formulas,
        "assumptions": assumptions,
        "review_hint": "提供答案數值、單位及解題過程，才能比較結果並提出有證據的候選錯因。",
    }


def _ohm(case, params):
    voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
    resistance = _quantity(params, "resistance", "resistance", positive=True)
    current = voltage / resistance
    power = voltage * current
    return _base(case, "ohm", {"current": _result(current, "A"), "power": _result(power, "W")}, [
        f"換成 SI 單位，V = {_format(voltage)} V，R = {_format(resistance)} Ω。",
        f"I = V / R = {_format(current)} A。",
        f"P = VI = {_format(power)} W。",
    ], ["I = V / R", "P = VI = V² / R"], ["單一固定阻值的理想歐姆電阻。", "電壓為該電阻兩端的非負直流電位差。"])


def _divider(case, params):
    voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
    r1 = _quantity(params, "r1", "resistance", positive=True)
    r2 = _quantity(params, "r2", "resistance", positive=True)
    unloaded = voltage * (r2 / (r1 + r2))
    steps = [f"上臂 R₁ = {_format(r1)} Ω，下臂 R₂ = {_format(r2)} Ω。",
             f"空載輸出 Vout = Vin × R₂ / (R₁ + R₂) = {_format(unloaded)} V。"]
    if "load" in params:
        load = _quantity(params, "load", "resistance", positive=True)
        parallel = 1.0 / (1.0 / r2 + 1.0 / load)
        loaded = voltage * (parallel / (r1 + parallel))
        steps.extend([f"負載與下臂並聯，Rp = R₂ ∥ Rᴸ = {_format(parallel)} Ω。",
                      f"帶載輸出改用 Rp 分壓，得到 {_format(loaded)} V。"])
        assumptions = ["輸出取自下臂電阻兩端，負載與下臂並聯。", "理想直流電壓源與固定阻值電阻。"]
    else:
        loaded = unloaded
        steps.append("未指定負載，因此 loaded_voltage 與空載輸出相同。")
        assumptions = ["未指定負載，輸出端電流為 0。", "理想直流電壓源與固定阻值電阻。"]
    return _base(case, "divider", {
        "unloaded_voltage": _result(unloaded, "V"), "loaded_voltage": _result(loaded, "V"),
    }, steps, ["Vout,空載 = Vin × R₂ / (R₁ + R₂)", "Rp = 1 / (1/R₂ + 1/Rᴸ)",
               "Vout,帶載 = Vin × Rp / (R₁ + Rp)"], assumptions)


def _rc(case, params):
    voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
    resistance = _quantity(params, "resistance", "resistance", positive=True)
    capacitance = _quantity(params, "capacitance", "capacitance", positive=True)
    time = _quantity(params, "time", "time", nonnegative=True)
    tau = _number(resistance * capacitance, "時間常數", positive=True)
    fraction = -math.expm1(-time / tau)
    capacitor_voltage = voltage * fraction
    return _base(case, "rc", {
        "tau": _result(tau, "s"), "capacitor_voltage": _result(capacitor_voltage, "V"),
        "charge_fraction": _result(fraction, "1"),
    }, [f"R = {_format(resistance)} Ω，C = {_format(capacitance)} F，t = {_format(time)} s。",
        f"τ = RC = {_format(tau)} s，t/τ = {_format(time / tau)}。",
        f"Vc(t) = Vs × (1 − exp(−t/τ)) = {_format(capacitor_voltage)} V。"],
        ["τ = RC", "Vc(t) = Vs × (1 − exp(−t / τ))", "充電比例 = 1 − exp(−t / τ)"],
        ["電容初始電壓為 0 V。", "理想串聯 RC 電路，輸入由 0 V 階躍至指定的直流電壓。", "t ≥ 0，所有單位先換為 Ω、F 與 s。"])


def _rlc_step_fraction(alpha, omega0, time):
    """Zero-state series-RLC capacitor step response, including repeated roots."""
    ratio = _number(alpha / omega0, "阻尼比", nonnegative=True)
    if math.isclose(ratio, 1.0, rel_tol=1e-10, abs_tol=0.0):
        damping = "critical"
    else:
        damping = "underdamped" if ratio < 1 else "overdamped"
    if time == 0:
        return 0.0, damping, ratio
    at = alpha * time
    wt = omega0 * time
    # The series avoids cancellation between two first-order terms near t=0.
    if max(at, wt) < 1e-4:
        fraction = wt ** 2 * (0.5 - at / 3 + (4 * at ** 2 - wt ** 2) / 24
                             + at * (wt ** 2 - 2 * at ** 2) / 30)
    elif damping == "critical":
        fraction = 1.0 if at > 745 else -math.expm1(-at) - at * math.exp(-at)
    elif damping == "underdamped":
        if at > 745:
            fraction = 1.0
        else:
            wd = omega0 * math.sqrt((1 - ratio) * (1 + ratio))
            angle = _number(wd * time, "阻尼振盪相角")
            sinc = math.sin(angle) / angle if angle else 1.0
            fraction = -math.expm1(-at) + math.exp(-at) * (2 * math.sin(angle / 2) ** 2 - at * sinc)
    else:
        # Compute the slow root through its product with the fast root. This
        # avoids subtracting nearly equal alpha and sqrt(alpha² - omega0²).
        root_ratio = math.sqrt((1 - 1 / ratio) * (1 + 1 / ratio))
        slow = -(omega0 / alpha) * omega0 / (1 + root_ratio)
        slow_time = slow * time
        root_weight = (slow / alpha) / (2 * root_ratio)
        root_difference = -math.expm1(-2 * at * root_ratio)
        fraction = -math.expm1(slow_time) + root_weight * math.exp(slow_time) * root_difference
    return _number(fraction, "步階響應比例"), damping, ratio


def _second_order_rlc(case, params):
    voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
    resistance = _quantity(params, "resistance", "resistance", nonnegative=True)
    inductance = _quantity(params, "inductance", "inductance", positive=True)
    capacitance = _quantity(params, "capacitance", "capacitance", positive=True)
    time = _quantity(params, "time", "time", nonnegative=True)
    alpha = _number(resistance / inductance / 2, "衰減係數", nonnegative=True)
    omega0 = _number(1 / math.sqrt(inductance) / math.sqrt(capacitance), "自然角頻率", positive=True)
    fraction, damping, ratio = _rlc_step_fraction(alpha, omega0, time)
    names = {"underdamped": "欠阻尼", "critical": "臨界阻尼", "overdamped": "過阻尼"}
    voltage_c = voltage * fraction
    solved = _base(case, "second_order_rlc", {
        "alpha": _result(alpha, "1/s"), "omega0": _result(omega0, "rad/s"),
        "damping_ratio": _result(ratio, "1"), "capacitor_voltage": _result(voltage_c, "V"),
    }, [f"先換 SI 單位，α = R/(2L) = {_format(alpha)} s⁻¹，ω₀ = 1/√(LC) = {_format(omega0)} rad/s。",
        f"ζ = α/ω₀ = {_format(ratio)}，依本題模型判定為{names[damping]}。",
        f"套用零初始條件的{names[damping]}步階響應，t = {_format(time)} s 時 Vc = {_format(voltage_c)} V。"],
        ["Vc'' + 2αVc' + ω₀²Vc = ω₀²Vs", "α = R/(2L)，ω₀ = 1/√(LC)，ζ = α/ω₀",
         "欠阻尼：Vc/Vs = 1 − exp(−αt)[cos(ωdt) + (α/ωd)sin(ωdt)]，ωd = √(ω₀² − α²)",
         "臨界：Vc/Vs = 1 − exp(−αt)(1 + αt)",
         "過阻尼：Vc/Vs = 1 + [s₂exp(s₁t) − s₁exp(s₂t)]/(s₁ − s₂)"],
        ["理想串聯 RLC，由直流步階 Vs 驅動，輸出為電容電壓。", "Vc(0−) = 0 V 且電感初始電流 I(0−) = 0 A。",
         "R ≥ 0、L > 0、C > 0、t ≥ 0。R = 0 時允許無耗損振盪與超越最終值。",
         "阻尼比在 1 的相對誤差 1e-10 內採臨界公式，以維持重根附近的數值穩定。"])
    solved["damping"] = damping
    return solved


def _phasor(case, params):
    peak = _quantity(params, "voltage_peak", "voltage", nonnegative=True)
    phase = _quantity(params, "phase", "angle")
    frequency = _quantity(params, "frequency", "frequency", positive=True)
    phase = math.remainder(phase, 360.0)
    rms = peak / math.sqrt(2)
    omega = 2 * math.pi * frequency
    phasor = cmath.rect(rms, math.radians(phase))
    return _base(case, "phasor", {
        "voltage_rms": _result(rms, "V"), "omega": _result(omega, "rad/s"),
        "phasor_real": _result(phasor.real, "V"), "phasor_imag": _result(phasor.imag, "V"),
        "phase_deg": _result(phase, "deg"),
    }, [f"以 v(t) = Vm cos(ωt + φ) 為參考，Vm = {_format(peak)} V，φ = {_format(phase)}°。",
        f"有效值 Vrms = Vm/√2 = {_format(rms)} V，ω = 2πf = {_format(omega)} rad/s。",
        f"相量為 {_format(rms)}∠{_format(phase)}° V，即 {_format(phasor.real)} + j({_format(phasor.imag)}) V。"],
        ["v(t) = Vm cos(ωt + φ)", "Vrms = Vm/√2，ω = 2πf", "V̲ = Vrms(cos φ + j sin φ)"],
        ["單一頻率的正弦電壓，輸入 magnitude 是峰值，所有輸出相量幅值採有效值。",
         "使用餘弦參考及 exp(jωt) 慣例。輸入若寫為正弦函數，須先換成同一餘弦參考。",
         "輸出 phase_deg 採與輸入等價、介於 −180° 與 180° 的相角。"])


def _ac_rlc(case, params):
    voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
    frequency = _quantity(params, "frequency", "frequency", positive=True)
    resistance = _quantity(params, "resistance", "resistance", nonnegative=True)
    inductance = _quantity(params, "inductance", "inductance", positive=True)
    capacitance = _quantity(params, "capacitance", "capacitance", positive=True)
    omega = _number(2 * math.pi * frequency, "角頻率", positive=True)
    reactance = _number(omega * inductance - 1 / (omega * capacitance), "總電抗")
    impedance = complex(resistance, reactance)
    magnitude = _number(abs(impedance), "阻抗幅值", positive=True)
    current = voltage / magnitude
    phase = math.degrees(cmath.phase(impedance))
    pf = resistance / magnitude
    active = current ** 2 * resistance
    reactive = current ** 2 * reactance
    apparent = voltage * current
    return _base(case, "ac_rlc", {
        "real_impedance": _result(resistance, "Ω"), "imag_impedance": _result(reactance, "Ω"),
        "impedance_magnitude": _result(magnitude, "Ω"), "current_rms": _result(current, "A"),
        "phase_angle": _result(phase, "deg"), "power_factor": _result(pf, "1"),
        "active_power": _result(active, "W"), "reactive_power": _result(reactive, "var"),
        "apparent_power": _result(apparent, "VA"),
    }, [f"ω = 2πf = {_format(omega)} rad/s，X = ωL − 1/(ωC) = {_format(reactance)} Ω。",
        f"Z = {_format(resistance)} + j({_format(reactance)}) Ω，|Z| = {_format(magnitude)} Ω。",
        f"Irms = Vrms/|Z| = {_format(current)} A，阻抗相角為 {_format(phase)}°。",
        f"P = I²R = {_format(active)} W，Q = I²X = {_format(reactive)} var，S = VI = {_format(apparent)} VA。"],
        ["Z = R + j(ωL − 1/(ωC))", "Irms = Vrms/|Z|，θ = arg(Z)", "pf = cos θ = R/|Z|",
         "P = I²R，Q = I²X，S = VrmsIrms"],
        ["單相、理想串聯 RLC，已達單一頻率的正弦穩態。", "輸入電壓及電流均採有效值，相角 phase_angle 為電壓相對電流的角度。",
         "正 Q 表示淨感性，負 Q 表示淨容性。R 可為 0，但總阻抗幅值必須大於 0。"])


def _balanced_three_phase(case, params):
    line_voltage = _quantity(params, "line_voltage", "voltage", positive=True)
    resistance = _quantity(params, "phase_resistance", "resistance", nonnegative=True)
    reactance = _quantity(params, "phase_reactance", "resistance")
    connection = params.get("connection")
    if connection not in ("Y", "Delta"):
        raise ValueError("connection 必須是 Y 或 Delta。")
    impedance = _number(math.hypot(resistance, reactance), "每相阻抗幅值", positive=True)
    phase_voltage = line_voltage / math.sqrt(3) if connection == "Y" else line_voltage
    phase_current = phase_voltage / impedance
    line_current = phase_current if connection == "Y" else math.sqrt(3) * phase_current
    active = 3 * phase_current ** 2 * resistance
    reactive = 3 * phase_current ** 2 * reactance
    apparent = 3 * phase_voltage * phase_current
    pf = resistance / impedance
    return _base(case, "balanced_three_phase", {
        "phase_voltage": _result(phase_voltage, "V"), "phase_current": _result(phase_current, "A"),
        "line_current": _result(line_current, "A"), "active_power": _result(active, "W"),
        "reactive_power": _result(reactive, "var"), "apparent_power": _result(apparent, "VA"),
        "power_factor": _result(pf, "1"),
    }, [f"使用 {connection} 平衡負載關係，線電壓 {_format(line_voltage)} V 對應相電壓 {_format(phase_voltage)} V。",
        f"每相阻抗 = {_format(resistance)} + j({_format(reactance)}) Ω，|Zφ| = {_format(impedance)} Ω。",
        f"相電流為 {_format(phase_current)} A，線電流為 {_format(line_current)} A。",
        f"總三相功率 P = {_format(active)} W，Q = {_format(reactive)} var，S = {_format(apparent)} VA。"],
        ["Y：Vφ = VL/√3，IL = Iφ", "Delta：Vφ = VL，IL = √3Iφ", "Iφ = Vφ/|Zφ|",
         "P = 3Iφ²R，Q = 3Iφ²X，S = 3VφIφ = √3VLIL"],
        ["理想平衡三相正弦電源與三個相同的負載阻抗，忽略線路阻抗。", "所有電壓及電流為有效值，line_voltage 是線對線電壓。",
         "Y 的相電壓為負載線對中性點電壓，Delta 的相電壓為每個三角支路電壓。",
         "只回傳幅值及總功率，未計算不平衡系統、零序或各相相量方向。"])


def _coupled_inductors(case, params):
    l1 = _quantity(params, "inductance_1", "inductance", positive=True)
    l2 = _quantity(params, "inductance_2", "inductance", positive=True)
    coupling = _number(params.get("coupling"), "耦合係數", nonnegative=True)
    if coupling > 1:
        raise ValueError("耦合係數 coupling 不能大於 1。")
    orientation = params.get("orientation")
    if orientation not in ("aiding", "opposing"):
        raise ValueError("orientation 必須是 aiding 或 opposing。")
    frequency = _quantity(params, "frequency", "frequency", positive=True)
    current = _quantity(params, "current_rms", "current", nonnegative=True)
    mutual = coupling * math.sqrt(l1) * math.sqrt(l2)
    # This form avoids subtracting equal inductances for perfectly opposed coils.
    if orientation == "aiding":
        equivalent = (math.sqrt(l1) + math.sqrt(l2)) ** 2 - 2 * (1 - coupling) * math.sqrt(l1) * math.sqrt(l2)
    else:
        equivalent = (math.sqrt(l1) - math.sqrt(l2)) ** 2 + 2 * (1 - coupling) * math.sqrt(l1) * math.sqrt(l2)
    induced = 2 * math.pi * frequency * mutual * current
    return _base(case, "coupled_inductors", {
        "mutual_inductance": _result(mutual, "H"), "equivalent_inductance": _result(equivalent, "H"),
        "induced_voltage_rms": _result(induced, "V"),
    }, [f"互感 M = k√(L₁L₂) = {_format(mutual)} H。",
        f"依點標及串聯方向選擇 {orientation}，Leq = {_format(equivalent)} H。",
        f"線圈 1 電流在線圈 2 造成的互感電壓分量幅值 ωMI₁ = {_format(induced)} V rms。"],
        ["M = k√(L₁L₂)", "串聯助磁 Leq = L₁ + L₂ + 2M", "串聯反磁 Leq = L₁ + L₂ − 2M",
         "|E₂,互感| = ωMI₁,rms = 2πfMI₁,rms"],
        ["線性、理想耦合電感，0 ≤ k ≤ 1，輸入 L₁、L₂ 為自感。",
         "orientation 已由題圖點標及電流參考方向確認，aiding 為串聯助磁，opposing 為串聯反磁。",
         "induced_voltage_rms 僅表示線圈 1 電流造成的互感電壓分量幅值，未包含線圈 2 自感壓降或端電壓。",
         "互感電壓的正負與相位仍依點標和電壓參考方向決定。"])


def _power_factor(case, params):
    voltage = _quantity(params, "voltage", "voltage", positive=True)
    frequency = _quantity(params, "frequency", "frequency", positive=True)
    loads = params.get("loads")
    if not isinstance(loads, list) or not loads:
        raise ValueError("loads 必須是非空負載陣列。")
    active_values = []
    reactive_values = []
    steps = []
    for index, raw in enumerate(loads, 1):
        load = _object(raw, f"負載 {index}")
        power = _quantity(load, "power", "power", nonnegative=True)
        pf = _number(load.get("pf"), f"負載 {index} 功率因數", positive=True)
        if pf > 1:
            raise ValueError(f"負載 {index} 功率因數不能大於 1。")
        if load.get("mode") not in ("lagging", "leading"):
            raise ValueError(f"負載 {index} 的 mode 必須是 lagging 或 leading。")
        sign = 1 if load["mode"] == "lagging" else -1
        reactive = _number(sign * power * math.tan(math.acos(pf)), f"負載 {index} 無功功率")
        active_values.append(power)
        reactive_values.append(reactive)
        steps.append(f"負載 {index} 的 P = {_format(power)} W，Q = {_format(reactive)} var（{load['mode']}）。")
    try:
        active = _number(math.fsum(active_values), "總有功功率", positive=True)
        reactive = _number(math.fsum(reactive_values), "總無功功率")
    except OverflowError as exc:
        raise ValueError("負載總功率超出可計算範圍。") from exc
    if reactive < 0:
        raise ValueError("總無功功率為負，這個模型需要電感補償，不能用電容補償公式。")
    apparent = _number(math.hypot(active, reactive), "總視在功率", positive=True)
    total_pf = active / apparent
    capacitance = reactive / (2 * math.pi * frequency * voltage ** 2)
    steps.extend([f"先加總 P 與帶正負號的 Q，得到 P = {_format(active)} W，Q = {_format(reactive)} var。",
                  f"S = √(P² + Q²) = {_format(apparent)} VA，總功率因數 = {_format(total_pf)}。",
                  f"若理想補償至功率因數 1，C = Q / (2πfVᵣₘₛ²) = {_format(capacitance)} F。"])
    return _base(case, "power_factor", {
        "active_power": _result(active, "W"), "reactive_power": _result(reactive, "var"),
        "apparent_power": _result(apparent, "VA"), "power_factor": _result(total_pf, "1"),
        "capacitor": _result(capacitance, "F"),
    }, steps, ["Qᵢ = sign × Pᵢ × tan(arccos(pfᵢ))", "P = ΣPᵢ，Q = ΣQᵢ", "S = √(P² + Q²)，pf = P / S",
               "C = Q / (2πfVᵣₘₛ²)"],
        ["正弦穩態，所有負載並聯於同一個有效值電壓。", "lagging 的 Q 為正，leading 的 Q 為負。",
         "電容量是假設理想補償至總功率因數 1 的理論值。", "本模型只提供理論計算。"])


def _parse_nodal(params):
    known_raw = _object(params.get("known_voltages"), "known_voltages")
    if not known_raw or any(not isinstance(node, str) or not node for node in known_raw):
        raise ValueError("known_voltages 至少需要一個具名稱的已知電壓節點。")
    known = {node: _number(value, f"節點 {node} 電壓") for node, value in known_raw.items()}
    unknown = params.get("unknown_nodes")
    if not isinstance(unknown, list) or not 1 <= len(unknown) <= 3:
        raise ValueError("unknown_nodes 必須列出 1 至 3 個未知節點。")
    if any(not isinstance(node, str) or not node for node in unknown):
        raise ValueError("未知節點名稱必須是非空字串。")
    if len(set(unknown)) != len(unknown) or set(unknown) & known.keys():
        raise ValueError("已知與未知節點名稱不可重複。")
    nodes = set(known) | set(unknown)
    raw_resistors = params.get("resistors")
    if not isinstance(raw_resistors, list) or not raw_resistors:
        raise ValueError("resistors 必須是非空陣列。")
    resistors = []
    identifiers = set()
    graph = {node: set() for node in nodes}
    for index, raw in enumerate(raw_resistors, 1):
        item = _object(raw, f"電阻 {index}")
        identifier = item.get("id")
        n1, n2 = item.get("n1"), item.get("n2")
        if not isinstance(identifier, str) or not identifier or identifier in identifiers:
            raise ValueError("電阻 id 必須是唯一的非空字串。")
        if not isinstance(n1, str) or not isinstance(n2, str) or n1 not in nodes or n2 not in nodes:
            raise ValueError(f"電阻 {identifier} 引用了未宣告節點。")
        if n1 == n2:
            raise ValueError(f"電阻 {identifier} 的兩端不可是同一節點。")
        resistance = _quantity(item, "resistance", "resistance", positive=True)
        resistors.append({"id": identifier, "n1": n1, "n2": n2, "resistance": resistance})
        identifiers.add(identifier)
        graph[n1].add(n2)
        graph[n2].add(n1)
    reachable = set(known)
    pending = list(known)
    while pending:
        for neighbor in graph[pending.pop()]:
            if neighbor not in reachable:
                reachable.add(neighbor)
                pending.append(neighbor)
    if not set(unknown) <= reachable:
        raise ValueError("未知節點未經電阻連接到已知電壓參考，無法求唯一解。")
    return known, unknown, resistors


def _linear_solve(matrix, vector):
    size = len(vector)
    augmented = [list(row) + [right] for row, right in zip(matrix, vector)]
    scale = max(abs(value) for row in matrix for value in row)
    if scale == 0 or not math.isfinite(scale):
        raise ValueError("節點方程為奇異矩陣，或超出數值範圍。")
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) <= scale * 1e-12:
            raise ValueError("節點方程沒有穩定的唯一解，請檢查參考連接與阻值範圍。")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [left - factor * right for left, right in zip(augmented[row], augmented[column])]
    return [_number(augmented[row][-1], "節點電壓解") for row in range(size)]


def _nodal_values(params):
    known, unknown, resistors = _parse_nodal(params)
    positions = {node: index for index, node in enumerate(unknown)}
    matrix = [[0.0] * len(unknown) for _ in unknown]
    vector = [0.0] * len(unknown)
    for item in resistors:
        conductance = 1.0 / item["resistance"]
        for node, other in ((item["n1"], item["n2"]), (item["n2"], item["n1"])):
            if node in positions:
                index = positions[node]
                matrix[index][index] += conductance
                if other in positions:
                    matrix[index][positions[other]] -= conductance
                else:
                    vector[index] += conductance * known[other]
    values = dict(known)
    values.update(zip(unknown, _linear_solve(matrix, vector)))
    return values, unknown, resistors


def _residuals(values, unknown, resistors):
    residuals = {}
    for node in unknown:
        currents = []
        for item in resistors:
            if node == item["n1"]:
                currents.append((values[node] - values[item["n2"]]) / item["resistance"])
            elif node == item["n2"]:
                currents.append((values[node] - values[item["n1"]]) / item["resistance"])
        residuals[node] = _result(math.fsum(currents), "A")
    return residuals


def kcl_residuals(case, node_voltages):
    """Sum outward currents using supplied unknown-node voltages in volts."""
    case = _object(case, "case")
    if case.get("topic") != "nodal":
        raise ValueError("KCL 殘差檢查需要 topic='nodal'。")
    known, unknown, resistors = _parse_nodal(_object(case.get("params"), "params"))
    supplied = _object(node_voltages, "node_voltages")
    values = dict(known)
    for node in unknown:
        if node not in supplied:
            raise ValueError(f"缺少未知節點 {node} 的待檢查電壓。")
        values[node] = _number(supplied[node], f"節點 {node} 待檢查電壓")
    return _residuals(values, unknown, resistors)


def _nodal(case, params):
    values, unknown, resistors = _nodal_values(params)
    steps = []
    for node in unknown:
        incident = [r["id"] for r in resistors if node in (r["n1"], r["n2"])]
        steps.append(f"節點 {node} 納入支路 {'、'.join(incident)}，列出向外電流總和為 0 的方程。")
    steps.append("使用帶部分選主元的高斯消去法，解聯立的節點電壓方程。")
    steps.extend(f"V{node} = {_format(values[node])} V。" for node in unknown)
    solved = _base(case, "nodal", {f"voltage_{node}": _result(values[node], "V") for node in unknown},
                   steps, ["每條電阻支路的向外電流 I = (V節點 − V另一端) / R", "每個未知節點皆須滿足 ΣI向外 = 0"],
                   ["固定阻值的理想電阻網路，已知節點電壓作為參考。", "每個未知節點都必須經由電阻連接到已知電壓節點。", "最多解算 3 個未知節點。"])
    solved["kcl_residuals"] = _residuals(values, unknown, resistors)
    return solved


def solve_case(case):
    """Calculate a validated idealized case. Input errors raise ValueError."""
    case = _object(case, "case")
    topic = case.get("topic")
    if not isinstance(topic, str) or topic not in TOPIC_TITLES:
        raise ValueError("topic 須為 " + "、".join(TOPIC_TITLES) + "。")
    params = _object(case.get("params"), "params")
    functions = {"ohm": _ohm, "divider": _divider, "rc": _rc, "power_factor": _power_factor, "nodal": _nodal,
                 "second_order_rlc": _second_order_rlc, "phasor": _phasor, "ac_rlc": _ac_rlc,
                 "balanced_three_phase": _balanced_three_phase, "coupled_inductors": _coupled_inductors}
    try:
        return functions[topic](case, params)
    except (OverflowError, ZeroDivisionError) as exc:
        raise ValueError("輸入範圍使計算溢位或無法穩定計算，請調整數值。") from exc


def perturb_resistor(case, resistor_id, new_quantity):
    """Return an independent case with exactly one nodal resistor changed."""
    solve_case(case)
    if case.get("topic") != "nodal":
        raise ValueError("單一支路反例實驗需要 topic='nodal'。")
    _quantity({"resistance": new_quantity}, "resistance", "resistance", positive=True)
    changed = copy.deepcopy(case)
    matches = [r for r in changed["params"]["resistors"] if r["id"] == resistor_id]
    if len(matches) != 1:
        raise ValueError(f"找不到唯一的電阻 {resistor_id}。")
    matches[0]["resistance"] = copy.deepcopy(new_quantity)
    solve_case(changed)
    return changed


def _close(actual, expected):
    return math.isclose(actual, expected, rel_tol=RELATIVE_TOLERANCE, abs_tol=ABSOLUTE_TOLERANCE)


def _finding(category, evidence, suggestion):
    return {"category": category, "evidence": evidence, "suggestion": suggestion}


def _candidate_findings(case, solved, key, actual, expected):
    findings = []
    if expected != 0 and actual != 0:
        ratio = actual / expected
        if any(_close(ratio, scale) for scale in (1000.0, 0.001, 1e6, 1e-6)):
            findings.append(_finding("unit_scale", f"換成 SI 單位後，學生值約為參考值的 {_format(ratio)} 倍，符合常見單位倍率錯誤的數值訊號。這是候選錯因。",
                                     "逐行寫出 k、m、μ 等前綴的換算，再確認最後答案的單位。"))
    params = case["params"]
    topic = case["topic"]
    if topic == "divider" and key == "loaded_voltage" and "load" in params:
        unloaded = solved["result"]["unloaded_voltage"]["value"]
        if _close(actual, unloaded):
            findings.append(_finding("loaded_as_unloaded", f"學生值 {_format(actual)} V 與空載值 {_format(unloaded)} V 相近，但題目已指定負載。這支持檢查是否沿用空載公式。",
                                     "先計算 R₂ 與負載的並聯等效電阻，再重新分壓，並補上原先代入的式子。"))
    elif topic == "rc" and key in ("capacitor_voltage", "charge_fraction"):
        voltage = _quantity(params, "voltage", "voltage", nonnegative=True)
        time = _quantity(params, "time", "time", nonnegative=True)
        full = voltage if key == "capacitor_voltage" else 1.0
        if time == 0 and full != 0 and _close(actual, full):
            findings.append(_finding("rc_initial_condition", "t = 0 的學生值接近最終值，但本模型的初始電容電壓為 0 V。可能混用初始與最終條件。",
                                     "寫出 Vc(0)，並核對使用的是充電公式或放電公式。"))
        elif (time > 0 and full != 0 and _close(actual, full)
              and solved["result"]["charge_fraction"]["value"] < 0.99
              and any(word in case.get("student_answer", {}).get("reasoning", "")
                      for word in ("充飽", "穩態"))):
            findings.append(_finding("early_steady_state", "學生值接近最終電壓，且解題文字提到充飽或穩態，但指定時刻的模型充電比例尚低於 99%。可能過早套用穩態近似，仍需核對原列式。",
                                     "先計算 t/τ 與 1 − exp(−t/τ)，比較目前時刻和最終值，再判斷近似是否符合題目精度。"))
        elif full != 0 and _close(actual, full * (1 - math.exp(-1))):
            findings.append(_finding("rc_one_tau_assumption", "學生值接近最終值的 63.2%，但指定時間並非本模型的一倍時間常數。可能把一倍 τ 的比例套用到其他時間。",
                                     "先算 t/τ，再代入指數式，並保留這一步的數值。"))
    elif topic == "power_factor":
        if key == "power_factor":
            average = math.fsum(item["pf"] for item in params["loads"]) / len(params["loads"])
            if _close(actual, average):
                findings.append(_finding("pf_average", f"學生值接近各負載功率因數的算術平均 {_format(average)}。直接平均是候選錯因，仍須查看計算式確認。",
                                         "逐項求 P 與帶正負號的 Q，分別加總，再用 P / √(P² + Q²)。"))
        elif key == "capacitor":
            voltage = _quantity(params, "voltage", "voltage", positive=True)
            frequency = _quantity(params, "frequency", "frequency", positive=True)
            reactive = solved["result"]["reactive_power"]["value"]
            missing = []
            if _close(actual, reactive / voltage ** 2):
                missing.append("分母的 2πf")
            if _close(actual, reactive / (2 * math.pi * frequency)):
                missing.append("分母的 Vᵣₘₛ²")
            if missing:
                findings.append(_finding("pf_capacitance_formula", f"學生值符合省略 {'或'.join(missing)} 時的數值。這只能列為公式代入的候選錯因。",
                                         "展開 C = Q / (2πfVᵣₘₛ²)，逐項寫出頻率、有效值電壓及其平方，再檢查量綱。"))
    return findings


def _nodal_review(case, solved, key, actual):
    node = key.removeprefix("voltage_")
    values, unknown, resistors = _nodal_values(case["params"])
    values[node] = actual
    solved["kcl_residuals"] = _residuals(values, unknown, resistors)
    residual = solved["kcl_residuals"][node]["value"]
    evidence = f"將學生的 V{node} = {_format(actual)} V 代入所有已列支路，ΣI向外 = {_format(residual)} A。"
    if len(unknown) > 1:
        evidence += "其餘未知節點暫用程式解算值，因此這是局部一致性檢查。"
    candidates = []
    for resistor in resistors:
        if node not in (resistor["n1"], resistor["n2"]):
            continue
        modified = copy.deepcopy(case["params"])
        modified["resistors"] = [item for item in modified["resistors"] if item["id"] != resistor["id"]]
        try:
            alternative, _, _ = _nodal_values(modified)
        except ValueError:
            continue
        if _close(actual, alternative[node]):
            candidates.append(resistor["id"])
    if candidates:
        evidence += f"分別暫移支路 {'、'.join(candidates)} 後重解，可以得到接近學生值的結果，因此漏支路屬候選錯因，數值本身不能證明原解題過程。"
        return _finding("branch_omission_candidate", evidence,
                        "在原解題過程逐一勾選所有接到該節點的支路，再用只改一個電阻的反例實驗比較預測。")
    return _finding("kcl_residual", evidence + "非零殘差表示這組待檢查節點值不滿足原題 KCL，尚不足以判定是哪一步出錯。",
                    "補上每條支路的電流方向、電流式及聯立方程，再逐項檢查。")


def analyze_case(case):
    """Compare an optional student value and provide explicitly tentative findings.

    Numerical comparison permits 1% relative error or 1e-9 absolute error after
    unit conversion. Missing reasoning is reported even when a value matches.
    """
    solved = solve_case(case)
    answer = case.get("student_answer")
    if answer is None:
        solved["verdict"] = "待補解題過程"
        solved["findings"] = [_finding("insufficient_work", "尚未提供學生答案與解題過程，目前只能計算參考值，無法辨認學生錯因。",
                                        "提供欲比較的 quantity、數值、單位與 reasoning 解題過程。")]
        return solved
    answer = _object(answer, "student_answer")
    key = answer.get("quantity")
    if not isinstance(key, str) or key not in solved["result"]:
        raise ValueError("student_answer.quantity 必須是本題 result 中的量名。")
    value = _number(answer.get("value"), "學生答案")
    unit = answer.get("unit")
    expected = solved["result"][key]
    factors = ANSWER_UNITS[expected["unit"]]
    if not isinstance(unit, str) or unit not in factors:
        raise ValueError(f"學生答案的單位須為 {'、'.join(factors)}。")
    actual = _number(value * factors[unit], "學生答案換算結果")
    reasoning = answer.get("reasoning", "")
    if not isinstance(reasoning, str):
        raise ValueError("student_answer.reasoning 必須是文字。")
    matched = _close(actual, expected["value"])
    solved["verdict"] = "數值符合" if matched else "數值不符"
    findings = []
    if not reasoning.strip():
        findings.append(_finding("reasoning_missing", "只提供數值與單位，尚缺可核對的解題過程。",
                                  "補上使用公式、單位換算與代入步驟，再評估候選錯因。"))
    if matched:
        if case["topic"] == "nodal":
            values = {key.removeprefix("voltage_"): item["value"] for key, item in solved["result"].items()}
            values[answer["quantity"].removeprefix("voltage_")] = actual
            solved["kcl_residuals"] = kcl_residuals(case, values)
        findings.append(_finding("numerical_match", f"換算後學生值為 {_format(actual)} {expected['unit']}，在參考值 1% 相對容差或 1e-9 絕對容差內。",
                                  "保留公式與單位換算步驟，確認數值以外的推理也與模型假設一致。"))
        solved["review_hint"] = "數值在設定容差內，可再用解題過程與模型假設檢查推理。"
    else:
        findings.extend(_candidate_findings(case, solved, key, actual, expected["value"]))
        if case["topic"] == "nodal":
            findings.append(_nodal_review(case, solved, key, actual))
        if not any(f["category"] != "reasoning_missing" for f in findings):
            findings.append(_finding("numerical_mismatch", f"學生值為 {_format(actual)} {expected['unit']}，參考值為 {_format(expected['value'])} {expected['unit']}。尚無足夠證據指向特定錯因。",
                                      "逐行提供原先計算式、單位與中間結果，以便比較差異。"))
        first_evidence = next(f for f in findings if f["category"] != "reasoning_missing")
        solved["review_hint"] = "待驗證提示：" + first_evidence["suggestion"]
    solved["findings"] = findings
    return solved
