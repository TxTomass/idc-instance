# 运行镜像：Web（gunicorn）+ Celery worker/beat 共用同一个镜像
# 构建：docker compose build
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=ops_sql_instance.settings

WORKDIR /app

# curl 用于健康检查；tzdata 保证 Asia/Shanghai 与 beat 的 00:00 准确
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata \
    && rm -rf /var/lib/apt/lists/*

# 依赖单独一层，改代码不触发重装依赖
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

COPY . /app

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/staticfiles /app/.dev /var/lib/celery/beat \
    && chmod +x /app/docker/entrypoint.sh \
    && chown -R app:app /app /var/lib/celery
USER app

EXPOSE 8000

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "ops_sql_instance.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "3", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
