-- Reference DDL for PostgreSQL 10.23 Views & Tables
-- Note: PG 10.23 does not support `security_invoker = true` (introduced in PG 15),
-- so `v_llm_secure_*` views with `security_barrier = true` + `app.desk_ids` are used for RBAC.

-- 1. Event / Course Summary View
CREATE OR REPLACE VIEW public.v_llm_event_summary
AS WITH reg_counts AS (
         SELECT participant_registration_fact.global_event_id,
            count(participant_registration_fact.global_participant_id) AS total_registered_participants
           FROM participant_registration_fact
          WHERE (participant_registration_fact.is_test <> 1 OR participant_registration_fact.is_test IS NULL)
            AND (participant_registration_fact.is_deleted_prod = 0 OR participant_registration_fact.is_deleted_prod IS NULL)
          GROUP BY participant_registration_fact.global_event_id
        )
 SELECT e.global_event_id,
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
    date_trunc('month'::text, e.course_event_start_date)::date AS event_start_month,
    e.city AS event_city,
    e.district_name AS event_district,
    e.course_event_state AS event_state,
    e.country,
    COALESCE(rc.total_registered_participants, 0::bigint) AS total_registered_participants,
    COALESCE(e.new_pax, 0) AS new_participants_count,
    COALESCE(e.repeat_pax, 0) AS repeat_participants_count,
    e.apex_name,
    e.course_desk_id AS desk_id,
    e.desk_name
   FROM event e
     LEFT JOIN llm_course_id_mapping cm ON e.course_type::text = cm.course_type_id::text
     LEFT JOIN reg_counts rc ON e.global_event_id::text = rc.global_event_id::text
  WHERE (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
    AND e.ui_event_id IS NOT NULL
    AND e.course_event_start_date < (now()::date + '2 years'::interval);

-- 2. Secured Event Summary View
CREATE OR REPLACE VIEW public.v_llm_secure_event_summary
WITH (security_barrier = true) AS
SELECT *
FROM v_llm_event_summary vles
WHERE vles.desk_id = ANY (
    string_to_array(
        COALESCE(NULLIF(current_setting('app.desk_ids', true), ''), '-1'),
        ','
    )::int[]
);

-- 3. Teacher Performance View
CREATE OR REPLACE VIEW public.v_llm_teacher_performance
AS SELECT ctf.global_teacher_id,
    t.teacher_code,
    c.name AS teacher_name,
    t."full_time/part_time" AS employment_type,
    t."active/inactive" AS teacher_status,
    ctf.global_event_id,
    e.course_event_name AS course_name,
    e.course_type,
    e.course_category,
    e.course_event_start_date AS event_start_date,
    date_trunc('month'::text, e.course_event_start_date)::date AS event_start_month,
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
     JOIN teacher t ON ctf.global_teacher_id::text = t.global_teacher_id::text
     JOIN contact c ON ctf.global_teacher_id::text = c.global_contact_id::text
     LEFT JOIN event e ON ctf.global_event_id::text = e.global_event_id::text
  WHERE (ctf.is_deleted_prod = 0 OR ctf.is_deleted_prod IS NULL)
    AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL);

-- 4. Secured Teacher Performance View
CREATE OR REPLACE VIEW public.v_llm_secure_teacher_performance
WITH (security_barrier = true) AS
SELECT *
FROM v_llm_teacher_performance vltp
WHERE vltp.desk_id = ANY (
    string_to_array(
        COALESCE(NULLIF(current_setting('app.desk_ids', true), ''), '-1'),
        ','
    )::int[]
);

-- 4b. Materialized View for Teacher-Course Last Taught (for Inactive Teachers queries)
CREATE MATERIALIZED VIEW IF NOT EXISTS public.mv_teacher_course_last_taught AS
SELECT
    ctf.global_teacher_id,
    e.course_type::text AS course_type_id,
    e.course_desk_id AS desk_id,
    MAX(e.course_event_start_date) AS last_taught_date
FROM course_teacher_fact ctf
JOIN event e
  ON ctf.global_event_id = e.global_event_id
WHERE (ctf.is_deleted_prod = 0 OR ctf.is_deleted_prod IS NULL)
  AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
  AND COALESCE(e.event_status, 'Not Cancelled') != 'Cancelled'
GROUP BY ctf.global_teacher_id, e.course_type::text, e.course_desk_id;

-- 4c. Materialized View for Teacher Eligibility (for Inactive Teachers queries)
CREATE MATERIALIZED VIEW IF NOT EXISTS public.mv_teacher_eligibility AS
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
    tct.course_type_id::text AS course_type_id,
    COALESCE(cm.course_name, tct.course_type_name, tct.course_type) AS course_name,
    cm.label AS course_label,
    cm.desk_id
FROM view_teacher vt
JOIN teacher_course_type tct
  ON vt.global_teacher_id = tct.global_teacher_id
JOIN llm_course_id_mapping cm
  ON tct.course_type_id::text = cm.course_type_id::text
