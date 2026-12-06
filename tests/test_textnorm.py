from brain import textnorm as tn


def test_year_normalization():
    assert tn.normalize_year("22학번") == "2022"
    assert tn.normalize_year("이십이 학번이요") == "2022"
    assert tn.normalize_year("2021") == "2021"
    assert tn.normalize_year("2021년도 교육과정") == "2021"


def test_first_number_korean_words():
    assert tn.first_number("네 학기 했어요") == 4
    assert tn.first_number("6학기") == 6
    assert tn.first_number("두 번") == 2


def test_dont_know():
    assert tn.is_dont_know("잘 모르겠어요")
    assert tn.is_dont_know("기억이 안 나요")
    assert not tn.is_dont_know("컴퓨터공학과요")


def test_phone_extract_mask_format():
    assert tn.extract_phone("010-1234-5678로 주세요") == "01012345678"
    assert tn.extract_phone("공일공 일이삼사 오육칠팔이요") == "01012345678"
    assert tn.extract_phone("내일 전화 주세요") is None
    assert tn.mask_phone("01012345678") == "010-****-5678"
    assert tn.format_phone("01012345678") == "010-1234-5678"


def test_canonical_aliases():
    values = ["컴퓨터공학과", "인공지능학과", "소프트웨어융합학과"]
    aliases = {"컴퓨터공학과": ["컴공"], "소프트웨어융합학과": ["소융"]}
    assert tn.match_canonical("컴공 22학번이에요", values, aliases) == "컴퓨터공학과"
    assert tn.match_canonical("소융이요", values, aliases) == "소프트웨어융합학과"
    assert tn.match_canonical("경영학과요", values, aliases) is None


def test_strip_ending():
    assert tn.strip_ending("자료구조요") == "자료구조"
    assert tn.strip_ending("알고리즘이에요") == "알고리즘"


def test_non_hangul_letters_flags_foreign_script():
    assert tn.non_hangul_letters("안녕하세요. 2026년 3월입니다.") == []
    assert tn.non_hangul_letters("확인 OK 해요") == []  # 라틴 문자는 허용 (학과 약어 등)
    assert tn.non_hangul_letters("確認해요") == ["確", "認"]  # 한자
    assert tn.non_hangul_letters("да 해요") == ["д", "а"]  # 키릴


def test_best_option_argmax_and_ordinals():
    labels = ["컴퓨터공학과 교육과정", "인공지능학과, 소프트웨어융합학과 교육과정"]
    assert tn.best_option("두 번째요", labels) == 1
    assert tn.best_option("첫 번째", labels) == 0
    assert tn.best_option("컴퓨터공학과 쪽이요", labels) == 0
    assert tn.best_option("소프트웨어융합학과요", labels) == 1
    assert tn.best_option("글쎄요", labels) is None


def test_overlap_ratio():
    assert tn.overlap_ratio("자료구조", "없어진 과목은 자료구조였어요") == 1.0
    assert tn.overlap_ratio("운영체제", "자료구조요") == 0.0
