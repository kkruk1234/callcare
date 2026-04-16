#!/usr/bin/env bash
set -euo pipefail

DB_NAME="${DB_NAME:-callcare}"

NEXT_CHART_NUMBER="$(psql -At "$DB_NAME" <<'SQL'
WITH last_num AS (
  SELECT COALESCE(MAX(NULLIF(regexp_replace(chart_number, '[^0-9]', '', 'g'), '')::bigint), 0) AS n
  FROM callcare.patients
)
SELECT 'CC-' || lpad((n + 1)::text, 8, '0')
FROM last_num;
SQL
)"

echo
echo "=== CallCare Patient Entry ==="
echo
echo "Assigned chart number: $NEXT_CHART_NUMBER"
echo

read -r -p "Legal first name: " FIRST_NAME
read -r -p "Legal middle name (optional): " MIDDLE_NAME
read -r -p "Legal last name: " LAST_NAME
read -r -p "Preferred name (optional): " PREFERRED_NAME
read -r -p "Date of birth (YYYY-MM-DD): " DOB
read -r -p "Sex at birth (female/male/other/unknown): " SEX_AT_BIRTH
read -r -p "Phone number: " PHONE_NUMBER
read -r -p "Email (optional): " EMAIL

echo
echo "Address"
read -r -p "Address line 1: " ADDRESS_LINE_1
read -r -p "Address line 2 (optional): " ADDRESS_LINE_2
read -r -p "City: " CITY
read -r -p "State (2-letter): " STATE
read -r -p "ZIP code: " POSTAL_CODE
read -r -p "County name: " COUNTY_NAME
read -r -p "County FIPS (optional): " COUNTY_FIPS
read -r -p "Rural eligible? (true/false): " RURAL_ELIGIBLE
read -r -p "Rural eligibility source (optional, example manual_staff_entry): " RURAL_SOURCE

echo
echo "Verification / communication"
read -r -s -p "Verbal PIN: " VERBAL_PIN
echo
read -r -p "Email notifications enabled? (true/false): " EMAIL_NOTIFICATIONS
read -r -p "Portal access enabled? (true/false): " PORTAL_ACCESS
read -r -p "USPS mail enabled? (true/false): " USPS_MAIL
read -r -p "Preferred written language (example en): " WRITTEN_LANGUAGE
read -r -p "Allow voicemail? (true/false): " ALLOW_VOICEMAIL

echo
echo "Preferred pharmacy"
read -r -p "Pharmacy name (optional): " PHARMACY_NAME
read -r -p "Pharmacy address line 1 (optional): " PHARMACY_ADDRESS_LINE_1
read -r -p "Pharmacy address line 2 (optional): " PHARMACY_ADDRESS_LINE_2
read -r -p "Pharmacy city (optional): " PHARMACY_CITY
read -r -p "Pharmacy state (optional): " PHARMACY_STATE
read -r -p "Pharmacy ZIP code (optional): " PHARMACY_POSTAL_CODE
read -r -p "Pharmacy phone (optional): " PHARMACY_PHONE
read -r -p "Pharmacy fax (optional): " PHARMACY_FAX
read -r -p "Pharmacy NCPDP ID (optional): " PHARMACY_NCPDP_ID

echo
echo "Optional initial chart info"
read -r -p "Medication name (optional): " MED_NAME
read -r -p "Medication strength (optional): " MED_STRENGTH
read -r -p "Medication instructions (optional): " MED_INSTR
read -r -p "Medication route (optional): " MED_ROUTE
read -r -p "Medication frequency (optional): " MED_FREQ

read -r -p "Allergy (optional, example NKDA): " ALLERGEN
read -r -p "Allergy reaction (optional): " ALLERGY_REACTION
read -r -p "Allergy severity (optional): " ALLERGY_SEVERITY

read -r -p "Condition (optional): " CONDITION_NAME
read -r -p "Condition status (optional, example active): " CONDITION_STATUS

read -r -p "Social history note (optional, example previous smoker): " SOCIAL_NOTE

