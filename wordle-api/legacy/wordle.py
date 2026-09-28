from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from typing import Literal
import random

app = FastAPI(title="Wordle")

WORDS: list[str] = [
	"crane", "ghost", "plumb", "vivid", "jolly",
	"mirth", "quart", "zesty", "brisk", "lodge",
]

WORD_LENGTH = 5
MAX_ATTEMPTS = 6


LetterState = Literal["correct", "present", "absent"]


class LetterResult(BaseModel):
	position: int
	letter: str
	state: LetterState


class GuessRequest(BaseModel):

	game_id: int = Field(ge=0, description="/wordle/new에서 발급받은 게임 번호")
	guess: str = Field(
		min_length=WORD_LENGTH,
		max_length=WORD_LENGTH,
		pattern="^[a-zA-Z]+$",
		description=f"{WORD_LENGTH}글자 영단어",
	)
	attempt: int = Field(ge=1, description="몇 번째 시도인지 (1부터 시작)")


class GuessResponse(BaseModel):
	guess: str
	attempt: int
	results: list[LetterResult]
	solved: bool
	remaining_attempts: int


class NewGameResponse(BaseModel):
	game_id: int
	word_length: int
	max_attempts: int


class AnswerResponse(BaseModel):
	game_id: int
	answer: str


def get_word(game_id: int) -> str:
	if not 0 <= game_id < len(WORDS):
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="존재하지 않는 game_id입니다.",
		)
	return WORDS[game_id]


def judge(answer: str, guess: str) -> list[LetterResult]:
	results: list[LetterResult | None] = [None] * len(guess)
	remaining: dict[str, int] = {}

	for i, (a, g) in enumerate(zip(answer, guess)):
		if a == g:
			results[i] = LetterResult(position=i, letter=g, state="correct")
		else:
			remaining[a] = remaining.get(a, 0) + 1

	for i, g in enumerate(guess):
		if results[i] is not None:
			continue
		if remaining.get(g, 0) > 0:
			remaining[g] -= 1
			results[i] = LetterResult(position=i, letter=g, state="present")
		else:
			results[i] = LetterResult(position=i, letter=g, state="absent")

	return results


@app.get("/wordle/new")
def new_game() -> NewGameResponse:
	return NewGameResponse(
		game_id=random.randrange(len(WORDS)),
		word_length=WORD_LENGTH,
		max_attempts=MAX_ATTEMPTS,
	)


@app.post("/wordle/guess")
def guess_word(req: GuessRequest) -> GuessResponse:
	answer = get_word(req.game_id)
	guess = req.guess.lower()


	if req.attempt > MAX_ATTEMPTS:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail=f"이미 {MAX_ATTEMPTS}번의 기회를 모두 사용했습니다. 정답은 '{answer}'입니다.",
		)

	results = judge(answer, guess)
	solved = guess == answer


	if not solved and req.attempt == MAX_ATTEMPTS:
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail={
				"message": f"{MAX_ATTEMPTS}번 모두 정답을 맞추지 못했습니다.",
				"answer": answer,
				"results": [r.model_dump() for r in results],
			},
		)

	return GuessResponse(
		guess=guess,
		attempt=req.attempt,
		results=results,
		solved=solved,
		remaining_attempts=MAX_ATTEMPTS - req.attempt,
	)


@app.get("/wordle/answer")
def reveal_answer(game_id: int) -> AnswerResponse:
	return AnswerResponse(game_id=game_id, answer=get_word(game_id))


if __name__ == "__main__":
	import uvicorn
	uvicorn.run(app, host="127.0.0.1", port=8000)
