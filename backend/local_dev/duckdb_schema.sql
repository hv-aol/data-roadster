-- Local development DuckDB mirror of the PostgreSQL 10.7 views & mapping table.
-- Kept separate from production code in backend/app/.

CREATE TABLE IF NOT EXISTS temp_course_id_mapping (
    id BIGINT,
    label VARCHAR,
    value VARCHAR,
    name VARCHAR,
    refresh_date TIMESTAMP
);

CREATE TABLE IF NOT EXISTS llm_course_id_mapping (
    course_type_id VARCHAR,
    course_name VARCHAR,
    label VARCHAR,
    desk_id INTEGER,
    is_active INTEGER DEFAULT 1,
    PRIMARY KEY (course_type_id, desk_id)
);

CREATE TABLE IF NOT EXISTS event (
    global_event_id VARCHAR PRIMARY KEY,
    ui_event_id VARCHAR,
    course_event_name VARCHAR,
    course_type VARCHAR,
    course_category VARCHAR,
    event_status VARCHAR,
    course_event_start_date DATE,
    course_event_end_date DATE,
    event_language VARCHAR,
    city VARCHAR,
    district_name VARCHAR,
    course_event_state VARCHAR,
    country VARCHAR,
    new_pax INTEGER,
    repeat_pax INTEGER,
    apex_name VARCHAR,
    course_desk_id INTEGER,
    desk_name VARCHAR,
    is_deleted_prod INTEGER
);

CREATE TABLE IF NOT EXISTS teacher (
    global_teacher_id VARCHAR PRIMARY KEY,
    teacher_code VARCHAR,
    "full_time/part_time" VARCHAR,
    "active/inactive" VARCHAR,
    ttc_year VARCHAR
);

CREATE TABLE IF NOT EXISTS teacher_course_type (
    global_teacher_id VARCHAR,
    course_type VARCHAR,
    course_type_name VARCHAR,
    teaching_status VARCHAR DEFAULT 'Active',
    is_deleted_prod INTEGER DEFAULT 0,
    ttc_year VARCHAR,
    course_type_id VARCHAR
);

CREATE TABLE IF NOT EXISTS contact (
    global_contact_id VARCHAR PRIMARY KEY,
    name VARCHAR,
    birth_date DATE,
    phone VARCHAR,
    gender VARCHAR,
    city VARCHAR,
    district_name VARCHAR,
    state VARCHAR,
    country VARCHAR,
    occupation VARCHAR,
    email VARCHAR,
    participant_age INTEGER,
    is_deleted_prod INTEGER
);

CREATE TABLE IF NOT EXISTS course_teacher_fact (
    global_teacher_id VARCHAR,
    global_event_id VARCHAR,
    participants INTEGER,
    refresh_type VARCHAR,
    is_deleted_prod INTEGER
);

CREATE TABLE IF NOT EXISTS participant_registration_fact (
    global_participant_id VARCHAR PRIMARY KEY,
    global_contact_id VARCHAR,
    global_event_id VARCHAR,
    registration_date DATE,
    participant_status VARCHAR,
    is_test INTEGER,
    is_deleted_prod INTEGER
);

CREATE TABLE IF NOT EXISTS payment_transactions (
    global_participant_id VARCHAR,
    tpsl_tnx_id VARCHAR,
    status INTEGER,
    created_date TIMESTAMP,
    paid_at TIMESTAMP,
    is_deleted_prod INTEGER
);

CREATE TABLE IF NOT EXISTS civicrm_course_participants_details (
    entity_id VARCHAR,
    participant_age INTEGER,
    participant_dob DATE
);

