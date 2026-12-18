"""What is being said: local transcript scoring, no network, no model.

Works on Whisper words ([{"w", "s", "e", "p"}], see transcribe.words) for Russian and English speech:
  - hooks at the start of a clip ("смотри", "прикинь", "что если", "you won't believe"...),
  - emotional words, questions, numbers and money, swearing, exclamations,
  - sponsor / promo reads (promo codes, "ссылка в описании", casino bonuses) → a penalty or a skip,
  - sentences built from words, and clip edges moved to whole sentences: a clip does not start on a
    word that continues the previous thought ("и", "потому что", "который") and does not end mid-thought
    (on "в", "и", "чтобы"... or in the middle of continuous speech),
  - topic similarity between candidates (bag of word stems, cosine) to drop clips about the same thing,
  - a per-signal breakdown with reasons in Russian for the UI ("почему выбран").

The word lists are our own, written for streamer speech; they are deliberately short and stem-based."""
import math
import re
from collections import Counter

# --- text helpers --------------------------------------------------------------------------------

_PUNCT = re.compile(r"[^\w\s'-]+", re.U)
_SENT_END = re.compile(r"[.!?…]+[\"»)]*$")
_STRETCH = re.compile(r"([аоуыиеэяюaeiouy])\1{2,}", re.I)


def norm(word):
    """Lower case, ё→е, without punctuation around the word."""
    w = word.lower().replace("ё", "е")
    return _PUNCT.sub("", w).strip("'-")


def tokens(text):
    return [t for t in (norm(w) for w in text.split()) if t]


def _hit(tok, stems):
    """A token matches a stem: whole word for short stems (≤3 letters), prefix for longer ones."""
    for st in stems:
        if len(st) <= 3:
            if tok == st:
                return st
        elif tok.startswith(st):
            return st
    return None


def _phrase_hits(toks, phrases):
    """Multi-word phrases found in a token list, as (index of the first word, phrase)."""
    out = []
    for ph in phrases:
        p = ph.split()
        n = len(p)
        for i in range(len(toks) - n + 1):
            if all(toks[i + k] == p[k] or (len(p[k]) > 3 and toks[i + k].startswith(p[k])) for k in range(n)):
                out.append((i, ph))
    return out


# --- lexicons (our own wording) -----------------------------------------------------------------

# words that make a viewer stay for the next seconds when they open the clip
HOOKS = [
    # Russian
    "смотри", "смотрите", "гляди", "глянь", "зацени", "заценит", "прикинь", "прикиньте", "представь",
    "представьте", "почему", "зачем", "как так", "что если", "а если", "знаешь что", "знаете что",
    "слушай", "слушайте", "короче", "сейчас будет", "щас будет", "щас покажу", "сейчас покажу",
    "внимание", "секрет", "никто не", "не поверишь", "не поверите", "угадай", "угадайте", "спорим",
    "впервые", "первый раз", "никогда", "история", "случилось", "проблема", "правда в том", "оказывается",
    "самый", "самая", "самое", "вот это",
    # English
    "look", "watch this", "check this", "check it", "why", "what if", "imagine", "guess what",
    "you won't believe", "won't believe", "listen", "here's the thing", "the craziest", "never",
    "first time", "story time", "secret", "nobody", "the best", "the worst",
]

EMOTION = [
    # Russian: surprise, delight, fear, anger, laughter
    "ого", "вау", "ох", "ах", "ух", "ой", "ужас", "кошмар", "жесть", "капец", "пипец", "офиге", "обалде",
    "невероят", "крут", "класс", "шок", "бомб", "огонь", "страшн", "пугает", "испуг", "боюсь", "люблю",
    "ненави", "бесит", "обидн", "грустн", "смешн", "ржу", "ору", "угар", "кринж", "имба", "мощн",
    "легенд", "гениал", "дурак", "идиот", "господи", "боже", "мама", "блин", "черт", "ничего себе",
    "да ладно", "не может быть", "какого", "аха", "хаха", "хах", "ахах", "хехе",
    # English
    "wow", "omg", "insane", "crazy", "amazing", "awesome", "terrible", "scary", "love", "hate", "funny",
    "hilarious", "cringe", "legend", "epic", "unbeliev", "oh my god", "holy", "no way", "what the",
    "haha", "lol", "lmao",
]

