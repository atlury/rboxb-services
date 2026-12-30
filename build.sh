#!/bin/bash
# Construct service packages without reading ambient applet working files.
set -euo pipefail
service_root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
source "$service_root/toolchain.sh"
require_release_bash "$0" "$@"
APPLET_REV=10391f9e7e9ff6be5a4e7b22ef06f21ee5591bc7
PCM='"snd_pcm_open","snd_pcm_set_params","snd_pcm_wait","snd_pcm_writei","snd_pcm_state","snd_pcm_start","snd_pcm_prepare","snd_pcm_delay","snd_pcm_drop","snd_pcm_close"'
network_workers=(rbd-iwarp rbd-rist rbd-quic rbd-homa rbd-time)

stage_policy() {
    local pkg=$1 name=${2#rbd-} arch=$3 ns=$4 column=3 audit=$((0xc000003e))
    local groups=base images=false handoff=false seat=false
    if [[ $arch == arm64 ]]; then column=4; audit=$((0xc00000b7)); fi
    case $name in
        services|seat) groups+=' files child'; images=true; handoff=true
            if [[ $name == seat ]]; then seat=true; fi ;;
        audio) groups+=' files'; images=true ;;
        *) groups+=' net' ;;
    esac
    sed "s/^namespace rb$/namespace $ns/" "$service_root/src/policy.blood" >"$pkg/policy.blood"
    {
        printf 'namespace %s\nconst AUDIT:u64=%s\n' "$ns" "$audit"
        printf 'const LOAD_IMAGES:bool=%s\nconst SEAT_LAUNCHER:bool=%s\nconst HANDOFF:bool=%s\n' "$images" "$seat" "$handoff"
        awk -v column="$column" -v groups=" $groups $name " '
            /^#/ {next}
            NF!=4 {exit 1}
            $1=="abi" {print "const "$2":u64="$column; next}
            index(groups," "$1" ") && $column!="-" {
                if ($column !~ /^[0-9]+$/ || seen[$column]++) exit 1
                numbers=numbers (count++ ? "," : "") $column "u64"
            }
            END {if (count<1 || count>229) exit 1; print "const ALLOWED:[u64;"count"]=["numbers"]"}
        ' "$service_root/src/syscalls.tsv"
    } >"$pkg/arch.blood"
}

stage_service() {
    local pkg=$1 name=$2 arch=$3 repo=${4:-$service_root/../rboxb}
    local ns=rb caps=.Env symbols extra='' module archive
    local src=$service_root/src
    case $arch in
        arm64|aarch64) arch=arm64 ;;
        x86_64) ;;
        *) fail_build "Unsupported worker architecture $arch" ;;
    esac
    case $name in
        rbd-iwarp|rbd-rist|rbd-quic|rbd-homa|rbd-time)
            symbols='"prctl","getuid","geteuid","close_range","clock_gettime","poll","recv","send","shutdown","getentropy"'
            if [[ $name == rbd-time || $name == rbd-quic ]]; then
                for module in signature mlcommon kem identity; do
                    bounded 20 git --no-replace-objects -C "$repo" show "$APPLET_REV:linux/$module.blood" >"$pkg/$module.blood"
                done
            fi
            case $name in
                rbd-time) extra=,Clock; symbols+=',"clock_adjtime","adjtime"' ;;
                rbd-homa) extra=,Homa; symbols+=',"mmap","munmap","memcpy","memmove","sendmsg","recvmsg","setsockopt","close"' ;;
                rbd-quic)
                    archive=${RBD_BLOOD_SOURCE:?Set RBD_BLOOD_SOURCE to the pinned archive}
                    cp "$archive" "$pkg/source.tgz"
                    [[ $(sha_file "$pkg/source.tgz") == "$SOURCE_SHA" ]] || fail_build 'Unexpected Blood source archive'
                    tar -xOf "$pkg/source.tgz" "blood-$BLOOD_REV/std/crypto/aes.blood" >"$pkg/aes.blood"
                    rm "$pkg/source.tgz"
                    replace_once "$pkg/aes.blood" 'namespace std.crypto' 'namespace rb'
                    cp "$src"/net/quic/{types,varint,packet}.blood "$src"/net/{protection,tls}.blood "$pkg/"
                    ;;
            esac
            cp "$src/net/wire.blood" "$src/net/${name#rbd-}.blood" "$pkg/"
            replace_once "$pkg/wire.blood" 'provide { Guard,Io,KeyOS }' "provide { Guard,Io,KeyOS$extra }"
            ;;
        rbd-services|rbd-seat|rbd-audio)
            case $name in
                rbd-services)
                    ns=actions; caps=.Env,.Fs,.Process
                    symbols='"getuid","geteuid","prctl","close_range","fcntl"' ;;
                rbd-seat)
                    ns=seat; caps=.Env,.Fs
                    symbols='"getuid","geteuid","prctl","close_range","dup3","fexecve","getentropy"' ;;
                rbd-audio)
                    caps=.Env
                    symbols=$PCM',"prctl","getuid","geteuid","close_range"'
                    cp "$src/pcm.blood" "$pkg/"
                    ;;
            esac
            symbols+=',"clock_gettime","recv","send"'
            sed "s/namespace rb/namespace $ns/g" "$src/ipc.blood" >"$pkg/ipc.blood"
            module=$ns
            if [[ $ns == rb ]]; then module=audio; fi
            cp "$src/$module.blood" "$pkg/main.blood" ;;
        *) fail_build "Unknown worker $name" ;;
    esac
    stage_policy "$pkg" "$name" "$arch" "$ns"
    symbols+=',"malloc","free"'
    if [[ $name != rbd-homa ]]; then symbols+=',"memcpy"'; fi
    printf 'Package { name:"%s",entry:"%s.main",caps:[%s],ffi:Ffi { symbols:[%s] } }\n' \
        "$ns" "$ns" "$caps" "$symbols" >"$pkg/package.blood"
}

