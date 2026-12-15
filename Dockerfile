FROM python:3.12-slim

WORKDIR /app
ENV PYTHONPATH=/app/src

COPY src/ /app/src/

ENTRYPOINT ["python", "-m", "flow_auditor"]
CMD ["/data/in", "/data/out"]
