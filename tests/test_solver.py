"""备款求解器自测：

* 手工构造“共用收盘价导致单票极值不可同时取得”的耦合案例；
* 回执冲突（回执日达不到敲出价 / 更早日期已敲出 / 回执日不在观察序列）；
* 回执相容时收紧共用行情并把回执票排除出备款；
* 大量随机小实例与暴力枚举（枚举全部整数行情向量）对拍精确上下界，
  并校验复原行情确实达到所报界且满足回执条件；
* Flask API 端到端（环境装有 Flask 时自动执行）。

运行：python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import itertools
import os
import random
import sys
import unittest
from copy import deepcopy
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sample_data import SAMPLE_PAYLOAD
from solver import (
    InputError,
    evaluate_scenario,
    normalize_payload,
    parse_price_spec,
    receipt_scenario_ok,
    solve_payload,
    effective_domains,
)


def make_payload(dates_spec, notes):
    """dates_spec: [(date, price_text), ...]；notes 见各测试构造。"""
    return {"days": [{"date": d, "price": p} for d, p in dates_spec], "notes": notes}


def note_payload(nid, name, maturity_date, maturity_amount, terms, receipt_date=""):
    return {
        "id": nid,
        "name": name,
        "maturityDate": maturity_date,
        "maturityAmount": maturity_amount,
        "receiptDate": receipt_date,
        "terms": terms,
    }


def brute_force(payload):
    """独立暴力枚举：枚举每日区间内全部整数收盘价向量，直接逐单判定。"""
    model = normalize_payload(payload)
    domains, reasons = effective_domains(model)
    if reasons:
        return "conflict", reasons
    unpaid = [n for n in model.notes if n.receipt_date is None]
    receipts = [n for n in model.notes if n.receipt_date is not None]
    D = len(model.dates)

    best = {"min": None, "max": None}
    for vec in itertools.product(*[range(domains[d][0], domains[d][1] + 1) for d in range(D)]):
        vec = list(vec)
        ok = True
        for rn in receipts:
            r = rn.receipt_idx
            if r is None or vec[r] < rn.ko_price[r]:
                ok = False
                break
            if any(vec[d] >= rn.ko_price[d] for d in range(r)):
                ok = False
                break
        if not ok:
            continue
        total = 0
        for n in unpaid:
            hit = None
            for d, x in enumerate(vec):
                if x >= n.ko_price[d]:
                    hit = d
                    break
            if hit is None:
                total += n.maturity_amount
            else:
                total += n.ko_amount[hit]
        if best["min"] is None or total < best["min"]["total"]:
            best["min"] = {"total": total, "prices": vec}
        if best["max"] is None or total > best["max"]["total"]:
            best["max"] = {"total": total, "prices": vec}
    if best["min"] is None:
        return "conflict", ["暴力枚举未找到相容行情"]
    return "ok", best


class PriceParsingTests(unittest.TestCase):
    def test_fixed_and_intervals(self):
        self.assertEqual(parse_price_spec("10000", "d"), (10000, 10000))
        self.assertEqual(parse_price_spec("9000~11000"), (9000, 11000))
        self.assertEqual(parse_price_spec("9000-11000"), (9000, 11000))
        self.assertEqual(parse_price_spec("9000至11000"), (9000, 11000))
        self.assertEqual(parse_price_spec("[9000, 11000]"), (9000, 11000))
        self.assertEqual(parse_price_spec("【9000，11000】"), (9000, 11000))
        with self.assertRaises(InputError):
            parse_price_spec("abc")
        with self.assertRaises(InputError):
            parse_price_spec("12000~9000")
        with self.assertRaises(InputError):
            parse_price_spec("")


class SharedMarketCouplingTests(unittest.TestCase):
    """同一天一个价格同时决定两张票：独立取极值的和不可同时达成。"""

    def test_single_day_conflicting_extremes(self):
        payload = make_payload(
            [("2026-01-01", "100~200")],
            [
                note_payload(
                    "A", "高价敲出但敲出额巨大", "2026-07-01", 1000,
                    {"2026-01-01": {"koPrice": 150, "koAmount": 100000}},
                ),
                note_payload(
                    "B", "低价敲出但到期额巨大", "2026-07-01", 100000,
                    {"2026-01-01": {"koPrice": 120, "koAmount": 1}},
                ),
            ],
        )
        result = solve_payload(payload)
        self.assertEqual(result["status"], "ok", result)
        # 三种行情区间：
        #   x<120      -> A 到期 1000 + B 到期 100000 = 101000
        #   120<=x<150 -> A 到期 1000 + B 敲出 1       = 1001
        #   x>=150     -> A 敲出 100000 + B 敲出 1     = 100001
        # 注意：若按单票各自取最大，A 最大 100000（x>=150）与 B 最大 100000
        # （x<120 到期）互斥，朴素相加的 200000 不可能达到；精确上界是 101000。
        self.assertEqual(result["bounds"]["min"]["total"], 1001)
        self.assertEqual(result["bounds"]["max"]["total"], 101000)

        min_prices = [p["close"] for p in result["bounds"]["min"]["prices"]]
        max_prices = [p["close"] for p in result["bounds"]["max"]["prices"]]
        self.assertEqual(min_prices, [120])
        self.assertEqual(max_prices, [100])

        model = normalize_payload(payload)
        self.assertEqual(evaluate_scenario(model, min_prices)["total"], 1001)
        self.assertEqual(evaluate_scenario(model, max_prices)["total"], 101000)

        min_dates = {(s["noteId"]): (s["kind"], s["date"], s["amount"])
                     for s in result["bounds"]["min"]["schedule"]}
        self.assertEqual(min_dates["A"], ("maturity", "2026-07-01", 1000))
        self.assertEqual(min_dates["B"], ("ko", "2026-01-01", 1))
        max_dates = {s["noteId"]: (s["kind"], s["date"], s["amount"])
                     for s in result["bounds"]["max"]["schedule"]}
        self.assertEqual(max_dates["A"], ("maturity", "2026-07-01", 1000))
        self.assertEqual(max_dates["B"], ("maturity", "2026-07-01", 100000))

    def test_multi_day_first_knock_and_maturity(self):
        payload = make_payload(
            [("2026-01-01", "100~200"), ("2026-02-01", "100~200")],
            [note_payload(
                "A", "首敲", "2026-03-01", 9999,
                {
                    "2026-01-01": {"koPrice": 150, "koAmount": 300},
                    "2026-02-01": {"koPrice": 120, "koAmount": 200},
                },
            )],
        )
        result = solve_payload(payload)
        self.assertEqual(result["status"], "ok")
        # 最小：第一天压到 100 不敲（<150），第二天取 120 首次敲出 -> 200
        # （首日敲出额 300 更高，故最优不在首日敲出）
        self.assertEqual(result["bounds"]["min"]["total"], 200)
        self.assertEqual([p["close"] for p in result["bounds"]["min"]["prices"]], [100, 120])
        min_sched = result["bounds"]["min"]["schedule"][0]
        self.assertEqual((min_sched["kind"], min_sched["date"], min_sched["amount"]),
                         ("ko", "2026-02-01", 200))
        # 最大：两天都低于敲出价（x0=100<150 且 x1=100<120）-> 到期 9999
        self.assertEqual(result["bounds"]["max"]["total"], 9999)
        max_sched = result["bounds"]["max"]["schedule"][0]
        self.assertEqual(max_sched["kind"], "maturity")
        self.assertEqual(max_sched["date"], "2026-03-01")


class ReceiptTests(unittest.TestCase):
    def test_sample_receipt_consistent_and_excluded(self):
        result = solve_payload(SAMPLE_PAYLOAD)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["noteCount"], 4)
        self.assertEqual(result["unpaidCount"], 3)
        self.assertEqual(result["receiptCount"], 1)
        note_ids_min = {s["noteId"] for s in result["bounds"]["min"]["schedule"]}
        note_ids_max = {s["noteId"] for s in result["bounds"]["max"]["schedule"]}
        self.assertNotIn("sample-c", note_ids_min)
        self.assertNotIn("sample-c", note_ids_max)

        eff = {d["date"]: (d["effectiveLo"], d["effectiveHi"]) for d in result["days"]}
        # C 的回执约束：2026-01-15 x<=9999；2026-02-16 x<=10099；2026-03-16 x>=9900
        self.assertEqual(eff["2026-01-15"], (9600, 9999))
        self.assertEqual(eff["2026-02-16"], (9400, 10099))
        self.assertEqual(eff["2026-03-16"], (9900, 10000))

        model = normalize_payload(SAMPLE_PAYLOAD)
        for mode in ("min", "max"):
            prices = [p["close"] for p in result["bounds"][mode]["prices"]]
            self.assertTrue(receipt_scenario_ok(model, prices), mode)
            for p in result["bounds"][mode]["prices"]:
                self.assertGreaterEqual(p["close"], p["effectiveLo"])
                self.assertLessEqual(p["close"], p["effectiveHi"])
            ev = evaluate_scenario(model, prices)
            self.assertEqual(ev["total"], result["bounds"][mode]["total"])
            self.assertLessEqual(result["bounds"]["min"]["total"],
                                 result["bounds"]["max"]["total"])

    def test_receipt_conflict_receipt_day_unreachable(self):
        payload = deepcopy(SAMPLE_PAYLOAD)
        payload["days"][2]["price"] = "9000~9500"  # C 回执日需 x>=9900
        result = solve_payload(payload)
        self.assertEqual(result["status"], "conflict")
        self.assertTrue(result["reasons"])
        joined = " ".join(result["reasons"])
        self.assertIn("衡石C", joined)
        self.assertIn("2026-03-16", joined)

    def test_receipt_conflict_earlier_day_already_knocked(self):
        payload = make_payload(
            [("2026-01-01", "150~160"), ("2026-02-01", "100")],
            [note_payload(
                "R", "回执票", "2026-03-01", 1,
                {
                    "2026-01-01": {"koPrice": 120, "koAmount": 1},
                    "2026-02-01": {"koPrice": 100, "koAmount": 100},
                },
                receipt_date="2026-02-01",
            )],
        )
        result = solve_payload(payload)
        self.assertEqual(result["status"], "conflict")
        joined = " ".join(result["reasons"])
        self.assertIn("2026-01-01", joined)
        self.assertIn("119", joined)  # 120 - 1

    def test_receipt_date_not_in_observations(self):
        payload = make_payload(
            [("2026-01-01", "100")],
            [note_payload(
                "R", "回执票", "2026-03-01", 1,
                {"2026-01-01": {"koPrice": 100, "koAmount": 1}},
                receipt_date="2026-09-09",
            )],
        )
        result = solve_payload(payload)
        self.assertEqual(result["status"], "conflict")
        self.assertTrue(any("2026-09-09" in r for r in result["reasons"]))

    def test_receipt_constraint_reshapes_shared_market_for_unpaid(self):
        # 回执 R 在第二天敲出：第一天被迫 x0<=199，第二天 x1>=50。
        # 未付 U 第一天敲出价 150（敲出额 1000），第二天敲出价 10（敲出额 1），
        # 到期额 99999。共享行情下 min=1（第一天压到 100 不敲，第二天必敲），
        # max=1000（第一天取 150 敲出）；到期 99999 无法在回执约束下达到
        # （第一天区间上限被 R 压到 199 并不妨碍 U 不敲——等等：x0 可以取 100，
        # 但第二天 x1>=50 必然触发 U 的 10 阈值，故 U 不可能到期）。
        payload = make_payload(
            [("2026-01-01", "100~300"), ("2026-02-01", "0~200")],
            [
                note_payload(
                    "R", "回执票", "2026-03-01", 1,
                    {
                        "2026-01-01": {"koPrice": 200, "koAmount": 1},
                        "2026-02-01": {"koPrice": 50, "koAmount": 500},
                    },
                    receipt_date="2026-02-01",
                ),
                note_payload(
                    "U", "未付票", "2026-03-01", 99999,
                    {
                        "2026-01-01": {"koPrice": 150, "koAmount": 1000},
                        "2026-02-01": {"koPrice": 10, "koAmount": 1},
                    },
                ),
            ],
        )
        result = solve_payload(payload)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["bounds"]["min"]["total"], 1)
        self.assertEqual(result["bounds"]["max"]["total"], 1000)
        model = normalize_payload(payload)
        for mode in ("min", "max"):
            prices = [p["close"] for p in result["bounds"][mode]["prices"]]
            self.assertTrue(receipt_scenario_ok(model, prices))
            self.assertEqual(evaluate_scenario(model, prices)["total"],
                             result["bounds"][mode]["total"])
        self.assertEqual([p["close"] for p in result["bounds"]["min"]["prices"]], [100, 50])
        self.assertEqual([p["close"] for p in result["bounds"]["max"]["prices"]], [150, 50])


class LimitAndValidationTests(unittest.TestCase):
    def _bare_payload(self, ndays=1, nnotes=1):
        dates = [f"2026-01-{d + 1:02d}" for d in range(ndays)]
        days = [{"date": d, "price": "1000"} for d in dates]
        notes = []
        for i in range(nnotes):
            terms = {d: {"koPrice": 1000, "koAmount": 100} for d in dates}
            notes.append(note_payload(f"n{i}", f"票{i}", "2026-12-31", 500, terms))
        return {"days": days, "notes": notes}

    def test_too_many_notes(self):
        with self.assertRaises(InputError) as cm:
            solve_payload(self._bare_payload(nnotes=13))
        self.assertTrue(any("最多 12" in e for e in cm.exception.errors))

    def test_too_many_dates_after_dedup(self):
        payload = self._bare_payload(ndays=61, nnotes=1)
        with self.assertRaises(InputError) as cm:
            solve_payload(payload)
        self.assertTrue(any("最多 60" in e for e in cm.exception.errors))

    def test_duplicate_dates_dedup(self):
        payload = self._bare_payload(ndays=1, nnotes=1)
        payload["days"].append({"date": "2026-01-01", "price": "2000"})  # 重复，去重保留首条
        result = solve_payload(payload)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["dates"], ["2026-01-01"])

    def test_non_integer_cents_rejected(self):
        payload = self._bare_payload()
        payload["notes"][0]["maturityAmount"] = 12.5
        with self.assertRaises(InputError):
            solve_payload(payload)

    def test_missing_term_cell_rejected(self):
        payload = self._bare_payload()
        payload["notes"][0]["terms"] = {}
        with self.assertRaises(InputError):
            solve_payload(payload)


class RandomDifferentialTests(unittest.TestCase):
    def test_random_small_instances_against_bruteforce(self):
        rng = random.Random(20261202)
        for case in range(400):
            nd = rng.randint(0, 5)
            base = date(2026, 1, 1)
            dates = [(base + timedelta(days=31 * d)).isoformat() for d in range(nd)]
            days_spec = []
            for _ in range(nd):
                lo = rng.randint(0, 6)
                hi = lo + rng.randint(0, 3)
                if rng.random() < 0.3:
                    days_spec.append((dates[len(days_spec)], str(lo)))
                else:
                    days_spec.append((dates[len(days_spec)], f"{lo}~{hi}"))

            nn = rng.randint(0, 4)
            notes = []
            for i in range(nn):
                terms = {}
                for d in dates:
                    terms[d] = {
                        "koPrice": rng.randint(1, 12),
                        "koAmount": rng.choice([0, 1, 100, 500, 1000, 5000, 10000]),
                    }
                receipt = ""
                if nd > 0 and rng.random() < 0.35:
                    receipt = rng.choice(dates)
                notes.append(note_payload(
                    f"r{i}-{case}", f"随机票{i}", "2026-12-31",
                    rng.choice([0, 100, 500, 2000, 99999]), terms, receipt,
                ))
            payload = make_payload(days_spec, notes)

            try:
                result = solve_payload(payload)
            except InputError as exc:
                self.fail(f"case {case} 意外录入错误: {exc.errors}\npayload={payload}")

            bf_status, bf = brute_force(payload)
            if result["status"] == "conflict":
                self.assertEqual(bf_status, "conflict",
                                 f"case {case}: 求解器报冲突但暴力枚举有解\n{payload}")
                continue
            self.assertEqual(bf_status, "ok", f"case {case}: 暴力枚举冲突但求解器有解")
            self.assertEqual(result["bounds"]["min"]["total"], bf["min"]["total"],
                             f"case {case} min 不一致\n{payload}")
            self.assertEqual(result["bounds"]["max"]["total"], bf["max"]["total"],
                             f"case {case} max 不一致\n{payload}")

            model = normalize_payload(payload)
            for mode, bfkey in (("min", "min"), ("max", "max")):
                bound = result["bounds"][mode]
                prices = [p["close"] for p in bound["prices"]]
                self.assertEqual(len(prices), nd)
                for p in bound["prices"]:
                    self.assertGreaterEqual(p["close"], p["effectiveLo"])
                    self.assertLessEqual(p["close"], p["effectiveHi"])
                self.assertTrue(receipt_scenario_ok(model, prices), f"case {case} {mode} 回执不满足")
                ev = evaluate_scenario(model, prices)
                self.assertEqual(ev["total"], bound["total"], f"case {case} {mode} 行情复算不符")
                self.assertEqual(ev["total"], bf[bfkey]["total"], f"case {case} {mode} 未达暴力界")
                # 逐单金额合计必须等于总额
                self.assertEqual(sum(s["amount"] for s in bound["schedule"]), bound["total"])

    def test_random_wider_domains_fewer_cases(self):
        rng = random.Random(424242)
        for case in range(40):
            nd = rng.randint(1, 4)
            dates = [f"2026-0{ d + 1 }-15" if d < 9 else f"2026-10-{d + 1:02d}" for d in range(nd)]
            days_spec = []
            for d in range(nd):
                lo = rng.randint(0, 8)
                hi = lo + rng.randint(0, 5)
                days_spec.append((dates[d], f"{lo}~{hi}"))
            nn = rng.randint(1, 4)
            notes = []
            for i in range(nn):
                terms = {d: {"koPrice": rng.randint(1, 14),
                             "koAmount": rng.randint(0, 3000)} for d in dates}
                receipt = rng.choice(dates) if rng.random() < 0.3 else ""
                notes.append(note_payload(f"w{i}", f"宽域票{i}", "2026-12-31",
                                          rng.randint(0, 8000), terms, receipt))
            payload = make_payload(days_spec, notes)
            result = solve_payload(payload)
            bf_status, bf = brute_force(payload)
            if result["status"] == "conflict":
                self.assertEqual(bf_status, "conflict", f"wide case {case}\n{payload}")
                continue
            self.assertEqual(bf_status, "ok")
            self.assertEqual(result["bounds"]["min"]["total"], bf["min"]["total"], f"wide {case}")
            self.assertEqual(result["bounds"]["max"]["total"], bf["max"]["total"], f"wide {case}")


try:
    import server as flask_server  # noqa: E402
    HAS_FLASK = True
except ImportError:  # 测试环境未装 Flask 时跳过 API 测试
    HAS_FLASK = False


@unittest.skipUnless(HAS_FLASK, "未安装 Flask，跳过 HTTP API 测试")
class FlaskApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = flask_server.app.test_client()

    def test_healthz_and_index(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["status"], "ok")
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("票据自动赎回", html)
        self.assertIn("sample-data", html)
        self.assertIn("/static/app.js", html)

    def test_api_sample_ok(self):
        r = self.client.post("/api/solve", json=SAMPLE_PAYLOAD)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertLessEqual(data["bounds"]["min"]["total"], data["bounds"]["max"]["total"])

    def test_api_conflict(self):
        payload = deepcopy(SAMPLE_PAYLOAD)
        payload["days"][2]["price"] = "9000~9500"
        r = self.client.post("/api/solve", json=payload)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["status"], "conflict")
        self.assertTrue(data["reasons"])

    def test_api_invalid_payload(self):
        r = self.client.post("/api/solve", json={"days": [{"date": "bad", "price": "x"}], "notes": []})
        self.assertEqual(r.status_code, 422)
        data = r.get_json()
        self.assertEqual(data["status"], "invalid")
        self.assertTrue(data["errors"])

    def test_api_non_json(self):
        r = self.client.post("/api/solve", data="not json", content_type="text/plain")
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
