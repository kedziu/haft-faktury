#!/usr/bin/env bash
# Aktualizacja wszystkich trzech aplikacji Vault z konsoli kontenera (LXC 102, root): vault-update
# Błąd jednej nie zatrzymuje pozostałych; na końcu podsumowanie. Kod wyjścia 1, gdy coś się nie udało.
set -uo pipefail

GOOGLE=${VAULT_GOOGLE_DIR:-/opt/google-vault}
ANDROID=${VAULT_ANDROID_DIR:-/opt/vault-android}
INVOICE=${VAULT_INVOICE_DIR:-/opt/invoice}
KEY=${VAULT_ANDROID_KEY:-/root/.ssh/vault-android}

apps_script() { cd "$GOOGLE" && git pull --ff-only && npm install --no-audit --no-fund && npm run deploy; }

android() {
  if [ ! -d "$ANDROID/.git" ]; then
    [ -f "$KEY" ] || { mkdir -p "$(dirname "$KEY")" && ssh-keygen -q -t ed25519 -N '' -C vault-android -f "$KEY"; } || return 1
    local cmd="ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
    if ! GIT_SSH_COMMAND=$cmd git clone git@github.com:kedziu/vault-android.git "$ANDROID"; then
      printf '\nJednorazowo dodaj ten klucz (bez prawa zapisu) i uruchom vault-update jeszcze raz:\nhttps://github.com/kedziu/vault-android/settings/keys/new\n\n%s\n' "$(cat "$KEY.pub")"
      return 1
    fi
    git -C "$ANDROID" config core.sshCommand "$cmd"
  fi
  git -C "$ANDROID" pull --ff-only && chmod -R a+rX "$ANDROID/wydanie" && cat "$ANDROID/wydanie/wersja.json"
}

container() { cd "$INVOICE" && git pull --ff-only && bash deploy/install.sh; }

main() {
  local summary="" failed=0
  step() { # nazwa, funkcja
    printf '\n=== %s ===\n' "$1"
    if ("$2"); then summary+="OK    $1"$'\n'; else summary+="BŁĄD  $1"$'\n'; failed=1; fi
  }
  step "Apps Script" apps_script
  step "Telefon (APK)" android
  step "Kontener" container
  printf '\n=== Podsumowanie ===\n%s' "$summary"
  return $failed
}

# całość wczytana przed startem: git pull może podmienić ten plik w trakcie
main "$@"; exit
