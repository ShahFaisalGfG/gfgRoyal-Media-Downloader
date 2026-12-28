#!/bin/sh
# Run the tests in the container (scripts/linux/Dockerfile) as an ordinary user, with the ad blocker's engine
# and the Browser's sandbox, which needs the two options:
#   docker run --rm --cap-add SYS_ADMIN --security-opt apparmor=unconfined \
#       -v "$PWD:/src" gfgmd-linux sh scripts/linux/test.sh [PYTEST ARGUMENTS]
set -eu
mkdir /home/tester/src
cd /src
tar cf - --exclude=./.git --exclude=./.venv --exclude=./build --exclude=./dist --exclude=node_modules --exclude=__pycache__ \
    --exclude=./android/build --exclude=./android/app/build --exclude=./android/blocker/target . | tar xf - -C /home/tester/src
cd /home/tester/src
install -Dm644 /opt/libblocker.so gfgmd/assets/blocker/libblocker.so
mkdir -p companion/.output
cp -r /opt/extension companion/.output/chrome-mv3
chown -R tester:tester /home/tester
exec runuser -u tester -- env HOME=/home/tester QT_QPA_PLATFORM=offscreen \
    dbus-run-session -- python3 -m pytest -q -p no:cacheprovider "$@"
