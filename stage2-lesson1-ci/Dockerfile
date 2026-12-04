FROM python:3.13-slim AS builder
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.13-slim 
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
RUN useradd -m -u 1009 appuser
WORKDIR /app
COPY app.py .
RUN chown -R appuser:appuser /app

USER appuser
EXPOSE 5000
CMD [ "python", "app.py" ]











