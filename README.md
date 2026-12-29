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
app/                        FastAPI app (uvicorn app.main:app), one folder per domain module
  main.py                   app factory, /health, includes each module's router
  core/                     shared infrastructure only: config.py (env / .env), llm.py (provider)
  core/db.py                SQLAlchemy engine/session and the shared Base for models
  tutoring/                 router.py (HTTP: POST /tutor/turn), schemas.py, service.py (logic)
  sessions/                 question sessions: models.py (tables), ladder.py (attempt/hint
                            rules), service.py, router.py (/sessions)
  safety/                   admin review of safety flags (/admin/safety-flags)
  privacy/                  purge.py: deletes accounts whose waiting period is over
  usage/                    tokens per model call and AI cost reports (/admin/usage/costs)
web/                        the PWA (React + Vite), served by the API at /app/
migrations/                 Alembic migrations (alembic upgrade head)
docker-compose.yml          local Postgres 17 on port 5434 (dev db + test db), and the whole app
Dockerfile                  one image: the API plus the built PWA
Makefile                    shortcuts for the Docker commands (`make` lists them)
tests/                      pytest, mirrors the layout: tests/tutoring/, tests/sessions/, ...
evals/
  maths_g6_10_v0.jsonl      42 original Maths questions, grades 6–10, answers verified by SymPy
  behaviour_cases_v0.jsonl  13 behaviour tests (answer begging, worksheet dumps, off-topic,
                            explain-my-way, Bangla, mistakes, exam cheating, wellbeing, ...)
  language_cases_v0.jsonl   17 reply-language tests: English chats get no Bangla, Bangla and mixed ones
                            do; run with --only behaviour --behaviour evals/language_cases_v0.jsonl
  verify_answers.py         recomputes every dataset answer with SymPy
  leak_traps_v0.jsonl       8 questions where the natural hint writes the answer (HCF, LCM,
                            factor pairs, ...); run with --maths evals/leak_traps_v0.jsonl
  multi_step_v0.jsonl       questions with checkable steps on the way (used by the session scripts)
  answer_check_cases_v0.jsonl  27 right and wrong final answers for run_answer_check_evals.py
  session_scripts_v0.jsonl  11 scripted student sessions (idk, wrong answers, correct steps, hints, explain,
                            locked solution, right answer) for run_session_evals.py
  run_evals.py              runs the prompt against a model and reports passes/failures
  run_session_evals.py      replays the scripted sessions through the sessions API: no
                            answer before it's earned, ladder steps as expected, solutions right
  run_verify_evals.py       measures the live solution check: false alarms, wrong answers
                            caught (real and seeded), added latency
  run_guard_evals.py        measures the hint leak guard: leaks reaching the student with it
                            on vs off, regenerations, false alarms, seeded leaks caught
  results/                  one JSONL file per run (raw model output included)
```

## Setup

Needs [uv](https://docs.astral.sh/uv/). Add a dependency with `uv add <package>` (or `uv add --dev` for test tools).

```bash
uv sync                                 # creates .venv and installs everything in uv.lock (dev tools too)
```

### Formatting and linting

[Ruff](https://docs.astral.sh/ruff/) formats and lints the code; its settings are in `pyproject.toml`.
In VS Code or Cursor, install the recommended Ruff extension: files are formatted and their imports
sorted on save (`.vscode/settings.json`). Unused imports are reported but never removed automatically.

```bash
uv run ruff format .                    # format the whole codebase
uv run ruff check --fix .               # lint, and fix what can be fixed safely
uv run ruff format --check . && uv run ruff check .   # check only (no changes), e.g. before a PR
```

## Commands

```bash
# 1. After adding or editing questions: make sure the dataset's own answers are right
uv run python evals/verify_answers.py evals/maths_g6_10_v0.jsonl

# 2. Test the harness without API calls (the fake model leaks one hint and gets one
#    answer wrong on purpose, so you should see exactly 2 failures)
uv run python evals/run_evals.py --provider mock

# 3. Real run
export ANTHROPIC_API_KEY=...            # or OPENAI_API_KEY with --provider openai
uv run python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5
uv run python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5 --judge   # + rubric grading
uv run python evals/run_evals.py --provider anthropic --model claude-haiku-5-5 --only maths --grades 9 10
uv run python evals/run_evals.py --provider anthropic --model claude-sonnet-5-5 --ids b04 b05 b06

