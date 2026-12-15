WITH active_in_window AS (
    SELECT DISTINCT p.global_teacher_id
    FROM v_llm_secure_teacher_performance p
    WHERE p.course_type::text IN ({{SELECTED_COURSE_IDS}})
      AND COALESCE(p.event_status, 'Not Cancelled') != 'Cancelled'
      AND p.event_start_date >= :date_from
      AND p.event_start_date <= :date_to
),
eligible_teachers AS (
    SELECT DISTINCT e.global_teacher_id
    FROM v_llm_secure_teacher_eligibility e
    WHERE {{WHERE_CLAUSE}}
)
SELECT
    COUNT(*) AS unique_eligible_teachers,
    COUNT(a.global_teacher_id) AS unique_active_teachers,
    COUNT(*) - COUNT(a.global_teacher_id) AS unique_inactive_teachers
FROM eligible_teachers et
LEFT JOIN active_in_window a ON et.global_teacher_id = a.global_teacher_id