# swearing (tokens are normalized: lower case, ё→е), matched from the start of a word
PROFANITY = re.compile(r"^(бля|пизд|ху[йеяию]|нихуя|[ао]ху[еи]|е[бп][аеуыл]|заеб|наеб|сук[аи]|нах(уй|ер)|"
                       r"пидор|мудак|fuck|shit|bitch|damn)")

QUESTION_WORDS = ["что", "как", "почему", "зачем", "кто", "где", "когда", "сколько", "какой", "какая",
                  "какие", "разве", "неужели", "why", "how", "what", "who", "where", "when", "really"]

NUMBER_WORDS = ["миллион", "миллиард", "тысяч", "сотн", "процент", "рубл", "доллар", "бакс", "евро",
                "косар", "лям", "million", "billion", "thousand", "hundred", "percent", "dollar", "bucks"]

INTERJECTIONS = ["стоп", "stop", "yeah", "ура", "погнали", "вперед"]

# sponsor reads and channel service talk
AD_TERMS = [
    "промокод", "промо код", "по ссылке", "ссылка в описании", "ссылку в описании", "ссылке в описании",
    "в описании", "спонсор", "партнер", "реклам", "скидк", "кэшбек", "кешбэк", "кешбек", "бонус",
    "депозит", "регистрац", "зарегистрир", "переходи", "переходите", "казино", "ставк", "букмекер",
    "фрибет", "фриспин", "розыгрыш", "закажи", "закажите", "оформи", "доставк", "скачай", "скачивайте",
    "установи", "приложени", "подписк", "акци", "предложени", "выгодн", "первый депозит",
    "promo code", "use code", "code", "sponsor", "sponsored", "link in", "link below", "description",
    "discount", "sign up", "affiliate", "giveaway", "download", "deposit", "bonus", "offer",
]
CASINO_TERMS = ["казин", "слот", "бонуск", "фриспин", "депозит", "деп", "депнул", "занос", "букмекер", "фрибет", "вейджер",
                "вагер", "рулетк", "спин", "максвин", "джекпот", "ставк", "бонус", "казик", "додеп", "casino", "slots",
                "jackpot", "wager", "freespin"]
SERVICE_TERMS = ["подписывайтесь", "подпишись", "подписаться", "лайк", "колокольчик", "донат", "спасибо за",
                 "subscribe", "like and", "follow", "donation", "thanks for the"]

# a sentence starting with these continues the previous one
CONTINUES = ["и", "а", "но", "или", "либо", "потому", "поэтому", "зато", "причем", "которы", "так что",
             "то есть", "тоже", "также", "чтобы", "ибо", "and", "but", "or", "so", "because", "which",
             "also", "too", "then"]
# a clip ending on these stops mid-thought
DANGLING = ["в", "на", "с", "со", "к", "ко", "по", "за", "из", "от", "до", "для", "об", "о", "у", "при", "про",
            "и", "а", "но", "что", "чтобы", "потому", "если", "когда", "как", "это", "этот", "эта", "мой", "моя",
            "the", "a", "an", "to", "of", "and", "but", "because", "if", "with", "for", "in", "on", "at", "my"]

STOP = set("""и а но или в на с со к ко по за из от до для об о у при про не ни что это этот эта эти то так
как да нет ну вот вон же ли бы уж ещё еще уже там тут здесь он она оно они я ты мы вы его ее её их мне
меня тебе тебя нам нас вам вас себя свой своя мой моя твой был была было были быть есть будет если
когда чтобы потому очень просто короче типа щас сейчас всё все весь вообще даже только тоже the a an
to of and but or so is are was were be been it this that i you he she we they me my your his her our
their in on at for with not no yes just like really very what""".split())


# --- sentences -----------------------------------------------------------------------------------

