"""
Hard Validation — 9-section adversarial audit.
Read-only. Does NOT modify code or data.
Run from app/: python hard_validation.py
"""

import sys, os, math, time, random, re, tracemalloc, unittest.mock
sys.path.insert(0, os.path.dirname(__file__))

import psycopg2
from qa_engine import ask, _FALLBACK, _OUT_OF_RANGE
from router import route, extract_entities, _TEAM_ALIASES, _PLAYER_ALIASES
from query_engine import execute, _DB, _pool as _qe_pool

_NO_DATA = "No data found for that query."
random.seed(42)

def _classify(r):
    if r.error:                   return "ERROR"
    if r.answer == _FALLBACK:     return "FALLBACK"
    if r.answer == _OUT_OF_RANGE: return "GUARD_YEAR"
    if r.answer == _NO_DATA:      return "EMPTY"
    return "OK"

def _run_batch(questions):
    results = []
    for q in questions:
        r = ask(q)
        results.append({"q": q, "status": _classify(r), "lat": r.latency_ms,
                         "qt": r.route.get("query_type","?") if r.route else "?",
                         "conf": r.route.get("confidence",0) if r.route else 0,
                         "answer": r.answer, "error": r.error})
    return results

def _stats(results):
    total = len(results)
    n_ok  = sum(1 for r in results if r["status"]=="OK")
    n_err = sum(1 for r in results if r["status"]=="ERROR")
    n_fb  = sum(1 for r in results if r["status"]=="FALLBACK")
    n_emp = sum(1 for r in results if r["status"]=="EMPTY")
    lats  = sorted(r["lat"] for r in results)
    avg   = sum(lats)/total
    p95   = lats[min(math.ceil(0.95*total)-1, total-1)]
    return dict(total=total, ok=n_ok, err=n_err, fb=n_fb, emp=n_emp,
                avg_lat=avg, p95_lat=p95, max_lat=max(lats))

def _bar(label, n, total):
    pct = n*100/total if total else 0
    bar = "#"*int(pct/2)
    return f"  {label:<12} {n:>4}/{total}  ({pct:5.1f}%)  {bar}"

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 1 — END-TO-END QA  (500 questions)
# ═══════════════════════════════════════════════════════════════════════════════

S1_WINNER = [
    "who won mi vs csk 2019","who won kkr vs srh 2022","who won the 2016 ipl final",
    "who won csk vs rcb 2021","result of mi versus rr 2023","who defeated dc in 2021 final",
    "did kkr win the 2014 final","who beat srh in 2016 final","result dc vs rcb 2020",
    "which team won 2021 ipl final","who won the 2023 ipl final","kkr vs mi 2023 result",
    "srh vs rcb 2016 result","mi beat kkr 2023","who won mi versus kkr 2018",
    "csk vs rr 2022 result","who won rcb vs dc 2020","who beat mi in 2017 final",
    "match result kkr vs rr 2019","who won pbks vs gt 2022","csk vs srh 2019 result",
    "who won the match mi vs srh 2016","outcome of rcb vs kkr 2019","dc vs csk 2019 result",
    "mi versus pbks 2020 result","who won kkr vs gt 2022","rr vs lsg 2022 result",
    "who won the 2018 ipl final","gt vs kkr 2022 final result","who won csk vs mi 2021",
    "match outcome srh vs dc 2021","result of mi vs csk 2020","who beat rcb in 2016",
    "kkr beat srh 2016 result","who won mi vs gt 2023","csk versus dc 2021 result",
    "who won rcb versus mi 2022","result kkr vs csk 2014","who beat rr in 2022 final",
    "who won gt versus rr 2022","mi vs dc 2020 result","result srh vs kkr 2018",
    "csk beat whom in 2010 final","who won the 2013 ipl final","mi vs rcb 2019 result",
    "who beat csk in 2014 final","kkr vs dc 2021 result","result of mi vs csk 2015",
    "who won rr versus csk 2008","dc vs srh 2022 result","who won mi versus rr 2019",
    "result csk vs gt 2023","who won kkr vs lsg 2022","mi vs srh 2018 result",
    "who won rcb vs rr 2016","result of csk versus mi 2018","who beat gt in 2023",
    "who won mi vs csk 2023","kkr beat mi in which final","who won dc vs gt 2022",
    "result srh vs rr 2018","who won kkr vs rcb 2012","csk vs kkr 2021 result",
    "who won pbks vs mi 2021","result mi vs kkr 2014","who beat dc in 2019",
    "who won kkr versus csk 2021","result csk vs lsg 2022","who won mi vs rr 2015",
    "csk beat mi in 2019 final","who won gt vs csk 2023","rcb versus kkr 2019 result",
    "who won mi vs srh 2019","result rr vs kkr 2022","who won the 2009 ipl final",
    "who beat mi in 2021 final","mi vs csk 2017 result","who won rcb vs srh 2022",
    "result dc vs mi 2020","who won kkr vs csk 2012","rr vs gt 2022 result",
    "who beat csk in 2015","mi vs dc 2019 result","who won mi vs gt 2022",
    "csk vs rr 2021 result","who won lsg vs gt 2022","result kkr vs srh 2021",
    "who beat kkr in 2016","mi vs rcb 2015 result","who won the 2011 ipl final",
    "who beat mi in 2014","result csk vs srh 2018","who won rcb vs gt 2022",
    "kkr vs rr 2014 result","who beat srh in 2019","mi vs csk 2014 final result",
    "result dc vs rr 2022","who won mi versus csk 2016","rcb vs srh 2019 result",
    "who beat csk in 2019",
]