CHART_NUMBER="$NEXT_CHART_NUMBER"

if [[ ! "$DOB" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo
  echo "ERROR: Date of birth must be YYYY-MM-DD, for example 1978-08-05"
  exit 1
fi

if [[ -z "$VERBAL_PIN" ]]; then
  echo
  echo "ERROR: Verbal PIN cannot be blank."
  exit 1
fi

psql "$DB_NAME" \
  -v CHART_NUMBER="$CHART_NUMBER" \
  -v FIRST_NAME="$FIRST_NAME" \
  -v MIDDLE_NAME="$MIDDLE_NAME" \
  -v LAST_NAME="$LAST_NAME" \
  -v PREFERRED_NAME="$PREFERRED_NAME" \
  -v DOB="$DOB" \
  -v SEX_AT_BIRTH="$SEX_AT_BIRTH" \
  -v PHONE_NUMBER="$PHONE_NUMBER" \
  -v EMAIL="$EMAIL" \
  -v ADDRESS_LINE_1="$ADDRESS_LINE_1" \
  -v ADDRESS_LINE_2="$ADDRESS_LINE_2" \
  -v CITY="$CITY" \
  -v STATE="$STATE" \
  -v POSTAL_CODE="$POSTAL_CODE" \
  -v COUNTY_NAME="$COUNTY_NAME" \
  -v COUNTY_FIPS="$COUNTY_FIPS" \
  -v RURAL_ELIGIBLE="$RURAL_ELIGIBLE" \
  -v RURAL_SOURCE="$RURAL_SOURCE" \
  -v VERBAL_PIN="$VERBAL_PIN" \
  -v EMAIL_NOTIFICATIONS="$EMAIL_NOTIFICATIONS" \
  -v PORTAL_ACCESS="$PORTAL_ACCESS" \
  -v USPS_MAIL="$USPS_MAIL" \
  -v WRITTEN_LANGUAGE="$WRITTEN_LANGUAGE" \
  -v ALLOW_VOICEMAIL="$ALLOW_VOICEMAIL" \
  -v PHARMACY_NAME="$PHARMACY_NAME" \
  -v PHARMACY_ADDRESS_LINE_1="$PHARMACY_ADDRESS_LINE_1" \
  -v PHARMACY_ADDRESS_LINE_2="$PHARMACY_ADDRESS_LINE_2" \
  -v PHARMACY_CITY="$PHARMACY_CITY" \
  -v PHARMACY_STATE="$PHARMACY_STATE" \
  -v PHARMACY_POSTAL_CODE="$PHARMACY_POSTAL_CODE" \
  -v PHARMACY_PHONE="$PHARMACY_PHONE" \
  -v PHARMACY_FAX="$PHARMACY_FAX" \
  -v PHARMACY_NCPDP_ID="$PHARMACY_NCPDP_ID" \
  -v MED_NAME="$MED_NAME" \
  -v MED_STRENGTH="$MED_STRENGTH" \
  -v MED_INSTR="$MED_INSTR" \
  -v MED_ROUTE="$MED_ROUTE" \
  -v MED_FREQ="$MED_FREQ" \
  -v ALLERGEN="$ALLERGEN" \
  -v ALLERGY_REACTION="$ALLERGY_REACTION" \
  -v ALLERGY_SEVERITY="$ALLERGY_SEVERITY" \
  -v CONDITION_NAME="$CONDITION_NAME" \
  -v CONDITION_STATUS="$CONDITION_STATUS" \
  -v SOCIAL_NOTE="$SOCIAL_NOTE" <<'SQL'
CREATE EXTENSION IF NOT EXISTS pgcrypto;

BEGIN;

CREATE TEMP TABLE tmp_new_patient AS
SELECT
  gen_random_uuid() AS patient_id,
  gen_random_uuid() AS address_id,
  gen_random_uuid() AS consent_id,
  gen_random_uuid() AS audit_id;

INSERT INTO callcare.patients (
  id,
  chart_number,
  legal_first_name,
  legal_middle_name,
  legal_last_name,
  preferred_name,
  date_of_birth,
  sex_at_birth,
  phone_number,
  email
)
SELECT
  patient_id,
  NULLIF(:'CHART_NUMBER', ''),
  NULLIF(:'FIRST_NAME', ''),
  NULLIF(:'MIDDLE_NAME', ''),
  NULLIF(:'LAST_NAME', ''),
  NULLIF(:'PREFERRED_NAME', ''),
  NULLIF(:'DOB', '')::date,
  NULLIF(:'SEX_AT_BIRTH', ''),
  NULLIF(:'PHONE_NUMBER', ''),
  NULLIF(:'EMAIL', '')
FROM tmp_new_patient;

INSERT INTO callcare.patient_auth (
  patient_id,
  verbal_pin_hash,
  portal_enabled
)
SELECT
  patient_id,
  crypt(:'VERBAL_PIN', gen_salt('bf')),
  CASE WHEN lower(:'PORTAL_ACCESS') = 'true' THEN true ELSE false END
FROM tmp_new_patient;

INSERT INTO callcare.patient_addresses (
  id,
  patient_id,
  address_line_1,
  address_line_2,
  city,
  state,
  postal_code,
  county_name,
  county_fips,
  is_current,
  is_mailing_address,
  rural_eligible,
  rural_eligibility_source,
  rural_eligibility_checked_at
)
SELECT
  address_id,
  patient_id,
  NULLIF(:'ADDRESS_LINE_1', ''),
  NULLIF(:'ADDRESS_LINE_2', ''),
  NULLIF(:'CITY', ''),
  NULLIF(:'STATE', ''),
  NULLIF(:'POSTAL_CODE', ''),
  NULLIF(:'COUNTY_NAME', ''),
  NULLIF(:'COUNTY_FIPS', ''),
  true,
  true,
  CASE WHEN lower(:'RURAL_ELIGIBLE') = 'true' THEN true ELSE false END,
  NULLIF(:'RURAL_SOURCE', ''),
  now()
FROM tmp_new_patient;

INSERT INTO callcare.patient_communication_preferences (
  patient_id,
  email_notifications_enabled,
  portal_access_enabled,
  usps_mail_enabled,
  preferred_written_language,
  allow_voicemail
)
SELECT
  patient_id,
  CASE WHEN lower(:'EMAIL_NOTIFICATIONS') = 'true' THEN true ELSE false END,
  CASE WHEN lower(:'PORTAL_ACCESS') = 'true' THEN true ELSE false END,
  CASE WHEN lower(:'USPS_MAIL') = 'true' THEN true ELSE false END,
  NULLIF(:'WRITTEN_LANGUAGE', ''),
  CASE WHEN lower(:'ALLOW_VOICEMAIL') = 'true' THEN true ELSE false END
FROM tmp_new_patient;

INSERT INTO callcare.patient_consents (
  id,
  patient_id,
  consent_type,
  consent_version,
  status,
  signed_at,
  capture_method
)
SELECT
  consent_id,
  patient_id,
  'treatment_consent',
  'v1',
  'signed',
  now(),
  'manual_staff_entry'
FROM tmp_new_patient;

INSERT INTO callcare.patient_medications (
  id,
  patient_id,
  medication_name,
  strength,
  dose_instructions,
  route,
  frequency,
  source,
  verification_status
)
SELECT
  gen_random_uuid(),
  patient_id,
  NULLIF(:'MED_NAME', ''),
  NULLIF(:'MED_STRENGTH', ''),
  NULLIF(:'MED_INSTR', ''),
  NULLIF(:'MED_ROUTE', ''),
  NULLIF(:'MED_FREQ', ''),
  'manual_staff_entry',
  'staff_entered'
FROM tmp_new_patient
WHERE NULLIF(:'MED_NAME', '') IS NOT NULL;

INSERT INTO callcare.patient_allergies (
  id,
  patient_id,
  allergen,
  reaction,
  severity,
  source,
  verification_status
)
SELECT
  gen_random_uuid(),
  patient_id,
  NULLIF(:'ALLERGEN', ''),
  NULLIF(:'ALLERGY_REACTION', ''),
  NULLIF(:'ALLERGY_SEVERITY', ''),
  'manual_staff_entry',
  'staff_entered'
FROM tmp_new_patient
WHERE NULLIF(:'ALLERGEN', '') IS NOT NULL;

INSERT INTO callcare.patient_conditions (
  id,
  patient_id,
  condition_name,
  status,
  source,
  verification_status
)
SELECT
  gen_random_uuid(),
  patient_id,
  NULLIF(:'CONDITION_NAME', ''),
  NULLIF(:'CONDITION_STATUS', ''),
  'manual_staff_entry',
  'staff_entered'
FROM tmp_new_patient
WHERE NULLIF(:'CONDITION_NAME', '') IS NOT NULL;

INSERT INTO callcare.patient_social_history (
  id,
  patient_id,
  domain,
  value_text,
  source,
  verification_status
)
SELECT
  gen_random_uuid(),
  patient_id,
  'general',
  NULLIF(:'SOCIAL_NOTE', ''),
  'manual_staff_entry',
  'staff_entered'
FROM tmp_new_patient
WHERE NULLIF(:'SOCIAL_NOTE', '') IS NOT NULL;

INSERT INTO callcare.pharmacies (
  id,
  name,
  address_line_1,
  address_line_2,
  city,
  state,
  postal_code,
  phone,
  fax,
  ncpdp_id
)
SELECT
  gen_random_uuid(),
  NULLIF(:'PHARMACY_NAME', ''),
  NULLIF(:'PHARMACY_ADDRESS_LINE_1', ''),
  NULLIF(:'PHARMACY_ADDRESS_LINE_2', ''),
  NULLIF(:'PHARMACY_CITY', ''),
  NULLIF(:'PHARMACY_STATE', ''),
  NULLIF(:'PHARMACY_POSTAL_CODE', ''),
  NULLIF(:'PHARMACY_PHONE', ''),
  NULLIF(:'PHARMACY_FAX', ''),
  NULLIF(:'PHARMACY_NCPDP_ID', '')
WHERE NULLIF(:'PHARMACY_NAME', '') IS NOT NULL;

INSERT INTO callcare.patient_pharmacies (
  id,
  patient_id,
  pharmacy_id,
  is_preferred
)
SELECT
  gen_random_uuid(),
  p.patient_id,
  ph.id,
  true
FROM tmp_new_patient p
JOIN callcare.pharmacies ph
  ON ph.name = NULLIF(:'PHARMACY_NAME', '')
 AND COALESCE(ph.phone, '') = COALESCE(NULLIF(:'PHARMACY_PHONE', ''), '')
 AND COALESCE(ph.postal_code, '') = COALESCE(NULLIF(:'PHARMACY_POSTAL_CODE', ''), '')
WHERE NULLIF(:'PHARMACY_NAME', '') IS NOT NULL
ORDER BY ph.created_at DESC
LIMIT 1;

INSERT INTO callcare.audit_events (
  id,
  actor_type,
  patient_id,
  event_type,
  event_json
)
SELECT
  audit_id,
  'staff',
  patient_id,
  'patient_created',
  jsonb_build_object(
    'chart_number', :'CHART_NUMBER',
    'capture_method', 'manual_staff_entry'
  )
FROM tmp_new_patient;

COMMIT;

SELECT
  p.chart_number,
  p.legal_first_name,
  p.legal_last_name,
  p.date_of_birth
FROM callcare.patients p
WHERE p.chart_number = :'CHART_NUMBER';

SELECT
  ph.name,
  ph.city,
  ph.state,
  ph.phone,
  pp.is_preferred
FROM callcare.patient_pharmacies pp
JOIN callcare.patients p
  ON p.id = pp.patient_id
JOIN callcare.pharmacies ph
  ON ph.id = pp.pharmacy_id
WHERE p.chart_number = :'CHART_NUMBER';
SQL

echo
echo "Done."
