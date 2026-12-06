"""텍스트 정규화 — 학번·전화번호·학과명 등. 한국어 중심, 중국어·영어 통화용 단서도 조금."""
from __future__ import annotations

import re
import unicodedata

_KO_DIGIT = {"영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_NATIVE = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_ZH_DIGIT = {"零": 0, "〇": 0, "一": 1, "幺": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_EN_DIGIT = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

# 확실한 단서는 LLM 전에 정규식으로 잡는다 (탈출구 "선생님 연결"은 LLM이 놓쳐도 동작해야 한다).
HUMAN_RE = re.compile(
    r"(선생님|사람|상담원|상담사|직원|담당자)[^.?!]{0,8}(연결|바꿔|통화|얘기|이야기|말하고|받아)|사람이랑|상담원"
    r"|(跟|和|找|转接|转给|联系).{0,4}(老师|工作人员|人工)|人工服务|真人"
    r"|\b(talk|speak|connect)\b.{0,25}\b(teacher|staff|person|human|someone)\b|real person",
    re.I,
)
END_RE = re.compile(r"(끊을게|끊겠습니다|그만할게|종료할게)|挂了|再见|\b(bye|goodbye|hang up)\b", re.I)
YES_RE = re.compile(r"^\s*(네|예|응|좋아요|그래요|부탁|연결해|是|对|好的|好|可以|麻烦|yes\b|yeah\b|yep\b|sure\b|ok|okay\b|please\b)", re.I)
NO_RE = re.compile(r"^\s*(아니|괜찮아요|괜찮습니다|됐어요|없어요|不用|不需要|不了|没有|no\b|nope\b|not really|that's all|i'm good)", re.I)

_DONT_KNOW = re.compile(
    r"(모르겠|몰라|모름|기억(이)?\s*안|잘\s*모르|확실하지\s*않|생각이\s*안"
    r"|不知道|不清楚|不记得|忘了|不确定"
    r"|don't know|do not know|not sure|no idea|don't remember|can't remember|dunno)",
    re.I,
)


def is_dont_know(text: str) -> bool:
    return bool(_DONT_KNOW.search(text or ""))


def sino_korean_to_int(word: str) -> int | None:
    """'이십이' → 22, '십오' → 15. 0~99만."""
    word = word.strip()
    if not word or any(c not in "영공일이삼사오육칠팔구십" for c in word):
        return None
    if "십" in word:
        tens_s, _, ones_s = word.partition("십")
        tens = _KO_DIGIT.get(tens_s, None) if tens_s else 1
        ones = _KO_DIGIT.get(ones_s, None) if ones_s else 0
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(word) == 1:
        return _KO_DIGIT.get(word)
    # '이이' 같은 자릿수 읽기
    digits = [_KO_DIGIT.get(c) for c in word]
    if None in digits:
        return None
    return int("".join(str(d) for d in digits))


def first_number(text: str) -> int | None:
    m = re.search(r"\d+", text or "")
    if m:
        return int(m.group())
    for word, n in sorted(_NATIVE.items(), key=lambda kv: -len(kv[0])):
        if word in (text or ""):
            return n
    m = re.search(r"\b(" + "|".join(_EN_DIGIT) + r")\b", text or "", re.I)
    if m:
        return _EN_DIGIT[m.group(1).lower()]
    for ch in text or "":
        if ch in _ZH_DIGIT:
            return _ZH_DIGIT[ch]
    m = re.search(r"[영공일이삼사오육칠팔구십]+", text or "")
    if m:
        return sino_korean_to_int(m.group())
    return None


def normalize_year(text: str) -> str | None:
    """'22학번', '22', '2022년', '이십이 학번' → '2022'."""
    t = (text or "").strip()
    m = re.search(r"(19|20)\d{2}", t)
    if m:
        return m.group()
    m = re.search(r"\d{2}", t)
    n = int(m.group()) if m else None
    if n is None:
        m = re.search(r"([영공일이삼사오육칠팔구십]+)\s*학번", t) or re.fullmatch(r"\s*([영공일이삼사오육칠팔구십]+)\s*", t)
        n = sino_korean_to_int(m.group(1)) if m else None
    if n is None:
        return None
    if 0 <= n <= 99:
        return str(2000 + n if n < 70 else 1900 + n)
    return None


_PHONE = re.compile(r"01[016789][\s.-]?\d{3,4}[\s.-]?\d{4}")


def extract_phone(text: str) -> str | None:
    t = text or ""
    m = _PHONE.search(t)
    if not m:
        # STT가 숫자를 글자로 낼 때: "공일공 일이삼사", "零一零 一二三四", "oh one oh one two three four"
        t = re.sub(r"\b(zero|oh|one|two|three|four|five|six|seven|eight|nine)\b", lambda w: str(_EN_DIGIT[w.group(1).lower()]), t, flags=re.I)
        table = {**_KO_DIGIT, **_ZH_DIGIT}
        digits = "".join(str(table[c]) if c in table else (c if c.isdigit() else "") for c in t)
        m2 = re.search(r"01[016789]\d{7,8}", digits)
        return m2.group() if m2 else None
    return re.sub(r"\D", "", m.group())


def mask_phone(digits: str | None) -> str | None:
    if not digits:
        return None
    d = re.sub(r"\D", "", digits)
    if len(d) < 8:
        return "*" * len(d)
    return f"{d[:3]}-****-{d[-4:]}"


def format_phone(digits: str) -> str:
    d = re.sub(r"\D", "", digits)
    if len(d) == 11:
        return f"{d[:3]}-{d[3:7]}-{d[7:]}"
    if len(d) == 10:
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return d


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def match_canonical(value: str, values: list[str], aliases: dict[str, list[str]]) -> str | None:
    v = compact(value).lower()
    for canon in values:
        if compact(canon) in v or (len(v) >= 2 and v in compact(canon)):
            return canon
    for canon, als in aliases.items():
        for a in sorted(als, key=len, reverse=True):
            if compact(a).lower() in v:
                return canon
    return None


_ENDINGS = re.compile(r"(이었어요|였어요|이에요|예요|이요|입니다|이었습니다|였습니다|요|이고요|고요)$")


def strip_ending(value: str) -> str:
    v = value.strip().strip(".!?~ ")
    v = re.sub(r"^(음+|어+|그+|아+)[,.\s]+", "", v)
    v2 = _ENDINGS.sub("", v).strip()
    return v2 or v


def non_hangul_letters(text: str) -> list[str]:
    """한글·라틴 문자·숫자·문장부호를 뺀 글자 (예: 한자, 가나, 키릴). 한국어 출력 품질 점검용."""
    out = []
    for ch in text or "":
        if ch.isspace() or ch.isdigit():
            continue
        cat = unicodedata.category(ch)
        if not cat.startswith("L"):
            continue  # 문장부호·기호
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3 or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
            continue  # 한글
        if ch.isascii():
            continue  # 라틴
        out.append(ch)
    return out


def _is_hangul(ch: str) -> bool:
    code = ord(ch)
    return 0xAC00 <= code <= 0xD7A3 or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F


def _is_cjk(ch: str) -> bool:
    return 0x4E00 <= ord(ch) <= 0x9FFF or 0x3400 <= ord(ch) <= 0x4DBF


def wrong_script_letters(text: str, lang: str) -> list[str]:
    """통화 언어에 맞지 않는 글자. 한국어: 한글·라틴 외, 중국어: 한자·라틴 외, 영어: 라틴 외."""
    if lang == "ko":
        return non_hangul_letters(text)
    out = []
    for ch in text or "":
        if ch.isspace() or ch.isdigit() or not unicodedata.category(ch).startswith("L") or ch.isascii():
            continue
        if lang == "zh" and _is_cjk(ch):
            continue
        out.append(ch)
    return out


def bigrams(text: str) -> set[str]:
    t = compact(text)
    return {t[i : i + 2] for i in range(len(t) - 1)} if len(t) > 1 else {t} if t else set()


def overlap_ratio(needle: str, hay: str) -> float:
    """needle의 2글자 조각 중 hay에 있는 비율."""
    nb = bigrams(needle)
    if not nb:
        return 0.0
    return len(nb & bigrams(hay)) / len(nb)


def best_option(text: str, labels: list[str], min_ratio: float = 0.3) -> int | None:
    """학생 답이 가장 잘 맞는 선택지 번호. "첫 번째", "두 번째"도 읽는다."""
    if re.search(r"첫\s*번째|첫째|앞에\s*거|앞의\s*것|第一|前面|\bfirst\b|\bformer\b", text or "", re.I):
        return 0 if labels else None
    if re.search(r"두\s*번째|둘째|뒤에\s*거|뒤의\s*것|第二|后面|\bsecond\b|\blatter\b", text or "", re.I):
        return 1 if len(labels) > 1 else None
    scores = [overlap_ratio(label, text) for label in labels]
    if not scores:
        return None
    best = max(range(len(scores)), key=lambda i: scores[i])
    ranked = sorted(scores, reverse=True)
    if scores[best] < min_ratio or (len(ranked) > 1 and ranked[0] - ranked[1] < 0.1):
        return None
    return best