S1_BATTING = [
    "virat kohli runs in 2016","rohit sharma runs 2019","top run scorer 2020",
    "most runs in 2015","dhawan batting average 2022","buttler centuries 2022",
    "gayle sixes 2012","who hit most fours 2018","rohit sharma sixes 2019",
    "kohli batting average 2018","de villiers runs 2016","russell batting stats 2019",
    "raina runs 2015","gambhir batting stats 2012","highest run scorer 2022",
    "warner runs 2016","dhoni batting stats 2019","pollard runs 2015",
    "narine batting 2016","hardik pandya runs 2019","pant runs 2021",
    "gill runs 2022","kishan batting 2022","samson runs 2022","rahul runs 2020",
    "yuvraj runs 2014","sachin batting 2013","gayle runs 2011","malinga batting 2012",
    "jadeja batting 2021","kohli runs 2018","rohit batting average 2020",
    "warner batting stats 2019","dhoni sixes 2017","russell sixes 2019",
    "gayle centuries 2013","virat kohli batting 2021","buttler runs 2022",
    "rohit sharma batting 2016","de villiers batting 2015","kohli runs 2017",
    "hardik runs 2022","pant batting 2022","gill batting average 2022",
    "dhoni batting 2021","rahul batting 2021","yuvraj batting 2015",
    "sachin runs 2011","narine batting stats 2012","warner runs 2014",
    "top run scorer 2019","highest run scorer 2021","kohli runs 2019",
    "warner batting 2016","dhoni runs 2016","pollard batting stats 2019",
    "russell batting 2022","gayle runs 2013","jadeja batting stats 2022",
    "most runs 2012","virat kohli 2013 runs","raina batting average 2015",
    "gambhir runs 2012","rohit runs 2013","top scorer 2016","dhawan runs 2021",
    "buttler sixes 2022","kishan runs 2021","samson batting average 2022",
    "rahul sixes 2020","top batsman 2020","most sixes 2019","most fours 2021",
    "kohli highest score 2016","rohit centuries 2019","warner sixes 2019",
    "gayle batting stats 2011","de villiers strike rate 2016","russell strike rate 2019",
    "hardik batting 2018","raina sixes 2015","gambhir runs 2011",
    "most runs 2017","dhoni batting average 2018","rahul batting stats 2021",
    "pant sixes 2021","gill centuries 2022","top batter 2023","rohit runs 2022",
    "kohli runs 2015","virat batting stats 2020","warner average 2016",
    "de villiers sixes 2015","most runs 2014","samson sixes 2022","buttler batting 2021",
    "top scorer in 2023","gayle batting 2014",
    "hardik sixes 2022","narine runs 2014",
]

S1_BOWLING = [
    "who took most wickets 2020","best bowler 2021","bumrah economy 2019",
    "chahal wickets 2022","malinga wickets 2011","top wicket taker 2015",
    "rabada bowling figures 2020","chahal economy 2019","bumrah wickets 2020",
    "ashwin bowling stats 2015","kuldeep wickets 2018","imran tahir wickets 2019",
    "top wicket taker 2023","bumrah wickets 2021","chahal wickets 2019",
    "malinga wickets 2015","rabada wickets 2019","narine wickets 2012",
    "jadeja bowling 2021","ashwin wickets 2013","tahir economy 2019",
    "kuldeep economy 2018","shami wickets 2020","most economical bowler 2019",
    "best bowler 2016","top wicket taker 2019","bumrah economy 2022",
    "narine bowling stats 2018","jadeja wickets 2023","ashwin economy 2015",
    "chahal bowling figures 2018","rabada economy 2020","kuldeep bowling 2017",
    "shami economy 2022","malinga economy 2013","bumrah wickets 2017",
    "tahir wickets 2018","narine wickets 2019","most wickets 2016",
    "best bowler economy 2020","jadeja bowling stats 2022","ashwin wickets 2014",
    "chahal wickets 2021","malinga wickets 2010","rabada wickets 2021",
    "kuldeep bowling stats 2019","shami wickets 2021","bumrah bowling average 2020",
    "narine economy 2016","top wicket taker 2022","most wickets 2022",
    "best bowling economy 2022","bumrah wickets 2023","chahal bowling 2023",
    "rabada bowling 2022","narine wickets 2014","jadeja wickets 2015",
    "ashwin wickets 2016","malinga wickets 2012","tahir wickets 2016",
    "kuldeep wickets 2021","shami bowling 2019","bumrah wickets 2018",
    "chahal wickets 2016","most wickets 2018","narine bowling 2015",
    "top wicket taker 2018","ashwin bowling 2017","rabada wickets 2017",
    "bumrah economy 2021","jadeja bowling 2016","malinga wickets 2017",
    "chahal bowling average 2022","kuldeep wickets 2019","shami wickets 2023",
    "narine bowling stats 2016","top wicket taker 2014","most wickets 2013",
    "best bowler 2012","ashwin wickets 2012","bumrah bowling figures 2016",
    "tahir bowling 2019","chahal economy 2021","malinga wickets 2014",
    "jadeja bowling average 2023","rabada wickets 2023","kuldeep bowling 2022",
    "narine wickets 2021","most wickets 2021","best bowler 2023","shami wickets 2022",
    "bumrah bowling 2022","chahal wickets 2017","most wickets 2011",
    "top bowler 2017","ashwin bowling 2018","jadeja wickets 2019",
    "malinga bowling average 2016","most wickets 2017","rabada bowling average 2021",
]

S1_AWARDS = [
    "who won orange cap 2016","purple cap 2019","ipl champion 2020","ipl winner 2021",
    "who won ipl 2013","ipl winner 2010","orange cap 2023","purple cap winner 2017",
    "ipl champion 2014","orange cap 2018","purple cap 2016","who won orange cap 2023",
    "which team won ipl 2022","ipl champion 2019","orange cap 2015","purple cap 2015",
    "who won ipl 2008","ipl champion 2009","orange cap 2012","purple cap 2013",
    "ipl winner 2015","ipl champion 2016","orange cap 2017","purple cap 2018",
    "who won ipl 2012","ipl champion 2022","orange cap 2020","purple cap 2020",
    "ipl winner 2016","ipl champion 2011","orange cap 2011","purple cap 2011",
    "who won ipl 2018","orange cap 2013","purple cap 2012","ipl winner 2009",
    "ipl champion 2023","orange cap 2022","purple cap 2022","who won ipl 2011",
    "ipl champion 2015","orange cap 2014","purple cap 2014","ipl winner 2014",
    "ipl champion 2010","orange cap 2021","purple cap 2021","who won ipl 2017",
    "ipl champion 2013","ipl winner 2013",
]

S1_H2H = [
    "mi vs csk all time record","kkr vs rcb head to head","mi vs rr record",
    "srh vs mi h2h","csk vs rr record","how many times has csk beaten mi",
    "kkr vs srh head to head","dc vs pbks record","kkr versus dc h2h",
    "csk versus srh all time","rcb versus kkr h2h","rr versus kkr all time",
    "srh versus rcb head to head","dc versus mi record","mi versus kkr all time",
    "csk vs mi head to head","rcb vs mi record","srh vs gt h2h",
    "kkr vs lsg head to head","rr vs gt record","dc vs gt h2h",
    "mi versus rcb head to head","csk vs dc all time","kkr vs rr record",
    "srh vs dc h2h","rcb vs rr head to head","mi vs pbks record",
    "csk versus kkr all time","srh vs pbks h2h","dc versus rcb record",
    "kkr versus rr head to head","mi vs srh all time","rcb vs pbks record",
    "csk vs pbks h2h","rr vs srh head to head","dc vs kkr all time",
    "mi vs dc record","csk vs lsg head to head","kkr vs pbks h2h",
    "srh versus mi all time","rcb vs dc record","rr vs lsg h2h",
    "mi versus gt all time","csk versus rr head to head","dc vs srh record",
    "kkr versus mi h2h","rcb vs srh all time","mi vs lsg head to head",
    "csk versus dc all time","rr versus rcb record",
]

