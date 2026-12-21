#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"
load_backup_env() {
  local line key value first last
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    if [[ -z "$line" || "$line" == \#* ]]; then
      continue
    fi
    if [[ ! "$line" =~ ^([A-Z_][A-Z0-9_]*)=(.*)$ ]]; then
      echo "Ungültige Zeile in BACKUP_ENV_FILE: $line" >&2
      return 1
    fi
    key="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    if (( ${#value} >= 2 )); then
      first="${value:0:1}"
      last="${value: -1}"
      if [[ "$first" == "\"" && "$last" == "\"" ]] || [[ "$first" == "'" && "$last" == "'" ]]; then
        value="${value:1:${#value}-2}"
      fi
    fi
    case "$key" in
      NAS_BACKUP_DIR|BACKUP_PASSPHRASE|POSTGRES_PASSWORD|POSTGRES_USER|POSTGRES_DB|BACKUP_RETENTION_DAYS|COMPOSE_OVERLAY|BACKUP_ALLOW_ROOT_FS|BACKUP_EXPECTED_MOUNT)
        printf -v "$key" '%s' "$value"
        export "$key"
        ;;
      *)
        echo "Unbekannte Variable in BACKUP_ENV_FILE: $key" >&2
        return 1
        ;;
    esac
  done < "$BACKUP_ENV_FILE"
}

