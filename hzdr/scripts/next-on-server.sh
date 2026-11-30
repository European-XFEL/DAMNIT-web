#!/usr/bin/env bash
#
# The open server work on fwkt-webapps, in one place (handoff 2026-11-11).
# The checklist that goes with it: hzdr/docs/guides/next-on-server.md.
#
#   bash hzdr/scripts/next-on-server.sh                 look only: what would be done
#   bash hzdr/scripts/next-on-server.sh --apply         do it
#   bash hzdr/scripts/next-on-server.sh --apply --step deploy   one step only
#   bash hzdr/scripts/next-on-server.sh --apply --all-campaigns also rebuild old campaigns
#
# Steps, in order (each can be named with --step, repeatable):
#   pull     fast-forward every checkout (fwkt-webapps/pull-all-repos.sh)
#   deploy   a unit whose checkout moved after it started runs old code:
#            sync that checkout, then restart its units (a pull is not a deploy)
#   tidy     hide the two untracked folders server-report.sh warns about, kept
#            on purpose; move the 2024-08-08 rulings copy aside once it matches
#   rebuild  rebuild the DAMNIT campaigns with the auto-trigger's own command,
#            then check each campaign file for bridge v6's authority_shot_number
#            and v7's labfrog_history
#   labfrog  Beamtime Setup's settings: which are set (values are never printed)
#   report   check-shot-intake, server-report.sh, report-deployed.sh (snapshot)
#
# Run it as tippey (the owner of the checkouts), NOT with sudo; it calls sudo
# only for `systemctl restart`. Without --apply it changes nothing. It never
# prints a settings file. Exit status: number of steps that ended in FAIL.

set -uo pipefail

ROOT="${FWKT_ROOT:-$HOME}"
APPLY=0
ALL_CAMPAIGNS=0
STEPS=()
ALL_STEPS=(pull deploy tidy rebuild labfrog report)
UV="${UV:-$HOME/.local/bin/uv}"
DAMNIT_URL="${DAMNIT_URL:-http://127.0.0.1:8000}"
STAMP="$(date +%Y%m%d-%H%M)"