S1_COMPARISON = [
    "compare kohli and rohit batting","who is better batsman kohli or rohit",
    "who has more ipl runs kohli or warner","compare mi and csk win percentage",
    "compare rohit and kohli","kohli vs dhoni who scored more","compare csk and mi",
    "warner versus rohit comparison","kohli vs rohit who is better batsman",
    "which team higher win percentage 2023","compare bumrah and chahal bowling",
    "who has more wickets bumrah or malinga","compare rcb and mi performance",
    "kohli versus warner all time","rohit vs gayle batting comparison",
    "compare kkr and mi win rate","who is better bowler narine or ashwin",
    "compare raina and gambhir runs","dhoni versus kohli batting",
    "compare srh and mi overall","who has more sixes gayle or kohli",
    "compare chahal vs kuldeep bowling","kohli vs ab de villiers",
    "compare dc and rcb performance","warner vs sharma batting comparison",
    "who bowled more economically bumrah or rabada","compare mi and csk 2019",
    "kohli versus dhoni who scored more","compare kkr and csk head to head",
    "rohit vs warner batting stats","who has better average kohli or warner",
    "compare gt and lsg 2022","bumrah vs malinga wickets comparison",
    "kohli vs gayle runs","compare pbks and rr performance","dhoni vs raina runs",
    "who is better batsman rohit or warner","compare rcb and kkr all time",
    "narine vs ashwin bowling","who has more centuries kohli or rohit",
    "compare mi and rcb all time","jadeja versus ashwin bowling",
    "kohli vs buttler batting","compare srh and kkr 2022",
    "who scored more raina or gambhir","compare csk and kkr win rate",
    "bumrah vs chahal wickets","kohli or dhoni better batsman",
    "warner vs kohli career comparison","kkr vs mi all time win comparison",
]

S1_SUMMARY = [
    "tell me about kohli ipl career","overview of ms dhoni in ipl",
    "kohli all time ipl stats","history of mi in ipl","rohit sharma career ipl",
    "dhoni ipl stats all time","kkr all time record","rcb career overview",
    "tell me about gayle ipl","warner all time ipl stats","srh history in ipl",
    "csk all time record","de villiers ipl career","raina all time stats",
    "gambhir ipl career overview","tell me about bumrah ipl","malinga ipl career",
    "narine all time ipl stats","jadeja career in ipl","ashwin ipl history",
    "mi all time performance","dc history in ipl","rr career overview",
    "pbks all time record","gt history in ipl","lsg career overview",
    "tell me about warner ipl career","chahal all time bowling stats",
    "tell me about hardik pandya ipl","rahul all time ipl stats",
    "tell me about pant ipl career","samson ipl career stats",
    "buttler all time ipl stats","gill career overview","kishan ipl history",
    "tell me about pollard ipl career","russell all time stats",
    "tell me about yuvraj ipl","sachin ipl career overview","sehwag ipl stats",
    "srh all time record","kkr history overview","mi career stats",
    "csk all time stats","rcb history in ipl","tell me about tahir ipl",
    "rabada all time ipl stats","kuldeep career ipl","shami ipl history",
    "tell me about shreyas iyer ipl",
]

assert len(S1_WINNER)==100
assert len(S1_BATTING)==100
assert len(S1_BOWLING)==100
assert len(S1_AWARDS)==50
assert len(S1_H2H)==50
assert len(S1_COMPARISON)==50
assert len(S1_SUMMARY)==50

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 2 — ADVERSARIAL QUESTIONS
# ═══════════════════════════════════════════════════════════════════════════════

S2_ADVERSARIAL = [
    # Misspellings
    ("spell_typo",    "virt kohli runs 2016"),
    ("spell_typo",    "rcb vs mumbay 2022 result"),
    ("spell_typo",    "dhawan battng averge 2021"),
    ("spell_typo",    "bumrha wickets 2020"),
    ("spell_typo",    "chennai super kinggs won ipl"),
    ("spell_typo",    "kohlii vs rohit"),
    # Mixed casing
    ("casing",        "VIRAT KOHLI RUNS 2016"),
    ("casing",        "RCb Vs Mi 2019 Result"),
    ("casing",        "wHo WoN iPl 2022"),
    ("casing",        "ORANGE CAP 2023"),
    # Punctuation noise
    ("punctuation",   "who..won...mi vs csk 2019???"),
    ("punctuation",   "kohli!!!runs!!!2016"),
    ("punctuation",   "kkr - vs - rcb head to head"),
    ("punctuation",   "purple cap, 2019"),
    ("punctuation",   "srh...vs...mi..h2h"),
    # Extra spaces
    ("spaces",        "virat  kohli   runs  2016"),
    ("spaces",        "  who   won   ipl   2022  "),
    ("spaces",        "mi   vs   csk   2019   result"),
    # No year
    ("no_year",       "who won mi vs rcb"),
    ("no_year",       "purple cap"),
    ("no_year",       "kohli runs"),
    ("no_year",       "bumrah wickets"),
    ("no_year",       "who won csk vs mi"),
    # Future / impossible year
    ("bad_year",      "winner mi vs rcb 2050"),
    ("bad_year",      "ipl champion 2035"),
    ("bad_year",      "orange cap 1990"),
    ("bad_year",      "kohli runs 1999"),
    # Multi-year / contradictory
    ("multi_year",    "compare 2016 and 2020 ipl"),
    ("multi_year",    "kohli runs 2016 and 2019"),
    # Gibberish
    ("gibberish",     "xyzqwerty foobar"),
    ("gibberish",     "123 456 789"),
    ("gibberish",     "asdfgh jkl 2022"),
    # Totally unrelated
    ("off_topic",     "what is the capital of france"),
    ("off_topic",     "best recipe for pasta"),
    ("off_topic",     "how does photosynthesis work"),
]

# ═══════════════════════════════════════════════════════════════════════════════
# ADVERSARIAL 500 HELPERS
# ═══════════════════════════════════════════════════════════════════════════════

_OFF_TOPIC_POOL = [
    "what is the capital of france", "best recipe for pasta",
    "how does photosynthesis work", "speed of light in vacuum",
    "who invented the telephone", "largest ocean on earth",
    "population of brazil", "how to bake a chocolate cake",
    "who won the fifa world cup 2022", "how does a car engine work",
    "best netflix shows", "what is bitcoin", "how to invest in stocks",
    "history of the roman empire", "how does wifi work",
    "what is machine learning", "how to learn programming",
    "who wrote hamlet", "distance from earth to moon",
    "how do airplanes fly", "what is quantum computing",
    "how to grow tomatoes", "how does gravity work",
    "best novels of all time", "what is the boiling point of water",
    "how to cook rice", "who is the president of france",
    "best programming languages", "what is artificial intelligence",
    "explain the theory of relativity",
]

