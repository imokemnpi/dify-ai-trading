FROM fx-analyzer-unified:aitrade28
COPY server.py /app/strategy.py
RUN mkdir -p /data && chown 1000:1000 /data && python -m py_compile /app/strategy.py
USER 1000:1000
ENTRYPOINT []
CMD ["python", "-u", "/app/strategy.py"]
