#!/bin/bash
# The suite owns the disposable trees. A controller receives its private
# SOCK_SEQPACKET endpoint on fd 3 and keeps it across all requests for a role.
set -euo pipefail
umask 077
source "$(dirname "$0")/../toolchain.sh"
zpk() {
    local rc
    if bounded 60 "$RBD_ROOT/rboxb/zpk" "$@" >"$RBD_TMP/z.out" 2>"$RBD_TMP/z.err" 3<&-; then
        return
    else
        rc=$?
        printf 'zpk failed (%d) %s\n' "$rc" "$*" >&2
        head -c 120 "$RBD_TMP/z.err" >&2
        head -c 150 "$RBD_TMP/z.out" >&2
        exit "$rc"
    fi
}
setup_updates() {
    local version apk idx=repo/APKINDEX.tar.gz
    mkdir tree repo pkg keys authority
    zpk keygen -f keys/root
    zpk keygen -f keys/release
    cp keys/release.pub release.pub
    zpk trust init authority keys/root.pub
    for version in 1 2; do
        printf '%s' "$version" >pkg/value
        printf 'pkgname = example\npkgver = %s-r0\narch = noarch\n' "$version" >header
        apk=repo/example-$version-r0.apk
        zpk mkpkg --root pkg -o "$apk" header
        zpk sign --sign-key keys/release --key release.pub "$apk"
        if [[ $version == 1 ]]; then
            zpk --key release.pub index -o repo/start "$apk"
            zpk sign --sign-key keys/release --key release.pub --index repo/start
            zpk --root tree --key release.pub -X repo/start add example
        fi
    done
    zpk --key release.pub index -o "$idx" "$apk"
    zpk sign --sign-key keys/release --key release.pub --index "$idx"
    zpk trust issue keys/root keys/root.pub 1 "$(( $(date +%s) + 600 ))" release.pub "$idx" ticket
    zpk trust accept authority ticket
    rm -rf keys
}
file_keys() {
    bounded 10 "$RBD_ROOT/rboxb/rb-seal" keygen File.key 3<&-
    bounded 10 "$RBD_ROOT/rboxb/rb-seal" public File.key Peer.pub 3<&-
}
request() {
    "$RBD_TEST_DRIVER" request "$@" >"$RBD_TMP/reply"
    reply=$(cat "$RBD_TMP/reply")
}
exact_reply() {
    request "$1"
    printf '%s' "$2" | cmp - "$RBD_TMP/reply"
}
refused() {
    request "$1"
    [[ $reply == Error* ]]
}
packages() {
    local plan rollback
    setup_updates
    refused profiles
    request review
    [[ $reply == *'example 1-r0 2-r0'* ]]
    printf 1 | cmp - tree/value
    read -r _ plan _ <<<"${reply//$'\n'/ }"
    [[ -n $plan ]]
    request "apply upgrade $plan"
    [[ $reply == Activated* ]]
    printf 2 | cmp - tree/value
    refused "apply upgrade $plan"
    exact_reply audit OK
    exact_reply review $'Current\n'
    printf changed >tree/value
    request audit
    [[ $reply == 'Audit differences'* && $reply == *value* ]]
    printf 2 >tree/value
    request restore
    [[ $reply == *'example 2-r0 1-r0'* ]]
    read -r _ rollback _ <<<"${reply//$'\n'/ }"
    [[ -n $rollback ]]
    request "apply rollback $rollback"
    [[ $reply == Activated* ]]
    printf 1 | cmp - tree/value
    echo 'Signed upgrade, repeated approval refusal, audit, current and rollback passed'
}
archives() {
    local kind out f
    refused activate
    refused 'packtar path'
    mkdir Source
    for kind in traversal symlink; do
        "$RBD_TEST_DRIVER" ustar "$kind"
        refused untar
        [[ ! -e FromTar && ! -e outside ]]
        rm Inbox.tar
    done
    "$RBD_TEST_DRIVER" payload >"$RBD_TMP/payload"
    cp "$RBD_TMP/payload" Source/test
    chmod 640 Source/test
    for kind in tar zip; do
        exact_reply "pack$kind" OK
        refused "pack$kind"
        mv "Outbox.$kind" "Inbox.$kind"
        exact_reply "un$kind" OK
        if [[ $kind == tar ]]; then out=FromTar; else out=FromZip; fi
        f=$out/Source/test
        cmp "$RBD_TMP/payload" "$f"
        [[ $((8#$(stat -c %a "$f") & 0777)) == 416 ]]
        refused "un$kind"
        cmp "$RBD_TMP/payload" "$f"
    done
    echo 'Tar and ZIP round trips, ordinary permissions and exclusive publication passed'
    refused seal
    file_keys
    mv Inbox.tar Outbox.tar
    exact_reply sealpack OK
    mv Outbox.rbs Inbox.rbs
    exact_reply openpack OK
    cmp Inbox.tar Outbox.tar
    refused openpack
    rm Inbox.rbs
    cp "$RBD_TMP/payload" Message
    exact_reply seal OK
    mv Outbox.rbs Inbox.rbs
    cp Inbox.rbs "$RBD_TMP/complete"
    truncate -s -1 Inbox.rbs
    refused unseal
    [[ ! -e Received ]]
    cp "$RBD_TMP/complete" Inbox.rbs
    exact_reply unseal OK
    cmp Received "$RBD_TMP/payload"
    refused unseal
    echo 'Pinned file applet round trip and truncated signature refusal passed'
}
clock_test() {
    refused 'sample nowhere'
    refused 'sample 127.0.0.1 -p 500'
    refused 'sample 127.0.0.1'
    request sample ntp
    [[ $reply == *Unauthenticated* && $reply == *stratum=2* ]]
    refused sample
    echo 'Untrusted time sample rejects bad targets and absent provider replies'
}
storage() {
    request volumes
    [[ $reply == *UUID* ]]
    (set -C; : >Volume.img)
    truncate -s 67108865 Volume.img
    refused repair
    [[ ! -e Repaired.img ]]
    rm Volume.img
    exact_reply format 'Saved Volume.img'
    cp Volume.img "$RBD_TMP/original"
    [[ $(stat -c %s "$RBD_TMP/original") == 33554432 ]]
    [[ $(od -An -tx1 -j1080 -N2 "$RBD_TMP/original" | tr -d ' \n') == 53ef ]]
    refused format
    exact_reply repair 'Saved Repaired.img'
    refused repair
    cmp Volume.img "$RBD_TMP/original"
    [[ -e Repaired.img && ! Volume.img -ef Repaired.img ]]
    bounded 30 /usr/sbin/e2fsck -fn Repaired.img 3<&-
    echo 'Exclusive ext4 creation, repair to copy, original preservation and independent check passed'
}
desktop() (
    cd "$(mktemp -d "$RBD_TMP/session.XXXXXXXX")"
    mkdir updates devices drives notes archives
    if [[ $1 == --headless ]]; then
        (cd updates; setup_updates)
        (cd archives; mkdir Source; printf archive >Source/data; printf private >Message; file_keys)
    fi
    "$RBD_TEST_DRIVER" desktop "$1"
)
case $1 in
    suite)
        shift
        for action in "$@"; do
            case $action in
                storage) role=drives ;;
                archives) role=archives ;;
                clock) role=devices ;;
                packages) role=updates ;;
                desktop) desktop --headless; desktop --virtual; continue ;;
                *) exit 2 ;;
            esac
            (cd "$(mktemp -d "$RBD_TMP/$role.XXXXXXXX")"; "$RBD_TEST_DRIVER" service "$role")
        done ;;
    drives) storage ;;
    updates) packages ;;
    archives) archives ;;
    devices) clock_test ;;
    *) exit 2 ;;
esac
