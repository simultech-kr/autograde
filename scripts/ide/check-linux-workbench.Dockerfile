# Build with no host files in the context:
# docker build --platform linux/amd64 --iidfile /tmp/autograde-x11.id - < scripts/ide/check-linux-workbench.Dockerfile
# Use the image ID with check-linux-workbench-container.py. Never run student code in this image.
FROM ubuntu:24.04
RUN apt-get -o Acquire::Retries=1 -o Acquire::Languages=none update \
 && DEBIAN_FRONTEND=noninteractive apt-get -y --no-install-recommends install \
      xvfb libatomic1 xauth libgtk-3-0t64 libasound2t64 libnss3 libxss1 libgbm1 libxshmfence1 \
      libxkbcommon0 libdrm2 libx11-xcb1 libxcomposite1 libxdamage1 libxrandr2 libxfixes3 \
      libatk-bridge2.0-0t64 libatspi2.0-0t64 libxext6 dbus-x11 libsecret-1-0 libnotify4 fonts-dejavu-core \
 && rm -r /var/lib/apt/lists/*
USER ubuntu
ENV HOME=/home/ubuntu
