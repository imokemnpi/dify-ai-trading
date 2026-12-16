FROM fx-analyzer-unified:aitrade28
COPY server.py /app/strategy.py
COPY signals.py /app/signals.py
COPY messages.py /app/messages.py
RUN mkdir -p /data && chown 1000:1000 /data && python -m py_compile /app/strategy.py /app/signals.py /app/messages.py
USER 1000:1000
ENTRYPOINT []
CMD ["python", "-u", "/app/strategy.py"]
