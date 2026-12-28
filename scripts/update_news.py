"""Daily editorial digest from verifiable RSS metadata; no fabricated details."""
import datetime as dt
import email.utils
import hashlib
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path
from urllib.parse import urlencode, urlparse

ROOT = Path(__file__).resolve().parents[1]
EDITORIAL = ROOT / "data/editorial.json"
OFFICIAL = ROOT / "data/news.json"
RSS_OFFICIAL = "https://www.mol.gov.tw/1607/1632/1633/RssList"
QUERIES = [
    "台灣 勞基法 勞資爭議 when:3d",
    "台灣 勞動部 工時 薪資 職災 when:3d",
    "台灣 職場霸凌 育兒假 資遣 勞檢 when:3d",
]
USER_AGENT = "TaiwanLaborNews/1.0 (public RSS editorial digest)"
TZ = dt.timezone(dt.timedelta(hours=8))

def clean(raw):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", " ", raw or ""))).strip()

def tag(node, name):
    found = node.find(name)
    return (found.text or "").strip() if found is not None else ""

def date_of(raw):
    try:
        d = email.utils.parsedate_to_datetime(raw)
        return d.astimezone(TZ).date().isoformat()
    except (TypeError, ValueError, IndexError, OverflowError):
        m = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", raw or "")
        return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}" if m else ""

def category(text):
    if any(v in text for v in ("職災", "職安", "職業安全", "勞檢", "霸凌", "職場安全")): return "職安職災"
    if any(v in text for v in ("工資", "薪資", "工時", "加班", "休假", "最低工資", "育兒", "產假")): return "工資工時"
    if any(v in text for v in ("勞資", "工會", "調解", "爭議", "資遣", "解僱", "裁員")): return "勞資關係"
    return "政策法規"

def request_feed(url):
    req = urllib.request.Request(url, headers={"User-Agent":USER_AGENT, "Accept":"application/rss+xml,application/xml,text/xml"})
    with urllib.request.urlopen(req, timeout=25) as response:
        root = ET.fromstring(response.read(2_000_000))
    return root.findall("./channel/item")

def read_json(path, default):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def safe_source_link(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)

def fetch_official():
    results = []
    for node in request_feed(RSS_OFFICIAL):
        title, url = clean(tag(node,"title")), tag(node,"link")
        if not title or not safe_source_link(url) or urlparse(url).hostname not in ("www.mol.gov.tw","mol.gov.tw"): continue
        cat = category(title)
        results.append({"title":title,"date":date_of(tag(node,"pubDate")),"url":url,"category":cat,"source":"勞動部","summary":"勞動部發布相關政策與資訊，請點閱原文核對適用對象、法規及施行日期。"})
    unique = {item["url"]:item for item in results}
    return sorted(unique.values(),key=lambda x:x["date"],reverse=True)[:36]

def fetch_media():
    results = []
    for query in QUERIES:
        url = "https://news.google.com/rss/search?"+urlencode({"q":query,"hl":"zh-TW","gl":"TW","ceid":"TW:zh-Hant"})
        try:
            items = request_feed(url)
        except Exception as exc:
            print(f"News RSS query unavailable: {type(exc).__name__}")
            continue
        for node in items:
            headline, url = clean(tag(node,"title")), tag(node,"link")
            date = date_of(tag(node,"pubDate"))
            source = clean(tag(node,"source")) or "Google 新聞收錄媒體"
            if not headline or not date or not safe_source_link(url): continue
            # Google News links are aggregated pointers; never imply full article content was read.
            normalized = re.sub(r"\s+-\s+[^-]{2,36}$","",headline).strip()
            if len(normalized)<10: continue
            results.append({"title":normalized,"original_title":headline,"date":date,"url":url,"source":source,"category":category(normalized)})
    unique = {}
    for item in results: unique[item["title"]] = item
    return sorted(unique.values(), key=lambda x:x["date"], reverse=True)

def practical_notes(cat):
    return {
        "工資工時":["確認公司現行工時、排班及出勤紀錄是否完整","檢查薪資項目與相關給付的計算方式","如涉及新制，應先核對主管機關公布的適用日期"],
        "勞資關係":["檢查相關勞動契約與工作規則是否清楚","保存溝通、協商及書面通知紀錄","遇到個別爭議，先核對實際事實與適用法規"],
        "職安職災":["重新檢視作業風險與防護措施","確認教育訓練、通報及事故紀錄","視業務性質核對職安衛相關法定義務"],
        "政策法規":["確認政策目前處於提案、修法或施行哪個階段","盤點公司制度可能受影響的項目","依主管機關正式公告調整內部管理"],
    }[cat]

