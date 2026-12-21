FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY releasewatch releasewatch
COPY data data
RUN mkdir /state && chown 65534:65534 /state
USER 65534:65534
ENV RELEASEWATCH_DB=/state/releasewatch.sqlite3
EXPOSE 8080
CMD ["python","-m","uvicorn","releasewatch.api:app","--host","0.0.0.0","--port","8080"]
