ARG BUILD_FROM
FROM $BUILD_FROM

RUN apk add --no-cache \
    python3 py3-requests py3-beautifulsoup4 py3-jinja2 py3-paho-mqtt \
    tesseract-ocr tesseract-ocr-data-ita tzdata

WORKDIR /app

COPY src ./src
COPY run.sh ./

RUN chmod a+x /app/run.sh

CMD ["/app/run.sh"]
