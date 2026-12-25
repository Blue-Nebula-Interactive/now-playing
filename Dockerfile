FROM python:3.13-alpine
# the one dependency: a WebSocket client for Music Assistant's audio feed
RUN pip install --no-cache-dir websockets
