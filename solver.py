"""票据自动赎回组合备款试算 —— 精确求解核心（仅用 Python 标准库）。

业务模型
--------
* 全局观察日 ``dates``（YYYY-MM-DD，去重、升序，至多 60 天）。
* 每个观察日有一个全组合共用的收盘价 ``x_d``（整数分），其取值范围由录入的
  一个整数（固定价）或闭区间 ``[lo, hi]``（整数分）给出。
* 每张票据在每个观察日有敲出价 ``b[i][d]`` 与敲出兑付额 ``a[i][d]``；
  若直到最后一个观察日都未敲出，则在该票到期日按 ``m_i`` 兑付。
* 票据在**第一个**满足 ``x_d >= b[i][d]`` 的观察日敲出并兑付 ``a[i][d]``。
* 已录入回执敲出日 ``r_i`` 的票据视为已兑付：不计入待付总额，但其行情必须
  满足“首次敲出日恰为 ``r_i``”：
    - ``x[r_i] >= b[i][r_i]``
    - 对所有 ``d < r_i``：``x[d] < b[i][d]``（整数即 ``x[d] <= b[i][d]-1``）

求解思路（精确，无近似）
------------------------
所有行情约束都是“同一变量 x_d 上的逐变量上下界”，跨日没有耦合。
对未付票据按天扫描，用掩码 ``mask`` 记录已敲出的票据集合（至多 12 张 -> 2^12）。
在第 d 天，给定存活集合，``x_d`` 越过各存活票据敲出价的顺序天然把当天的敲出
集合分成至多 ``存活数+1`` 个“阈值前缀”组；每组对应一个非空整数价格区间。
DP 对每种掩码保留累计兑付额的最小/最大值，并保存父指针以复原一组达到该界的
收盘价与逐单日程。最后加上仍存活票据的到期兑付额，即得待付总额的精确上下界。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MAX_DATES = 60
MAX_NOTES = 12

_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_INT_RE = re.compile(r"^[+-]?\d+$")


class InputError(ValueError):
    """录入数据本身不合法（HTTP 422）。"""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class MarketConflict(Exception):
    """数据合法但不存在相容行情（只报冲突）。"""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


# --------------------------------------------------------------------------- #
# 解析工具
# --------------------------------------------------------------------------- #
def parse_cents(value: Any, field_name: str, *, allow_negative: bool = False) -> int:
    """把整数分字段解析为 int；拒绝小数、浮点、布尔与非数字。"""
    if isinstance(value, bool):
        raise InputError([f"{field_name} 必须是整数分，不能是布尔值"])
    if isinstance(value, int):
        iv = value
    elif isinstance(value, str):
        s = value.strip().replace(",", "").replace("，", "").replace(" ", "")
        if not _INT_RE.match(s):
            raise InputError([f"{field_name} 必须是整数分（例如 10000），收到：{value!r}"])
        iv = int(s)
    elif isinstance(value, float):
        if value.is_integer():
            iv = int(value)
        else:
            raise InputError([f"{field_name} 必须是整数分，不能带小数：{value}"])
    else:
        raise InputError([f"{field_name} 必须是整数分，收到：{type(value).__name__}"])
    if not allow_negative and iv < 0:
        raise InputError([f"{field_name} 不能为负数：{iv}"])
    return iv


def parse_date(value: Any, field_name: str) -> str:
    """校验 YYYY-MM-DD 真实日期，返回规范字符串。"""
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        raise InputError([f"{field_name} 日期格式应为 YYYY-MM-DD，收到：{value!r}"])
    y, m, d = (int(x) for x in _DATE_RE.match(value.strip()).groups())
    try:
        import datetime

        datetime.date(y, m, d)
    except ValueError:
        raise InputError([f"{field_name} 不是真实日期：{value}"])
    return f"{y:04d}-{m:02d}-{d:02d}"


def parse_price_spec(text: Any, day_label: str = "") -> tuple[int, int]:
    """解析单日共用收盘价录入。

    支持：``10000``（固定价）、``9000~11000``、``9000-11000``、
    ``9000至11000``、``[9000, 11000]``、``9000,11000`` 等；单位均为整数分。
    返回闭区间 ``(lo, hi)``。
    """
    label = f"观察日 {day_label} 的收盘价" if day_label else "收盘价"
    if text is None or (isinstance(text, str) and not text.strip()):
        raise InputError([f"{label}为空：请填一个整数分，或 下限~上限 的闭区间"])
    if isinstance(text, int) and not isinstance(text, bool):
        if text < 0:
            raise InputError([f"{label}不能为负：{text}"])
        return text, text
    s = str(text).strip()
    if _INT_RE.match(s):
        v = int(s)
        if v < 0:
            raise InputError([f"{label}不能为负：{v}"])
        return v, v

    t = s
    replacements = {
        "～": "~", "—": "~", "–": "~", "至": "~", "到": "~", "..": "~",
        "，": ",", "、": ",", "；": ",", ";": ",",
        "【": "[", "】": "]", "（": "(", "）": ")",
    }
    for a, b in replacements.items():
        t = t.replace(a, b)
    m = re.fullmatch(
        r"\s*[\[\(]?\s*([+-]?\d+)\s*[~\-,\s;/|]+\s*([+-]?\d+)\s*[\]\)]?\s*",
        t,
    )
    if not m:
        raise InputError(
            [f"{label}无法解析：{s!r}。应为整数分（如 10000）或闭区间（如 9000~11000）"]
        )
    lo, hi = int(m.group(1)), int(m.group(2))
    if lo < 0 or hi < 0:
        raise InputError([f"{label}不能为负数：{s}"])
    if lo > hi:
        raise InputError([f"{label}区间下限 {lo} 大于上限 {hi}：{s}"])
    return lo, hi


# --------------------------------------------------------------------------- #
# 规范化模型
# --------------------------------------------------------------------------- #
@dataclass
class DayModel:
    date: str
    spec_lo: int  # 录入区间（或固定价）下界
    spec_hi: int


@dataclass
class NoteModel:
    id: str
    name: str
    maturity_date: str
    maturity_amount: int
    receipt_date: str | None
    ko_price: list[int] = field(default_factory=list)   # 与 dates 对齐
    ko_amount: list[int] = field(default_factory=list)
    receipt_idx: int | None = None


@dataclass
class Model:
    dates: list[str]
    days: list[DayModel]
    notes: list[NoteModel]


def normalize_payload(payload: Any) -> Model:
    """把前端/API 载荷规范化为内部模型；收集全部录入错误后一次性抛出。"""
    errors: list[str] = []
    if not isinstance(payload, dict):
        raise InputError(["请求体必须是 JSON 对象"])

    raw_days = payload.get("days")
    if not isinstance(raw_days, list):
        raise InputError(["缺少 days 列表（观察日与每日收盘价）"])
    if len(raw_days) > MAX_DATES:
        errors.append(f"观察日最多 {MAX_DATES} 天，当前录入 {len(raw_days)} 天")

    # 日期去重（保留首次出现顺序），随后升序排列
    day_map: dict[str, DayModel] = {}
    order: list[str] = []
    for idx, d in enumerate(raw_days):
        if not isinstance(d, dict):
            errors.append(f"第 {idx + 1} 个观察日不是对象")
            continue
        try:
            date = parse_date(d.get("date"), f"第 {idx + 1} 个观察日")
        except InputError as e:
            errors.extend(e.errors)
            continue
        try:
            lo, hi = parse_price_spec(d.get("price"), date)
        except InputError as e:
            errors.extend(e.errors)
            continue
        if date in day_map:
            # 去重：同一日期只保留第一条行情约束
            continue
        day_map[date] = DayModel(date=date, spec_lo=lo, spec_hi=hi)
        order.append(date)

    dates = sorted(order)
    if len(dates) > MAX_DATES:
        errors.append(f"观察日期去重后最多 {MAX_DATES} 天，当前 {len(dates)} 天")
    days = [day_map[d] for d in dates]

    raw_notes = payload.get("notes", [])
    if not isinstance(raw_notes, list):
        raise InputError(["notes 必须是列表"])
    if len(raw_notes) > MAX_NOTES:
        errors.append(f"票据最多 {MAX_NOTES} 张，当前录入 {len(raw_notes)} 张")

    notes: list[NoteModel] = []
    seen_ids: set[str] = set()
    for idx, n in enumerate(raw_notes):
        label = f"第 {idx + 1} 张票据"
        if not isinstance(n, dict):
            errors.append(f"{label}不是对象")
            continue
        nid = str(n.get("id") or f"note-{idx + 1}")
        if nid in seen_ids:
            nid = f"{nid}-{idx + 1}"
        seen_ids.add(nid)
        name = str(n.get("name") or "").strip() or f"票据{idx + 1}"

        try:
            maturity_date = parse_date(n.get("maturityDate"), f"{name} 的到期日")
        except InputError as e:
            errors.extend(e.errors)
            maturity_date = ""
        try:
            maturity_amount = parse_cents(
                n.get("maturityAmount"), f"{name} 的到期兑付额"
            )
        except InputError as e:
            errors.extend(e.errors)
            maturity_amount = 0

        receipt_raw = n.get("receiptDate")
        receipt_date: str | None = None
        if receipt_raw not in (None, ""):
            try:
                receipt_date = parse_date(receipt_raw, f"{name} 的回执敲出日")
            except InputError as e:
                errors.extend(e.errors)

        terms = n.get("terms")
        if not isinstance(terms, dict):
            errors.append(f"{name} 缺少 terms（各观察日敲出价/兑付额）")
            terms = {}

        ko_price: list[int] = []
        ko_amount: list[int] = []
        for d in dates:
            cell = terms.get(d)
            if not isinstance(cell, dict):
                errors.append(f"{name} 缺少观察日 {d} 的敲出价/兑付额")
                ko_price.append(0)
                ko_amount.append(0)
                continue
            try:
                bp = parse_cents(cell.get("koPrice"), f"{name} 在 {d} 的敲出价")
            except InputError as e:
                errors.extend(e.errors)
                bp = 0
            try:
                aa = parse_cents(cell.get("koAmount"), f"{name} 在 {d} 的敲出兑付额")
            except InputError as e:
                errors.extend(e.errors)
                aa = 0
            ko_price.append(bp)
            ko_amount.append(aa)

        receipt_idx = dates.index(receipt_date) if receipt_date in dates else None
        notes.append(
            NoteModel(
                id=nid,
                name=name,
                maturity_date=maturity_date,
                maturity_amount=maturity_amount,
                receipt_date=receipt_date,
                ko_price=ko_price,
                ko_amount=ko_amount,
                receipt_idx=receipt_idx,
            )
        )

    if errors:
        raise InputError(errors)
    return Model(dates=dates, days=days, notes=notes)


# --------------------------------------------------------------------------- #
# 回执约束 -> 每日有效区间；收集全部冲突
# --------------------------------------------------------------------------- #
def effective_domains(model: Model) -> tuple[list[list[int]], list[str]]:
    """返回每日 [lo, hi]（已与回执首次敲出条件取交），以及冲突原因列表。"""
    domains = [[d.spec_lo, d.spec_hi] for d in model.days]
    reasons: list[str] = []

    for n in model.notes:
        if n.receipt_date is None:
            continue
        if n.receipt_idx is None:
            reasons.append(
                f"票据「{n.name}」的回执敲出日 {n.receipt_date} 不在观察日期序列中，"
                f"无法核验其首次敲出条件（观察日：{', '.join(model.dates) or '无'}）"
            )
            continue
        r = n.receipt_idx
        # 回执日当天必须达到敲出价：x_r >= b[r]
        b_r = n.ko_price[r]
        if domains[r][0] < b_r:
            domains[r][0] = b_r
        if domains[r][0] > domains[r][1]:
            reasons.append(
                f"票据「{n.name}」回执敲出日为 {n.receipt_date}，当日敲出价 {b_r} 分，"
                f"但共用收盘价录入区间为 [{model.days[r].spec_lo}, {model.days[r].spec_hi}] 分，"
                f"无法在当天达到敲出价"
            )
        # 回执日之前的所有观察日都必须未敲出：x_d <= b[d] - 1
        for d in range(r):
            b_d = n.ko_price[d]
            upper = b_d - 1
            if domains[d][1] > upper:
                domains[d][1] = upper
            if domains[d][0] > domains[d][1]:
                reasons.append(
                    f"票据「{n.name}」声称于 {n.receipt_date} 首次敲出，"
                    f"但更早的观察日 {model.dates[d]} 敲出价为 {b_d} 分；"
                    f"该日共用收盘价区间下界为 {model.days[d].spec_lo} 分，"
                    f"而首次敲出要求当日收盘价 ≤ {b_d - 1} = {upper} 分，行情不相容"
                )
    return domains, reasons


# --------------------------------------------------------------------------- #
# DP 精确优化
# --------------------------------------------------------------------------- #
@dataclass
class BoundResult:
    mode: str
    total: int
    prices: list[int]          # 与 model.dates 对齐的达成行情
    schedule: list[dict[str, Any]]


def _optimize_bound(model: Model, domains: list[list[int]], mode: str) -> BoundResult:
    assert mode in ("min", "max")
    unpaid = [n for n in model.notes if n.receipt_date is None]
    k = len(unpaid)
    D = len(model.dates)

    # dp[mask] = 处理完当前若干天后，已敲出集合为 mask 时的累计敲出兑付额
    dp: dict[int, int] = {0: 0}
    # parents[step][mask] = (prev_mask, 本次敲出的本地下标元组, 选定收盘价)
    parents: list[dict[int, tuple[int, tuple[int, ...], int]]] = [
        {} for _ in range(D + 1)
    ]

    for d in range(D):
        lo_d, hi_d = domains[d]
        new_dp: dict[int, int] = {}
        par: dict[int, tuple[int, tuple[int, ...], int]] = {}

        for mask, acc in dp.items():
            alive = [i for i in range(k) if not (mask & (1 << i))]

            # 按当日敲出价升序分组（同价票据必然同时被同一收盘价触发）
            groups: list[tuple[int, list[int]]] = []
            for i in sorted(alive, key=lambda i: (unpaid[i].ko_price[d], i)):
                b = unpaid[i].ko_price[d]
                if groups and groups[-1][0] == b:
                    groups[-1][1].append(i)
                else:
                    groups.append((b, [i]))

            # 枚举当天所有可能的“恰好敲出集合”转移：
            # (S, x) —— S 为当天敲出的本地下标集合，x 为能产生该集合的一个整数收盘价
            transitions: list[tuple[tuple[int, ...], int] | None] = []

            # S = 空：x 必须低于最小敲出价
            if groups:
                first_b = groups[0][0]
                x_lo, x_hi = lo_d, min(hi_d, first_b - 1)
                transitions.append(((), lo_d) if x_lo <= x_hi else None)
            else:
                transitions.append(((), lo_d))  # 没有存活票据，取区间下界即可

            prefix: list[int] = []
            for t, (b, idxs) in enumerate(groups):
                prefix.extend(idxs)
                next_b = groups[t + 1][0] if t + 1 < len(groups) else None
                x_lo = max(lo_d, b)
                x_hi = hi_d if next_b is None else min(hi_d, next_b - 1)
                if x_lo <= x_hi:
                    transitions.append((tuple(prefix), x_lo))
                else:
                    transitions.append(None)

            for trans in transitions:
                if trans is None:
                    continue
                s_tuple, x = trans
                s_mask = 0
                reward = 0
                for i in s_tuple:
                    s_mask |= 1 << i
                    reward += unpaid[i].ko_amount[d]
                new_mask = mask | s_mask
                candidate = acc + reward
                old = new_dp.get(new_mask)
                better = old is None or (
                    candidate < old if mode == "min" else candidate > old
                )
                if better:
                    new_dp[new_mask] = candidate
                    par[new_mask] = (mask, s_tuple, x)

        dp = new_dp
        parents[d + 1] = par

    # 终点：存活票据按到期兑付额计入
    def maturity_sum(mask: int) -> int:
        return sum(
            unpaid[i].maturity_amount
            for i in range(k)
            if not (mask & (1 << i))
        )

    best_mask = None
    best_total = None
    for mask, acc in dp.items():
        total = acc + maturity_sum(mask)
        if best_total is None or (total < best_total if mode == "min" else total > best_total):
            best_total = total
            best_mask = mask
    assert best_mask is not None and best_total is not None

    # 父指针复原行情与逐单日程
    prices: list[int | None] = [None] * D
    ko_day: dict[int, int] = {}
    mask = best_mask
    for step in range(D, 0, -1):
        prev_mask, s_tuple, x = parents[step][mask]
        d = step - 1
        prices[d] = x
        for i in s_tuple:
            ko_day[i] = d
        mask = prev_mask
    assert mask == 0
    assert all(p is not None for p in prices), "行情复原不完整"

    schedule: list[dict[str, Any]] = []
    recomputed = 0
    for i, note in enumerate(unpaid):
        if i in ko_day:
            d = ko_day[i]
            amount = note.ko_amount[d]
            recomputed += amount
            schedule.append(
                {
                    "noteId": note.id,
                    "name": note.name,
                    "kind": "ko",
                    "date": model.dates[d],
                    "amount": amount,
                    "close": prices[d],
                    "koPrice": note.ko_price[d],
                }
            )
        else:
            recomputed += note.maturity_amount
            schedule.append(
                {
                    "noteId": note.id,
                    "name": note.name,
                    "kind": "maturity",
                    "date": note.maturity_date,
                    "amount": note.maturity_amount,
                    "close": None,
                    "koPrice": None,
                }
            )
    assert recomputed == best_total, (recomputed, best_total)

    return BoundResult(mode=mode, total=best_total, prices=[p for p in prices], schedule=schedule)


# --------------------------------------------------------------------------- #
# 对外主入口
# --------------------------------------------------------------------------- #
def solve_payload(payload: Any) -> dict[str, Any]:
    """求解一次试算请求，返回可直接 JSON 序列化的结果字典。

    返回 ``{"status": "ok", ...}`` 或 ``{"status": "conflict", "reasons": [...]}``。
    录入错误抛 ``InputError``（由 Web 层映射为 422）。
    """
    model = normalize_payload(payload)
    domains, reasons = effective_domains(model)
    if reasons:
        return {"status": "conflict", "reasons": reasons}

    lo_res = _optimize_bound(model, domains, "min")
    hi_res = _optimize_bound(model, domains, "max")

    def bound_dict(r: BoundResult) -> dict[str, Any]:
        return {
            "total": r.total,
            "prices": [
                {
                    "date": model.dates[d],
                    "close": r.prices[d],
                    "specLo": model.days[d].spec_lo,
                    "specHi": model.days[d].spec_hi,
                    "effectiveLo": domains[d][0],
                    "effectiveHi": domains[d][1],
                }
                for d in range(len(model.dates))
            ],
            "schedule": r.schedule,
        }

    receipts = [
        {
            "noteId": n.id,
            "name": n.name,
            "receiptDate": n.receipt_date,
            "koPriceAtReceipt": n.ko_price[n.receipt_idx] if n.receipt_idx is not None else None,
            "koAmountAtReceipt": n.ko_amount[n.receipt_idx] if n.receipt_idx is not None else None,
            "maturityDate": n.maturity_date,
            "maturityAmount": n.maturity_amount,
        }
        for n in model.notes
        if n.receipt_date is not None
    ]

    return {
        "status": "ok",
        "dates": model.dates,
        "days": [
            {
                "date": d.date,
                "specLo": d.spec_lo,
                "specHi": d.spec_hi,
                "effectiveLo": domains[i][0],
                "effectiveHi": domains[i][1],
            }
            for i, d in enumerate(model.days)
        ],
        "noteCount": len(model.notes),
        "unpaidCount": sum(1 for n in model.notes if n.receipt_date is None),
        "receiptCount": len(receipts),
        "bounds": {"min": bound_dict(lo_res), "max": bound_dict(hi_res)},
        "receipts": receipts,
    }


def evaluate_scenario(model: Model, prices: list[int]) -> dict[str, Any]:
    """按给定收盘价向量逐单评估（测试与结果校验用）。"""
    total = 0
    rows = []
    for n in model.notes:
        if n.receipt_date is not None:
            continue
        hit = None
        for d, x in enumerate(prices):
            if x >= n.ko_price[d]:
                hit = d
                break
        if hit is None:
            total += n.maturity_amount
            rows.append({"noteId": n.id, "kind": "maturity", "date": n.maturity_date,
                          "amount": n.maturity_amount})
        else:
            total += n.ko_amount[hit]
            rows.append({"noteId": n.id, "kind": "ko", "date": model.dates[hit],
                         "amount": n.ko_amount[hit], "close": prices[hit],
                         "koPrice": n.ko_price[hit]})
    return {"total": total, "schedule": rows}


def receipt_scenario_ok(model: Model, prices: list[int]) -> bool:
    """校验行情向量满足所有回执票据的首次敲出条件。"""
    for n in model.notes:
        if n.receipt_date is None:
            continue
        r = n.receipt_idx
        if r is None:
            return False
        if not (prices[r] >= n.ko_price[r]):
            return False
        for d in range(r):
            if prices[d] >= n.ko_price[d]:
                return False
    return True
