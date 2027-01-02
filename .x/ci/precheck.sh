#!/usr/bin/env bash
# ./x supplies the booted driver. Keep all scratch files out of the checkout
# copied to Linux, including the decisions for this run.
set -euo pipefail
lyr=$1
shift
dry=false
extra=()
usage() {
    echo 'Usage: ./x precheck [--dry-run] [--jobs 1] [TASK ...]' >&2
    exit 2
}
while (( $# )); do
    case $1 in
        --dry-run) dry=true ;;
        --jobs) [[ ${2:-} == 1 ]] || usage; shift ;;
        -*|'') usage ;;
        *) extra+=("$1") ;;
    esac
    shift
done

base=$(git merge-base origin/main HEAD) || {
    echo 'precheck needs the history of origin/main. Run git fetch origin main.' >&2
    exit 1
}
work=$(mktemp -d "$PWD/.work/precheck.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
git diff --no-renames --name-only -z "$base" -- > "$work/paths"
git ls-files --others --exclude-standard -z >> "$work/paths"

# Build the selector with the same binder and linker as the native runner.
tools=$(dirname "$(cat .work/boot-path)")
host=$(uname -s)-$(uname -m)
choose=$work/choose
bash .x/join.sh --used tests/compiler/precheck.lyr |
    "$tools/bind" | "$tools/link" > "$choose.o"
case $host in
    Darwin-arm64)
        /usr/bin/ld -arch arm64 -platform_version macos 13.0 13.0 \
            -syslibroot "$(xcrun --sdk macosx --show-sdk-path)" -lSystem \
            -o "$choose" "$choose.o" ;;
    Linux-x86_64) mv "$choose.o" "$choose" ;;
    *) echo "Unsupported precheck host $host" >&2; exit 1 ;;
esac
chmod 700 "$choose"
bash .x/ci/precheck_test.sh "$choose"
# Bound the selector's arena even on large renames.
xargs -0 -n 32 "$choose" < "$work/paths" |
    tr ' ' '\n' | LC_ALL=C sort -u > "$work/plan"

selected() { grep -Fqx -- "$1" "$work/plan"; }
task() {
    echo "precheck: $1"
    if "$dry"; then
        "$lyr" run "$1" --dry-run
    else
        "$lyr" task "$1" --jobs 1
    fi
}
task precheck
if selected launcher; then task launcher; fi
for name in ${extra[@]+"${extra[@]}"}; do
    case $name in
        cli_tests|library_tests|binaries) echo "$name" >> "$work/plan" ;;
        launcher) if ! selected launcher; then task launcher; fi ;;
        *) task "$name" ;;
    esac
done

suites=$(sed -n '/^[0-9][0-9]*$/p' "$work/plan" | sort -n | paste -sd ' ' -)
if selected all; then suites=all; fi
linux=false
for step in sizes cli_tests library_tests binaries; do
    if selected "$step"; then
        linux=true
        echo "precheck: $step"
    fi
done
if [[ -n $suites ]]; then
    linux=true
    echo "precheck: native $suites"
fi
echo 'precheck: tracked source languages'
experiments=$(sed -n 's/^experiment=//p' "$work/plan" | paste -sd ' ' -)
if selected experiment=all; then experiments=all; fi
if [[ -n $experiments ]]; then
    echo "precheck: experiments $experiments"
fi
if "$dry"; then exit 0; fi

# Check names and executable bits on the tree we would push, using the
# same inventory as probes verify. Keep the build out of the private index.
"$lyr" build .x/languages/languages.lyr --out "$work/languages"

# A private index includes unstaged edits, additions and deletions without
# altering the user's index. Never mix native tools with the host boot.
(
    export GIT_INDEX_FILE=$work/index
    objects=$(git rev-parse --path-format=absolute --git-path objects)
    mkdir "$work/objects"
    export GIT_OBJECT_DIRECTORY=$work/objects
    export GIT_ALTERNATE_OBJECT_DIRECTORIES=$objects
    git read-tree HEAD
    git add -A -- .
    tree=$(git write-tree)
    git ls-tree -rlz "$tree" | "$work/languages"
    if "$linux"; then git archive --prefix=tree/ "$tree" > "$work/tree.tar"; fi
)
if [[ -n $experiments ]]; then
    run=("$lyr" exec --native tests/experiments/run/main.lyr)
    if [[ $experiments != all ]]; then
        read -r -a names <<< "$experiments"
        run+=(-- "${names[@]}")
    fi
    "${run[@]}"
fi
if ! "$linux"; then exit 0; fi
if selected keys; then
    git archive --prefix=base/ "$base" > "$work/base.tar"
fi
repo=$PWD
cd "$work"
if [[ $host == Linux-x86_64 ]]; then
    tar xf tree.tar
    bash tree/.x/ci/precheck_linux.sh "$suites"
elif [[ $(docker info --format '{{.Architecture}}' 2>/dev/null || :) == x86_64 ]]; then
    image=$(docker build -q --platform linux/amd64 --target tools - \
        < "$repo/.x/ci/precheck.Dockerfile")
    tar --no-xattrs -cf - plan ./*.tar | docker run --rm -i --platform linux/amd64 \
        --network none "$image" bash -ec '
            tar xf -
            tar xf tree.tar
            bash tree/.x/ci/precheck_linux.sh "$1"
        ' bash "$suites"
else
    if [[ -x /opt/homebrew/bin/qemu-system-x86_64 ]]; then
        export PATH=$PATH:/opt/homebrew/bin
    fi
    if ! command -v qemu-system-x86_64 >/dev/null; then
        echo 'precheck needs qemu-system-x86_64 or an x86-64 Docker engine.' >&2
        exit 1
    fi
    bash "$repo/.x/ci/precheck_vm.sh" "$repo" "$suites"
fi