WHERE COALESCE(tct.is_deleted_prod, 0) = 0
  AND COALESCE(tct.teaching_status, 'Active') != 'Inactive'
  AND COALESCE(cm.is_active, 1) = 1
  AND tct.course_type_id IS NOT NULL
  AND TRIM(tct.course_type_id::text) <> '';

-- 4d. Materialized View Refresh Tracking Table
CREATE TABLE IF NOT EXISTS public.mv_refresh_status (
    view_name TEXT PRIMARY KEY,
    last_refreshed_at TIMESTAMPTZ,
    last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status TEXT NOT NULL,
    duration_ms DOUBLE PRECISION,
    error_message TEXT
);

-- 4e. Secured Views over Materialized Views (for NLP / LLM queries)
CREATE OR REPLACE VIEW public.v_llm_secure_mv_teacher_course_last_taught
WITH (security_barrier = true) AS
SELECT *
FROM mv_teacher_course_last_taught m
WHERE m.desk_id = ANY (
    string_to_array(
        COALESCE(NULLIF(current_setting('app.desk_ids', true), ''), '-1'),
        ','
    )::int[]
);

CREATE OR REPLACE VIEW public.v_llm_secure_mv_teacher_eligibility
WITH (security_barrier = true) AS
SELECT *
FROM mv_teacher_eligibility m
WHERE m.desk_id = ANY (
    string_to_array(
        COALESCE(NULLIF(current_setting('app.desk_ids', true), ''), '-1'),
        ','
    )::int[]
);

-- 5. Participant Registrations View
CREATE OR REPLACE VIEW public.v_llm_participant_registrations
AS SELECT prf.global_participant_id,
    prf.global_contact_id,
    prf.global_event_id,
    prf.registration_date,
    date_trunc('month'::text, prf.registration_date)::date AS registration_month,
    prf.participant_status,
    c.birth_date AS participant_dob,
    c.phone::text AS participant_phone,
    c.name AS participant_name,
    c.gender AS participant_gender,
    c.city AS participant_city,
    c.district_name AS participant_district,
    c.state AS participant_state,
    c.country AS participant_country,
    c.occupation AS participant_occupation,
    c.email::text AS participant_email,
        CASE
            WHEN ccpd.participant_age IS NOT NULL THEN ccpd.participant_age::integer
            WHEN ccpd.participant_dob IS NOT NULL THEN date_part('year'::text, age(e.course_event_start_date, ccpd.participant_dob::timestamp without time zone))::integer
            ELSE c.participant_age::integer
        END AS participant_age,
    e.course_event_name,
    e.course_type,
    e.ui_event_id AS program_id,
    e.course_event_state AS event_state,
    e.district_name AS event_district,
    e.postal_code AS event_postal_code,
    e.course_event_start_date,
    cc.tpsl_tnx_id AS transaction_id,
        CASE
            WHEN cc.status = 1 THEN 'Pending'::text
            WHEN cc.status = 2 THEN 'Paid'::text
            WHEN cc.status = 3 THEN 'Received at Bank'::text
            WHEN cc.status = 4 THEN 'Failed'::text
            WHEN cc.status = 5 THEN 'Awaited'::text
            WHEN cc.status = 6 THEN 'Transfered'::text
            WHEN cc.status = 7 THEN 'Refunded'::text
            WHEN cc.status = 8 THEN 'Refund Pending'::text
            WHEN cc.status = 9 THEN 'Refund Failed'::text
            WHEN cc.status = 10 THEN 'Refund Requested'::text
            WHEN cc.status = 11 THEN 'Refund Approved'::text
            WHEN cc.status = 12 THEN 'Refund Rejected'::text
            WHEN cc.status = 13 THEN 'User Aborted Payment'::text
            ELSE 'NA'::text
        END AS transaction_status,
    cc.created_date AS transaction_created_date,
    cc.paid_at AS transaction_paid_at,
    e.event_language,
    e.apex_name,
    e.course_desk_id AS desk_id
   FROM participant_registration_fact prf
     JOIN contact c ON prf.global_contact_id::text = c.global_contact_id::text AND (c.is_deleted_prod = 0 OR c.is_deleted_prod IS NULL)
     LEFT JOIN payment_transactions cc ON prf.global_participant_id::text = cc.global_participant_id AND (cc.is_deleted_prod = 0 OR cc.is_deleted_prod IS NULL)
     LEFT JOIN event e ON prf.global_event_id::text = e.global_event_id::text AND (e.is_deleted_prod = 0 OR e.is_deleted_prod IS NULL)
     LEFT JOIN civicrm_course_participants_details ccpd ON prf.global_participant_id::text = ('AOLT'::text || ccpd.entity_id::text)
  WHERE (prf.is_test <> 1 OR prf.is_test IS NULL)
    AND (prf.is_deleted_prod = 0 OR prf.is_deleted_prod IS NULL)
    AND prf.registration_date IS NOT NULL;

-- 6. Course ID Mapping Table
CREATE TABLE public.temp_course_id_mapping (
    id int8 NULL,
    "label" varchar(255) NULL,
    value varchar(128) NULL,
    "name" varchar(255) NULL,
    refresh_date timestamp NULL
);

