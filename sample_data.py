"""内置可编辑样例：同一标的下 4 张合成票据、6 个去重观察日。

所有价格与金额均为整数分。其中「衡石C」已录入回执敲出日 2026-03-16，
其敲出条件与每日行情区间相容（回执约束会进一步收紧每日可行区间），
但不计入待付总额。
"""

SAMPLE_PAYLOAD = {
    "days": [
        {"date": "2026-01-15", "price": "9600~10400"},
        {"date": "2026-02-16", "price": "9400~10200"},
        {"date": "2026-03-16", "price": "9000~10000"},
        {"date": "2026-04-15", "price": "8800~9800"},
        {"date": "2026-05-15", "price": "8600~9600"},
        {"date": "2026-06-15", "price": "9000"},
    ],
    "notes": [
        {
            "id": "sample-a",
            "name": "示例票据·晨星A",
            "maturityDate": "2026-07-15",
            "maturityAmount": 1000000,
            "receiptDate": "",
            "terms": {
                "2026-01-15": {"koPrice": 10200, "koAmount": 1020000},
                "2026-02-16": {"koPrice": 10000, "koAmount": 1010000},
                "2026-03-16": {"koPrice": 9800, "koAmount": 1000000},
                "2026-04-15": {"koPrice": 9600, "koAmount": 990000},
                "2026-05-15": {"koPrice": 9400, "koAmount": 980000},
                "2026-06-15": {"koPrice": 9200, "koAmount": 970000},
            },
        },
        {
            "id": "sample-b",
            "name": "示例票据·暮云B",
            "maturityDate": "2026-07-15",
            "maturityAmount": 800000,
            "receiptDate": "",
            "terms": {
                "2026-01-15": {"koPrice": 10500, "koAmount": 850000},
                "2026-02-16": {"koPrice": 10300, "koAmount": 840000},
                "2026-03-16": {"koPrice": 10100, "koAmount": 830000},
                "2026-04-15": {"koPrice": 9900, "koAmount": 820000},
                "2026-05-15": {"koPrice": 9700, "koAmount": 810000},
                "2026-06-15": {"koPrice": 9500, "koAmount": 800000},
            },
        },
        {
            "id": "sample-c",
            "name": "示例票据·衡石C（已回执）",
            "maturityDate": "2026-07-15",
            "maturityAmount": 900000,
            "receiptDate": "2026-03-16",
            "terms": {
                "2026-01-15": {"koPrice": 10000, "koAmount": 910000},
                "2026-02-16": {"koPrice": 10100, "koAmount": 915000},
                "2026-03-16": {"koPrice": 9900, "koAmount": 920000},
                "2026-04-15": {"koPrice": 9700, "koAmount": 925000},
                "2026-05-15": {"koPrice": 9500, "koAmount": 930000},
                "2026-06-15": {"koPrice": 9300, "koAmount": 935000},
            },
        },
        {
            "id": "sample-d",
            "name": "示例票据·短链D",
            "maturityDate": "2026-08-15",
            "maturityAmount": 500000,
            "receiptDate": "",
            "terms": {
                "2026-01-15": {"koPrice": 9700, "koAmount": 520000},
                "2026-02-16": {"koPrice": 9300, "koAmount": 515000},
                "2026-03-16": {"koPrice": 9100, "koAmount": 510000},
                "2026-04-15": {"koPrice": 8900, "koAmount": 505000},
                "2026-05-15": {"koPrice": 8700, "koAmount": 500000},
                "2026-06-15": {"koPrice": 8500, "koAmount": 495000},
            },
        },
    ],
}