def sentences(ws, gap=0.8, max_words=32):
    """Whisper words grouped into sentences: [{"s", "e", "i0", "i1", "text"}] (i1 exclusive).
    A sentence ends at . ! ? …, at a pause of `gap` seconds, or when it gets too long."""
    out = []
    if not ws:
        return out
    i0 = 0
    for i, w in enumerate(ws):
        last = i == len(ws) - 1
        end = last or bool(_SENT_END.search(w["w"])) or ws[i + 1]["s"] - w["e"] >= gap or i + 1 - i0 >= max_words
        if end:
            part = ws[i0:i + 1]
            out.append({"s": part[0]["s"], "e": part[-1]["e"], "i0": i0, "i1": i + 1,
                        "text": " ".join(x["w"] for x in part).strip()})
            i0 = i + 1
    return out


def _continues(sent):
    toks = tokens(sent["text"])
    if not toks:
        return False
    if _phrase_hits(toks[:2], [p for p in CONTINUES if " " in p]):
        return True
    return _hit(toks[0], [p for p in CONTINUES if " " not in p]) is not None


def _dangles(sent, ws):
    """The sentence stops mid-thought: ends on a preposition/conjunction, or flows straight into the next
    word without a sentence mark."""
    toks = tokens(sent["text"])
    if toks and toks[-1] in DANGLING:
        return True
    if _SENT_END.search(ws[sent["i1"] - 1]["w"]):
        return False
    nxt = sent["i1"]
    return nxt < len(ws) and ws[nxt]["s"] - ws[nxt - 1]["e"] < 0.35


def _inside(ws, lo, hi):
    return [w for w in ws if lo <= w["s"] < hi]


# --- signals -------------------------------------------------------------------------------------

def ad_score(ws, start, end):
    """How much [start, end] sounds like a sponsor/promo read or channel service talk, 0..1."""
    toks = tokens(" ".join(w["w"] for w in _inside(ws, start, end)))
    if not toks:
        return 0.0
    multi = [p for p in AD_TERMS if " " in p]
    single = [p for p in AD_TERMS if " " not in p]
    found = Counter()
    for _, ph in _phrase_hits(toks, multi):
        found[ph] += 1
    for t in toks:
        h = _hit(t, single)
        if h:
            found[h] += 1
    service = sum(1 for _, _ in _phrase_hits(toks, [p for p in SERVICE_TERMS if " " in p]))
    service += sum(1 for t in toks if _hit(t, [p for p in SERVICE_TERMS if " " not in p]))
    if len(found) < 2 and service < 3:
        return 0.0          # one "ставка" or "бонус" is just a word, not an ad
    hits = sum(found.values()) + 0.5 * service
    return round(min(1.0, hits / max(3.0, len(toks) / 25.0)), 3)


def casino(ws, start, end):
    """The talk in [start, end] is about slots and deposits (two different words of it at least)."""
    found = {h for h in (_hit(t, CASINO_TERMS) for t in tokens(" ".join(w["w"] for w in _inside(ws, start, end)))) if h}
    return len(found) >= 2 or bool(found & {"казин", "казик", "casino", "фриспин", "бонуск", "додеп", "максвин"})


def ad_blocks(ws, window=20.0, step=5.0, threshold=0.5):
    """Stretches of a whole transcript that are ad reads: [(start, end)], merged."""
    if not ws:
        return []
    t, last = ws[0]["s"], ws[-1]["e"]
    out = []
    while t < last:
        if ad_score(ws, t, t + window) >= threshold:
            if out and t <= out[-1][1]:
                out[-1] = (out[-1][0], t + window)
            else:
                out.append((t, t + window))
        t += step
    return [(round(a, 2), round(min(b, last), 2)) for a, b in out]