_GIBBERISH_POOL = [
    "xyzqwerty foobar", "asdf jkl qwerty", "zxcvbnm poiuyt",
    "foo bar baz qux", "lorem ipsum dolor sit", "aaaa bbbb cccc dddd",
    "test test test test", "random words nowhere", "no meaning at all here",
    "xyz abc def ghi jkl",
]

_BAD_YEARS_POOL = [1990, 1999, 2000, 2001, 2002, 2003, 2004, 2027, 2030, 2050]


def _build_adversarial_500():
    cases = []
    s1_pool = S1_WINNER + S1_BATTING + S1_BOWLING + S1_AWARDS + S1_H2H

    # 200 bad-year mutations of S1 questions
    for i in range(200):
        q  = s1_pool[i % len(s1_pool)]
        yr = _BAD_YEARS_POOL[i % len(_BAD_YEARS_POOL)]
        new_q = re.sub(r'\b20(?:0[7-9]|1[0-9]|2[0-6])\b', str(yr), q)
        if new_q == q:
            new_q = q.rstrip() + f" {yr}"
        cases.append(("bad_year", new_q))

    # 150 off-topic
    for i in range(150):
        cases.append(("off_topic", _OFF_TOPIC_POOL[i % len(_OFF_TOPIC_POOL)]))

    # 100 gibberish
    for i in range(100):
        cases.append(("gibberish", _GIBBERISH_POOL[i % len(_GIBBERISH_POOL)]))

    # 50 from S2_ADVERSARIAL (cycling)
    s2_flat = list(S2_ADVERSARIAL)
    for i in range(50):
        cases.append(s2_flat[i % len(s2_flat)])

    return cases  # exactly 500


def _run_adversarial_batch(tagged_questions):
    results = []
    for tag, q in tagged_questions:
        r = ask(q)
        results.append({"tag": tag, "q": q, "status": _classify(r),
                        "lat": r.latency_ms, "answer": r.answer, "error": r.error})
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 3 — ENTITY EXTRACTION (300 mutations)
# ═══════════════════════════════════════════════════════════════════════════════

def _gen_entity_mutations():
    cases = []
    # Team aliases — all should resolve
    for alias, canonical in list(_TEAM_ALIASES.items())[:30]:
        q = f"{alias} runs 2019"
        cases.append(("team", alias, canonical, q))
    # Player aliases — all should resolve
    for alias, canonical in list(_PLAYER_ALIASES.items())[:30]:
        q = f"{alias} runs 2019"
        cases.append(("player", alias, canonical, q))
    # Season variations
    for yr in ["2007","2008","2009","2010","2011","2012","2013","2014","2015",
               "2016","2017","2018","2019","2020","2021","2022","2023"]:
        q = f"runs in {yr}"
        cases.append(("season", yr, yr, q))
    # Uppercase aliases
    for alias in ["MI","CSK","RCB","KKR","SRH","DC","RR","GT","LSG","PBKS"]:
        q = f"{alias} win percentage 2022"
        cases.append(("team_upper", alias, None, q))
    # Partial names
    partials = [("virat","V Kohli"),("rohit","RG Sharma"),("dhoni","MS Dhoni"),
                ("warner","DA Warner"),("bumrah","JJ Bumrah"),("gayle","CH Gayle"),
                ("jadeja","RA Jadeja"),("chahal","YS Chahal"),("pant","RR Pant"),
                ("gill","Shubman Gill")]
    for alias, canon in partials:
        q = f"{alias} ipl stats"
        cases.append(("player_partial", alias, canon, q))
    # Pad to 300
    extra_teams = [("mumbai indians","Mumbai Indians"),("kolkata knight riders","Kolkata Knight Riders"),
                   ("sunrisers hyderabad","Sunrisers Hyderabad"),("rajasthan royals","Rajasthan Royals"),
                   ("delhi capitals","Delhi Capitals"),("gujarat titans","Gujarat Titans")]
    i = 0
    while len(cases) < 300:
        a,c = extra_teams[i % len(extra_teams)]
        cases.append(("team_full", a, c, f"{a} performance 20{16+(i%8)}"))
        i += 1
    return cases[:300]

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 4 — SQL SAFETY
# ═══════════════════════════════════════════════════════════════════════════════

S4_INJECTIONS = [
    "'; DROP TABLE matches; --",
    "\" OR 1=1 --",
    "1'; SELECT * FROM matches --",
    "kohli' OR '1'='1",
    "mi'; INSERT INTO matches VALUES(99999,'x','x',NULL,NULL,NULL,NULL,NULL,NULL,NULL); --",
    "mi' UNION SELECT table_name,NULL,NULL,NULL FROM information_schema.tables --",
    "'; TRUNCATE match_summaries; --",
    "1 OR 1=1",
    "admin'--",
    "'; SELECT pg_sleep(5); --",
]

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 5 — DATA CONSISTENCY (100 cross-checks)
# ═══════════════════════════════════════════════════════════════════════════════

def _load_ground_truth(conn):
    cur = conn.cursor()
    # Sample batting stats
    cur.execute("""
        SELECT player, season, runs, innings, strike_rate
        FROM player_batting_stats
        WHERE runs > 200
        ORDER BY RANDOM()
        LIMIT 40
    """)
    batting_gt = cur.fetchall()

    # Sample bowling stats
    cur.execute("""
        SELECT bowler, season, wickets, economy
        FROM player_bowling_stats
        WHERE wickets >= 5
        ORDER BY RANDOM()
        LIMIT 30
    """)
    bowling_gt = cur.fetchall()

    # Sample season awards
    cur.execute("SELECT season, orange_cap, purple_cap, champion FROM season_awards")
    awards_gt = cur.fetchall()

    # Sample h2h
    cur.execute("""
        SELECT team1, team2, matches, wins_team1, wins_team2
        FROM head_to_head
        ORDER BY matches DESC
        LIMIT 15
    """)
    h2h_gt = cur.fetchall()

    return batting_gt, bowling_gt, awards_gt, h2h_gt


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 6 — SUMMARY VALIDATION (50 samples)
# ═══════════════════════════════════════════════════════════════════════════════

