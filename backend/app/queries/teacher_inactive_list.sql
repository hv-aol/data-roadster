WITH active_in_window AS (
    SELECT DISTINCT m.global_teacher_id
    FROM mv_teacher_course_last_taught m
    WHERE {{MV_DESK_FILTER}}
      AND m.course_type_id IN ({{SELECTED_COURSE_IDS}})
      AND m.last_taught_date >= :date_from
      AND m.last_taught_date <= :date_to
),
inactive_rows AS (
    SELECT
        e.global_teacher_id,
        e.teacher_code,
        e.teacher_name,
        e.employment_type,
        e.teacher_status,
        e.teacher_city,
        e.teacher_district,
        e.teacher_state,
        e.teacher_apex,
        e.teacher_email,
        e.teacher_phone,
        e.course_name
    FROM mv_teacher_eligibility e
    LEFT JOIN active_in_window a ON e.global_teacher_id = a.global_teacher_id
    WHERE {{WHERE_CLAUSE}}
      AND a.global_teacher_id IS NULL
)
SELECT
    i.teacher_code,
    i.teacher_name,
    i.employment_type,
    i.teacher_status,
    i.teacher_city,
    i.teacher_district,
    i.teacher_state,
    i.teacher_apex,
    STRING_AGG(DISTINCT i.course_name, ', ') AS eligible_courses_not_taught,
    i.teacher_email,
    i.teacher_phone
FROM inactive_rows i
GROUP BY
    i.global_teacher_id,
    i.teacher_code,
    i.teacher_name,
    i.employment_type,
    i.teacher_status,
    i.teacher_city,
    i.teacher_district,
    i.teacher_state,
    i.teacher_apex,
    i.teacher_email,
    i.teacher_phone
ORDER BY i.teacher_name ASC
LIMIT 1000000