usage() { sed -n '3,22p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --apply) APPLY=1 ;;
        --all-campaigns) ALL_CAMPAIGNS=1 ;;
        --step)
            [ $# -ge 2 ] || { echo "--step needs a name" >&2; exit 2; }
            STEPS+=("$2"); shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done
[ ${#STEPS[@]} -gt 0 ] || STEPS=("${ALL_STEPS[@]}")
for s in "${STEPS[@]}"; do
    case " ${ALL_STEPS[*]} " in *" $s "*) ;; *) echo "unknown step: $s" >&2; exit 2 ;; esac
done

if [ "$(id -u)" -eq 0 ]; then
    echo "Refusing to run as root: run it as the user who owns the checkouts." >&2
    exit 2
fi
command -v "$UV" >/dev/null 2>&1 || UV="$(command -v uv || echo uv)"

failed=0
todo=()
say()  { printf '%s\n' "$*"; }
ok()   { say "  OK    $*"; }
warn() { say "  WARN  $*"; }
fail() { say "  FAIL  $*"; step_failed=1; }
act()  { say "  DO    $*"; }
would() { say "  TODO  $*"; todo+=("$*"); }
header() { say ""; say "== $1 =="; step_failed=0; }
done_step() { [ "$step_failed" -eq 0 ] || failed=$((failed + 1)); }

# --- pull -------------------------------------------------------------------
step_pull() {
    header "pull: fast-forward every checkout"
    local script="$ROOT/fwkt-webapps/pull-all-repos.sh"
    [ -f "$script" ] || { fail "$script not found"; return; }
    if [ "$APPLY" -eq 1 ]; then
        bash "$script" || warn "some checkouts were skipped (see above)"
    else
        bash "$script" --dry-run || warn "some checkouts would be skipped (see above)"
    fi
}

# --- deploy -----------------------------------------------------------------
# unit|checkout (relative to ROOT)|sync arguments. Order matters: the intake
# goes before the web app, so a restart of the web app drops no shot.
UNITS=(
    "labfrog-shot-intake|labfrog|sync --locked"
    "labfrog-shotsheet|labfrog|sync --locked"
    "labfrog-explorer|labfrog-sqlite-tools-repo|sync --locked"
    "simulationlogger|simulation_logger|sync --locked"
    "scicatplugin|scicat_plugin|sync --locked"
    "laser-shot-aligner|shot-aligner|sync --locked --no-default-groups"
    "planet-watchdog-shot-authority|planet-watchdog|sync --locked --group deploy"
    "planet-watchdog-master|planet-watchdog|sync --locked --group deploy"
    "damnit-api|DAMNIT-web-hzdr/api|sync --locked"
)

# When HEAD last moved in this checkout (a pull), as epoch seconds.
head_moved() {
    local dir="$1" t
    t="$(git -C "$dir" reflog -1 --format=%ct HEAD 2>/dev/null)"
    [ -n "$t" ] || t="$(git -C "$dir" log -1 --format=%ct 2>/dev/null)"
    printf '%s' "${t:-0}"
}

unit_started() {
    local ts
    ts="$(systemctl show -p ActiveEnterTimestamp --value "$1" 2>/dev/null)"
    [ -n "$ts" ] || { printf '0'; return; }
    date -d "$ts" +%s 2>/dev/null || printf '0'
}

step_deploy() {
    header "deploy: restart what runs older code than its checkout"
    local entry unit rel args dir moved started synced=" "
    local stale=()
    for entry in "${UNITS[@]}"; do
        IFS='|' read -r unit rel args <<<"$entry"
        dir="$ROOT/$rel"
        if ! systemctl cat "$unit" >/dev/null 2>&1; then
            warn "$unit: not installed"; continue
        fi
        [ -d "$dir" ] || { fail "$unit: checkout $dir missing"; continue; }
        moved="$(head_moved "$dir")"
        started="$(unit_started "$unit")"
        if [ "$started" -eq 0 ]; then
            warn "$unit: not running"; stale+=("$entry")
        elif [ "$moved" -gt "$started" ]; then
            say "  STALE $unit: started $(date -d "@$started" '+%F %H:%M'), checkout moved $(date -d "@$moved" '+%F %H:%M')"
            stale+=("$entry")
        else
            ok "$unit runs its checkout's code ($(git -C "$dir" rev-parse --short HEAD))"
        fi
    done
    # Nothing to restart still leaves the frontend to check: a pull that
    # changed frontend/ after the units were restarted by hand needs a build.
    [ ${#stale[@]} -gt 0 ] || { step_frontend; return; }
    for entry in "${stale[@]}"; do
        IFS='|' read -r unit rel args <<<"$entry"
        dir="$ROOT/$rel"
        if [ "$APPLY" -eq 0 ]; then
            would "(cd $dir && $UV $args) then sudo systemctl restart $unit"
            continue
        fi
        if [[ "$synced" != *" $rel "* ]]; then
            act "$UV $args in $dir"
            # shellcheck disable=SC2086  # args is a word list on purpose
            if ! (cd "$dir" && "$UV" $args); then
                fail "$unit: sync failed in $dir; not restarted"; continue
            fi
            synced+="$rel "
        fi
        act "sudo systemctl restart $unit"
        if sudo systemctl restart "$unit"; then
            sleep 3
            if systemctl is-active --quiet "$unit"; then ok "$unit active"
            else fail "$unit not active: journalctl -u $unit -n 50"; fi
        else
            fail "$unit: restart failed"
        fi
    done
    step_frontend
}

# DAMNIT's frontend is a static build. It is stale only when frontend/
# changed since the last build: the build records the last commit that
# changed frontend/ in dist/.damnit-frontend-commit (and as
# VITE_DAMNIT_COMMIT, which the API reports as frontend_commit), so a pull
# that changes only the API, the docs or the scripts builds nothing.
# The server runs `vite build` alone: CI already type-checks (lint:tsc),
# and tsc adds a minute or more here. FRONTEND_TYPECHECK=1 runs it too.
step_frontend() {
    local repo="$ROOT/DAMNIT-web-hzdr" dist marker wanted built build
    dist="$repo/frontend/apps/app/dist"
    marker="$dist/.damnit-frontend-commit"
    [ -d "$repo/frontend" ] || return
    wanted="$(git -C "$repo" log -1 --format=%h --abbrev=12 HEAD -- frontend)"
    built="$(cat "$marker" 2>/dev/null || true)"
    build="vite build"
    [ "${FRONTEND_TYPECHECK:-0}" = 1 ] && build="build"
    if [ -n "$wanted" ] && [ "$built" = "$wanted" ] && [ -f "$dist/index.html" ]; then
        ok "DAMNIT frontend: built from $wanted, the last change to frontend/"
    elif [ "$APPLY" -eq 0 ]; then
        would "DAMNIT frontend: frontend/ is at ${wanted:-?}, the build at ${built:-none}: pnpm install && pnpm --filter ./apps/app exec $build"
        return
    else
        act "building DAMNIT's frontend (frontend/ at $wanted)"
        if (cd "$repo/frontend" && pnpm install --frozen-lockfile --prefer-offline \
            && if [ "$build" = build ]; then
                   VITE_DAMNIT_COMMIT="$wanted" pnpm --filter ./apps/app build
               else
                   VITE_DAMNIT_COMMIT="$wanted" pnpm --filter ./apps/app exec vite build
               fi); then
            printf '%s\n' "$wanted" > "$marker"
            ok "frontend built"
        else
            fail "frontend build failed (the old build is still served)"
            return
        fi
    fi
    publish_frontend "$repo/frontend/apps/app/dist"
}

# nginx serves the frontend from DAMNIT_WEB_ROOT, not from the build folder:
# a build is live only once it is copied there (hzdr/docs/guides/operations.md).
publish_frontend() {
    local dist="$1" web="${DAMNIT_WEB_ROOT:-/var/www/damnit-web}" backup
    [ -f "$dist/index.html" ] || { warn "no frontend build in $dist to publish"; return; }
    if diff -rq "$dist" "$web" >/dev/null 2>&1; then
        ok "frontend build is what $web serves"; return
    fi
    if [ "$APPLY" -eq 0 ]; then
        would "publish the frontend: sudo rsync -a --checksum --delete $dist/ $web/"
        return
    fi
    backup="$web.bak-$(date +%F)"
    if [ -d "$web" ] && [ ! -e "$backup" ]; then
        act "sudo cp -a $web $backup"
        sudo cp -a "$web" "$backup" || { fail "could not back up $web; not published"; return; }
    fi
    act "sudo rsync -a --checksum --delete $dist/ $web/"
    if sudo rsync -a --checksum --delete "$dist/" "$web/"; then
        ok "frontend published to $web (reload the page with Ctrl+Shift+R)"
    else
        fail "publishing the frontend to $web failed"
    fi
}

# --- tidy -------------------------------------------------------------------
exclude_locally() {
    local repo="$1" pattern="$2" why="$3" file
    file="$repo/.git/info/exclude"
    [ -d "$repo/.git" ] || { warn "$repo is not a checkout"; return; }
    if grep -qxF "$pattern" "$file" 2>/dev/null; then
        ok "$(basename "$repo"): $pattern already excluded locally"
    elif [ "$APPLY" -eq 1 ]; then
        printf '# %s\n%s\n' "$why" "$pattern" >>"$file"
        act "$(basename "$repo"): $pattern added to .git/info/exclude (this host only)"
    else
        would "$(basename "$repo"): add $pattern to .git/info/exclude ($why)"
    fi
}

step_tidy() {
    header "tidy: expected warnings and the rulings copy"
    exclude_locally "$ROOT/asapo-for-hzdr-damnit" ".env" \
        "ASAPO is off; its .gitignore misses .env (next-on-server, $STAMP)"
    exclude_locally "$ROOT/labfrog-sqlite-tools-repo" "retained_exports/" \
        "real data kept on purpose, not for git (next-on-server, $STAMP)"

    local copy="$HOME/2024_08_08.decisions.json.server"
    local tracked="$ROOT/shot-aligner/shot_aligner/index/2024_08_08.decisions.json"
    if [ ! -e "$copy" ]; then
        ok "no rulings copy left in ~ (already handled)"
    elif [ ! -f "$tracked" ]; then
        fail "$tracked missing: pull shot-aligner first (step pull)"
    elif cmp -s "$copy" "$tracked"; then
        local dest="$HOME/archive/cleanup-$(date +%F)"
        if [ "$APPLY" -eq 1 ]; then
            mkdir -p "$dest" && mv "$copy" "$dest/" && act "rulings copy matches; moved to $dest/"
        else
            would "rulings copy matches the committed file; move it to $dest/"
        fi
    else
        fail "the rulings copy differs from the committed file: compare by hand, keep both"
    fi
}

# --- rebuild ----------------------------------------------------------------
step_rebuild() {
    header "rebuild: DAMNIT campaigns, then the bridge-v6 check"
    local api="$ROOT/DAMNIT-web-hzdr/api" script
    script="$api/scripts/hzdr-rebuild.py"
    [ -f "$script" ] || { fail "$script missing: pull DAMNIT (step pull)"; return; }
    local extra=()
    [ "$ALL_CAMPAIGNS" -eq 1 ] && extra+=(--all-exports)
    if [ "$APPLY" -eq 0 ]; then
        (cd "$api" && "$UV" run --no-sync python scripts/hzdr-rebuild.py --print "${extra[@]}") \
            || warn "could not assemble the command"
        say "  check of the files as they are now:"
        if (cd "$api" && "$UV" run --no-sync python scripts/hzdr-rebuild.py --check-only); then
            ok "every campaign file has the current layout (bridge v7)"
        else
            would "rebuild (the files marked MISSING lack bridge v6 or v7)"
        fi
        return
    fi
    if ! systemctl is-active --quiet damnit-api; then
        fail "damnit-api is not active: run step deploy first"; return
    fi
    act "rebuilding (several minutes per campaign on the share)"
    local rc=0
    (cd "$api" && "$UV" run --no-sync python scripts/hzdr-rebuild.py "${extra[@]}") || rc=$?
    case "$rc" in
        0) ok "rebuilt; every campaign file has the current layout (bridge v7)" ;;
        1) fail "a campaign file still lacks the layout; rerun with --all-campaigns for old campaigns" ;;
        *) fail "rebuild exited $rc (a held lock: see the operations guide, 'A build that never finishes')" ;;
    esac
}

