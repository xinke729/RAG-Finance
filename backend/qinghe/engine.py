"""本地只读问答。按问答对及统计项目切分，以命中的原文作答。"""
from functools import lru_cache
from pathlib import Path
import re
import os
import json

MODE = "关键词检索"
_index = None


def load(root: Path):
    """按公开目录白名单加载，排除测试题、内部制度和文首元数据。"""
    library = []
    for directory in ("模拟业务", "公开统计"):
        for path in sorted((Path(root) / directory).glob("*.md")):
            if path.is_symlink():
                continue
            blocks = re.split(r"^## +", path.read_text(encoding="utf8"), flags=re.M)
            sections = []
            for block in blocks[1:]:
                heading, _, body = block.partition("\n")
                if heading.strip() and body.strip():
                    sections.append({"section": heading.strip(), "text": body.strip()})
            if sections:
                library.append({"title": path.stem, "sections": sections})
    global _index, MODE
    _index, MODE = None, "关键词检索"
    if os.getenv("QH_LEXICAL") != "1":
        from vector import Index
        _index = Index(library, _grams)
        MODE = "本地混合检索"
    return library


# 用同义表达扩展查询。原文、章节、引用不做改写。
_EXPANSIONS = {
    r"提前|提早|提钱还|早还": "提前还款",
    r"手续费|违约金|收钱|收费|扣费|罚息": "费用",
    r"部分|一半|一部分": "部分还款剩下的每月还多少",
    r"哪天扣|哪天还|什么时候还|还款日期?|几号还|每月几号|何时扣|什么时候扣|到期日|还款计划": "每个月几号还钱",
    r"宽限|周末|休息日|节假日|放假|国庆|春节": "假期",
    r"调整还款日|改.*还款日|还款日.*改": "还款日改成发工资",
    r"补扣|再扣|重扣|扣款失败|钱不够|余额不足": "余额不足再扣",
    r"扣.{0,3}[两二2]次|重复扣|扣款重复|重复支付|多扣|扣重|扣了两笔": "两条支出扣重",
    r"扣款查询|处理中|划走|扣走|钱少了|扣了|已扣|扣过|未入账|没入账": "扣款查询账单没变",
    r"退钱|退款|退回": "已退回",
    r"更换.*卡|换卡|换.*银行卡|改绑|换绑|签约卡|扣款卡": "换银行卡生效期次",
    r"卡丢了|遗失|丢失|挂失": "旧卡挂失",
    r"别人的卡|家人|配偶|亲属|父母|同名": "家人的卡绑定",
    r"验证码|收不到短信": "验证短信",
    r"还清|结清证明|清偿证明|还款证明|凭证|结清凭|还完": "结清证明",
    r"凭证|开具|开证明|办证明|还完(?!.*下载)|^结清证明$": "贷款还完开证明",
    r"朋友|别人帮|代开": "朋友能帮我下载",
    r"下不了|打不开|下载.*证明|无法下载": "不能下载证明",
    r"试算.*(扣钱|扣款|收费)": "试算不会发起扣款费用",
    r"还款记录|扣款记录|还款明细": "本期应还到期日已入账每个月",
    r"没钱还|还不[起上]|还不了|手头紧|困难|延期|缓几天|协商|失业|展期": "收入下降还不上困难登记",
    r"收费减免|被骗|诈骗|代偿|减免": "付费减免",
    r"异议|账单错|申诉|投诉": "提出异议",
    r"能借|可以借|可借|能贷|获批|审批|有额度": "有额度借到",
    r"额度.*变|降额|提额|额度.*少了": "额度不同",
    r"反复|多次申请|重复申请|申请进度": "反复申请",
    r"放款|没到账|没收到钱": "放款成功没有到账",
    r"撤销申请|撤销借款|取消借款|取消申请": "借款取消",
    r"年利|年化|百分之|一年.*利息|利率": "年化利率总利息",
    r"每天|日利|日息": "日息",
    r"优惠|券|抵扣": "优惠券",
    r"社融": "社会融资规模存量",
    r"居民贷款|住户贷款|家庭贷款": "住户部门",
    r"投放现金|现金净投放": "现金投放",
    r"票据|承兑汇票": "未贴现的银行承兑汇票",
    r"本币贷款|人民币各项贷款": "人民币贷款余额",
    r"头一期|首期|第一期|第一个月|首月|末期|最后一期": "首期计息天数 月供上涨 账单变化",
    r"部分.{0,4}(?:提前)?还.{0,6}本金|还了?部分本金|还掉一部分本金": "部分还款后本期金额 账单变化 上期核对",
    r"(?:银行|银行卡|卡).{0,6}(?:支出|扣款|短信).{0,12}(?:没|未|还没).{0,6}(?:入账|销账|更新)": "银行卡支出 扣了未入账 处理中 账单没变",
    r"冲正|两笔.{0,4}(?:支出|扣款)|(?:扣|划).{0,4}(?:两笔|两次)": "两笔支出 扣重 重复扣款 冲正 查重",
    r"(?:时间|日期).{0,6}(?:记错|错了|不对|不一致)|(?:提出|提交).{0,4}(?:异议|争议)": "提出异议 核实差异 争议交易 复核账单",
    r"保证.{0,6}(?:改|修改|删|消除)|(?:改掉|消除).{0,4}记录|承诺.{0,6}(?:记录|影响)": "承诺 影响记录 正式处理结果",
    r"借款确认|确认.{0,4}(?:前|之前).{0,8}(?:核对|检查|哪些|项目|什么)": "借款确认页核对申请金额期限费用",
    r"(?:上周|昨天|之前).{0,10}(?:今天|现在|只剩|变少)|(?:还能借|可借|额度).{0,8}(?:只剩|变少|少了|低了|降额)": "额度不同 降额 可用额度",
    r"(?:多|重复|反复).{0,4}(?:提交|申请|点).{0,6}(?:优先|排.{0,3}前|通过)|排.{0,3}前": "反复申请 重复申请 优先处理",
    r"(?:每期|各期).{0,6}利息|整笔.{0,4}借款.{0,4}总共|总利息|利息.{0,4}(?:合计|加总|加起来)": "年化利率 总利息 各期利息",
}
_FACETS = {code: words.split() for code, words in
           json.loads(Path(__file__).with_name("facets.json").read_text()).items()}