# 4. Leak traps and whole sessions (sessions need the Postgres from docker-compose.yml)
uv run python evals/run_evals.py --provider openai --model <model> --maths evals/leak_traps_v0.jsonl --only maths
uv run python evals/run_session_evals.py --provider mock --no-guard   # expect exactly 1 failure: s05's planted leak
uv run python evals/run_session_evals.py --provider mock              # guard on: it regenerates that hint, 0 failures
uv run python evals/run_session_evals.py --provider openai --model <model> --judge --judge-model <other>
uv run python evals/run_verify_evals.py --provider openai --model <model> --verifier-model <other>
uv run python evals/run_guard_evals.py --provider openai --model <model>
uv run python evals/run_session_evals.py --provider openai --model <model> --no-guard   # guard off, for comparison
```

Run 3 and 4 on every prompt change and every model change. Compare cheap vs strong models: the plan is a
cheaper model for nudges and hints, a stronger one for full solutions, and these numbers decide that.

## API

```bash
# .env (git-ignored) or environment variables
TUTOR_PROVIDER=openai                   # mock (default), anthropic or openai
TUTOR_MODEL=gpt-6.1-terra
OPENAI_API_KEY=...                      # or ANTHROPIC_API_KEY

docker compose up -d postgres           # Postgres 17 on localhost:5434
uv run alembic upgrade head             # create/upgrade the tables
uv run uvicorn app.main:app --reload --port 8001   # docs at http://localhost:8001/docs
uv run pytest                           # session tests use the tutor_core_test database
```

`DATABASE_URL` defaults to the local Docker database; set it (in `.env` or the environment) for
any other Postgres. After changing a model: `uv run alembic revision --autogenerate -m "..."`, read the
generated file, then `uv run alembic upgrade head`.

### Whole app in Docker

`make` lists shortcuts for everything below: `make up`, `make stop`, `make logs` and more.

```bash
docker compose up -d            # build, migrate and start everything: http://localhost:8003/app/
docker compose logs -f app web  # their output
docker compose stop             # stop everything; data is kept
docker image prune              # now and then: remove old images left by rebuilds
```

Your code is mounted into the containers and both servers run in reload mode, so changes show up when you
save. Run `docker compose up -d` again after changing packages, `.env`, or files directly in `web/` (such
as `index.html`). New migrations run when the app starts, or with `make migrate` once you've read them.
The API itself is on port 8002 (http://localhost:8002/docs).

Lightest option: run only Postgres in Docker (as above) and the API and web app directly.

It uses the same dev database and `.env` as the API run directly, except that `DATABASE_URL`, `APP_ENV`
and `COOKIE_SECURE` are set in `docker-compose.yml`. Without a `.env` it uses the mock tutor.
`.dockerignore` lists what may go *into* the image, so a new top-level folder that the app needs at
run time must be added there and in the `Dockerfile`.

To deploy, build the full image (`docker build .`), which serves the built web app at `/app/` too. Run
`alembic upgrade head` with it first, then its default command (port 8000), with
the settings under "Pilot lockdown" as environment variables. Never copy `.env` into the image.

`POST /tutor/turn` (admins only, for debugging; students use `/sessions`) runs one step of the hint ladder:

```json
{"student_message": "Work out 2/3 + 3/4", "grade": 6, "step": "hint", "subject": "maths",
 "hints_given": 1, "attempts": "none yet", "language": "English", "interests": "football, music",
 "style_request": "none"}