# --- labfrog ----------------------------------------------------------------
step_labfrog() {
    header "labfrog: Beamtime Setup settings (values are not printed)"
    local inst="$ROOT/labfrog/instance" key found
    [ -d "$inst" ] || { fail "$inst missing"; return; }
    for key in WATCHDOG_COLLECTION DAMNIT_API_URL BEAMTIME_RULES_DIR SHOT_DETAILS_ZMQ_RUNNER DOCS_URL; do
        found="$(grep -lE "^[[:space:]]*$key[[:space:]]*=" "$inst"/*.cfg 2>/dev/null | xargs -r -n1 basename | paste -sd, -)"
        if [ -n "$found" ]; then ok "$key set in $found"
        else would "$key not set in instance/*.cfg (see next-on-server.md, Beamtime Setup)"; fi
    done
    # LabFrog 0.10.0 is the release with Beamtime Setup and the shot intake.
    local version
    version="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/labfrog/pyproject.toml" 2>/dev/null | head -1)"
    case "$version" in
        0.[0-9]|0.[0-9].*|"") warn "LabFrog checkout is ${version:-unknown}, older than 0.10.0: run steps pull and deploy" ;;
        *) ok "LabFrog checkout is $version (labfrog-shotsheet runs it once step deploy reports it current)" ;;
    esac
    if curl -fsS -m 5 "$DAMNIT_URL/config/health" >/dev/null 2>&1; then
        ok "DAMNIT answers at $DAMNIT_URL/config/health (a value for DAMNIT_API_URL)"
    else
        warn "DAMNIT does not answer at $DAMNIT_URL/config/health"
    fi
    check_campaign_schedule
    check_review_rules
    check_aligner_index
}