CREATE OR REPLACE VIEW v_llm_event_summary AS
WITH reg_counts AS (
    SELECT
        global_event_id,
        COUNT(global_participant_id) AS total_registered_participants
    FROM participant_registration_fact
    WHERE (is_test <> 1 OR is_test IS NULL)
      AND (is_deleted_prod = 0 OR is_deleted_prod IS NULL)
    GROUP BY global_event_id
)
SELECT
    e.global_event_id,
    e.ui_event_id AS program_id,
    e.course_event_name,
    e.course_type AS course_type_code,
    cm.course_type_id,
    cm.course_name,
    cm.label AS course_label,
    e.course_category,
    e.event_status,
    e.course_event_start_date AS event_start_date,
    e.course_event_end_date AS event_end_date,
    e.event_language,
    date_trunc('month', e.course_event_start_date)::DATE AS event_start_month,
    e.city AS event_city,
    e.district_name AS event_district,
    e.course_event_state AS event_state,
    e.country,
    COALESCE(rc.total_registered_participants, 0) AS total_registered_participants,
    COALESCE(e.new_pax, 0) AS new_participants_count,
    COALESCE(e.repeat_pax, 0) AS repeat_participants_count,
    e.apex_name,
    e.course_desk_id AS desk_id,
    e.desk_name
FROM event e
LEFT JOIN llm_course_id_mapping cm ON e.course_type = cm.course_type_id
LEFT JOIN reg_counts rc ON e.global_event_id = rc.global_event_id
WHERE (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
  AND e.ui_event_id IS NOT NULL;

CREATE OR REPLACE VIEW v_llm_secure_event_summary AS
SELECT * FROM v_llm_event_summary;

CREATE OR REPLACE VIEW v_llm_teacher_performance AS
SELECT
    ctf.global_teacher_id,
    t.teacher_code,
    c.name AS teacher_name,
    t."full_time/part_time" AS employment_type,
    t."active/inactive" AS teacher_status,
    ctf.global_event_id,
    e.course_event_name AS course_name,
    e.course_type,
    e.course_category,
    e.course_event_start_date AS event_start_date,
    date_trunc('month', e.course_event_start_date)::DATE AS event_start_month,
    e.course_event_state AS event_state,
    e.city AS event_city,
    e.district_name AS event_district,
    COALESCE(ctf.participants, COALESCE(e.new_pax, 0) + COALESCE(e.repeat_pax, 0)) AS participants_attended,
    ctf.refresh_type,
    e.apex_name,
    e.ui_event_id AS program_id,
    e.event_status,
    e.course_desk_id AS desk_id,
    e.desk_name
FROM course_teacher_fact ctf
JOIN teacher t ON ctf.global_teacher_id = t.global_teacher_id
JOIN contact c ON ctf.global_teacher_id = c.global_contact_id
LEFT JOIN event e ON ctf.global_event_id = e.global_event_id
WHERE (ctf.is_deleted_prod = 0 OR ctf.is_deleted_prod IS NULL)
  AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL);

CREATE OR REPLACE VIEW v_llm_secure_teacher_performance AS
SELECT * FROM v_llm_teacher_performance;

CREATE OR REPLACE VIEW mv_teacher_course_last_taught AS
SELECT
    ctf.global_teacher_id,
    CAST(e.course_type AS VARCHAR) AS course_type_id,
    e.course_desk_id AS desk_id,
    MAX(e.course_event_start_date) AS last_taught_date
FROM course_teacher_fact ctf
JOIN event e ON ctf.global_event_id = e.global_event_id
WHERE (ctf.is_deleted_prod = 0 OR ctf.is_deleted_prod IS NULL)
  AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
  AND COALESCE(e.event_status, 'Not Cancelled') != 'Cancelled'
GROUP BY ctf.global_teacher_id, CAST(e.course_type AS VARCHAR), e.course_desk_id;

CREATE OR REPLACE VIEW v_llm_participant_registrations AS
SELECT
    prf.global_participant_id,
    prf.global_contact_id,
    prf.global_event_id,
    prf.registration_date,
    date_trunc('month', prf.registration_date)::DATE AS registration_month,
    prf.participant_status,
    c.birth_date AS participant_dob,
    c.phone AS participant_phone,
    c.name AS participant_name,
    c.gender AS participant_gender,
    c.city AS participant_city,
    c.district_name AS participant_district,
    c.state AS participant_state,
    c.country AS participant_country,
    c.occupation AS participant_occupation,
    c.email AS participant_email,
    COALESCE(ccpd.participant_age, c.participant_age) AS participant_age,
    e.course_event_name,
    e.course_type,
    e.ui_event_id AS program_id,
    e.course_event_state AS event_state,
    e.district_name AS event_district,
    '560001' AS event_postal_code,
    e.course_event_start_date,
    cc.tpsl_tnx_id AS transaction_id,
    CASE
        WHEN cc.status = 1 THEN 'Pending'
        WHEN cc.status = 2 THEN 'Paid'
        WHEN cc.status = 3 THEN 'Received at Bank'
        WHEN cc.status = 4 THEN 'Failed'
        WHEN cc.status = 7 THEN 'Refunded'
        ELSE 'NA'
    END AS transaction_status,
    cc.created_date AS transaction_created_date,
    cc.paid_at AS transaction_paid_at,
    e.event_language,
    e.apex_name,
    e.course_desk_id AS desk_id
