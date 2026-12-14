FROM node:22-alpine AS ui-builder
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY sandbox_app/ ./sandbox_app/
COPY agent_platform/ ./agent_platform/
COPY evals/ ./evals/
COPY scripts/ ./scripts/
COPY --from=ui-builder /ui/dist ./frontend/dist
EXPOSE 8000
CMD ["uvicorn", "agent_platform.main:app", "--host", "0.0.0.0", "--port", "8000"]