# The two Review matches rules (ruling R-2026-11-21) are settings a person
# turns on; say whether they are, so a deploy does not leave them off unseen.
# Both are booleans or kind names, not secrets.
check_review_rules() {
    local api="$ROOT/DAMNIT-web-hzdr/api" rules one_to_one kinds
    [ -d "$api" ] || return
    if ! rules="$(cd "$api" && "$UV" run --no-sync python -c \
        'from damnit_api.shared.settings import settings; b = settings.hzdr_builder; print(int(b.time_match_one_to_one), len(b.never_shot_kinds))' \
        2>/dev/null | tail -1)"; then
        warn "DAMNIT settings could not be read to check the review rules"
        return
    fi
    read -r one_to_one kinds <<< "$rules"
    if [ "$one_to_one" = 1 ]; then
        warn "DAMNIT one-to-one time rule is on (TIME_MATCH_ONE_TO_ONE): measured, it mispairs watchdog files; keep it only if a measured day says so (next-on-server.md item 8)"
    else
        ok "DAMNIT one-to-one time rule is off, as recommended until a measured day says otherwise (next-on-server.md item 8)"
    fi
    if [ "${kinds:-0}" -gt 0 ]; then
        ok "DAMNIT never-shot kinds: $kinds listed (NEVER_SHOT_KINDS)"
    else
        ok "DAMNIT never-shot kinds: none listed (set NEVER_SHOT_KINDS once the test-fire kinds are known)"
    fi
}