FROM participant_registration_fact prf
JOIN contact c ON prf.global_contact_id = c.global_contact_id AND (c.is_deleted_prod = 0 OR c.is_deleted_prod IS NULL)
LEFT JOIN payment_transactions cc ON prf.global_participant_id = cc.global_participant_id AND (cc.is_deleted_prod = 0 OR cc.is_deleted_prod IS NULL)
LEFT JOIN event e ON prf.global_event_id = e.global_event_id AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
LEFT JOIN civicrm_course_participants_details ccpd ON prf.global_participant_id = ('AOLT' || ccpd.entity_id)
WHERE (prf.is_test <> 1 OR prf.is_test IS NULL)
  AND (prf.is_deleted_prod = 0 OR prf.is_deleted_prod IS NULL)
  AND prf.registration_date IS NOT NULL;

CREATE OR REPLACE VIEW v_llm_secure_participant_registrations AS
SELECT * FROM v_llm_participant_registrations;

CREATE OR REPLACE VIEW view_teacher AS
SELECT
    t.global_teacher_id,
    t.teacher_code AS teacher_id,
    t.teacher_code,
    REPLACE(t."full_time/part_time", ' ', '') AS "full_time/part_time",
    t.ttc_year,
    t."active/inactive",
    c.name AS teacher_name,
    c.email AS teacher_email,
    c.phone AS teacher_phone,
    c.gender AS teacher_gender,
    c.birth_date AS teacher_birth_date,
    c.city AS teacher_city,
    c.state AS teacher_state,
    c.country AS teacher_country,
    c.district_name AS teacher_district,
    'India Apex' AS teacher_apex
FROM teacher t
JOIN contact c ON t.global_teacher_id = c.global_contact_id
WHERE t.teacher_code IS NOT NULL;

CREATE OR REPLACE VIEW mv_teacher_eligibility AS
SELECT
    vt.global_teacher_id,
    vt.teacher_code,
    vt.teacher_name,
    vt."full_time/part_time" AS employment_type,
    vt."active/inactive" AS teacher_status,
    vt.teacher_city,
    vt.teacher_district,
    vt.teacher_state,
    vt.teacher_apex,
    vt.teacher_email,
    vt.teacher_phone,
    CAST(tct.course_type_id AS VARCHAR) AS course_type_id,
    COALESCE(cm.course_name, tct.course_type_name, tct.course_type) AS course_name,
    cm.label AS course_label,
    cm.desk_id
FROM view_teacher vt
JOIN teacher_course_type tct
  ON vt.global_teacher_id = tct.global_teacher_id
JOIN llm_course_id_mapping cm
  ON CAST(tct.course_type_id AS VARCHAR) = CAST(cm.course_type_id AS VARCHAR)
WHERE COALESCE(tct.is_deleted_prod, 0) = 0
  AND COALESCE(tct.teaching_status, 'Active') != 'Inactive'
  AND COALESCE(cm.is_active, 1) = 1
  AND tct.course_type_id IS NOT NULL
  AND TRIM(CAST(tct.course_type_id AS VARCHAR)) <> '';

CREATE OR REPLACE VIEW v_llm_secure_mv_teacher_course_last_taught AS
SELECT * FROM mv_teacher_course_last_taught;

CREATE OR REPLACE VIEW v_llm_secure_mv_teacher_eligibility AS
SELECT * FROM mv_teacher_eligibility;