prepare_service() {
    local pkg=$1 report
    stage_service "$@"
    report=$(cd "$pkg" && bounded_child 120 "$compiler" test)
    printf '%s\n' "$report"
    local summary=${report##*$'\n'}
    [[ $summary =~ ^ok\ listed=0\ picked=([1-9][0-9]*)\ executed=([1-9][0-9]*)\ passed=([1-9][0-9]*)\ failed=0\ skipped=0\ refused=0$ &&
       ${BASH_REMATCH[1]} == "${BASH_REMATCH[2]}" && ${BASH_REMATCH[2]} == "${BASH_REMATCH[3]}" ]] || fail_build 'Blood tests incomplete'
}

build_worker() (
    local out=$1 name=$2 tmp
    tmp=$(mktemp -d "$out/.worker.XXXXXXXX")
    trap 'trap "" HUP INT TERM; rm -rf -- "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    prepare_service "$tmp" "$name" x86_64 "${3:-$service_root/../rboxb}"
    (cd "$tmp" && bounded_child 420 "$compiler" build --target x86_64-unknown-linux-gnu --release --opt z -o "$name")
    chmod 755 "$tmp/$name"
    [[ ! -d $out/$name ]] || fail_build "Invalid worker destination $name"
    mv -f "$tmp/$name" "$out/$name"
)

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    umask 077
    trap 'exit 1' HUP INT TERM
    if [[ ${1:-} == --network && $# == 2 ]]; then set -- "$2" --network; fi
    usage='usage: build.sh OUT [--network | --worker NAME] or build.sh --package DIR NAME ARCH REPO'
    if [[ $# == 1 && $1 == --help ]]; then echo "$usage"; exit 0; fi
    if [[ ${1:-} == -* && ${1:-} != --package ]]; then fail_build "$usage"; fi
    if [[ ${1:-} == --package && $# != 5 ]]; then fail_build "$usage"; fi
    if [[ $# == 1 ]]; then workers=(rbd-services rbd-seat)
    elif [[ $# == 2 && $2 == --network ]]; then workers=("${network_workers[@]}")
    elif [[ $# == 3 && $2 == --worker ]]; then workers=("$3")
    elif [[ $# == 5 && $1 == --package ]]; then
        select_compiler
        prepare_service "$2" "$3" "$4" "$5"
        exit
    else fail_build "$usage"; fi
    select_compiler
    mkdir -p -- "$1"
    out=$(cd -- "$1" && pwd -P)
    for name in "${workers[@]}"; do build_worker "$out" "$name" "${RBOXB_ROOT:-$service_root/../rboxb}"; done
fi