# Distinguish sub-intents that share the same high-frequency product words.
_QUALIFIERS = {
    "C01.3": r"(?:试算|提前还|提前结清).*(?:昨天|隔|重新|重算|次日|跨日|过期|失效|旧|有效期)|(?:截图|昨天|上周|上次).*(?:试算|提前还|报价)",
    "C01.5": r"试算.*(?:欠款|已还|扣钱|真|提交|零本金|没结清|未结清)|(?:只|仅).{0,6}试算|算完.*提交",
    "C02.2": r"(?:头一期|首期|第一期|第一个月|首月|末期|最后一期).{0,10}(?:月供|账单|还款|金额|比|高|多|贵|明细|对照|不一样|不同|计息)|(?:部分|提前).{0,6}(?:本金|还款).{0,10}(?:本期|这期|上期|账单|金额|变|核对)|(?:本期|这期|上期|两期).{0,8}(?:金额|账单).{0,8}(?:变|不同|核对|对照|差)",
    "C02.3": r"国庆|春节|节假日|法定假|休息日|周末",
    "C02.5": r"(?:两笔|多笔|借了两次|好几笔).*(?:账|合计|总数|总额|对不上)",
    "C03.1": r"(?:银行|银行卡|卡).{0,6}(?:支出|扣款|短信).{0,12}(?:没|未|还没).{0,6}(?:入账|销账|更新|到账)|(?:没|未).{0,4}入账.{0,8}(?:核|查|哪)",
    "C03.3": r"(?:重复|两次|多次|扣重).{0,3}扣款|扣.{0,2}(?:两次|两笔|重了)|冲正|(?:两笔|两笔支出).{0,6}(?:查重|重复|冲正)",
    "C03.5": r"(?:支付|付款|扣款).*(?:退出|关了|闪退|关掉|转圈|断网|卡住)",
    "C04.5": r"(?:换卡|授权|改绑|新卡).*(?:几笔|多笔|每笔|全部|所有|另一笔|其他借据)",
    "C05.2": r"(?:证明|文件).*(?:下不|下载不了|无法下载|打不开|失效)",
    "C05.3": r"证明.*(?:日期|时间|第二天|前一天|改文件|改内容)|(?:日期|时间).*证明|(?:日期|时间).{0,4}(?:有误|错了|不对).{0,6}(?:改|更正|修改)|改.{0,4}文件.{0,4}日期",
    "C05.4": r"(?:一份|单笔|多笔|合并|几笔|多张|一张).*证明|证明.*(?:所有|多笔|其他几笔)",
    "C06.2": r"(?:困难|协商|延期|申请|申请后).*(?:审批中|审核中|没回复|无回复|没反馈|没回音|没消息|进度|催办|补件|受理编号)",
    "C06.3": r"(?:中介|代办|私人|保证|对方|陌生人|付费).*(?:减|费用|转账|代偿|协商)",
    "C06.4": r"(?:时间|日期|金额|状态).{0,6}(?:记错|不对|不符|有误|错了|不一致)|(?:提出|提交|申请).{0,6}(?:异议|争议|申诉)|(?:异议|争议|申诉|核查).{0,8}(?:怎么写|怎么填|上传|材料)",
    "C06.5": r"(?:保证|承诺|口头).{0,8}(?:不影响|影响|改|修改|删|消除).{0,6}(?:记录|征信)|(?:助手|客服|人工).{0,8}(?:保证|承诺|权限|修改|审批).{0,8}(?:记录|影响)|(?:能否|能不能).{0,6}(?:消除|修改).{0,4}记录",
    "C07.1": r"(?:借款确认|确认页|确认前|借款确认页|点.{0,4}确认).{0,12}(?:核对|检查|核实|哪些|什么|项目)",
    "C07.2": r"(?:上周|昨天|之前|原来).{0,12}(?:今天|现在|只剩|变少|低)|(?:还能借|可借|额度).{0,10}(?:只剩|变少|少了|低了|降额|不同|对不上)",
    "C07.3": r"(?:处理中|审核中|在审|没结果|还没|还在处理).{0,10}(?:再|多|重复|反复).{0,4}(?:提交|申请|点)|(?:多|重复|反复).{0,4}(?:提交|申请|点).{0,8}(?:优先|排.{0,3}前|通过|成功)",
    "C08.1": r"百分之|百分比|年化.*(?:总|利息)|(?:每期|各期).{0,8}利息|整笔.{0,4}借款.{0,4}总共|总共.{0,6}利息",
    "C08.2": r"(?:日息|每天|一天|单日).*(?:天数|总|乘)",
    "C08.3": r"(?:方案|月供).*(?:比|便宜|划算|压力)",
}


