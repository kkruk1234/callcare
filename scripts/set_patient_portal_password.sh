#!/usr/bin/env bash
set -euo pipefail

DB_NAME="${DB_NAME:-callcare}"

read -r -p "Patient first name: " FIRST_NAME
read -r -p "Patient last name: " LAST_NAME
read -r -p "Date of birth (YYYY-MM-DD): " DOB
read -r -s -p "New portal password: " PORTAL_PASSWORD
echo

if [[ -z "$FIRST_NAME" || -z "$LAST_NAME" || -z "$DOB" || -z "$PORTAL_PASSWORD" ]]; then
  echo "ERROR: first name, last name, DOB, and password are required."
  exit 1
fi

if [[ ! "$PORTAL_PASSWORD" =~ [A-Z] ]]; then
  echo "ERROR: password must contain at least one uppercase letter."
  exit 1
fi

if [[ ! "$PORTAL_PASSWORD" =~ [a-z] ]]; then
  echo "ERROR: password must contain at least one lowercase letter."
  exit 1
fi

if [[ ! "$PORTAL_PASSWORD" =~ [0-9] ]]; then
  echo "ERROR: password must contain at least one number."
  exit 1
fi

if [[ ! "$PORTAL_PASSWORD" =~ [^A-Za-z0-9] ]]; then
  echo "ERROR: password must contain at least one symbol."
  exit 1
fi

if [[ ${#PORTAL_PASSWORD} -lt 12 ]]; then
  echo "ERROR: password must be at least 12 characters long."
  exit 1
fi

psql "$DB_NAME" -v FIRST_NAME="$FIRST_NAME" -v LAST_NAME="$LAST_NAME" -v DOB="$DOB" -v PORTAL_PASSWORD="$PORTAL_PASSWORD" <<'SQL'
CREATE EXTENSION IF NOT EXISTS pgcrypto;

WITH target_patient AS (
  SELECT id, chart_number
  FROM callcare.patients
  WHERE lower(legal_first_name) = lower(NULLIF(:'FIRST_NAME', ''))
    AND lower(legal_last_name) = lower(NULLIF(:'LAST_NAME', ''))
    AND date_of_birth = NULLIF(:'DOB', '')::date
  LIMIT 1
)
INSERT INTO callcare.portal_accounts (
  id,
  patient_id,
  username,
  password_hash,
  is_active,
  created_at,
  updated_at
)
SELECT
  gen_random_uuid(),
  tp.id,
  tp.chart_number,
  crypt(:'PORTAL_PASSWORD', gen_salt('bf')),
  true,
  now(),
  now()
FROM target_patient tp
ON CONFLICT (patient_id) DO UPDATE
SET
  username = EXCLUDED.username,
  password_hash = EXCLUDED.password_hash,
  is_active = true,
  updated_at = now();

UPDATE callcare.patient_auth pa
SET
  portal_enabled = true,
  updated_at = now()
FROM callcare.patients p
WHERE pa.patient_id = p.id
  AND lower(p.legal_first_name) = lower(NULLIF(:'FIRST_NAME', ''))
  AND lower(p.legal_last_name) = lower(NULLIF(:'LAST_NAME', ''))
  AND p.date_of_birth = NULLIF(:'DOB', '')::date;

SELECT
  p.chart_number,
  p.legal_first_name,
  p.legal_last_name,
  pa.portal_enabled,
  CASE WHEN porta.is_active THEN 'active' ELSE 'inactive' END AS portal_status
FROM callcare.patients p
JOIN callcare.patient_auth pa
  ON pa.patient_id = p.id
LEFT JOIN callcare.portal_accounts porta
  ON porta.patient_id = p.id
WHERE lower(p.legal_first_name) = lower(NULLIF(:'FIRST_NAME', ''))
  AND lower(p.legal_last_name) = lower(NULLIF(:'LAST_NAME', ''))
  AND p.date_of_birth = NULLIF(:'DOB', '')::date;
SQL
