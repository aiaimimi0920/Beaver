# Only for testing the real exported template in a private, virtual display.
# Build the Wine base first. Neither image contains a project or a game.
FROM beaver-music-test:wine10
USER root
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --no-install-recommends xvfb xdotool x11-apps \
        libgl1-mesa-dri libglx-mesa0 libgl1 fonts-wqy-zenhei netpbm
ENV LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=3
USER 10001:10001
