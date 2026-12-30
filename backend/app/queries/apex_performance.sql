WITH eligible_teachers AS (
    SELECT DISTINCT
        e.global_teacher_id,
        e.teacher_code,
        e.teacher_name,
        e.teacher_apex AS base_apex,
        e.employment_type,
        vt.teacher_birth_date AS dob,
        COALESCE(vt.teacher_phone, e.teacher_phone) AS phone,
        COALESCE(vt.teacher_email, e.teacher_email) AS email,
        vt.ttc_year AS vt_ttc_year
    FROM mv_teacher_eligibility e
    LEFT JOIN view_teacher vt
      ON e.global_teacher_id = vt.global_teacher_id
    WHERE {{ELIGIBILITY_WHERE_CLAUSE}}
),
earliest_ttc AS (
    SELECT
        tct.global_teacher_id,
        MIN(NULLIF(TRIM(tct.ttc_year::text), '')) AS earliest_ttc_date
    FROM teacher_course_type tct
    WHERE COALESCE(tct.is_deleted_prod, 0) = 0
      AND NULLIF(TRIM(tct.ttc_year::text), '') IS NOT NULL
    GROUP BY tct.global_teacher_id
),
taught_stats AS (
    SELECT
        v.global_teacher_id,
        COUNT(DISTINCT v.global_event_id) AS courses_taught,
        COALESCE(SUM(v.participants_attended), 0) AS total_participants,
        COALESCE(ROUND(AVG(v.participants_attended)::numeric, 1), 0) AS avg_participants_per_course
    FROM v_llm_secure_teacher_performance v
    WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
      AND {{TAUGHT_WHERE_CLAUSE}}
    GROUP BY v.global_teacher_id
)
SELECT
    et.teacher_code,
    et.teacher_name,
    et.base_apex,
    et.employment_type,
    et.dob,
    et.phone,
    et.email,
    COALESCE(ettc.earliest_ttc_date, NULLIF(TRIM(et.vt_ttc_year::text), '')) AS teacher_since,
    COALESCE(ts.courses_taught, 0) AS courses_taught,
    COALESCE(ts.total_participants, 0) AS total_participants,
    COALESCE(ts.avg_participants_per_course, 0) AS avg_participants_per_course
FROM eligible_teachers et
LEFT JOIN earliest_ttc ettc
  ON et.global_teacher_id = ettc.global_teacher_id
LEFT JOIN taught_stats ts
  ON et.global_teacher_id = ts.global_teacher_id
ORDER BY total_participants DESC, courses_taught DESC, et.teacher_name ASC
LIMIT 1000000
