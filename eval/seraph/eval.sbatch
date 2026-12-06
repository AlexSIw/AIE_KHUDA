#!/bin/bash
#SBATCH -J callbot-eval
#SBATCH -p <moana 파티션명>
#SBATCH --gres=gpu:1
#SBATCH -t 04:00:00
#SBATCH -o logs/%x-%j.out
# 저장소 루트에서 제출: mkdir -p logs && MODEL=Qwen/Qwen3-8B-AWQ sbatch eval/seraph/eval.sbatch
# 세라프는 배치 평가 전용. 실시간 통화 경로에는 넣지 않는다 (v0.2 §7).

MODEL=${MODEL:-Qwen/Qwen3-8B-AWQ}
export LLM_EXTRA_BODY='{"chat_template_kwargs": {"enable_thinking": false}}'  # Qwen3 사고 모드 끔

# 잡 안에서 모델 서버를 띄우고 localhost로 평가
vllm serve "$MODEL" --port 8000 &
until curl -s localhost:8000/v1/models > /dev/null; do sleep 5; done
python -m eval.run --scenarios data/scenarios --backend openai --base-url http://localhost:8000/v1 --model "$MODEL" \
  --policies none,routing_only,scored,all_required --out "results/$SLURM_JOB_ID"