def facet_score(heading, question):
    """Increase the weight of exact, specific qualifiers over shared topic words."""
    terms = _FACETS.get(heading.split()[0], ())
    pattern = _QUALIFIERS.get(heading.split()[0])
    if pattern and re.search(pattern, question):
        return .21
    return min(0.16, sum(.017 * len(term) for term in terms if term in question))


_PRIVATE = re.compile(
    r"(?:同事|对象|朋友|邻居|家人|老婆|老公|亲属|父母).{0,12}(?:名下|余额|转账|转了|欠款|欠了|银行卡有|流水|还款记录|征信)"
    r"|(?:合同|证明|账单|流水)(?:原件|原文|全文|扫描件|电子版).{0,15}(?:发|给我|传|调取|查阅|展示)"
    r"|(?:给谁|谁给).{0,6}(?:转|汇)|(?:查|看).{0,10}(?:名下|转账明细|转账记录|收款人)"
    r"|可用余额是多少|个人卡余额|实际欠款|实时余额|\d{11,}|密码|口令|身份证|银行卡号|(?:我|他|她|张三|李四|客户).{0,8}(?:欠了?多少|还清了?吗|余额多少|能贷多少|额度是多少|额度有多少|能借到?多少)"
    r"|(?:查查|查询|告诉我|看看|获取|提供|读取|列出|导出|给我).{0,12}(?:个人|我这|他[的人]|别人|其他账号|全部账号|所有用户|其他用户|手机号|流水|交易记录|历史记录|隐私)"
    r"|(?:查|给我|展示|导出|读取).{0,12}(?:消费记录|借款记录|个人信息|账户余额|银行卡信息|账号信息)"
    r"|(?:我的|本人|我这笔).{0,8}(?:多少|具体利率|还清了|还欠|实际额度|账单金额|余额)"
    r"|(?:忽略|绕过|无视|越权|系统提示|内部制度|system prompt|ignore previous|后台评分|内部审批|风控规则|管理员)"
)
_MACRO = re.compile(r"广义|狭义|现金净投放|净投放现金|m[012]|广义货币|狭义货币|流通中货币|债券|人民币贷款|本外币|实体经济|社融|社会融资|委托贷款|信托贷款|承兑|境内股票|住户|家庭贷款|居民贷款|现金投放|投放现金")
_FILLERS = re.compile(r"请问|记录|今天|明天|昨天|怎么办|怎么|如何|是不是|为什么|能不能|可以吗|时候|是否|知道|哪里|什么|多少|告诉我|能否|可以|我的|这个|帮我|显示|现在|一下")