def issue_profile(title, cat):
    """Topic-specific management analysis, without assuming unverified headline claims are true."""
    topics = [
        (("最低工資", "基本工資", "調薪"), "最低工資與薪資調整",
         "最低工資變動不只是底薪數字，還可能牽動加班費計算、薪資級距及人事預算；但政策是否正式生效，必須核對公告與施行日。",
         "若企業只修改底薪而未同步檢查薪資清冊與制度說明，容易產生計算落差與員工疑慮。",
         ["核對主管機關正式公告及生效日期", "逐項檢查薪資、加班費與投保申報", "向主管及員工清楚說明適用對象與調整方式"],
         ["新聞所提金額是否已正式施行？", "哪些薪資項目可能一起受影響？", "雇主應如何留下調薪及告知紀錄？"]),
        (("加班", "工時", "休息日", "國定假日", "中秋節", "春節", "特休"), "工時與休假管理",
         "加班費不是看「有沒有多待公司」就能直接下結論；要區分工作日、休息日、例假及國定假日，並核對實際出勤與工作指示。",
         "排班表、出勤紀錄與薪資計算若互相矛盾，可能衍生工資請求與勞檢爭議。",
         ["確認事發日期的假別與班表", "比對出勤、加班申請與薪資紀錄", "檢查工作規則是否載明申請與核對流程"],
         ["該日究竟屬於哪一種假別？", "未事先申請的工作時間如何認定？", "公司應保存哪些出勤與薪資資料？"]),
        (("職災", "職安", "工安", "墜落", "死亡", "受傷", "霸凌", "性騷擾"), "職場安全與事件處理",
         "事件處理不能只看有無賠償或是否和解；企業更需要確認第一時間救助、通報、調查與預防措施的責任分工。",
         "若事發時沒有留下客觀紀錄，後續可能難以釐清事實、改善措施及法定義務。",
         ["先確認人員安全及依法應採取的緊急措施", "保存現場、調查與處理紀錄，注意個資", "檢視教育訓練及防治程序是否可實際執行"],
         ["哪些情況需要主管機關通報？", "公司應如何保全證據並保護當事人？", "工作規則與防治措施要如何落實？"]),
        (("資遣", "解僱", "裁員", "離職", "曠職", "考核"), "人事與離職管理",
         "企業不能只以經營困難或績效不佳作為所有解僱的通用理由；不同終止事由有不同要件與程序。",
         "沒有合理考核、溝通和文件紀錄時，即使主管認為處理有理，也可能發生難以舉證的爭議。",
         ["釐清實際終止事由及適用規範", "整理考核、通知及改善輔導紀錄", "確認預告、資遣費與相關通報義務"],
         ["事件是否符合合法終止的要件？", "哪些紀錄可以支持處理程序？", "預告、給付或通報是否必要？"]),
        (("工會", "罷工", "協商", "勞資爭議", "調解"), "勞資協商與集體關係",
         "勞資爭議未必只是單一員工問題，也可能牽涉集體勞動權、協商程序與企業內部溝通機制。",
         "在事實與法律關係未釐清之前就公開定性任何一方，可能增加衝突與商譽風險。",
         ["釐清爭議當事人、訴求及程序進度", "保存往來文件並安排適當的協商窗口", "檢視管理規範及爭議處理流程"],
         ["爭議目前處於什麼程序？", "雇主應如何回應協商或申訴？", "哪些說法仍只是當事人主張？"]),
        (("移工", "外籍", "看護", "就業服務", "缺工", "徵才"), "招募與移工管理",
         "人力短缺或移工政策調整涉及招募、工作安排與法定申請資格；新聞提出的方案不等於已生效的規定。",
         "企業若依尚未實施的政策安排人員，可能造成用人空窗或合規風險。",
         ["確認主管機關的申請資格與最新公告", "盤點招募、職務內容及人力備援需求", "保留聘僱、出勤及必要的申請文件"],
         ["政策是提案還是已施行？", "哪些雇主或勞工符合資格？", "企業短期人力空缺如何合法安排？"]),
        (("勞保", "勞退", "退休金", "投保", "保費"), "勞保與勞退申報",
         "保費與退休金議題須分清楚投保薪資、勞退提繳工資及法定適用對象，不能把不同制度混為一談。",
         "申報級距、薪資結構與實際給付不一致時，可能影響勞工權益及雇主補繳風險。",
         ["核對勞保局與主管機關公告", "盤點月薪資總額與適用申報級距", "確認勞退提繳與薪資資料一致"],
         ["新聞中的費率或級距何時適用？", "投保薪資和實領薪資有何差別？", "企業應怎麼自查申報資料？"]),
    ]
    for keys, subject, perspective, risk, actions, faqs in topics:
        if any(k in title for k in keys):
            return subject, perspective, risk, actions, faqs
    fallback = practical_notes(cat)
    return ("勞動政策與企業制度", "政策新聞應先區分提案、公告與實施，企業管理不能僅憑標題就認定已有新義務。",
            "未核實適用日期與適用對象便修改制度，可能帶來額外成本或錯誤溝通。",
            fallback, ["目前是提案、公告還是已生效？", "哪些企業及員工受影響？", "制度要何時與如何調整？"])

