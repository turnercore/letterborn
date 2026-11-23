FROM python:3-slim
WORKDIR /app
# `fly machine exec` does not start in /app.
ENV PYTHONPATH=/app
COPY control/requirements.txt control/
RUN pip install --no-cache-dir -r control/requirements.txt
COPY control control
COPY sprite sprite
# The version is a hash of the code, so it changes exactly when the code does.
RUN find control sprite -type f | LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -c1-12 > VERSION
USER nobody
CMD ["python", "-m", "control", "web"]