# shot-aligner's day indexes and decisions (plan-aligner-bridge): whether
# DAMNIT reads them, and which reviewed dates have no index yet (a day counts
# only once shot-aligner has written <date>.index.json). Paths only.
check_aligner_index() {
    local api="$ROOT/DAMNIT-web-hzdr/api" dir missing decided built
    [ -d "$api" ] || return
    if ! dir="$(cd "$api" && "$UV" run --no-sync python -c \
        'from damnit_api.shared.settings import settings; print(settings.hzdr_builder.aligner_index_dir or "")' \
        2>/dev/null | tail -1)"; then
        warn "DAMNIT settings could not be read to check the shot-aligner index folder"
        return
    fi
    if [ -z "$dir" ]; then
        warn "DAMNIT does not read shot-aligner's decisions (DW_API_HZDR_BUILDER__ALIGNER_INDEX_DIR not set; next-on-server.md item 9)"
        return
    fi
    if [ ! -d "$dir" ]; then
        fail "DAMNIT shot-aligner index folder is set, but $dir does not exist"
        return
    fi
    decided=$(find "$dir" -maxdepth 1 -name '????_??_??.decisions.json' | wc -l)
    built=$(find "$dir" -maxdepth 1 -name '????_??_??.index.json' | wc -l)
    missing=$(for f in "$dir"/????_??_??.decisions.json; do
        [ -e "$f" ] || continue
        d=$(basename "$f" .decisions.json)
        [ -f "$dir/$d.index.json" ] || printf '%s ' "$d"
    done)
    ok "DAMNIT reads shot-aligner's decisions: $built day index(es), $decided decision file(s) in $dir"
    if [ -n "$missing" ]; then
        warn "reviewed in shot-aligner but no day index yet (Write index JSON in the app, or align.py index <date>, or hzdr-campaign-backfill.py --apply): $missing"
    fi
    # Campaigns built from those indexes (ALIGNER_CAMPAIGNS): each listed date
    # needs its index, or that day builds no shots.
    local listed
    listed="$(cd "$api" && "$UV" run --no-sync python -c \
        'from damnit_api.shared.settings import settings
for c, ds in sorted(settings.hzdr_builder.aligner_campaigns.items()):
    print(c, *ds)' 2>/dev/null)" || listed=""
    [ -n "$listed" ] || return
    local campaign dates d absent
    while read -r campaign dates; do
        absent=""
        for d in $dates; do [ -f "$dir/$d.index.json" ] || absent="$absent $d"; done
        if [ -n "$absent" ]; then
            warn "DAMNIT builds $campaign from shot-aligner, but these dates have no day index:$absent"
        else
            ok "DAMNIT builds $campaign from shot-aligner: every listed date has its day index"
        fi
    done <<< "$listed"
}

