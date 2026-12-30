#!/bin/bash
# Prove each refusal comes from the intended counterexample.
set -euo pipefail
umask 077
trap 'exit 1' HUP INT TERM
source "$(dirname "$0")/../build.sh"
guard_driver_output() (
    local path diagnostic status
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/rbd-output.XXXXXXXX")
    tmp=$(cd -- "$tmp" && pwd -P)
    trap 'trap "" HUP INT TERM; rm -rf -- "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    cd "$tmp"
    [[ $(driver_destination "/${tmp##*/}-out") == "/${tmp##*/}-out" ]] || fail_build 'Root destination changed'
    mkdir dir
    ln -s dir link
    for path in dir link new/ dir/new/ missing/out -new/ -missing/out "$tmp/missing/out"; do
        # Deliberately invalid compiler selection proves the path check runs first.
        status=0
        diagnostic=$(bounded_child 5 env BLOOD_TOOLCHAIN_AUTO=1 bash "$service_root/tests/build_driver.sh" "$path" 2>&1) || status=$?
        [[ $status == 1 && $diagnostic == *'Expected a driver file path'* ]] || fail_build "Unexpected driver destination result for $path"
    done
)
guard_driver_output
select_compiler
# This module normally links into the desktop stream peer. Compile its real
# source with the pinned wait functions, without needing a desktop checkout.
prepare_endpoint() {
    local pkg=$1 repo=${RBOXB_ROOT:-$service_root/../rboxb} report
    cp "$service_root/src/net/endpoint.blood" "$pkg/"
    bounded_child 20 git --no-replace-objects -C "$repo" show "$APPLET_REV:linux/deadline_io.blood" |
        sed '/^fn stream_write(/,$d' >"$pkg/deadline.blood"
    if grep -q 'poll_one(' "$pkg/deadline.blood"; then
        bounded 20 git --no-replace-objects -C "$repo" show "$APPLET_REV:linux/poll_one.blood" >"$pkg/poll_one.blood"
    fi
    cat >"$pkg/main.blood" <<'BLOOD'
namespace rb
const DIRECT_TCP:bool=true
extern service Stream {
    fn time(kind:i32,mut value:std.os.Timespec) -> i32 fails { std.os.Errno } = "clock_gettime"
}
fn invalid() -> std.os.Errno { std.os.Errno { code:std.os.EINVAL } }
fn equal(a:[u8],b:[u8]) -> bool { std.bytes.eq(a,b) }
pub fn main() -> u8 { let _=ENDPOINT_VERIFIED; 0 }
BLOOD
    echo 'Package { name:"rb",entry:"rb.main",caps:[],ffi:Ffi { symbols:["clock_gettime"] } }' >"$pkg/package.blood"
    report=$(cd "$pkg" && bounded_child 120 "$compiler" test)
    [[ $report == *'passed=1 failed=0 skipped=0 refused=0'* ]] || fail_build "Incomplete endpoint test $report"
}
check_guard() (
    local name=$1 old=$2 new=$3 witness=$4 module=${1%%-*} worker src model pkg
    pkg=$(mktemp -d "${TMPDIR:-/tmp}/rbd-guard.XXXXXXXX")
    trap 'trap "" HUP INT TERM; rm -rf -- "$pkg"' EXIT
    trap 'exit 1' HUP INT TERM
    case $module in
        actions) worker=services ;;
        policy) worker=audio ;;
        ipc) worker=seat ;;
        wire) worker=iwarp ;;
        varint|types) worker=quic ;;
        *) worker=$module ;;
    esac
    if [[ $module == endpoint ]]; then prepare_endpoint "$pkg"
    else
        prepare_service "$pkg" "rbd-$worker" x86_64 "${RBOXB_ROOT:-$service_root/../rboxb}"
    fi
    cd "$pkg"
    case $module in
        actions|seat|audio) src=main.blood ;;
        *) src=$module.blood ;;
    esac
    replace_once "$src" "$old" "$new"
    refuse() {
        local status=0
        RBOX_APP="rbd-$worker" bounded 120 "$compiler" "$@" >log 2>&1 || status=$?
        if (( status == 0 || status >= 124 )) || [[ -e bad || -L bad ]] ||
            ! grep -Fq invalid_const_expression log || ! grep -Fq VERIFIED log; then
            cat log >&2
            fail_build "Unexpected $name result at $1"
        fi
    }
    refuse check
    refuse build --target x86_64-unknown-linux-gnu --release --opt z -o bad
    case $module in
        actions) model=action ;;
        ipc) model=packet ;;
        seat|audio|endpoint|policy) model=$module ;;
        *) model=transport; src=wire.blood ;;
    esac
    model+=_counterexample'()'
    replace_once "$src" "Verified($model)" "Verified(if $model==$witness { 0 } else { 1 })"
    bounded 120 "$compiler" check
    echo "$name refused at check and build, counterexample $witness"
)