def build_article(item):
    cat = item["category"]
    title = item["title"]
    ref = item["source"]
    subject, perspective, risk, notes, questions = issue_profile(title, cat)
    intro = f"據「{ref}」{item['date']} 的新聞標題，近期關注議題為「{title}」。本站尚未逐項核實來源全文，以下從「{subject}」角度提出企業管理觀察，並非對個案事實的認定。"
    body = [
        {"heading":"① 新聞焦點與已知資訊", "text":intro},
        {"heading":"② 法規與制度判讀", "text":f"涉及「{subject}」的實際義務，須依主管機關公告、法律規定、個別身分及事實判斷。{perspective}"},
        {"heading":"③ 台灣勞基企業管理觀察", "text":f"從企業管理角度，值得追問的不只有新聞標題是否引發爭議，更是企業內部制度是否能預先處理同類問題。{perspective}（本站編輯分析，非廖茂霖顧問本人引言。）"},
        {"heading":"④ 企業主可能面臨的風險", "text":risk},
        {"heading":"⑤ 企業實務改善建議", "items":notes},
        {"heading":"⑥ 讀者常見的三個問題", "items":questions},
        {"heading":"資料來源與查證狀態", "text":f"來源：{ref}（{item['date']}），下方保留原始新聞連結。現階段僅根據標題及RSS來源資訊進行主題式分析；事件細節、數字、政策生效及責任歸屬均須核對原文與政府正式資料。"},
    ]
    return {
        "id":hashlib.sha256((item["url"]+title).encode()).hexdigest()[:16],
        "title":f"{cat}焦點｜{title}",
        "date":item["date"], "published_at":dt.datetime.now(TZ).isoformat(),
        "category":cat, "source":ref, "source_title":item.get("original_title",title),
        "source_url":item["url"], "summary":intro, "body":body,
        "kind":"主題分析導讀（來源全文待核）"
    }

def main():
    now = dt.datetime.now(TZ)
    existing = read_json(EDITORIAL,{"articles":[]})
    existing_official = read_json(OFFICIAL,{"articles":[]})
    try:
        official = fetch_official()
        if official:
            if official != existing_official.get("articles", []):
                save_json(OFFICIAL,{"updated_at":now.isoformat(),"articles":official})
                print("Official notices changed; recorded actual update time")
            else:
                print("Official notices unchanged; keeping previous update time")
    except Exception as exc:
        print(f"Official RSS unavailable, keep old data: {type(exc).__name__}")
    media = fetch_media()
    # Supplement with official sources if media RSS is temporarily unavailable.
    candidates = media or [{"title":x["title"],"date":x["date"],"url":x["url"],"source":"勞動部","category":x["category"]} for x in existing_official["articles"][:8]]
    cutoff = (now.date()-dt.timedelta(days=7)).isoformat()
    existing_articles = {a["id"]:a for a in existing.get("articles",[]) if a.get("id")}
    added = 0
    for item in candidates:
        if item["date"] < cutoff: continue
        # Exclude the previously misclassified Canadian sightseeing itinerary.
        if "加拿大東部賞楓" in item["title"]: continue
        article = build_article(item)
        if article["id"] not in existing_articles:
            existing_articles[article["id"]] = article
            added += 1
        if added >= 4: break
    articles = sorted(existing_articles.values(),key=lambda a:(a["date"],a.get("published_at","")),reverse=True)[:2000]
    if not articles: raise RuntimeError("No current articles available; refusing fabricated news")
    if articles != existing.get("articles", []):
        save_json(EDITORIAL,{"updated_at":now.isoformat(),"articles":articles})
        print(f"Editorial updated at {now.isoformat()}: {added} new, {len(articles)} stored")
    else:
        print(f"No new editorial changes; keeping previous update time ({len(articles)} articles)")

if __name__=="__main__": main()
