FROM python:3.13 AS builder
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


FROM python:3.13-slim 
ENV PATH="/opt/venv/bin:$PATH"
COPY --from=builder /opt/venv /opt/venv
RUN useradd -m -u 1005 appuser
WORKDIR /app
COPY app.py .
RUN chown -R appuser:appuser /app


USER appuser
EXPOSE 5000
CMD ["python", "app.py"]
