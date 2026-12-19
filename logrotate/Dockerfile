FROM alpine:3.20
RUN apk add --no-cache logrotate tzdata
COPY mailpoint.conf /etc/logrotate.d/mailpoint
CMD ["sh", "-ec", "while true; do logrotate /etc/logrotate.d/mailpoint; sleep 3600; done"]
