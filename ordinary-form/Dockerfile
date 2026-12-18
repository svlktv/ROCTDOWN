FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY onec_mcp_toolkit_proxy/ ./onec_mcp_toolkit_proxy/
ENV LOG_LEVEL=WARNING RESPONSE_FORMAT=json
EXPOSE 6003
CMD ["python", "-m", "uvicorn", "onec_mcp_toolkit_proxy.ordinary:app", "--host", "0.0.0.0", "--port", "6003", "--log-level", "warning", "--no-access-log", "--no-proxy-headers"]
