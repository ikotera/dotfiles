# Rust cargo path
. "$HOME/.cargo/env"

# ~/.local/bin を ~/.cargo/bin より前に置く。~/.local/bin/cargo は bin/build-queue への symlink で、
# 重いビルドを Mac 全体で1本ずつに並べる。.zshenv に書くのは、エージェントが起動する
# 非対話・非ログインのシェル（zsh -c）でも順番待ちを効かせるため。
path=("$HOME/.local/bin" ${path:#$HOME/.local/bin})
