#!/usr/bin/env bash
# Inputs are inspected before use. Neither Node nor package scripts execute here.
set -euo pipefail
umask 077
work=${1:?Supply a new working directory or a directory without runtime/}
image='ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2'
mkdir -p "$work"
mkdir "$work/runtime"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
for cpu in arm64 amd64; do
    case "$cpu" in
        arm64)
            arch=arm64
            node_sha=445cbe20f8dd106dabd470c81bcb0f7758684dac81dc2b68dffcb8af6de927b5
            deb_sha=35d7ecdc48adf16588aaff2e502e1ad524adc122bdeb2a77671582b33f6ef5e6
            ;;
        amd64)
            arch=x64
            node_sha=1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd
            deb_sha=a03c174318368723a3fe1d0425af58f823e87faf8a34570f098c18314317adf3
            ;;
    esac
    folder="$work/runtime/ubuntu-$cpu"
    mkdir "$folder"
    package=node-v26.15.1-linux-$arch
    if [ -n "${NODE_ARCHIVES:-}" ]; then
        cp "$NODE_ARCHIVES/$package.tar.gz" "$stage/node.tar.gz"
    else
        curl -q -fsSL --proto '=https' --proto-redir '=https' --max-time 180 --max-filesize 70000000 \
            "https://nodejs.org/dist/v26.15.1/$package.tar.gz" -o "$stage/node.tar.gz"
    fi
    (cd "$stage"; printf '%s  node.tar.gz\n' "$node_sha" | shasum -a 256 -c -)
    tar xzOf "$stage/node.tar.gz" "$package/bin/node" > "$folder/node"
    docker run --pull never --rm --platform "linux/$cpu" "$image" bash -ec '
        cd /tmp
        sed -i "s/^Components:.*/Components: main/" /etc/apt/sources.list.d/ubuntu.sources
        apt-get -o Acquire::Retries=1 -o Acquire::http::Timeout=20 -o Acquire::AllowInsecureRepositories=false \
            -o APT::Get::AllowUnauthenticated=false -o APT::Update::Error-Mode=any update -qq >&2
        apt-get -o APT::Get::AllowUnauthenticated=false download libatomic1=14.2.0-4ubuntu2~24.04.2 >&2
        printf "%s  %s\n" "$1" libatomic*.deb | sha256sum -c - >&2
        dpkg-deb -x libatomic*.deb deps
        cat deps/usr/lib/*/libatomic.so.1
    ' prep "$deb_sha" > "$folder/libatomic.so.1"
done