-- 7. View Teacher 
-- public.view_teacher source

CREATE OR REPLACE VIEW public.view_teacher
AS SELECT t.global_teacher_id,
    t.teacher_id,
    t.teacher_code,
    replace(t."full_time/part_time"::text, ''::text, ''::text) AS "full_time/part_time",
    t.ttc_year,
    t."active/inactive",
    btrim(initcap(regexp_replace(c.name::text, '\s+'::text, ' '::text, 'g'::text))) AS teacher_name,
    c.email AS teacher_email,
    c.phone AS teacher_phone,
    c.gender AS teacher_gender,
    c.birth_date AS teacher_birth_date,
    c.city AS teacher_city,
    c.state AS teacher_state,
    c.country AS teacher_country,
    c.region AS teacher_region,
        CASE
            WHEN c.name::text ~ '[0-9]'::text AND length(c.name::text) = 32 THEN 1
            ELSE 0
        END AS is_md5,
    t.is_course_type_mapped,
    c.is_deleted AS is_contact_deleted,
    cc.country AS teacher_db_country,
    t.is_ssy_teacher,
    t.teacher_apex,
    c.district_name AS teacher_district,
        CASE
            WHEN tt.global_teacher_id IS NULL THEN 0
            ELSE 1
        END AS is_au_active,
        CASE
            WHEN tt_2023.global_teacher_id IS NULL THEN 0
            ELSE 1
        END AS is_au_active_2023
   FROM teacher t
     JOIN contact c ON t.global_teacher_id::text = c.global_contact_id::text
     LEFT JOIN country cc ON "substring"(t.global_teacher_id::text, 1, 2) = cc.iso_code
     LEFT JOIN ( SELECT c_1.global_teacher_id
           FROM course_teacher_fact c_1
             JOIN event e ON c_1.global_event_id::text = e.global_event_id::text
          WHERE e.course_event_start_date >= '2021-07-01 00:00:00'::timestamp without time zone AND e.course_event_start_date <= '2022-06-30 00:00:00'::timestamp without time zone AND (e.course_type::text = ANY (ARRAY['531'::character varying::text, '599'::character varying::text, '684'::character varying::text, '686'::character varying::text, '20'::character varying::text, '1'::character varying::text, '310'::character varying::text, '535'::character varying::text, '115'::character varying::text, '111'::character varying::text, '703'::character varying::text, '702'::character varying::text]))
          GROUP BY c_1.global_teacher_id) tt ON tt.global_teacher_id::text = t.global_teacher_id::text
     LEFT JOIN ( SELECT c_1.global_teacher_id
           FROM course_teacher_fact c_1
             JOIN event e ON c_1.global_event_id::text = e.global_event_id::text
          WHERE e.course_event_start_date >= '2022-07-01 00:00:00'::timestamp without time zone AND e.course_event_start_date <= '2023-06-30 00:00:00'::timestamp without time zone AND (e.course_type::text = ANY (ARRAY['531'::character varying::text, '599'::character varying::text, '684'::character varying::text, '686'::character varying::text, '20'::character varying::text, '1'::character varying::text, '310'::character varying::text, '535'::character varying::text, '115'::character varying::text, '111'::character varying::text, '703'::character varying::text, '702'::character varying::text]))
          GROUP BY c_1.global_teacher_id) tt_2023 ON tt_2023.global_teacher_id::text = t.global_teacher_id::text
  WHERE (btrim(initcap(regexp_replace(c.name::text, '\s+'::text, ' '::text, 'g'::text))) <> ALL (ARRAY['1bb1b9dfe46c1c5a86c3a670bb73d56f'::character varying::text, '766f602d99f94e644597ab1303f6ffc7'::character varying::text])) AND t.teacher_code IS NOT NULL;

-- 8. Secured Teacher Eligibility View (for negative/inactive teacher queries)
CREATE OR REPLACE VIEW public.v_llm_secure_teacher_eligibility
WITH (security_barrier = true) AS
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
    tct.course_type_id,
    COALESCE(cm.course_name, tct.course_type_name, tct.course_type) AS course_name,
    cm.label AS course_label,
    cm.desk_id,
    tct.teaching_status,
    tct.ttc_year
FROM view_teacher vt
JOIN teacher_course_type tct
  ON vt.global_teacher_id::text = tct.global_teacher_id::text
JOIN llm_course_id_mapping cm
  ON tct.course_type_id::text = cm.course_type_id::text
WHERE COALESCE(tct.is_deleted_prod, 0) = 0
  AND COALESCE(tct.teaching_status, 'Active') != 'Inactive'
  AND COALESCE(cm.is_active, 1) = 1
  AND tct.course_type_id IS NOT NULL
  AND TRIM(tct.course_type_id::text) <> ''
  AND cm.desk_id = ANY (
      string_to_array(
          COALESCE(NULLIF(current_setting('app.desk_ids', true), ''), '-1'),
          ','
      )::int[]
  );

