#!/usr/bin/env bash
set -euo pipefail

DB_NAME="${DB_NAME:-callcare}"

echo
echo "=== CallCare Verified Encounter Start ==="
echo

read -r -p "Legal first name: " FIRST_NAME
read -r -p "Legal last name: " LAST_NAME
read -r -p "Date of birth (YYYY-MM-DD): " DOB
read -r -s -p "Verbal PIN: " VERBAL_PIN
echo
read -r -p "Chief complaint: " CHIEF_COMPLAINT
read -r -p "Call SID (optional): " CALL_SID
read -r -p "Pathway ID (optional): " PATHWAY_ID

if [[ ! "$DOB" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo
  echo "ERROR: Date of birth must be YYYY-MM-DD, for example 1978-08-05"
  exit 1
fi

psql "$DB_NAME" \
  -v FIRST_NAME="$FIRST_NAME" \
  -v LAST_NAME="$LAST_NAME" \
  -v DOB="$DOB" \
  -v VERBAL_PIN="$VERBAL_PIN" \
  -v CHIEF_COMPLAINT="$CHIEF_COMPLAINT" \
  -v CALL_SID="$CALL_SID" \
  -v PATHWAY_ID="$PATHWAY_ID" <<'SQL'
CREATE EXTENSION IF NOT EXISTS pgcrypto;

BEGIN;

CREATE TEMP TABLE tmp_verified_patient AS
SELECT
  p.id AS patient_id,
  p.chart_number,
  p.legal_first_name,
  p.legal_last_name,
  p.date_of_birth
FROM callcare.patients p
JOIN callcare.patient_auth pa
  ON pa.patient_id = p.id
WHERE lower(p.legal_first_name) = lower(:'FIRST_NAME')
  AND lower(p.legal_last_name) = lower(:'LAST_NAME')
  AND p.date_of_birth = NULLIF(:'DOB', '')::date
  AND pa.verbal_pin_hash = crypt(:'VERBAL_PIN', pa.verbal_pin_hash)
LIMIT 1;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM tmp_verified_patient) THEN
    RAISE EXCEPTION 'Patient verification failed';
  END IF;
END
$$;

CREATE TEMP TABLE tmp_new_encounter AS
SELECT
  gen_random_uuid() AS encounter_id,
  patient_id
FROM tmp_verified_patient;

INSERT INTO callcare.encounters (
  id,
  patient_id,
  encounter_type,
  encounter_status,
  call_sid,
  pathway_id,
  chief_complaint,
  started_at,
  verified_name,
  verified_dob,
  verification_method,
  verification_success,
  initiated_by
)
SELECT
  e.encounter_id,
  e.patient_id,
  'telephone_async_review',
  'in_progress',
  NULLIF(:'CALL_SID', ''),
  NULLIF(:'PATHWAY_ID', ''),
  NULLIF(:'CHIEF_COMPLAINT', ''),
  now(),
  v.legal_first_name || ' ' || v.legal_last_name,
  v.date_of_birth,
  'dob_plus_verbal_pin',
  true,
  'patient_call'
FROM tmp_new_encounter e
JOIN tmp_verified_patient v
  ON v.patient_id = e.patient_id;

INSERT INTO callcare.audit_events (
  id,
  actor_type,
  patient_id,
  encounter_id,
  event_type,
  event_json
)
SELECT
  gen_random_uuid(),
  'system',
  e.patient_id,
  e.encounter_id,
  'encounter_started',
  jsonb_build_object(
    'verification_method', 'dob_plus_verbal_pin',
    'chief_complaint', NULLIF(:'CHIEF_COMPLAINT', ''),
    'call_sid', NULLIF(:'CALL_SID', ''),
    'pathway_id', NULLIF(:'PATHWAY_ID', '')
  )
FROM tmp_new_encounter e;

COMMIT;

SELECT jsonb_pretty(
  jsonb_build_object(
    'encounter_id', e.id,
    'chart_number', p.chart_number,
    'patient_name', p.legal_first_name || ' ' || p.legal_last_name,
    'date_of_birth', p.date_of_birth,
    'chief_complaint', e.chief_complaint,
    'encounter_status', e.encounter_status,
    'preferred_pharmacy',
      (
        SELECT jsonb_build_object(
          'name', ph.name,
          'address_line_1', ph.address_line_1,
          'city', ph.city,
          'state', ph.state,
          'postal_code', ph.postal_code,
          'phone', ph.phone,
          'fax', ph.fax,
          'ncpdp_id', ph.ncpdp_id
        )
        FROM callcare.patient_pharmacies pp
        JOIN callcare.pharmacies ph
          ON ph.id = pp.pharmacy_id
        WHERE pp.patient_id = p.id
          AND pp.is_preferred = true
        ORDER BY ph.created_at DESC
        LIMIT 1
      ),
    'medications',
      COALESCE(
        (
          SELECT jsonb_agg(
            jsonb_build_object(
              'medication_name', pm.medication_name,
              'strength', pm.strength,
              'dose_instructions', pm.dose_instructions,
              'route', pm.route,
              'frequency', pm.frequency
            )
            ORDER BY pm.created_at
          )
          FROM callcare.patient_medications pm
          WHERE pm.patient_id = p.id
            AND pm.is_current = true
        ),
        '[]'::jsonb
      ),
    'allergies',
      COALESCE(
        (
          SELECT jsonb_agg(
            jsonb_build_object(
              'allergen', pa2.allergen,
              'reaction', pa2.reaction,
              'severity', pa2.severity
            )
            ORDER BY pa2.created_at
          )
          FROM callcare.patient_allergies pa2
          WHERE pa2.patient_id = p.id
            AND pa2.is_active = true
        ),
        '[]'::jsonb
      ),
    'conditions',
      COALESCE(
        (
          SELECT jsonb_agg(
            jsonb_build_object(
              'condition_name', pc.condition_name,
              'status', pc.status
            )
            ORDER BY pc.created_at
          )
          FROM callcare.patient_conditions pc
          WHERE pc.patient_id = p.id
        ),
        '[]'::jsonb
      )
  )
)
FROM callcare.encounters e
JOIN callcare.patients p
  ON p.id = e.patient_id
WHERE e.id = (SELECT encounter_id FROM tmp_new_encounter);
SQL

echo
echo "Done."