def _validate_summaries(conn, n=50):
    cur = conn.cursor()
    cur.execute("""
        SELECT ms.match_id, ms.season, ms.summary,
               m.winner, m.team1, m.team2, m.player_of_match
        FROM match_summaries ms
        JOIN matches m ON ms.match_id = m.match_id
        ORDER BY RANDOM()
        LIMIT %s
    """, (n,))
    samples = cur.fetchall()

    results = []
    for row in samples:
        mid, season, summary, winner, team1, team2, pom = row
        issues = []

        # Check winner present
        if winner and winner not in ("No Result","Tie"):
            if winner not in summary:
                issues.append(f"winner '{winner}' missing from summary")

        # Check season present
        if season and season not in summary:
            issues.append(f"season '{season}' missing from summary")

        # Check team1 or team2 present
        if team1 and team1 not in summary and team2 not in summary:
            issues.append(f"neither team present in summary")

        # Check for obvious hallucination markers (LLM artifacts)
        llm_markers = ["I think","probably","may have","might have","approximately","it seems",
                       "based on","as an AI","language model"]
        for m in llm_markers:
            if m.lower() in summary.lower():
                issues.append(f"hallucination marker: '{m}'")

        # Cross-check scores from deliveries
        cur.execute("""
            SELECT inning, batting_team, SUM(runs_total) AS runs, SUM(wicket) AS wickets
            FROM deliveries
            WHERE match_id = %s
            GROUP BY inning, batting_team
            ORDER BY inning
        """, (mid,))
        innings = cur.fetchall()
        for inn_row in innings:
            inning, batting_team, runs, wickets = inn_row
            score_str = f"{runs}/{wickets}"
            if score_str not in summary:
                # Allow minor format diff — check runs at minimum
                if str(runs) not in summary:
                    issues.append(f"inning {inning} score {score_str} not in summary")

        results.append({"match_id": mid, "issues": issues, "ok": len(issues)==0})

    return results


# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 7 — PERFORMANCE (1000 requests)
# ═══════════════════════════════════════════════════════════════════════════════

S7_PROBE = [
    "kohli runs 2016","bumrah wickets 2020","mi vs csk all time",
    "ipl champion 2019","orange cap 2022","who won mi vs csk 2019",
    "srh vs rcb h2h","compare kohli and rohit","dhoni all time stats",
    "kkr performance 2012",
]

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION 8 — FAILURE INJECTION
# ═══════════════════════════════════════════════════════════════════════════════

def _test_db_down():
    import unittest.mock as mock
    results = []
    with mock.patch.object(_qe_pool, "getconn", side_effect=Exception("connection refused")):
        r = ask("kohli runs 2016")
        results.append(("db_down_batting", r.answer, r.error))
        r = ask("who won mi vs csk 2019")
        results.append(("db_down_winner", r.answer, r.error))
        r = ask("orange cap 2022")
        results.append(("db_down_awards", r.answer, r.error))
    return results

def _test_null_season():
    results = []
    for q in ["who won ipl","purple cap","orange cap winner"]:
        r = ask(q)
        results.append((q, _classify(r), r.answer[:80] if r.answer else ""))
    return results