def analyze(ws, start, end, peak=None, hook_window=6.0):
    """Per-signal breakdown of the speech in [start, end] and a total, 0..3.

    {"hook", "emotion", "question", "numbers", "profanity", "exclaim", "complete", "ad", "words", "total",
     "hook_text", "reasons": [Russian lines for the UI]}"""
    inside = _inside(ws, start, end)
    res = {"hook": 0.0, "emotion": 0.0, "question": 0.0, "numbers": 0.0, "profanity": 0.0, "exclaim": 0.0,
           "complete": 0.0, "ad": 0.0, "words": len(inside), "total": 0.0, "hook_text": "", "reasons": []}
    if not inside:
        return res
    toks = [norm(w["w"]) for w in inside]
    raw = [w["w"] for w in inside]

    # hook: in the first seconds it is what keeps a viewer; later it still counts a little
    first = [i for i, w in enumerate(inside) if w["s"] < start + hook_window]
    multi = [h for h in HOOKS if " " in h]
    single = [h for h in HOOKS if " " not in h]
    hook_hits = [(i, ph) for i, ph in _phrase_hits(toks, multi)]
    hook_hits += [(i, h) for i, t in enumerate(toks) for h in [_hit(t, single)] if h]
    early = [h for h in hook_hits if h[0] in first]
    res["hook"] = round(min(1.5, 0.8 * len(early) + 0.15 * (len(hook_hits) - len(early))), 3)
    if early:
        i = min(h[0] for h in early)
        res["hook_text"] = " ".join(raw[i:i + 8]).strip(" ,")

    emo_multi = [e for e in EMOTION if " " in e]
    emo_single = [e for e in EMOTION if " " not in e]
    emo = len(_phrase_hits(toks, emo_multi)) + sum(1 for t in toks if _hit(t, emo_single))
    swear = sum(1 for t in toks if PROFANITY.match(t))
    res["emotion"] = round(min(1.5, 0.3 * emo), 3)
    res["profanity"] = round(min(1.0, 0.25 * swear), 3)

    sents = sentences(inside)
    q = 0
    for s in sents:
        st = tokens(s["text"])
        if s["text"].rstrip().endswith("?") or (st and st[0] in QUESTION_WORDS and len(st) <= 10):
            q += 1
    res["question"] = round(min(1.0, 0.4 * q), 3)

    nums = sum(1 for w in raw if re.search(r"\d", w)) + sum(1 for t in toks if _hit(t, NUMBER_WORDS))
    res["numbers"] = round(min(1.0, 0.3 * nums), 3)

    excl = sum(1 for w in raw if "!" in w) + sum(1 for w in raw if _STRETCH.search(w.lower()))
    excl += sum(1 for t in toks if t in INTERJECTIONS)
    res["exclaim"] = round(min(1.0, 0.2 * excl), 3)

    # a finished thought: starts on a fresh sentence, ends on a finished one
    all_s = sentences(ws)
    head = next((s for s in all_s if s["e"] > start), None)
    tail = next((s for s in reversed(all_s) if s["s"] < end), None)
    clean_start = head is not None and head["s"] >= start - 0.3 and not _continues(head)
    clean_end = tail is not None and tail["e"] <= end + 0.3 and not _dangles(tail, ws)
    res["complete"] = 0.5 * clean_start + 0.5 * clean_end

    res["ad"] = ad_score(ws, start, end)
    total = (0.8 * res["hook"] + 0.5 * res["emotion"] + 0.35 * res["question"] + 0.25 * res["numbers"]
             + 0.2 * res["profanity"] + 0.3 * res["exclaim"] + 0.5 * res["complete"])
    res["total"] = round(min(3.0, total), 3)

    r = res["reasons"]
    if res["hook_text"]:
        r.append(f"цепляет с начала: «{res['hook_text']}»")
    if emo:
        r.append(f"эмоции в речи ({emo})")
    if q:
        r.append("вопрос" if q == 1 else f"вопросы ({q})")
    if nums:
        r.append("цифры/деньги")
    if swear:
        r.append("мат")
    if excl >= 2:
        r.append("восклицания")
    if res["complete"] >= 1:
        r.append("законченная мысль")
    elif res["complete"] == 0:
        r.append("обрывается на полуслове")
    if res["ad"] >= 0.5:
        r.append("похоже на рекламу — штраф")
    return res