# Name, original source, replacement and expected witness.
check_guard endpoint-retry 'code==std.os.EINTR || code==std.os.EAGAIN' 'code==std.os.EAGAIN' 7302
check_guard actions-uuid 'i==18 || i==23' 'i==19 || i==23' 6008
check_guard actions-mac 'i%3==2' 'i%3==1' 6005
check_guard actions-clock 'role=="devices" && req=="sample"' 'req=="sample"' 6009
check_guard actions-files 'role=="archives" && !files' '!files' 6010
check_guard actions-printer 'name.len>63' 'name.len>64' 6007
check_guard ipc-mode 'mode&3090' 'mode&18' 7225
check_guard actions-prefix 'decimal(a[end+1..],32)' 'decimal(a[end+1..],31)' 6006
check_guard quic-progress 'send_deadline(renewed,outbound)' 'send_deadline(renewed,0)' 5717
check_guard quic-delivery 'earlier(accepted+TIMEOUT,active)' 'earlier(accepted+TIMEOUT,0)' 5718
check_guard quic-limit 'if outbound==0 { idle } else { outbound }' 'if outbound==0 { idle } else { idle }' 5716
check_guard quic-span 'span<=hi && span<8' 'span<=hi && span<=8' 5713
check_guard quic-short 'if value<64 { 1u64 }' 'if value<=64 { 1u64 }' 5715
check_guard iwarp-prefix $'get(rx,begin,2)\n    check(len' $'get(rx,0,2)\n    check(len' 8301
check_guard iwarp-buffered 'rd==0 && got-begin>=need' 'rd==0 && got>=need' 8302
check_guard quic-ranges 'replies[j]==replies[j-1]+1' 'replies[j]==replies[j-1]+2' 5710
check_guard quic-credit '!done && credit<cost' 'credit<cost' 5703
# The highest-number window runs before the equivalent small-number case.
check_guard quic-window 'if age>=64' 'if age>=63' 5704
check_guard actions-id 's.len>10' 's.len>9' 6001
check_guard ipc-readonly 'flags&(2097152|3)' 'flags&3' 6002
check_guard actions-image 'n<=67108864' 'n<67108864' 6003
check_guard quic-falling 'else { t.smooth-x }' 'else { 0u64 }' 2261
check_guard quic-backoff 'delay<TIMEOUT/2' 'delay<10000' 2262
check_guard seat 'slot<=CARD+16' 'slot<CARD+16' 7101
check_guard seat-command 'b"release") { 82 }' 'b"release") { 83 }' 7103
check_guard audio 'n>=960' 'n>960' 7960
check_guard audio-align 'n%4==0' 'n%2==0' 7962
check_guard audio-limit 'n<=LIMIT' 'n<=LIMIT+4' 26204
check_guard policy-arch '1,21,1,0,AUDIT' '1,21,1,1,AUDIT' 6992
check_guard policy-prctl '20,21,2,0,3' '20,21,2,0,4' 6996
check_guard policy-default 'pc,6,0,0,DENY' 'pc,6,0,0,PASS' 6991
check_guard policy-exec 'pc,21,0,1,nr' 'pc,21,0,1,if pc==26 { EXEC } else { nr }' 6993
check_guard policy-exec-at 'pc,21,0,1,nr' 'pc,21,0,1,if pc==26 { EXEC_AT } else { nr }' 6994
check_guard policy-mprotect '14,69,1,0,4' '14,69,0,0,4' 6995
check_guard iwarp-crc 2197175160u32 2197175161u32 8300
# The one-byte input 254 selects table slot 1, outside the known frame's lookups.
check_guard iwarp-octet 'table[n]=x' 'table[n]=if n==1 { x^1 } else { x }' 8654
check_guard ipc-clamp 'ms>2147483647' 'ms>2147483648' 6110
check_guard ipc '(end-t-1)/1000000' '(end-t)/1000000' 6103
check_guard varint 'n<=available-offset' 'n<available-offset' 4600
check_guard types 'n<=MAX_CID_LEN' 'n<MAX_CID_LEN' 4020
check_guard wire 'active!=0 && active<end' 'active<end' 30001
check_guard iwarp '((n+3)/4)*4' '((n+2)/4)*4' 2
check_guard homa 'n<=PAGE-off%PAGE' 'n<PAGE-off%PAGE' 18
check_guard time-watch '2*MAX_RTT+1000' 'MAX_RTT' 2042
check_guard wire-pin 'for b in pin[32..]' 'for b in pin[0..]' 30007
check_guard time 'if a>0 && b>0 && c>0' 'if a>0 && b>0' 2012
check_guard quic 'if f.sent[i]==pn' 'if i+1==f.count && f.sent[i]==pn' 2044
check_guard wire-refusal 'linger && code==UDP_REFUSED' 'code==UDP_REFUSED' 30005
check_guard wire-hangup 'READ|8|16' 'READ|8' 30006
check_guard quic-fin 'n==0 && at==delivered' 'n==0 && at<=delivered' 5719
check_guard wire-watch 'fd:if events==0 { -1 }' 'fd:if events==0 { fd }' 30004
check_guard rist-repeat 't+2*NACK' 't+NACK' 5307
check_guard rist-wakeup 'std.num.max(t,nack_at)' t 5308
check_guard wire-clamp 'return 2147483647 }' 'return 2147483646 }' 30002
check_guard iwarp-padding 'if b[i]!=0 { return false }' 'if b[i]>1 { return false }' 8210
check_guard homa-boundary 'n>=8 && n<=MAX_RPC' 'n>=8 && n<MAX_RPC' 1100
check_guard homa-iovec 'const TX:u64=256' 'const TX:u64=159' 1
check_guard homa-port 'port<32768' 'port<=32768' 1400
check_guard time-sample 'prior<=current' 'prior<current' 2500
check_guard time-deadband 'if low>1000000' 'if low>=1000000' 2320
check_guard quic-clamp 'if ms>TIMEOUT { TIMEOUT }' 'if ms>TIMEOUT { TIMEOUT-20 }' 1401
check_guard rist-setup 'target==0 && rx==0 && ack==0' 'target==0 && ack==0' 5303
check_guard rist 'n-first>=WINDOW' 'n-first>WINDOW' 4033
