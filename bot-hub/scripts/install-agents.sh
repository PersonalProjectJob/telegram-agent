#!/bin/bash
# Install the Agent CLIs for the user that runs Bot Hub and the bots. No root, and nothing shared with other services.
# The versions and checksums are the ones Listener uses. Run it again after changing one; logins are not touched.
set -euo pipefail
[ "$(uname -sm)" = "Linux x86_64" ] || { echo "Chỉ hỗ trợ Linux x86_64" >&2; exit 1; }
[ "$(id -u)" != 0 ] || { echo "Chạy bằng user của bot, không dùng root" >&2; exit 1; }
root=${BOT_AGENTS_DIR:-$HOME/.local/share/bot-agents}
mkdir -p "$root/bin"
tmp=$(mktemp -d "$root/.new.XXXXXX"); trap 'rm -rf "$tmp"' EXIT

# name version program-inside url algorithm hex-checksum
install_one() {
  local name=$1 version=$2 program=$3 url=$4 kind=$5 sum=$6 target=$root/$1-$2 new=$tmp/$1
  if [ ! -x "$target/$program" ]; then
    mkdir "$new"
    curl -fsSL --retry 2 --max-time 600 "$url" -o "$tmp/$name.file"
    echo "$sum  $tmp/$name.file" | "${kind}sum" --check --quiet
    case $url in
    *.tar.gz | *.tgz) tar xzf "$tmp/$name.file" --no-same-owner -C "$new" ;;
    *) install -m 0755 "$tmp/$name.file" "$new/$program" ;;
    esac
    chmod 0755 "$new/$program"
    "$new/$program" --version > /dev/null
    rm -rf "$target"; mv "$new" "$target"
  fi
  ln -s "$target/$program" "$tmp/$name.link"; mv -T "$tmp/$name.link" "$root/bin/$name"
  echo "$name $version"
}

jobs=()
install_one codex 0.169.1 package/vendor/x86_64-unknown-linux-musl/bin/codex \
  https://registry.npmjs.org/@openai/codex/-/codex-0.169.1-linux-x64.tgz sha512 \
  2a694743f941f63727f18cb9cffb560a948fb2a06f237a54fb43d43dc72bfa92a2894d8d2520af65c003eecddd98816ae59bc662d19c4a7d8a74515d68f4080a & jobs+=($!)
install_one claude 2.1.358 claude \
  https://downloads.claude.ai/claude-code-releases/2.1.358/linux-x64/claude sha256 \
  b4867406bbf4053e627d466a46dde08b509962e4f0cd240deefc08ed440617d5 & jobs+=($!)
install_one agy 1.6.4 antigravity \
  https://storage.googleapis.com/antigravity-public/antigravity-cli/1.6.4-4620199824064512/linux-x64/cli_linux_x64.tar.gz sha512 \
  ec5844c3130cd78b9ccdb10ec9bf6f6ec960933b4cc3efe7c23c6a80b4635591d2a4b3cc9d8e25c5afe0b60adddca3452cbea67112bade42f09240ad5e1d3272 & jobs+=($!)
failed=0
for job in "${jobs[@]}"; do wait "$job" || failed=1; done
[ $failed = 0 ] || { echo "Có CLI chưa cài được, bản đang dùng giữ nguyên" >&2; exit 1; }
echo "Đã cài vào $root/bin"
