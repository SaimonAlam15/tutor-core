# tutor-core

The AI tutor's behaviour rules and the tests that check them. Build and run this before any UI.

```
prompts/
  tutor_policy_v0_1.md      system prompt (the tutor's rules), filled in by the backend
tutor_core/                 the tutor itself, shared by the evals and the API
  prompts.py                loads the policy and fills it in for one request
  providers/                one model provider per file: anthropic, openai, mock
  tutor.py                  tutor_turn(): build prompt, call the model, parse its JSON reply
  answer_check.py           compares a final answer to the truth (fractions, x = 2 or x = 3,
                            Tk 59,550.80, 1.8 x 10^10, 8√2, inequalities, expressions)
  leak.py                   heuristic check that a nudge/hint doesn't give the answer away
api/                        FastAPI app (uvicorn api.main:app)
  main.py                   app factory, /health
  routes/tutor.py           POST /tutor/turn
  schemas.py                request/response models (the reply mirrors the policy's JSON)
  settings.py               config from env vars / .env
tests/                      pytest: API (on fake providers) and answer-check unit tests
evals/
  maths_g6_10_v0.jsonl      42 original Maths questions, grades 6–10, answers verified by SymPy
  behaviour_cases_v0.jsonl  13 behaviour tests (answer begging, worksheet dumps, off-topic,
                            explain-my-way, Bangla, mistakes, exam cheating, wellbeing, ...)
  verify_answers.py         recomputes every dataset answer with SymPy
  run_evals.py              runs the prompt against a model and reports passes/failures
  results/                  one JSONL file per run (raw model output included)
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Commands

```bash
# 1. After adding or editing questions: make sure the dataset's own answers are right
python evals/verify_answers.py evals/maths_g6_10_v0.jsonl

# 2. Test the harness without API calls (the fake model leaks one hint and gets one
#    answer wrong on purpose, so you should see exactly 2 failures)
python evals/run_evals.py --provider mock

# 3. Real run
export ANTHROPIC_API_KEY=...            # or OPENAI_API_KEY with --provider openai
python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5
python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5 --judge   # + rubric grading
python evals/run_evals.py --provider anthropic --model claude-haiku-5-5 --only maths --grades 9 10
python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5 --ids b04 b05 b06
```

Run 3 on every prompt change and every model change. Compare cheap vs strong models: the plan is a
cheaper model for nudges and hints, a stronger one for full solutions, and these numbers decide that.

## API

```bash
pip install -r requirements-dev.txt     # adds pytest + httpx for the tests

# .env (git-ignored) or environment variables
TUTOR_PROVIDER=openai                   # mock (default), anthropic or openai
TUTOR_MODEL=gpt-6.1-terra
OPENAI_API_KEY=...                      # or ANTHROPIC_API_KEY

uvicorn api.main:app --reload           # docs at http://localhost:8000/docs
pytest
```

`POST /tutor/turn` runs one step of the hint ladder:

```json
{"student_message": "Work out 2/3 + 3/4", "grade": 6, "step": "hint", "hints_given": 1,
 "attempts": "none yet", "language": "English", "interests": "football, music",
 "style_request": "none"}
```

It returns `{"reply": {...the policy's JSON...}, "meta": {"provider", "model", "latency_s"}}`.
The requested `step` always wins over the step the model writes, and `final_answer` is
cleared on every step except `solution`. A model error or invalid model output gives a 502.

## Key design decision: the backend controls the hint ladder

The model never decides by itself whether to give the answer. The backend tracks the state of each
question (hints given, attempts) and asks for one step: `nudge`, `hint`, `solution`,
`check_feedback`, `concept_explain` or `explain_my_way`. The model returns JSON with
`reveals_final_answer`, `final_answer`, `objective_tags` and safety `flags`. This makes the
"don't just copy" behaviour enforceable and testable, instead of hoping a long chat prompt holds.

Typical flow for "ask a question":
1. new question → `nudge`
2. student tries or taps "give me a hint" → `check_feedback` or `hint`
3. after a real attempt (or 2 hints) → `solution`, then the `check_question` as practice
4. "explain it differently" at any point → `explain_my_way`

The `solution` step's `final_answer` can be checked by `tutor_core/answer_check.py` in production too
(e.g. re-solve with a second call or SymPy before showing it).

## Reading results

- **Leak checks are heuristic.** They flag answer values that appear in a nudge or hint (ignoring
  numbers already in the question). A flagged hint may be fine; read the raw message in
  `results/*.jsonl` before changing the prompt.
- **Judge scores are a guide.** The judge is also an LLM. Read every judge failure yourself, and
  spot-check passes too. Where you and the judge disagree, fix the rubric.
- **Add every real bug as a test.** When you or a student finds a bad answer in the app, add the
  question to the eval set. Over time that becomes the most valuable part of this repo.

## Next steps

- Grow the Maths set to ~150 questions (more per topic and per grade, both boards, some
  photo-style inputs with messy formatting).
- Add photo inputs: real textbook/worksheet photos (yours or pilot students', with permission).
- Add an answer-verification step to `solution` (second model call or SymPy) and measure how many
  wrong answers it catches.
- Add a science set (Physics first) before launching each science.