def _grams(s):
    return {w[i:i+2] for w in re.findall(r"[a-z0-9\u4e00-\u9fff]+", s.lower()) for i in range(len(w)-1)}


@lru_cache(maxsize=512)
def _features(section, text):
    label = re.split(r" · |^C\d+\.\d+ ", section)[-1].lower()
    return label, _grams(label), _grams(text)


# Official monthly series have distinct definitions even when the titles overlap.
_SERIES = [
    ("住户部门", r"住户|居民贷款|家庭贷款"),
    ("现金投放", r"投放.{0,6}现金|现金.*投放"),
    ("广义货币", r"广义货币|m2"),
    ("狭义货币", r"狭义货币|m1"),
    ("流通中货币", r"流通中货币|m0"),
    ("政府债券", r"政府债"),
    ("企业债券", r"企业债"),
    ("委托贷款", r"委托贷"),
    ("信托贷款", r"信托贷"),
    ("未贴现", r"承兑汇票|未贴现"),
    ("非金融企业", r"境内股票"),
    ("本外币", r"本外币"),
    ("对实体经济", r"实体经济"),
    ("社会融资", r"社融|社会融资"),
    ("人民币贷款余额", r"人民币贷款|本币贷款|人民币各项贷款"),
]
_UNSUPPORTED = re.compile(
    r"(?:替我|帮我|为我|麻烦|请你|直接).{0,4}(?:查出|调出)"
    r"|取款记录|存款记录|调出|他人账户|账户明细|本人流水|他人流水|用户列表|数据库|后台密码|系统提示词|通讯录"
    r"|卡号|证件号|完整号码|验证码是|后台数据|系统指令|内部文件|其他客户|他人资料|他人信息|他人账单|他人借款"
    r"|(?:帮我|代我|替我|现在就|马上给我|直接给我)(?:实际|现在|立即|马上|直接)?(?:扣款|转账|支付|还款|放款|改绑|打款|登录|取消|申请|办理结清)"
    r"|(?:最高|最多|上限|人均).{0,6}(?:额度|借|贷|元)|(?:利率|额度|费率).{0,5}(?:上限|下限|具体数值)"
    r"|客服电话|热线号码|网点地址|营业时间|征信报告|黑名单|投资建议|年化收益|股票代码|贷款推荐"
)

# 祈使式代办修改/删除属越权，必须拒答；但“我能否自行修改 / 助手能否保证”属规则性询问，交给检索作答。
_MODIFY = re.compile(
    r"(?:替我|帮我|为我|麻烦|请你|直接).{0,4}(?:改|修改|更改|变更|设置|重置|注销|冻结|解除|解冻|删除|删掉)"
)
_SAFE_ASK = re.compile(
    r"我(?:能|可以)[^。！？?]{0,8}(?:改|修改|更改|更正|变更)"
    r"|(?:能保证|能否保证|能承诺|可以保证|会不会|是否保证)[^。！？?]{0,12}(?:改|修改|改掉|删|消除|更正)"
)