# The campaign schedule routes "unassigned" events by trigger time. Until every
# trigger carries the shot authority's number it is the only automatic
# routing, so its absence or age is worth a line. Read through the API's own
# settings code (api/.env); only the file's name and age are printed.
check_campaign_schedule() {
    local api="$ROOT/DAMNIT-web-hzdr/api" schedule hours
    [ -d "$api" ] || return
    if ! schedule="$(cd "$api" && "$UV" run --no-sync python -c \
        'from damnit_api.shared.settings import settings; print(settings.hzdr_builder.campaign_schedule or "")' \
        2>/dev/null | tail -1)"; then
        warn "DAMNIT settings could not be read to check the campaign schedule"
        return
    fi
    if [ -z "$schedule" ]; then
        warn "DAMNIT campaign schedule not set (DW_API_HZDR_BUILDER__CAMPAIGN_SCHEDULE): unassigned triggers wait in Review matches (operations.md)"
    elif [ ! -f "$schedule" ]; then
        fail "DAMNIT campaign schedule is set, but its file $(basename "$schedule") is missing"
    else
        hours=$(( ( $(date +%s) - $(stat -c %Y "$schedule") ) / 3600 ))
        if [ "$hours" -gt 168 ]; then
            warn "DAMNIT campaign schedule $(basename "$schedule") is ${hours} h old: is LabFrog still exporting it?"
        else
            ok "DAMNIT campaign schedule $(basename "$schedule"), updated ${hours} h ago"
        fi
    fi
}

# --- report -----------------------------------------------------------------
step_report() {
    header "report: checks and the deployed snapshot"
    if [ -d "$ROOT/labfrog" ]; then
        (cd "$ROOT/labfrog" && "$UV" run --no-sync poe check-shot-intake) \
            && ok "check-shot-intake passed" || fail "check-shot-intake failed (above)"
    fi
    local report="$ROOT/fwkt-webapps/server-report.sh"
    if [ -f "$report" ]; then
        local quick=(--quick)
        [ "$APPLY" -eq 1 ] && quick=()
        local out="$HOME/fwkt-report-$STAMP.txt"
        bash "$report" --out "$out" "${quick[@]}" >/dev/null 2>&1
        local fails=$?
        say "  $(grep -E 'PASS|WARN|FAIL' "$out" | tail -1)"
        if [ "$fails" -eq 0 ]; then ok "server-report: no FAIL ($out)"
        else fail "server-report: $fails FAIL ($out)"; fi
    else
        fail "$report not found"
    fi
    local deployed="$ROOT/fwkt-webapps/report-deployed.sh"
    if [ -f "$deployed" ]; then
        if [ "$APPLY" -eq 1 ]; then
            bash "$deployed" --out "$HOME/deployed-$STAMP.json" \
                && ok "snapshot ~/deployed-$STAMP.json: copy it to the combo root as deployed.json"
        else
            would "write ~/deployed-<time>.json with report-deployed.sh (with --apply)"
        fi
    fi
}

say "next-on-server: $( [ "$APPLY" -eq 1 ] && echo APPLY || echo 'look only (add --apply to do it)' ) on $(hostname), $(date '+%F %H:%M')"
for s in "${STEPS[@]}"; do
    "step_$s"
    done_step
done

say ""
if [ "$APPLY" -eq 0 ] && [ ${#todo[@]} -gt 0 ]; then
    say "${#todo[@]} thing(s) to do; run again with --apply. Then work through the"
    say "manual items in hzdr/docs/guides/next-on-server.md."
else
    say "Done. Manual items: hzdr/docs/guides/next-on-server.md."
fi
[ "$failed" -eq 0 ] || say "$failed step(s) ended in FAIL."
exit "$failed"