# --- edges ---------------------------------------------------------------------------------------

def snap_to_words(ws, start, end):
    """Never cut a word in half: an edge inside a word moves outside it."""
    for w in ws:
        if w["s"] < start < w["e"]:
            start = w["s"] - 0.1
        if w["s"] < end < w["e"]:
            end = w["e"] + 0.15
    return start, end


def refine(ws, start, end, peak, s, duration=None):
    """Move clip edges to whole sentences, keeping min_len ≤ length ≤ max_len and the peak inside.

    The start goes to a sentence that does not continue an earlier one, the end to a sentence that does not
    stop mid-thought; among such edges the ones nearest to the given ones win. Returns (start, end)."""
    mn, mx = float(s["min_len"]), float(s["max_len"])
    sents = sentences(ws)
    if not sents:
        return start, end
    duration = duration if duration is not None else max(end, sents[-1]["e"] + 1)

    def mid_sentence(t):
        return any(x["s"] + 0.05 < t < x["e"] - 0.05 for x in sents)

    def start_cost(t):
        if mid_sentence(t):
            return 5.0
        nxt = next((x for x in sents if x["s"] >= t - 0.05), None)
        return 6.0 if nxt is not None and _continues(nxt) else 0.0

    def end_cost(t):
        if mid_sentence(t):
            return 5.0
        prev = next((x for x in reversed(sents) if x["e"] <= t + 0.05), None)
        return 6.0 if prev is not None and _dangles(prev, ws) else 0.0

    starts = [(x["s"] - 0.15, 6.0 if _continues(x) else 0.0) for x in sents
              if peak - mx <= x["s"] <= peak - 0.5]
    starts.append((start, start_cost(start)))
    ends = [(x["e"] + 0.25, 6.0 if _dangles(x, ws) else 0.0) for x in sents if peak + 0.5 <= x["e"] <= peak + mx]
    ends.append((end, end_cost(end)))

    best, best_cost = None, 1e9
    for a, pa in starts:
        for b, pb in ends:
            length = b - a
            if not (mn <= length <= mx and a < peak < b):
                continue
            cost = pa + pb + 0.35 * abs(a - start) + 0.35 * abs(b - end)
            if cost < best_cost:
                best, best_cost = (a, b), cost
    if best is None:
        return start, end
    a, b = snap_to_words(ws, *best)
    return round(max(0.0, a), 2), round(min(duration, b), 2)


# --- topics --------------------------------------------------------------------------------------

def bag(ws, start=None, end=None):
    """Word stems (first 5 letters) without stop words, counted."""
    src = ws if start is None else _inside(ws, start, end)
    c = Counter()
    for w in src:
        t = norm(w["w"])
        if len(t) < 3 or t in STOP or t.isdigit():
            continue
        c[t[:5]] += 1
    return c


def similarity(a, b):
    """Cosine of two bags."""
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def keywords(ws, start=None, end=None, n=5):
    """The most frequent meaningful words (as spoken, not stems), for hashtags."""
    src = ws if start is None else _inside(ws, start, end)
    seen, count = {}, Counter()
    for w in src:
        t = norm(w["w"])
        if len(t) < 4 or t in STOP or t.isdigit() or PROFANITY.match(t):
            continue
        count[t[:5]] += 1
        seen.setdefault(t[:5], t)
    return [seen[k] for k, _ in count.most_common(n)]


def dedupe(cands, threshold=0.6):
    """Candidates in the given order (best first), without later ones that talk about the same thing.

    Each dropped candidate gets c["dup_of"] = index (in the input) of the one it repeats."""
    kept, bags = [], []
    for i, c in enumerate(cands):
        b = bag(c.get("words") or [], c["start"], c["end"])
        dup = None
        if sum(b.values()) >= 6:      # too few words to judge a topic
            for j, kb in bags:
                if sum(kb.values()) >= 6 and similarity(b, kb) >= threshold:
                    dup = j
                    break
        if dup is None:
            kept.append(c)
            bags.append((i, b))
        else:
            c["dup_of"] = dup
    return kept