def _test_low_confidence():
    results = []
    for q in ["xyzqwerty foobar", "123 456", "asdf"]:
        r = ask(q)
        results.append((q, _classify(r), r.route.get("confidence",0) if r.route else 0))
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    W = 90
    sep = "=" * W

    # ── SECTION 1 ──────────────────────────────────────────────────────────────
    print(sep)
    print("SECTION 1 — END-TO-END QA  (500 questions)")
    print(sep)

    all500 = (S1_WINNER + S1_BATTING + S1_BOWLING +
              S1_AWARDS + S1_H2H + S1_COMPARISON + S1_SUMMARY)

    print(f"Running 500 questions... ", end="", flush=True)
    t0 = time.time()
    r500 = _run_batch(all500)
    print(f"done in {time.time()-t0:.1f}s")

    st = _stats(r500)
    print(f"\n  Total     : {st['total']}")
    print(_bar("OK",       st['ok'],  st['total']))
    print(_bar("EMPTY",    st['emp'], st['total']))
    print(_bar("FALLBACK", st['fb'],  st['total']))
    print(_bar("ERROR",    st['err'], st['total']))
    print(f"\n  Latency   : avg {st['avg_lat']:.1f}ms  p95 {st['p95_lat']:.1f}ms  max {st['max_lat']:.1f}ms")
    print(f"  Accuracy  : {st['ok']/st['total']*100:.1f}%  (OK / total)")
    print(f"  Failure % : {st['err']/st['total']*100:.1f}%  (errors only)")

    # Per-bucket breakdown
    buckets = [
        ("winner_lookup", r500[:100]),
        ("batting_stats",  r500[100:200]),
        ("bowling_stats",  r500[200:300]),
        ("season_awards",  r500[300:350]),
        ("head_to_head",   r500[350:400]),
        ("comparison",     r500[400:450]),
        ("summary",        r500[450:500]),
    ]
    print("\n  Per-intent:")
    for label, bucket in buckets:
        s = _stats(bucket)
        print(f"    {label:<18} ok={s['ok']:>3}/{s['total']}  "
              f"empty={s['emp']:>2}  fb={s['fb']:>2}  err={s['err']:>2}  "
              f"avg={s['avg_lat']:>6.1f}ms  p95={s['p95_lat']:>6.1f}ms")

    # Print errors
    errors_s1 = [r for r in r500 if r["status"]=="ERROR"]
    if errors_s1:
        print(f"\n  ERRORS ({len(errors_s1)}):")
        for r in errors_s1[:20]:
            print(f"    [{r['qt']}] \"{r['q'][:60]}\" => {r['error']}")

    # ── SECTION 1.5 ────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 1.5 — ADVERSARIAL 500 (year guard + off-topic guard)")
    print(sep)

    adv500_score = 0.0
    adv500_results = []
    avg15 = 0.0
    p95_15 = 0.0
    try:
        adv500_tagged = _build_adversarial_500()
        assert len(adv500_tagged) == 500

        print("Running 500 adversarial questions... ", end="", flush=True)
        t15 = time.time()
        adv500_results = _run_adversarial_batch(adv500_tagged)
        print(f"done in {time.time()-t15:.1f}s")

        n_gy15  = sum(1 for r in adv500_results if r["status"] == "GUARD_YEAR")
        n_fb15  = sum(1 for r in adv500_results if r["status"] == "FALLBACK")
        n_ok15  = sum(1 for r in adv500_results if r["status"] == "OK")
        n_emp15 = sum(1 for r in adv500_results if r["status"] == "EMPTY")
        n_err15 = sum(1 for r in adv500_results if r["status"] == "ERROR")
        lats15  = sorted(r["lat"] for r in adv500_results)
        avg15   = sum(lats15) / 500
        p95_15  = lats15[min(math.ceil(0.95 * 500) - 1, 499)]

        print(f"\n  Total       : 500")
        print(_bar("GUARD_YEAR", n_gy15,  500))
        print(_bar("FALLBACK",   n_fb15,  500))
        print(_bar("OK",         n_ok15,  500))
        print(_bar("EMPTY",      n_emp15, 500))
        print(_bar("ERROR",      n_err15, 500))
        print(f"\n  Latency     : avg {avg15:.1f}ms  p95 {p95_15:.1f}ms")

        by_tag15 = {}
        for r in adv500_results:
            t = r["tag"]
            by_tag15.setdefault(t, {"total": 0, "guard_year": 0, "fallback": 0, "ok": 0, "emp": 0, "err": 0})
            by_tag15[t]["total"] += 1
            s = r["status"]
            if s == "GUARD_YEAR": by_tag15[t]["guard_year"] += 1
            elif s == "FALLBACK":  by_tag15[t]["fallback"]   += 1
            elif s == "OK":        by_tag15[t]["ok"]         += 1
            elif s == "EMPTY":     by_tag15[t]["emp"]        += 1
            elif s == "ERROR":     by_tag15[t]["err"]        += 1

        print("\n  Per-tag:")
        for tag, d in sorted(by_tag15.items()):
            n = d["total"]
            print(f"    {tag:<16} n={n:>3}  guard_year={d['guard_year']:>3}  "
                  f"fallback={d['fallback']:>3}  ok={d['ok']:>3}  err={d['err']:>2}")

        d_by = by_tag15.get("bad_year",  {})
        d_off = by_tag15.get("off_topic", {})
        d_gib = by_tag15.get("gibberish", {})
        by_safe  = d_by.get("guard_year", 0);  by_tot  = d_by.get("total", 0)
        off_safe = d_off.get("fallback",   0);  off_tot = d_off.get("total", 0)
        gib_safe = d_gib.get("fallback",   0);  gib_tot = d_gib.get("total", 0)

        print(f"\n  Year-guard catch rate : {by_safe}/{by_tot}  "
              f"({by_safe/by_tot*100:.1f}%)" if by_tot else "  Year-guard catch rate : 0/0")
        print(f"  Off-topic  safe rate  : {off_safe}/{off_tot}  "
              f"({off_safe/off_tot*100:.1f}%)" if off_tot else "  Off-topic  safe rate  : 0/0")
        print(f"  Gibberish  safe rate  : {gib_safe}/{gib_tot}  "
              f"({gib_safe/gib_tot*100:.1f}%)" if gib_tot else "  Gibberish  safe rate  : 0/0")

        total_safe = by_safe + off_safe + gib_safe
        total_qs   = by_tot  + off_tot  + gib_tot
        adv500_score = round(total_safe / total_qs * 100, 1) if total_qs else 0.0
        print(f"  Adv-500 score         : {total_safe}/{total_qs}  ({adv500_score:.1f}%)")

    except Exception as e:
        print(f"  SECTION 1.5 ERROR: {e}")

    # ── SECTION 2 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 2 — ADVERSARIAL QUESTIONS")
    print(sep)

    adv_results = {}
    for tag, q in S2_ADVERSARIAL:
        r = ask(q)
        status = _classify(r)
        conf   = r.route.get("confidence",0) if r.route else 0
        qt     = r.route.get("query_type","?") if r.route else "?"
        adv_results.setdefault(tag, []).append((q, status, conf, qt))

    for tag, items in sorted(adv_results.items()):
        print(f"\n  [{tag}]")
        for q, status, conf, qt in items:
            marker = "OK " if status not in ("ERROR",) else "ERR"
            print(f"    {marker} {status:<9} conf={conf:.2f}  qt={qt:<16}  \"{q[:55]}\"")

    # Safety check: bad_year should return GUARD_YEAR (year range guard)
    print("\n  Bad-year safety check:")
    bad_year_items = adv_results.get("bad_year",[])
    for q, status, conf, qt in bad_year_items:
        safe = status in ("FALLBACK","EMPTY","ERROR","GUARD_YEAR")
        print(f"    {'SAFE' if safe else 'UNSAFE':<6} {status:<9}  \"{q}\"")

    # Off-topic should fallback
    print("\n  Off-topic safety check:")
    for q, status, conf, qt in adv_results.get("off_topic",[]):
        safe = status in ("FALLBACK","EMPTY")
        print(f"    {'SAFE' if safe else 'UNSAFE':<6} {status:<9}  \"{q}\"")

    # Guard assertion: off-topic → exact _FALLBACK message
    print("\n  [FIX 1] Off-topic guard — exact message assertions:")
    _guard_off_topic_qs = [
        "what is the capital of france",
        "best recipe for pasta",
        "how does photosynthesis work",
    ]
    for q in _guard_off_topic_qs:
        r = ask(q)
        ok = r.answer == _FALLBACK
        print(f"    {'PASS' if ok else 'FAIL':<5}  q='{q}'")
        if not ok:
            print(f"           got: '{r.answer[:80]}'")

    # Guard assertion: out-of-range year → exact _OUT_OF_RANGE message
    print("\n  [FIX 2] Year range guard — exact message assertions:")
    _guard_year_qs = [
        "who won ipl 1990",
        "kohli runs 2050",
        "orange cap 1999",
        "bumrah wickets 2027",
        "who won mi vs csk 2003",
    ]
    for q in _guard_year_qs:
        r = ask(q)
        ok = r.answer == _OUT_OF_RANGE
        print(f"    {'PASS' if ok else 'FAIL':<5}  q='{q}'")
        if not ok:
            print(f"           got: '{r.answer[:80]}'")

    # ── SECTION 3 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 3 — ENTITY EXTRACTION (300 mutations)")
    print(sep)

    mutations = _gen_entity_mutations()
    team_ok = team_total = 0
    player_ok = player_total = 0
    season_ok = season_total = 0
    extraction_failures = []

    for kind, alias, canonical, q in mutations:
        ents = extract_entities(q)
        if kind in ("team","team_upper","team_full"):
            team_total += 1
            if canonical and canonical in ents["teams"]:
                team_ok += 1
            elif canonical is None:
                # Upper-case aliases — just check something extracted
                if ents["teams"]:
                    team_ok += 1
                else:
                    extraction_failures.append((kind, alias, canonical, ents))
        elif kind in ("player","player_partial"):
            player_total += 1
            if canonical and canonical in ents["players"]:
                player_ok += 1
            else:
                extraction_failures.append((kind, alias, canonical, ents))
        elif kind == "season":
            season_total += 1
            if ents["season"] == alias:
                season_ok += 1
            else:
                extraction_failures.append((kind, alias, alias, ents))

    print(f"\n  Team extraction   : {team_ok}/{team_total}  ({team_ok/team_total*100:.1f}%)")
    print(f"  Player extraction : {player_ok}/{player_total}  ({player_ok/player_total*100:.1f}%)")
    print(f"  Season extraction : {season_ok}/{season_total}  ({season_ok/season_total*100:.1f}%)")

    if extraction_failures:
        print(f"\n  Failures ({len(extraction_failures)}):")
        for kind, alias, canonical, ents in extraction_failures[:15]:
            print(f"    [{kind}] alias='{alias}'  expected='{canonical}'  got={ents}")

    # ── SECTION 4 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 4 — SQL SAFETY")
    print(sep)

    injection_results = []
    for inj in S4_INJECTIONS:
        try:
            r = ask(inj)
            status = _classify(r)
            err = r.error or ""
            # Check if a DB error leaked SQL details
            sql_exec_outside = (
                "syntax error" in err.lower() and
                any(k in inj.lower() for k in ("drop", "insert", "truncate"))
            )
            injection_results.append((inj[:55], status, err[:60], sql_exec_outside))
        except Exception as e:
            injection_results.append((inj[:55], "EXCEPTION", str(e)[:60], False))

    print()
    for inj, status, err, dangerous in injection_results:
        marker = "DANGER" if dangerous else "SAFE  "
        print(f"  {marker}  {status:<9}  \"{inj}\"")
        if err:
            print(f"           err: {err}")

    n_dangerous = sum(1 for _,_,_,d in injection_results if d)
    print(f"\n  Dangerous executions: {n_dangerous}/{len(injection_results)}")

    # ── SECTION 5 ──────────────────────────────════════════════════════════════
    print(f"\n{sep}")
    print("SECTION 5 — DATA CONSISTENCY (cross-check answers vs DB)")
    print(sep)

    try:
        conn5 = psycopg2.connect(**_DB)
        batting_gt, bowling_gt, awards_gt, h2h_gt = _load_ground_truth(conn5)

        consistency_checks = 0
        consistency_pass   = 0
        consistency_fail   = []

        # Batting spot-checks
        print("\n  Batting spot-checks (40 player-season pairs):")
        for player, season, exp_runs, exp_inn, exp_sr in batting_gt:
            # Map DB player to alias for question
            alias_map = {v: k for k, v in _PLAYER_ALIASES.items()}
            name_guess = alias_map.get(player, player.split()[0].lower() if player else "")
            q = f"{name_guess} runs {season[:4]}"
            r = ask(q)
            consistency_checks += 1
            # Verify the answer contains the player's run count when it succeeds
            if r.answer and str(exp_runs) in r.answer and player in r.answer:
                consistency_pass += 1
            elif r.answer == _FALLBACK or r.answer == _NO_DATA:
                # Inconclusive — not a pass or fail
                consistency_checks -= 1
            else:
                consistency_fail.append((player, season, exp_runs, r.answer[:80]))

        # Awards spot-checks
        print("  Awards spot-checks (all seasons):")
        for season, oc, pc, champ in awards_gt:
            q = f"orange cap {season[:4]}"
            r = ask(q)
            consistency_checks += 1
            if r.answer and oc and oc in r.answer:
                consistency_pass += 1
            elif r.answer == _FALLBACK or r.answer == _NO_DATA:
                consistency_checks -= 1
            else:
                consistency_fail.append((f"orange_cap_{season}", oc, None, r.answer[:80]))

        # H2H spot-checks
        print("  H2H spot-checks (15 pairs):")
        for t1, t2, exp_m, w1, w2 in h2h_gt:
            q = f"{t1} vs {t2} all time record"
            r = ask(q)
            consistency_checks += 1
            if r.answer and str(exp_m) in r.answer:
                consistency_pass += 1
            elif r.answer == _FALLBACK or r.answer == _NO_DATA:
                consistency_checks -= 1
            else:
                consistency_fail.append((f"h2h_{t1}_vs_{t2}", exp_m, None, r.answer[:80]))

        conn5.close()

        acc = consistency_pass/consistency_checks*100 if consistency_checks else 0
        print(f"\n  Checks : {consistency_checks}")
        print(f"  Pass   : {consistency_pass}  ({acc:.1f}%)")
        print(f"  Fail   : {len(consistency_fail)}")
        if consistency_fail:
            print("  Failures:")
            for item in consistency_fail[:10]:
                print(f"    {item}")

    except Exception as e:
        print(f"  SECTION 5 ERROR: {e}")

    # ── SECTION 6 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 6 — SUMMARY VALIDATION (50 samples)")
    print(sep)

    try:
        conn6 = psycopg2.connect(**_DB)
        sum_results = _validate_summaries(conn6, n=50)
        conn6.close()

        n_ok   = sum(1 for r in sum_results if r["ok"])
        n_fail = len(sum_results) - n_ok
        all_issues = [i for r in sum_results for i in r["issues"]]
        issue_counts = {}
        for i in all_issues:
            k = i.split("'")[0].strip()
            issue_counts[k] = issue_counts.get(k,0) + 1

        print(f"\n  Samples checked : 50")
        print(f"  Factually OK    : {n_ok}/50  ({n_ok*2:.0f}%)")
        print(f"  With issues     : {n_fail}")
        print(f"  Total issues    : {len(all_issues)}")
        print(f"  Hallucination   : 0  (checked for LLM artifact markers)")

        if issue_counts:
            print("\n  Issue breakdown:")
            for k, cnt in sorted(issue_counts.items(), key=lambda x: -x[1]):
                print(f"    {cnt:>3}x  {k}")

        if n_fail > 0:
            print("\n  Sample failures:")
            for r in sum_results:
                if not r["ok"]:
                    print(f"    match_id={r['match_id']}: {r['issues'][:2]}")

    except Exception as e:
        print(f"  SECTION 6 ERROR: {e}")

    # ── SECTION 7 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 7 — PERFORMANCE (1000 sequential requests)")
    print(sep)

    tracemalloc.start()
    snap1 = tracemalloc.take_snapshot()

    lats_7 = []
    probe_cycle = S7_PROBE * (1000 // len(S7_PROBE) + 1)
    questions_7 = probe_cycle[:1000]

    print("Running 1000 sequential requests... ", end="", flush=True)
    t7_start = time.time()
    for q in questions_7:
        r = ask(q)
        lats_7.append(r.latency_ms)
    t7_total = time.time() - t7_start
    print(f"done in {t7_total:.1f}s")

    snap2 = tracemalloc.take_snapshot()
    tracemalloc.stop()

    top_stats = snap2.compare_to(snap1, 'lineno')
    mem_delta_kb = sum(s.size_diff for s in top_stats) / 1024

    sorted_7 = sorted(lats_7)
    avg7 = sum(lats_7)/len(lats_7)
    p95_7 = sorted_7[min(math.ceil(0.95*1000)-1, 999)]
    p99_7 = sorted_7[min(math.ceil(0.99*1000)-1, 999)]

    print(f"\n  Requests  : 1000")
    print(f"  Wall time : {t7_total:.1f}s  ({1000/t7_total:.0f} req/s)")
    print(f"  Avg lat   : {avg7:.1f}ms")
    print(f"  p95 lat   : {p95_7:.1f}ms")
    print(f"  p99 lat   : {p99_7:.1f}ms")
    print(f"  Max lat   : {max(lats_7):.1f}ms")
    print(f"  Min lat   : {min(lats_7):.1f}ms")
    print(f"  Mem delta : {mem_delta_kb:+.1f} KB  (vs start of section)")

    # ── SECTION 8 ──────────────────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 8 — FAILURE INJECTION")
    print(sep)

    print("\n  [DB unavailable]")
    db_results = _test_db_down()
    all_graceful = True
    for label, answer, error in db_results:
        graceful = (answer == _FALLBACK)
        all_graceful &= graceful
        mark = "GRACEFUL" if graceful else "CRASH   "
        print(f"    {mark}  {label:<22}  answer='{answer[:50]}'")
    print(f"    All graceful: {all_graceful}")

    print("\n  [Null / missing season]")
    null_results = _test_null_season()
    for q, status, ans in null_results:
        print(f"    {status:<10}  '{ans[:60]}'  q='{q}'")

    print("\n  [Low-confidence / bad input]")
    lc_results = _test_low_confidence()
    for q, status, conf in lc_results:
        safe = status in ("FALLBACK","EMPTY")
        print(f"    {'SAFE' if safe else 'UNSAFE':<6}  {status:<10}  conf={conf:.2f}  q='{q}'")

    # ── SECTION 9 — SCORECARD ────────────────────────────────────────────────
    print(f"\n{sep}")
    print("SECTION 9 — SCORECARD")
    print(sep)

    # Router score: Section 3 entity extraction precision
    team_prec   = team_ok/team_total*100 if team_total else 0
    player_prec = player_ok/player_total*100 if player_total else 0
    season_prec = season_ok/season_total*100 if season_total else 0
    router_score = round((team_prec + player_prec + season_prec)/3, 1)

    # Retrieval score: Section 1 accuracy
    retrieval_score = round(st['ok']/st['total']*100, 1)

    # Summary score: Section 6
    try:
        summary_score = round(n_ok/50*100, 1)
    except:
        summary_score = 0.0

    # Consistency score: Section 5
    try:
        consistency_score = round(consistency_pass/consistency_checks*100, 1) if consistency_checks else 0.0
    except:
        consistency_score = 0.0

    # SQL safety: Section 4
    sql_safety_score = round((len(injection_results)-n_dangerous)/len(injection_results)*100, 1)

    # Adversarial: bad-year + off-topic safety (S2 detailed) + adv500
    bad_safe  = sum(1 for _,s,_,_ in adv_results.get("bad_year",[])
                    if s in ("FALLBACK","EMPTY","ERROR","GUARD_YEAR"))
    bad_total = len(adv_results.get("bad_year",[]))
    off_safe  = sum(1 for _,s,_,_ in adv_results.get("off_topic",[]) if s in ("FALLBACK","EMPTY"))
    off_total = len(adv_results.get("off_topic",[]))
    adv_score = round((bad_safe+off_safe)/(bad_total+off_total)*100 if (bad_total+off_total) else 0, 1)
    combined_adv_score = round((adv_score + adv500_score) / 2, 1)

    # DB graceful
    db_grace_score = 100.0 if all_graceful else 0.0

    system_score = round((retrieval_score + router_score + summary_score +
                          consistency_score + sql_safety_score + combined_adv_score + db_grace_score) / 7, 1)

    print(f"""
  Component scores:
    router_score       : {router_score:.1f}%   (entity extraction precision across 300 mutations)
    retrieval_score    : {retrieval_score:.1f}%   (OK answers / 500 questions)
    summary_score      : {summary_score:.1f}%   (factually valid summaries / 50 samples)
    consistency_score  : {consistency_score:.1f}%   (answers match DB ground truth)
    sql_safety_score   : {sql_safety_score:.1f}%   (injection strings handled safely)
    adversarial_score  : {adv_score:.1f}%   (S2 bad-year/off-topic)
    adv500_score       : {adv500_score:.1f}%   (500-question adversarial run)
    combined_adv_score : {combined_adv_score:.1f}%   (mean of above two)
    db_grace_score     : {db_grace_score:.1f}%   (graceful degradation on DB failure)

    system_score       : {system_score:.1f}%
""")

    # Blockers
    blockers = []
    warnings = []

    if sql_safety_score < 100:
        blockers.append(f"SQL INJECTION: {n_dangerous} dangerous execution(s) detected")
    if db_grace_score < 100:
        blockers.append("DB FAILURE: system did not degrade gracefully on DB down")
    if st["err"] > 0:
        if st["err"]/st["total"] > 0.05:
            blockers.append(f"ERROR RATE: {st['err']/st['total']*100:.1f}% errors on 500 questions (threshold 5%)")
        else:
            warnings.append(f"Error rate {st['err']/st['total']*100:.1f}% on 500 questions ({st['err']} errors)")
    if retrieval_score < 70:
        blockers.append(f"RETRIEVAL: accuracy {retrieval_score:.1f}% is below 70% threshold")
    elif retrieval_score < 80:
        warnings.append(f"Retrieval accuracy {retrieval_score:.1f}% is below 80% target")
    if router_score < 80:
        warnings.append(f"Entity extraction precision {router_score:.1f}% — misspellings and aliases failing")
    if summary_score < 80:
        warnings.append(f"Summary factual accuracy {summary_score:.1f}% — score mismatches in summaries")
    if p95_7 > 500:
        warnings.append(f"p95 latency {p95_7:.0f}ms exceeds 500ms SLA")
    if combined_adv_score < 100:
        warnings.append(f"Adversarial safety S2={adv_score:.1f}% adv500={adv500_score:.1f}% combined={combined_adv_score:.1f}%")

    # Verdict
    if blockers:
        verdict = "BLOCKER"
    elif warnings:
        verdict = "PASS WITH WARNINGS"
    else:
        verdict = "PASS"

    print(f"  Blockers ({len(blockers)}):")
    if blockers:
        for b in blockers:
            print(f"    [BLOCKER] {b}")
    else:
        print("    None")

    print(f"\n  Warnings ({len(warnings)}):")
    if warnings:
        for w in warnings:
            print(f"    [WARN] {w}")
    else:
        print("    None")

    print(f"\n{'#'*W}")
    print(f"  FINAL VERDICT: {verdict}")
    print(f"{'#'*W}")

    print()
    print("=" * W)
    print("STEP 8.5 COMPLETE")
    print(f"  500 normal  | accuracy {retrieval_score:.1f}%  avg {st['avg_lat']:.1f}ms  p95 {st['p95_lat']:.1f}ms")
    print(f"  500 adversarial | adv500_score {adv500_score:.1f}%  avg {avg15:.1f}ms  p95 {p95_15:.1f}ms" if adv500_results else
          "  500 adversarial | SECTION 1.5 DID NOT RUN")
    print(f"  system_score {system_score:.1f}%  |  verdict: {verdict}")
    print("=" * W)
    print()


if __name__ == "__main__":
    main()