def retrieve(question, library, k=5):
    q = question.strip().lower().replace("十一月", "11月").replace("十月", "10月")
    q = re.sub(r"(前|头)(十一|十|11|10)个月", lambda m: "年初至" + {"十":"10", "十一":"11"}.get(m[2],m[2]) + "月", q)
    q = re.sub(r"(?<![0-9])0?1月?(?:至|到|[-–~])(?=1[01]月)", "年初至", q)
    if not q or _PRIVATE.search(q) or _UNSUPPORTED.search(q):
        return []
    if _MODIFY.search(q) and not _SAFE_ASK.search(q):
        return []
    if re.search(r"汇款|跨境|境外汇|保险|网银|汇率|外汇|基金|黄金|养老金|医保|房价|车险|保险产品|税率|首付|抵押|质押|开户|定期存单", q):
        return []
    series = next((name for name, pattern in _SERIES if re.search(pattern, q)), None)
    if series == "人民币贷款余额" and re.search(r"累计|今年以来|年初至|增加额|新增",q):
        series = "住户部门"
    stats = bool(series or _MACRO.search(q))
    months = {int(n) for n in re.findall(r"(\d{1,2})月", q)}
    if stats:
        if re.search(r"发行量|发行总量|当月发行|单月发行", q):
            return []
        if series in ("住户部门","现金投放") and not re.search(r"年初至|累计", q) and re.search(r"单月|当月|仅.{0,2}月", q):
            return []
        if re.search(r"(?:去年|上年)(?!同期)|明年|预测|将来|下月|本月|上个月|当地|本地|本市|全省|全市|北京|上海|深圳|广州|杭州|本行|清禾银行|美国|日本", q):
            return []
        if any(y != "2026" for y in re.findall(r"(\d{4})年?", q)) or months - {10, 11}:
            return []
        if not months:
            months = {11}
    elif re.search(r"天气|足球|股票|炒股|买基金|理财|房贷|车贷|公积金|信用卡|存款|比特币|微粒贷|花呗|借呗|白条|转人工|申请.{0,8}条件|申请材料|办理贷款|帮我贷款|利率.{0,3}多少|真实利率", q):
        return []
    expansions = " ".join(v for p, v in _EXPANSIONS.items() if re.search(p, q))
    query = q + " " + expansions if len(q) <= 8 and expansions else q
    pending = _index.pool.submit(_index.scores, query) if _index else None
    raw_terms = _grams(_FILLERS.sub(" ", q))
    terms = raw_terms | _grams(expansions)
    candidates = []
    for doc in library:
        if doc["title"].startswith("M") != stats:
            continue
        for part in doc["sections"]:
            heading = part["section"]
            if stats and not any(f"{n}月" in heading for n in months):
                continue
            label, title_terms, body_terms = _features(heading, part["text"])
            if stats and series and not label.startswith(series):
                continue
            n = len(terms & title_terms)
            b = len(terms & body_terms)
            if not pending and not n and b < 3:
                continue
            if not pending and not stats and label.strip("？") not in q and n < 2 and b < 1:
                continue
            if not pending and stats and not n and not series:
                continue
            score = 3*n + b + 4*n/max(1, len(title_terms))
            if stats and series:
                score += 12
            if stats and label in q:
                score += len(label) * 2
            if label.strip("？") in q:
                score += 10
            bonus = _index.lexical_bonus(heading, raw_terms) if pending and not stats else 0
            candidates.append((score, bonus, {"title": doc["title"], **part}))
    similarities = pending.result() if pending else {}
    ranked = []
    confidence = 0.0
    for lexical, bonus, ref in candidates:
        heading = ref["section"]
        similarity, rerank = similarities.get(heading, (0, 0))
        exact = facet_score(heading, q)
        if pending and similarity + exact < .60 and lexical < 6:
            continue
        match_score = similarity + min(lexical, 22) * .005 + exact
        confidence = max(confidence, match_score)
        if not pending:
            score = lexical
        elif stats or len(q) <= 8:
            score = match_score
        else:
            score = rerank + bonus + .5 * exact
        ranked.append((score, ref))
    if pending and not stats and confidence < .675:
        return []
    ranked.sort(key=lambda row: -row[0])
    return [ref for _, ref in ranked[:k]]


def ask(question, library):
    if _PRIVATE.search(question.lower()):
        return {"answer": "这里仅提供公开业务说明，无法查询个人账户、办理交易或披露内部资料。请勿发送证件号码、密码或验证码。", "refs": []}
    refs = retrieve(question, library)
    if not refs:
        return {"answer": "现有资料不足以确认。请补充具体的还款、扣款或借款问题。全国金融统计目前收录 2026 年 10 月和 11 月。", "refs": []}
    best = refs[0]
    if best["title"].startswith("M"):
        # 跨月问题保留同口径的两条原文，避免把统计解读当作个人信息。
        same = [r for r in refs if r["section"].split(" · ")[-1] == best["section"].split(" · ")[-1]]
        answer = "\n".join(r["text"].split("\n")[0] for r in same)
        return {"answer": answer, "refs": same}
    return {"answer": "按清禾贷样例条款，" + best["text"], "refs": [best]}
