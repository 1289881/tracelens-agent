"""Local retrieval over short passages. No network, embedding model or secrets required."""
from collections import Counter
from math import log, sqrt
import re

GUIDES = {
    "售后服务手册.md": """## 退款到账时间
退款审核通过后，款项会在 1 至 3 个工作日内原路退回。遇到节假日顺延。超时未到账，请提供订单号申请人工核查。
## 退货条件
普通商品签收后 7 天内可申请退货，商品、配件及包装须完好。定制商品或已拆封的个人护理用品须由客服核实。
## 退货运费
商品质量问题或错发商品，由商家承担退货运费。个人原因退货，由买家承担运费。请保留寄件凭证。
## 退款审批
提交退款申请后，客服会在 2 个工作日内审核。退款申请、取消订单和修改收货地址必须由人工核实，助手没有操作权限。""",
    "履约与配送.md": """## 物流停滞
物流轨迹超过 48 小时未更新，可凭订单号提交工单，由客服向承运商核查。签收异常请保留包裹照片。
## 发货时效
现货订单通常在支付成功后 48 小时内发货。预售商品以商品页约定的发货日期为准。
## 修改地址
未发货订单可联系人工客服核对收货地址。已发货订单需要承运商确认能否改派。""",
    "指标与分析.md": """## 净销售额口径
净销售额等于支付金额减去退款金额。退款归属原订单日，订单量包含发生退款的订单。金额以整数分存储。
## 环比变化
环比等于本期与前期的差额除以前期值。按数据末日向前取 7、14 或 28 天，前期为相邻的等长周期。基数为零时不计算百分比。
## 渠道贡献率
渠道贡献率是该渠道变动额与全店净变动额的比值。正负变动相抵时，单个渠道的贡献率可能超过 100%。该指标不能单独证明因果关系。
## 销售额异常排查
先核对订单量、支付金额和退款金额，再按渠道和品类拆分。确定异常分组后，补充检查曝光、点击率、转化率和库存。"""
}

ALIASES = {"退钱": "退款", "多久到账": "到账时间", "几天到账": "到账时间",
           "多久能到账": "到账时间", "快递": "物流", "没更新": "停滞",
           "不更新": "停滞", "邮费": "运费", "谁出": "承担", "定义": "口径",
           "怎么算": "口径", "多久发货": "发货时效", "百分之百": "100%",
           "什么时候发货": "发货时效", "几天发货": "发货时效",
           "退货政策": "退货条件", "退款政策": "退款到账时间", "退换货": "退货",
           "退货规则": "退货条件", "几天能退货": "退货条件", "多久能退货": "退货条件",
           "退款需要几天": "退款到账时间", "退款多久能到": "退款到账时间", "退款要多久": "退款到账时间",
           "退款几天": "退款到账时间", "退款多久": "退款到账时间", "可以退吗": "退货条件"}


def tokens(text):
    for k, v in ALIASES.items():
        text = text.replace(k, v)
    out = []
    for word in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9%]+", text.lower()):
        if word.isascii():
            out.append(word)
        else:
            out.extend(word[i:i+2] for i in range(len(word)-1))
    return Counter(out)


def chunks(name, content):
    title = name.rsplit(".", 1)[0]
    for part in re.split(r"(?m)(?=^#{1,4} )|\n\s*\n", content.strip()):
        part = part.strip()
        if part.startswith("#"):
            head, _, part = part.partition("\n")
            title = head.lstrip("# ").strip()[:80] or title
        part = part.strip()
        while part:
            yield title, part[:360]
            part = part[320:] if len(part) > 360 else ""


class Knowledge:
    def __init__(self):
        self.uploads = {}
        self.index()

    def index(self):
        self.docs, self.df = [], Counter()
        for name, text in {**GUIDES, **self.uploads}.items():
            for i, (title, body) in enumerate(chunks(name, text), 1):
                freq = tokens(title + " " + title + " " + body)
                if not freq:
                    continue
                self.df.update(freq.keys())
                self.docs.append((name, title, body, i, freq))
        self.avg = sum(v.total() for *_, v in self.docs) / len(self.docs)

    def upload(self, name, text):
        if (not isinstance(name, str) or not re.fullmatch(r"[\w .()（）-]{1,64}\.(?:txt|md)", name, re.I)
                or name in GUIDES):
            raise ValueError("请选择文件名简短的 Markdown 或 TXT 文件，不可覆盖内置手册。")
        if (not isinstance(text, str) or not 1 <= len(text) <= 20000 or "\x00" in text
                or "\ufffd" in text or not any(tokens(t + " " + b) for t, b in chunks(name, text))):
            raise ValueError("请检查文件内容，支持 UTF-8 文本，最多 20,000 字符。")
        if len(self.uploads) >= 5 and name not in self.uploads:
            raise ValueError("每个会话最多导入 5 份文档。")
        self.uploads[name] = text
        self.index()

    def search(self, text):
        """BM25 recall with a sparse TF-IDF cosine and heading match rerank."""
        q = tokens(text)
        if not q:
            return []
        n = len(self.docs)
        weights = {t: log(1 + (n - v + .5) / (v + .5)) for t, v in self.df.items()}
        ranked = []
        for name, title, body, i, freq in self.docs:
            common = sorted(q.keys() & freq.keys())
            if not common:
                continue
            norm = .25 + .75 * freq.total() / self.avg
            bm = sum(weights[t] * freq[t] * 2.2 / (freq[t] + 1.2 * norm) for t in common)
            dot = sum(freq[t] * q[t] * weights[t] ** 2 for t in common)
            a = sum((v * weights.get(t, 1)) ** 2 for t, v in sorted(q.items()))
            b = sum((v * weights[t]) ** 2 for t, v in sorted(freq.items()))
            heading = len(q.keys() & tokens(title).keys())
            score = bm + 5 * dot / sqrt(a*b) + heading
            # A generic word such as "退款" alone is weak evidence for an unrelated question.
            if len(common) == 1 and (len(q) > 3 or not heading):
                continue
            if score >= 2.5 and len(common) / len(q) >= .18:
                ranked.append(dict(source=name, section=title, text=body, chunk=i,
                                   score=round(score, 3), matches=common))
        ranked.sort(key=lambda hit: -hit["score"])
        return ranked[:3]
