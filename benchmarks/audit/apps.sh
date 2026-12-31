#!/bin/sh
# Run against archived sibling inputs in a private directory.
set -eu
root=$1
python=$2
repo=$PWD
out="$repo/benchmarks/audit/results"
prefix=${3:-}
if [ ! -d "$root/game/src" ]; then
    mkdir -p "$root/bamboo" "$root/game" "$root/home"
    git -C ../ocotillo-bamboo archive c4aa628 src benchmarks | tar -x -C "$root/bamboo"
    git -C ../walk-west archive 84c9966 src uv.lock | tar -x -C "$root/game"
    for texture in grass rock; do
        git -C ../walk-west show "84c9966:assets/textures/$texture.png" > "$root/game/$texture.png"
    done
fi
export HOME="$root/home" XDG_CACHE_HOME="$root/home/cache"
export PYTHONPATH="$repo:$root/bamboo/src:$root/deps" PYTHONDONTWRITEBYTECODE=1
cd "$root/game"
for mode in default escape; do
    set --
    if [ "$mode" = escape ]; then set -- --escape-only; fi
    for name in dispatch mesh; do
        file="$repo/benchmarks/audit/mesh.scm"
        if [ "$name" = dispatch ]; then file="$root/bamboo/benchmarks/dispatch.scm"; fi
        "$python" -m ocotillo "$@" --library-path "$root/bamboo/src/ocotillo_bamboo/scheme" \
            --library-path "$root/game/src" --build-dir "$root/game/.scheme-build" "$file" \
            > "$out/$prefix$name-$mode.txt"
    done
done