if [[ -n "${BACKUP_ENV_FILE:-}" ]]; then
  if [[ ! -f "$BACKUP_ENV_FILE" || ! -r "$BACKUP_ENV_FILE" ]]; then
    echo "BACKUP_ENV_FILE ist nicht lesbar: $BACKUP_ENV_FILE" >&2
    exit 1
  fi
  ENV_UID="$(stat -c '%u' "$BACKUP_ENV_FILE")"
  ENV_MODE="$(stat -c '%a' "$BACKUP_ENV_FILE")"
  if [[ "$ENV_UID" != "0" && "$ENV_UID" != "$(id -u)" ]]; then
    echo "BACKUP_ENV_FILE muss root oder dem Cron-Benutzer gehören." >&2
    exit 1
  fi
  if (( (8#$ENV_MODE & 077) != 0 )); then
    echo "BACKUP_ENV_FILE darf nur vom Besitzer gelesen/ geschrieben werden (z. B. 600)." >&2
    exit 1
  fi
  load_backup_env
fi

: "${NAS_BACKUP_DIR:?NAS_BACKUP_DIR muss auf einen verschlüsselten NAS-Ordner zeigen.}"
: "${BACKUP_PASSPHRASE:?BACKUP_PASSPHRASE muss gesetzt sein.}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD muss gesetzt sein.}"
: "${BACKUP_EXPECTED_MOUNT:?BACKUP_EXPECTED_MOUNT muss der erwartete NAS-Mountpunkt sein.}"

if (( ${#BACKUP_PASSPHRASE} < 16 )); then
  echo "BACKUP_PASSPHRASE muss mindestens 16 Zeichen lang sein." >&2
  exit 1
fi
if [[ ! -d "$NAS_BACKUP_DIR" ]]; then
  echo "NAS_BACKUP_DIR existiert nicht oder ist nicht gemountet: $NAS_BACKUP_DIR" >&2
  exit 1
fi
for required_command in docker gpg tar flock findmnt stat; do
  if ! command -v "$required_command" >/dev/null 2>&1; then
    echo "Benötigtes Kommando fehlt: $required_command" >&2
    exit 1
  fi
done

EXPECTED_MOUNT="${BACKUP_EXPECTED_MOUNT%/}"
if [[ -z "$EXPECTED_MOUNT" ]]; then
  EXPECTED_MOUNT="/"
fi
BACKUP_TARGET="$(findmnt -T "$NAS_BACKUP_DIR" -n -o TARGET)"
if [[ "$EXPECTED_MOUNT" == "/" ]]; then
  if [[ "${BACKUP_ALLOW_ROOT_FS:-0}" != "1" ]]; then
    echo "Der erwartete Mount ist `/`. Bitte einen NAS-Mount konfigurieren oder BACKUP_ALLOW_ROOT_FS=1 explizit setzen." >&2
    exit 1
  fi
elif [[ "$BACKUP_TARGET" != "$EXPECTED_MOUNT" && "$BACKUP_TARGET" != "$EXPECTED_MOUNT/"* ]]; then
  echo "NAS_BACKUP_DIR liegt nicht im erwarteten NAS-Mount $EXPECTED_MOUNT (gefunden: $BACKUP_TARGET)." >&2
  exit 1
fi

POSTGRES_USER="${POSTGRES_USER:-versicherungen}"
POSTGRES_DB="${POSTGRES_DB:-versicherungen}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
if [[ ! "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "BACKUP_RETENTION_DAYS muss eine nichtnegative Ganzzahl sein." >&2
  exit 1
fi

COMPOSE_ARGS=(-f compose.yaml)
if [[ "${COMPOSE_OVERLAY:-0}" == "1" ]]; then
  COMPOSE_ARGS+=(-f compose.nas.yaml)
fi
COMPOSE=(docker compose "${COMPOSE_ARGS[@]}")

if ! "${COMPOSE[@]}" ps --status running --services | grep -qx app; then
  echo "Der App-Container muss für ein konsistentes Backup laufen." >&2
  exit 1
fi
APP_CONTAINER="$("${COMPOSE[@]}" ps -q app)"
if [[ -z "$APP_CONTAINER" ]]; then
  echo "Die App-Container-ID konnte nicht ermittelt werden." >&2
  exit 1
fi

exec 9< "$NAS_BACKUP_DIR"
if ! flock -n 9; then
  echo "Ein anderes Backup läuft bereits." >&2
  exit 1
fi

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="$NAS_BACKUP_DIR/policenakte-$TIMESTAMP.tar.gpg"
if [[ -e "$BACKUP_FILE" || -L "$BACKUP_FILE" ]]; then
  echo "Backup-Ziel existiert bereits: $BACKUP_FILE" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
OUTPUT_DIR="$(mktemp -d "$NAS_BACKUP_DIR/.policenakte-backup.XXXXXX")"
chmod 700 "$TMP_DIR" "$OUTPUT_DIR"
APP_STOPPED=0
cleanup() {
  if [[ "$APP_STOPPED" == "1" ]]; then
    "${COMPOSE[@]}" start app >/dev/null 2>&1 || \
      echo "Warnung: Der App-Container konnte nicht gestartet werden." >&2
  fi
  rm -rf "$TMP_DIR" "$OUTPUT_DIR"
}
trap cleanup EXIT

APP_STOPPED=1
"${COMPOSE[@]}" stop app
mkdir -p "$TMP_DIR/documents"
"${COMPOSE[@]}" exec -T -e PGPASSWORD db \
  pg_dump --format=custom --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" \
  > "$TMP_DIR/database.dump"
docker cp "$APP_CONTAINER:/data/uploads/." "$TMP_DIR/documents/"
tar -C "$TMP_DIR/documents" -cf "$TMP_DIR/documents.tar" .

tar -C "$TMP_DIR" -cf - database.dump documents.tar | \
  gpg --batch --yes --no-tty --pinentry-mode loopback \
    --symmetric --cipher-algo AES256 --passphrase-fd 3 \
    --output "$OUTPUT_DIR/backup.tar.gpg" 3<<< "$BACKUP_PASSPHRASE"

mv -n "$OUTPUT_DIR/backup.tar.gpg" "$BACKUP_FILE"
if [[ -e "$OUTPUT_DIR/backup.tar.gpg" ]]; then
  echo "Backup-Ziel wurde zwischenzeitlich erstellt: $BACKUP_FILE" >&2
  exit 1
fi

if command -v sha256sum >/dev/null 2>&1; then
  (cd "$NAS_BACKUP_DIR" && sha256sum "$(basename "$BACKUP_FILE")") \
    > "$OUTPUT_DIR/backup.tar.gpg.sha256"
  mv -n "$OUTPUT_DIR/backup.tar.gpg.sha256" "$BACKUP_FILE.sha256"
  if [[ -e "$OUTPUT_DIR/backup.tar.gpg.sha256" ]]; then
    echo "Prüfsummen-Ziel wurde zwischenzeitlich erstellt: $BACKUP_FILE.sha256" >&2
    exit 1
  fi
fi

find "$NAS_BACKUP_DIR" -maxdepth 1 -type f \
  \( -name 'policenakte-*.tar.gpg' -o \
     -name 'policenakte-*.tar.gpg.sha256' -o \
     -name 'capitol-versicherungsmanager-*.tar.gpg' -o \
     -name 'capitol-versicherungsmanager-*.tar.gpg.sha256' \) \
  -mtime "+$BACKUP_RETENTION_DAYS" -delete

printf 'Backup erstellt: %s\n' "$BACKUP_FILE"
