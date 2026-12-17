#!/usr/bin/env bash
# Reset LearnShift local runtime state (downloads, generated quizzes, processed IDs, and students.csv)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

rm -rf "${ROOT_DIR}/downloads"
rm -rf "${ROOT_DIR}/quizzes"
rm -f "${ROOT_DIR}/processed_ids.json"

printf "timestamp,student,topic,questions,time_per_question,status\n" > "${ROOT_DIR}/students.csv"

echo "LearnShift reset complete:"
echo "  - Cleared downloads/"
echo "  - Cleared quizzes/"
echo "  - Removed processed_ids.json"
echo "  - Reset students.csv to base header"
