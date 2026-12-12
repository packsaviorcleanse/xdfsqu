# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
FROM python:3.11-slim
ENV TZ=Asia/Shanghai PYTHONUNBUFFERED=1
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir flask waitress pandas requests baostock pydantic-settings python-dotenv rich
COPY . .
EXPOSE 5188
CMD ["python", "web_app.py"]
