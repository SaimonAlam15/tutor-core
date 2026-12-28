# syntax=docker/dockerfile:1
# The final image is the whole app: the API plus the built PWA, which FastAPI serves at /app/.
# For local work docker-compose.yml runs the `api` and `web-dev` stages with your code mounted.
# Packages are installed before the code is copied in, so a code change never reinstalls them.

# --- the PWA's source and packages (local: the Vite dev server)
FROM node:22-slim AS web-dev
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY web ./
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

# --- the built PWA (web/dist)
FROM web-dev AS web
RUN npm run build

# --- Python packages (/app/.venv)
FROM python:3.12-slim AS packages
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

# --- the API: no Node, uv or build caches
FROM python:3.12-slim AS api
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --no-create-home tutor
WORKDIR /app
# The app only reads these files, so they stay owned by root. Don't add a `chown -R` here: it
# would copy every package into a new layer on each code change.
COPY --from=packages /app/.venv ./.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY prompts ./prompts
COPY tutor_core ./tutor_core
COPY app ./app
USER tutor
EXPOSE 8000
# Run `alembic upgrade head` before this when deploying (docker-compose.yml does it locally).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# --- the whole app, for hosting
FROM api
COPY --from=web /web/dist ./web/dist
