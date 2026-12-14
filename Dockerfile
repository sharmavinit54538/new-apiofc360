FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/p2
COPY pyproject.toml ./
COPY payroll ./payroll
COPY iam ./iam
COPY workforce ./workforce
COPY hros ./hros
RUN pip install --no-cache-dir . && useradd --create-home --uid 10001 payroll
COPY alembic.ini ./
COPY alembic ./alembic
USER payroll
EXPOSE 8102
CMD ["uvicorn","payroll.api:app","--host","0.0.0.0","--port","8102"]