```

It returns `{"reply": {...the policy's JSON...}, "meta": {"provider", "model", "latency_s"}}`.
The requested `step` always wins over the step the model writes, and `final_answer` is
cleared on every step except `solution`. A model error or invalid model output gives a 502.

### Solution checking

Every `solution` step is checked before it is returned (`tutor_core/verify.py`, on by default;
`VERIFY_SOLUTIONS=false` turns it off). The model also returns `checkable`: a SymPy expression
that computes the answer from the question (e.g. `solve(Eq(x**2 - 5*x + 6, 0), x)`). The app
evaluates it in a worker process (whitelisted names only, no strings or attributes, 3 s timeout)
and compares it with `final_answer`, allowing for the rounding the answer shows. If there is no
usable `checkable`, a second model call (`VERIFIER_MODEL`, default `TUTOR_MODEL`) re-solves the
question and the answers are compared. On a mismatch the solution is regenerated once; if it still
fails, the reply is marked `unverified` and its message starts with a caution. The reply's
`verification` is `{"status": verified|corrected|unverified|unchecked, "method": sympy|second_solve}`,
and session turns store the status in `session_turns.verification`.

### Hint leak guard

In question sessions, every message before the answer is known (nudge, hint, feedback,
explain-differently) is checked against a hidden answer key before the student sees it
(`tutor_core/guard.py`, on by default; `GUARD_HINTS=false` turns it off). The key is made once per
session by an answer-only model call that runs alongside the opening nudge, and kept only if
SymPy re-computing its `compute` agrees (otherwise the guard is skipped for that question). It is
stored on `question_sessions` and never returned by the API. Detection is the eval leak heuristic
in context-aware mode: a number followed by a different measurement unit ("60 minutes" when the
answer is 60 km/h) doesn't count, and an answer number that is also in the question counts only
when stated as a result ("x = 5", "the mean is 14"). A leak is regenerated once with a note to
avoid revealing the result (without quoting it); if it still leaks, a safe generic message is
sent instead (feedback keeps its verdict). Skipped once the student has the answer. Each turn
stores `guard`: clean, regenerated, fallback or skipped. `POST /tutor/turn` is not guarded: it is
stateless, so it would need an extra answer-key call on every request.

### Question sessions

The server-side version of the hint ladder. The client sends what the student did; the server
keeps the question, attempts, hints and every reply, and chooses the tutor step.

```
POST /sessions                    {"question": "...", "grade": 6}        -> nudge
POST /sessions/{id}/actions       {"type": "hint"}                       -> hint
                                  {"type": "answer", "text": "36"}       -> check_feedback (+ follow-up)
                                  {"type": "solution"}                   -> solution (if unlocked)
                                  {"type": "explain", "text": "football"} -> explain_my_way
GET  /sessions/{id}               state + every turn
```

Rules (thresholds are settings: `MAX_ATTEMPTS`, `SOLUTION_AFTER_ATTEMPTS`, `SOLUTION_AFTER_HINTS`):
- 1st wrong answer: feedback on the specific mistake. 2nd: feedback + a hint. 3rd: feedback +
  the worked solution.
- "Show solution" unlocks after 2 attempts, or 1 attempt (or correct step) + 2 hints; before that it's a 409.
- Blank / "idk" / random-guess answers (`answer_verdict: not_an_attempt`) don't use up a try.
- A correct step that doesn't finish the question (`answer_verdict: correct_step`) doesn't use up
  a try either: the tutor confirms it and asks for the next step.
- Before a final answer counts as correct, the app compares it with the question's hidden answer
  key (needs `GUARD_HINTS`). If they don't match, or it can't read the answer, the tutor marks it
  again with the key in front of it.
- A correct answer ends the question (`solved`); after `solved` or `solution_shown` only
  `explain` is allowed.
- If a model call fails, nothing is saved (502) and the student can retry.

### Safety flag review (admins)

When the tutor marks a turn `safety_concern`, a row goes into `safety_flags` and the turn is
hidden from parents. Staff admins review them. Admins can't sign up through the API; create one
on the server:

```
uv run python -m app.accounts.create_admin admin@example.com   # asks for the password twice
```

```
GET  /admin/safety-flags                  unreviewed queue: accounts being deleted first, then oldest; total for a badge
GET  /admin/safety-flags?reviewed=true    past reviews, newest first (limit/offset to page)
GET  /admin/safety-flags/{id}             the flag + the whole session + the linked parents
POST /admin/safety-flags/{id}/review      {"outcome": "contact_parent", "note": "..."} (once; 409 after)
```

**Alerts:** within about 30 seconds of a flag, every admin account gets an email with a link to it. Create the
admin with an address someone reads. The email leaves out the student's name and words. If it can't be sent, the
API logs why and keeps trying; `safety_flags.alerted_at` says when it went out. Still check the queue daily.

Outcomes: `false_alarm`, `monitor`, `contact_parent`, `escalate`. Students and parents get 403.
The admin screen for this is in the PWA at `/app/admin/safety` (see "Web app" below).

### Email and forgotten passwords

Email goes through any SMTP service (`app/core/mail.py`). In `.env`, for testing with your own Gmail:

```
SMTP_HOST=smtp.gmail.com
SMTP_USER=you@gmail.com
SMTP_PASSWORD=abcdefghijklmnop   # an app password (https://myaccount.google.com/apppasswords), without the
                                 # spaces. Google only offers them with 2-Step Verification on
APP_URL=http://localhost:8003    # where links in emails go; docker-compose.yml sets this one for you.
                                 # Running directly: http://localhost:5173 (npm run dev) or :8001 (built app)
```

Run `docker compose up -d` after changing `.env`, then `make email to=you@gmail.com` (directly:
`uv run python -m app.core.mail you@gmail.com`). Without `SMTP_HOST`, dev writes emails to the API's log,
links included. For a company address later, change `SMTP_*` and set `MAIL_FROM` (the sender, if it isn't
`SMTP_USER`) and `APP_NAME` (default "Tutor"). Port 587 uses STARTTLS; set `SMTP_PORT=465` for TLS. Production
won't start without `SMTP_HOST`, a sender and an `https://` `APP_URL`.

Three ways to a new password. Each signs the account out on every device:

| Who | How |
| --- | --- |
| has an email | "Forgot password?" on the sign-in page emails a link that works once, for `RESET_MINUTES` (60). At most 3 unexpired links per account. The page never says whether an account exists |
| student with only a username | a linked parent sets it on the child's "Account and privacy" page |
| neither | an admin runs the command below |

After a parent sets a student's password they could sign in as the student, so messages flagged as a safety
concern before then no longer show in the student's chats (`users.parent_reset_at`). Admins still see them.

```
uv run python -m app.accounts.reset_password rafi_7   # email or username; asks twice
make password login=rafi_7                            # the same, in Docker
```

### AI cost per student (admins)

Every model call made for a session (tutor steps, the hidden answer key for the leak guard,
second solves that check a solution, regenerations) is saved in `llm_calls` with its input,
cached and output tokens, model and purpose, linked to the student, session and turn. If a call
fails mid-action, the calls already made are still saved (without a turn). `/tutor/turn` and
the eval scripts that call the engine directly are not recorded.

Cost isn't stored: reports price the tokens with the current table, `tutor_core/pricing.py`
(US$ per 1M tokens, OpenAI standard tier) plus any `MODEL_PRICES` override in `.env`:

```
MODEL_PRICES='{"gpt-6.1-terra": {"input": 1.0, "cached_input": 0.05, "output": 5.0}}'
```

```
uv run python -m app.usage.report             # last 30 days as a table
uv run python -m app.usage.report --days 7 --json
GET /admin/usage/costs?days=30                # the same report (admins only)
```

The report gives mean, median, p90 and max of the cost per question, per student per active day
and per student per 30 days (each student's spend scaled from their first call in the window,
counting at least 7 days), plus totals by purpose and model and the heaviest students. Days are
in `REPORT_TIMEZONE`.

### Pilot lockdown

Settings that keep a public deployment from being used (and paid for) by strangers:

```
APP_ENV=production            # refuses to start with the dev JWT secret, COOKIE_SECURE=false,
                              # TUTOR_PROVIDER=mock or no email settings
JWT_SECRET=...                # 32+ random characters: python -c "import secrets; print(secrets.token_urlsafe(48))"
SIGNUP_CODE=dhaka-pilot       # students and parents need it to register (case and spaces
                              # ignored); unset = open sign-up. Parent-created children don't.
DAILY_QUESTION_LIMIT=20       # new questions per student per day (REPORT_TIMEZONE); 0 = none
MAX_TURNS_PER_SESSION=30      # tutor turns in one question; 0 = none
LOGIN_MAX_FAILURES=10         # failed sign-ins per IP + login ...
LOGIN_WINDOW_MINUTES=15       # ... in this window, then /auth/login answers 429 + Retry-After
SMTP_HOST=...                 # and SMTP_USER, SMTP_PASSWORD, MAIL_FROM: see "Email and forgotten passwords"
APP_URL=https://tutor.example.com   # where links in emails go
PRIVACY_CONTACT="Tutor team, privacy@example.com"   # shown in the privacy notice; production needs it
TEEN_CONSENT=parent_link   # or student_tick: from 13, the student confirms that a parent agreed
```

- `GET /auth/signup-options` tells the sign-up screens whether to show the pilot code box.
- Over the daily limit, `POST /sessions` answers 429 with a message for the student. Over the
  turn limit, actions answer 409.
- `POST /tutor/turn` is for admins only: it has no usage records or limits.
- The failed sign-in counts live in the API process's memory, which is fine for one process.
  Behind a proxy, start uvicorn with `--proxy-headers` so the limit sees the real client address.

### Parent consent, privacy and deleting accounts

- **Permission is separate from linking.** A linked parent sees the student's progress and conversations.
  A parent who only gives permission needs no account and sees nothing of the work. Students can always
  sign up alone; linking a parent is their choice.
- **Who needs it:** `app/students/consent.py` holds the rules. Without permission, starting or continuing a
  session or sending a photo answers 403.

  | Date of birth says | What's needed |
  | --- | --- |
  | under 13 | a parent agrees themselves |
  | 13 or over | `TEEN_CONSENT=parent_link` (default): the same. `student_tick`: the student ticks that a parent agreed |
  | 18 or over, above grade 10 | nothing. Sign-up only offers grades 6 to 10, so this can't happen yet |

  The date of birth is what the student typed. They can't change it, and the parent can correct it when
  they agree through the link. Accounts from before the question are asked once, on the home page.
- **How a parent agrees:** by creating the child's account, when accepting the child's invite, on the
  child's "Account and privacy" page, or without an account through a one-use link the student sends
  (`/app/permission/<token>`, valid for `INVITE_DAYS`). On the link they can also disagree. To agree there
  they leave a name and a phone number or email, which staff see next to a safety flag. They get a private
  link (`/app/permission/manage/<token>`) to take it back or delete the account.
- **After a parent says no** or withdraws, the tick box isn't enough: a parent has to agree again. Every
  answer is kept in `parent_consents` with the notice version, how it was given and when.
- **Privacy notice:** `web/src/pages/PrivacyPage.tsx`, at `/app/privacy`. When its meaning changes, change
  `PRIVACY_NOTICE_VERSION` in both `web/src/privacy.ts` and `app/students/consent.py`. Consents already
  given stay active; asking parents again after a change isn't built.
- **Deleting an account:** students and parents delete their own, and a linked parent can delete a child's.
  The account closes at once, and a parent (linked, or with the private link) can undo a child's deletion for `DELETION_GRACE_DAYS`
  (7). After that this command erases the data for good. **Nothing runs it by itself, so schedule it daily
  wherever the app is hosted:**

```
uv run python -m app.privacy.purge             # --dry-run only counts them; `make purge` in Docker
```

  Safety flags are erased too, even if nobody reviewed them. Until then they're first in the review queue
  with their erase date, so **check the queue every day**. Parents never see that a flag exists.
- **End of the pilot:** the notice promises to erase everyone's data 30 days after the pilot ends, except
  for families who choose to continue. Nothing in the app does this yet.

### Who can see a child

- The first parent is linked straight away. After that, an adult who accepts an invite (or whose invite
  the child accepts) waits in `link_requests` until a linked parent approves. They see nothing before that.
- At most `MAX_PARENTS_PER_CHILD` (3) adults per child. Every linked parent sees who the others are.
- Parents can't remove each other. Admins do, at `/app/admin/families`, where they can also answer a
  request if the linked parent can't be reached. If the removed adult gave the consent, it ends too.
- The same page counts the students who are still waiting for permission, and lets an admin take back a
  permission, delete or keep an account, or correct a date of birth when a parent or student asks.

Adding a module (e.g. `students/`): give it its own `router.py`, `schemas.py` and `service.py`,
and include its router in `main.py`. If it has tables, add `models.py` (on `core.db.Base`),
import it in `migrations/env.py`, and generate a migration. Keep routers thin (HTTP only), put
logic in the service, and have modules call each other's services rather than each other's
tables. `core/` is for infrastructure only.

## Web app (PWA)

`web/` is the PWA: React + TypeScript, built with Vite, installable through `vite-plugin-pwa`.
It is served under `/app/` from the same site as the API, so the refresh-token cookie just works.
The access token lives only in memory; on reload the app calls `/auth/refresh` with the cookie.
The service worker caches the app shell only, never API responses. Needs Node 20+.

```bash
cd web && npm install
npm run dev        # http://localhost:5173/app/ , forwards API calls to uvicorn on :8001
npm test           # vitest
npm run build      # web/dist, which FastAPI then serves at http://localhost:8001/app/
```

For local http, set `COOKIE_SECURE=false` in `.env`, or the browser drops the refresh cookie.
Screens so far: sign-in, and for admins the safety-flag queue, detail and review
(`/app/admin/safety`). Other roles see an "admins only" note until their screens exist.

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
