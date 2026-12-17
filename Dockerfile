FROM fx-analyzer-unified:aitrade28
COPY server.py /app/strategy.py
COPY signals.py /app/signals.py
COPY messages.py orders.py reviews.py meetings.py daily.py page.py positions.py indicators.py page.html /app/
RUN mkdir -p /data && chown 1000:1000 /data && python -m py_compile /app/strategy.py /app/signals.py /app/messages.py /app/orders.py /app/reviews.py /app/meetings.py /app/daily.py /app/page.py /app/positions.py /app/indicators.py
USER 1000:1000
ENTRYPOINT []
CMD ["python", "-u", "/app/strategy.py"]
