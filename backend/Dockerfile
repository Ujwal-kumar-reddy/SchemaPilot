FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY pyproject.toml .
COPY app ./app
COPY alembic.ini .
COPY migrations ./migrations
ARG INSTALL_ML_RUNTIME=true
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install 'pip==26.3.1' && \
    case "$INSTALL_ML_RUNTIME" in \
        true) pip install '.[ml-runtime]' ;; \
        false) pip install . ;; \
        *) exit 2 ;; \
    esac && useradd --uid 10001 --create-home appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
