# One image recipe for every Python component. COMPONENT selects which code
# is copied, so each container holds only its own code plus common/.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG COMPONENT
COPY common ./common
COPY ${COMPONENT} ./${COMPONENT}
ENV PYTHONUNBUFFERED=1
