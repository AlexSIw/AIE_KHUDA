"""단어 사전 초기 데이터.

`is_answer=True`인 단어만 그날의 정답이 될 수 있고, 나머지는
추측으로만 허용된다. 전부 5글자여야 한다 (tests에서 검증).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.word import Word

# 1주차 wordle.py의 10단어 + 확장
ANSWER_WORDS: tuple[str, ...] = (
    "crane", "ghost", "plumb", "vivid", "jolly",
    "mirth", "quart", "zesty", "brisk", "lodge",
    "audio", "bland", "chess", "drift", "eager",
    "flint", "grasp", "hover", "ivory", "knead",
    "lemon", "mango", "noble", "ocean", "pride",
    "quilt", "raven", "stone", "tiger", "ultra",
    "vault", "wharf", "xenon", "yacht", "zebra",
    "amber", "blaze", "crisp", "dwell", "ember",
    "frost", "glide", "haunt", "inlet", "joint",
    "karma", "lunar", "maple", "nudge", "olive",
    "patch", "quirk", "ridge", "shine", "trout",
    "udder", "vigor", "waltz", "yeast", "zonal",
)

# 정답은 되지 않지만 추측으로는 받아 주는 단어들.
GUESS_ONLY_WORDS: tuple[str, ...] = (
    "adieu", "alert", "arose", "beach", "bring",
    "cloud", "crate", "doubt", "dream", "earth",
    "found", "fresh", "giant", "great", "house",
    "index", "judge", "light", "march", "mount",
    "night", "ought", "paint", "pause", "plant",
    "point", "power", "press", "prime", "roast",
    "round", "salty", "scale", "scout", "serve",
    "shard", "share", "sharp", "shore", "short",
    "slate", "sleep", "small", "smart", "snake",
    "solar", "sound", "south", "spare", "spend",
    "spike", "spine", "stack", "stair", "stamp",
    "stand", "stare", "start", "steam", "steel",
    "stern", "stick", "still", "stock", "storm",
    "story", "stout", "strap", "straw", "sugar",
    "table", "teach", "thing", "third", "those",
    "three", "throw", "tired", "torch", "touch",
    "towel", "tower", "trace", "track", "trade",
    "trail", "train", "treat", "trend", "trial",
)


def seed_words(db: Session) -> int:
    """아직 없는 단어만 넣고, 넣은 개수를 반환한다.

    여러 번 호출해도 중복이 생기지 않으므로 서버를 띄울 때마다 실행해도 된다.
    """
    catalog: dict[str, bool] = dict.fromkeys(GUESS_ONLY_WORDS, False)
    # 같은 단어가 양쪽에 있으면 정답 후보 쪽이 이긴다.
    catalog.update(dict.fromkeys(ANSWER_WORDS, True))

    existing = set(db.scalars(select(Word.text)).all())
    rows = [
        Word(text=text, length=len(text), is_answer=is_answer)
        for text, is_answer in catalog.items()
        if text not in existing
    ]
    if rows:
        db.add_all(rows)
        db.commit()
    return len(rows)
